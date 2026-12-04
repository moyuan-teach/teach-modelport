from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .contracts import InferenceRequest


class CircuitState(str, Enum):
    """Three-state circuit breaker states per upstream provider route."""

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class UpstreamProviderError(RuntimeError):
    """Raised by an upstream LLM provider call on rate limit, outage, or timeout."""

    def __init__(
        self,
        provider: str,
        model: str,
        status_code: int,
        message: str = "",
        *,
        retryable: Optional[bool] = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self.status_code = status_code
        if retryable is None:
            self.retryable = status_code in (408, 429, 500, 502, 503, 504)
        else:
            self.retryable = retryable
        detail = message or f"upstream HTTP {status_code}"
        super().__init__(f"{provider}/{model} failed ({status_code}): {detail}")


class AllProvidersUnavailableError(RuntimeError):
    """Fail-closed error raised when no compliant provider can serve the request."""

    def __init__(
        self,
        request_id: str,
        attempted_routes: Sequence[str],
        errors: Sequence[str],
    ) -> None:
        self.request_id = request_id
        self.attempted_routes = tuple(attempted_routes)
        self.errors = tuple(errors)
        super().__init__(
            f"All compliant providers unavailable for request_id={request_id!r}; "
            f"attempted={list(self.attempted_routes)}, errors={list(self.errors)}"
        )


@dataclass(frozen=True)
class ProviderEndpoint:
    """Upstream provider/model endpoint with capability, latency, and pricing metadata."""

    provider: str
    model: str
    region: str = "us-east"
    input_cost_per_1k: float = 0.003
    output_cost_per_1k: float = 0.015
    cached_input_discount: float = 0.5
    avg_ttft_ms: float = 150.0
    supports_json_mode: bool = True
    supports_tool_calling: bool = True
    max_context_tokens: int = 128000

    def __post_init__(self) -> None:
        if not self.provider.strip() or not self.model.strip():
            raise ValueError("provider and model must be non-empty")
        if self.input_cost_per_1k < 0 or self.output_cost_per_1k < 0:
            raise ValueError("costs cannot be negative")
        if not (0.0 <= self.cached_input_discount <= 1.0):
            raise ValueError("cached_input_discount must be in [0.0, 1.0]")
        if self.avg_ttft_ms <= 0:
            raise ValueError("avg_ttft_ms must be positive")
        if self.max_context_tokens <= 0:
            raise ValueError("max_context_tokens must be positive")

    @property
    def route_key(self) -> str:
        return f"{self.provider}:{self.model}:{self.region}"

    def estimated_request_cost(self, prompt_tokens: int, max_tokens: int) -> float:
        return (
            (prompt_tokens / 1000.0) * self.input_cost_per_1k
            + (max_tokens / 1000.0) * self.output_cost_per_1k
        )


@dataclass(frozen=True)
class ExecutionOutcome:
    """Result returned by AdaptiveModelRouter after primary or fallback execution."""

    request_id: str
    provider: str
    model: str
    region: str
    route_key: str
    response_text: str
    fallback_used: bool
    attempted_routes: Tuple[str, ...]
    circuit_states: Dict[str, str]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "request_id": self.request_id,
            "provider": self.provider,
            "model": self.model,
            "region": self.region,
            "route_key": self.route_key,
            "response_text": self.response_text,
            "fallback_used": self.fallback_used,
            "attempted_routes": list(self.attempted_routes),
            "circuit_states": dict(self.circuit_states),
        }


@dataclass
class _BreakerRecord:
    state: CircuitState = CircuitState.CLOSED
    consecutive_failures: int = 0
    opened_at_s: Optional[float] = None
    half_open_inflight: int = 0
    trip_count: int = 0


