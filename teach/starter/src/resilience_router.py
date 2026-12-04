from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import time
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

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
        self._failure_threshold = failure_threshold
        self._recovery_timeout_s = recovery_timeout_s
        self._half_open_max_probes = half_open_max_probes
        self._clock = clock

    def state(self, route_key: str) -> CircuitState:
        # TODO(chapter-4): 返回 route_key 当前熔断状态，超时后自动由 OPEN 转入 HALF_OPEN。
        raise NotImplementedError("Implement ProviderCircuitBreaker.state in Chapter 4")

    def allow(self, route_key: str) -> bool:
        # TODO(chapter-4): CLOSED 放行、OPEN 短路拒绝、HALF_OPEN 仅放行限定探测次数。
        raise NotImplementedError("Implement ProviderCircuitBreaker.allow in Chapter 4")

    def record_success(self, route_key: str) -> None:
        # TODO(chapter-4): 成功回调重置连续失败计数并将熔断器恢复为 CLOSED。
        raise NotImplementedError("Implement ProviderCircuitBreaker.record_success in Chapter 4")

    def record_failure(self, route_key: str) -> CircuitState:
        # TODO(chapter-4): 累加失败计数；达到阈值或 HALF_OPEN 探测失败时立即转入 OPEN。
        raise NotImplementedError("Implement ProviderCircuitBreaker.record_failure in Chapter 4")

    def reset(self, route_key: str) -> None:
        # TODO(chapter-4): 将指定 route_key 重置为初始 CLOSED 状态。
        raise NotImplementedError("Implement ProviderCircuitBreaker.reset in Chapter 4")

    def snapshot(self) -> Dict[str, str]:
        # TODO(chapter-4): 返回所有已追踪 route_key 的熔断状态字典。
        raise NotImplementedError("Implement ProviderCircuitBreaker.snapshot in Chapter 4")


class AdaptiveModelRouter:
    """Cost- and capability-aware model router with circuit-breaker failover and fail-closed guard."""

    def __init__(
        self,
        endpoints: Sequence[ProviderEndpoint],
        *,
        breaker: Optional[ProviderCircuitBreaker] = None,
    ) -> None:
        self._endpoints: Tuple[ProviderEndpoint, ...] = tuple(endpoints)
        self._breaker = breaker if breaker is not None else ProviderCircuitBreaker()

    @property
    def breaker(self) -> ProviderCircuitBreaker:
        return self._breaker

    @property
    def endpoints(self) -> Tuple[ProviderEndpoint, ...]:
        return self._endpoints

    def is_compliant(self, endpoint: ProviderEndpoint, request: InferenceRequest) -> bool:
        # TODO(chapter-4): 严格校验 JSON 模式、工具调用能力、max_ttft_ms 与上下文窗口上限。
        raise NotImplementedError("Implement AdaptiveModelRouter.is_compliant in Chapter 4")

    def select_candidates(self, request: InferenceRequest) -> Tuple[ProviderEndpoint, ...]:
        # TODO(chapter-4): 过滤不合规节点后，按预估请求成本升序（同区优先、延迟次之）排序。
        raise NotImplementedError("Implement AdaptiveModelRouter.select_candidates in Chapter 4")

    def execute_with_fallback(
        self,
        request: InferenceRequest,
        invoker: Callable[[ProviderEndpoint, InferenceRequest], str],
    ) -> ExecutionOutcome:
        # TODO(chapter-4): 按候选顺序结合熔断器执行，遇 429/503/超时自动切换下一合规节点，
        # 全线不可用时 Fail-Closed 抛出 AllProvidersUnavailableError。
        raise NotImplementedError("Implement AdaptiveModelRouter.execute_with_fallback in Chapter 4")