class ProviderCircuitBreaker:
    """Three-state circuit breaker (CLOSED -> OPEN -> HALF_OPEN) isolated per provider/model route."""

    def __init__(
        self,
        *,
        failure_threshold: int = 3,
        recovery_timeout_s: float = 30.0,
        half_open_max_probes: int = 1,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if failure_threshold <= 0:
            raise ValueError("failure_threshold must be positive")
        if recovery_timeout_s <= 0:
            raise ValueError("recovery_timeout_s must be positive")
        if half_open_max_probes <= 0:
            raise ValueError("half_open_max_probes must be positive")
        self._failure_threshold = failure_threshold
        self._recovery_timeout_s = recovery_timeout_s
        self._half_open_max_probes = half_open_max_probes
        self._clock = clock
        self._records: Dict[str, _BreakerRecord] = {}

    def _get(self, route_key: str) -> _BreakerRecord:
        rec = self._records.get(route_key)
        if rec is None:
            rec = _BreakerRecord()
            self._records[route_key] = rec
        return rec

    def _refresh(self, rec: _BreakerRecord) -> None:
        if rec.state == CircuitState.OPEN and rec.opened_at_s is not None:
            if (self._clock() - rec.opened_at_s) >= self._recovery_timeout_s:
                rec.state = CircuitState.HALF_OPEN
                rec.half_open_inflight = 0

    def state(self, route_key: str) -> CircuitState:
        rec = self._get(route_key)
        self._refresh(rec)
        return rec.state

    def allow(self, route_key: str) -> bool:
        """Return True if a call to route_key is permitted under current circuit state."""
        rec = self._get(route_key)
        self._refresh(rec)
        if rec.state == CircuitState.CLOSED:
            return True
        if rec.state == CircuitState.OPEN:
            return False
        if rec.half_open_inflight < self._half_open_max_probes:
            rec.half_open_inflight += 1
            return True
        return False

    def record_success(self, route_key: str) -> None:
        rec = self._get(route_key)
        rec.state = CircuitState.CLOSED
        rec.consecutive_failures = 0
        rec.opened_at_s = None
        rec.half_open_inflight = 0

    def record_failure(self, route_key: str) -> CircuitState:
        rec = self._get(route_key)
        self._refresh(rec)
        if rec.state == CircuitState.HALF_OPEN:
            rec.state = CircuitState.OPEN
            rec.opened_at_s = self._clock()
            rec.half_open_inflight = 0
            rec.consecutive_failures = self._failure_threshold
            rec.trip_count += 1
            return rec.state

        rec.consecutive_failures += 1
        if rec.consecutive_failures >= self._failure_threshold:
            rec.state = CircuitState.OPEN
            rec.opened_at_s = self._clock()
            rec.half_open_inflight = 0
            rec.trip_count += 1
        return rec.state

    def reset(self, route_key: str) -> None:
        self._records[route_key] = _BreakerRecord()

    def snapshot(self) -> Dict[str, str]:
        return {key: self.state(key).value for key in sorted(self._records.keys())}


class AdaptiveModelRouter:
    """Cost- and capability-aware model router with circuit-breaker failover and fail-closed guard."""

    def __init__(
        self,
        endpoints: Sequence[ProviderEndpoint],
        *,
        breaker: Optional[ProviderCircuitBreaker] = None,
    ) -> None:
        if not endpoints:
            raise ValueError("AdaptiveModelRouter requires at least one ProviderEndpoint")
        seen = set()
        for ep in endpoints:
            if ep.route_key in seen:
                raise ValueError(f"Duplicate route_key: {ep.route_key}")
            seen.add(ep.route_key)
        self._endpoints: Tuple[ProviderEndpoint, ...] = tuple(endpoints)
        self._breaker = breaker if breaker is not None else ProviderCircuitBreaker()

    @property
    def breaker(self) -> ProviderCircuitBreaker:
        return self._breaker

    @property
    def endpoints(self) -> Tuple[ProviderEndpoint, ...]:
        return self._endpoints

    def is_compliant(self, endpoint: ProviderEndpoint, request: InferenceRequest) -> bool:
        if request.require_json_mode and not endpoint.supports_json_mode:
            return False
        if request.require_tool_calling and not endpoint.supports_tool_calling:
            return False
        if request.max_ttft_ms is not None and endpoint.avg_ttft_ms > request.max_ttft_ms:
            return False
        total_est = request.estimated_total_tokens()
        if total_est > endpoint.max_context_tokens:
            return False
        return True

    def select_candidates(self, request: InferenceRequest) -> Tuple[ProviderEndpoint, ...]:
        """Return capability- and latency-compliant endpoints sorted by lowest estimated cost."""
        request.validate()
        prompt_tokens = request.estimated_prompt_tokens or max(
            1, request.estimated_total_tokens() - request.max_tokens
        )
        compliant = [ep for ep in self._endpoints if self.is_compliant(ep, request)]
        compliant.sort(
            key=lambda ep: (
                round(ep.estimated_request_cost(prompt_tokens, request.max_tokens), 8),
                0 if ep.region == request.region else 1,
                ep.avg_ttft_ms,
                ep.route_key,
            )
        )
        return tuple(compliant)

    def execute_with_fallback(
        self,
        request: InferenceRequest,
        invoker: Callable[[ProviderEndpoint, InferenceRequest], str],
    ) -> ExecutionOutcome:
        """Execute against the cheapest compliant healthy provider with automatic failover."""
        candidates = self.select_candidates(request)
        if not candidates:
            raise AllProvidersUnavailableError(
                request.request_id,
                attempted_routes=(),
                errors=("no_compliant_provider_endpoint",),
            )

        attempted: List[str] = []
        errors: List[str] = []
        had_failure_or_skip = False

        for idx, ep in enumerate(candidates):
            route_key = ep.route_key
            if not self._breaker.allow(route_key):
                attempted.append(f"{route_key}:circuit_open")
                errors.append(f"{route_key}:circuit_open")
                had_failure_or_skip = True
                continue

            attempted.append(route_key)
            try:
                response_text = invoker(ep, request)
            except UpstreamProviderError as exc:
                if not exc.retryable:
                    raise
                self._breaker.record_failure(route_key)
                errors.append(f"{route_key}:http_{exc.status_code}")
                had_failure_or_skip = True
                continue
            except TimeoutError as exc:
                self._breaker.record_failure(route_key)
                errors.append(f"{route_key}:timeout:{exc}")
                had_failure_or_skip = True
                continue

            self._breaker.record_success(route_key)
            states = {cand.route_key: self._breaker.state(cand.route_key).value for cand in candidates}
            return ExecutionOutcome(
                request_id=request.request_id,
                provider=ep.provider,
                model=ep.model,
                region=ep.region,
                route_key=route_key,
                response_text=response_text,
                fallback_used=(idx > 0 or had_failure_or_skip),
                attempted_routes=tuple(attempted),
                circuit_states=states,
            )

        raise AllProvidersUnavailableError(
            request.request_id,
            attempted_routes=attempted,
            errors=errors,
        )
