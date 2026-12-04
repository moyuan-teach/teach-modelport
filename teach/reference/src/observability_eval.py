from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .contracts import GatewayTrace, InferenceRequest
from .resilience_router import (
    AdaptiveModelRouter,
    AllProvidersUnavailableError,
    ProviderEndpoint,
    UpstreamProviderError,
)


def percentile(values: Sequence[float], pct: float) -> float:
    """Nearest-rank percentile for pct in [0, 100]."""
    if not (0.0 <= pct <= 100.0):
        raise ValueError("pct must be between 0 and 100")
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    if pct == 0.0:
        return ordered[0]
    rank = max(1, int(math.ceil((pct / 100.0) * len(ordered))))
    return ordered[min(rank - 1, len(ordered) - 1)]


@dataclass(frozen=True)
class GatewayMetricsReport:
    """Aggregated gateway SLO metrics: TTFT/TPOT percentiles, cache hit rate, and cost savings."""

    total_requests: int
    error_count: int
    error_rate: float
    ttft_p50_ms: float
    ttft_p95_ms: float
    ttft_p99_ms: float
    tpot_p50_ms: float
    tpot_p95_ms: float
    tpot_p99_ms: float
    cache_hit_rate: float
    total_cost_usd: float
    baseline_uncached_cost_usd: float
    cost_savings_usd: float
    cost_savings_pct: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_requests": self.total_requests,
            "error_count": self.error_count,
            "error_rate": round(self.error_rate, 4),
            "ttft_p50_ms": round(self.ttft_p50_ms, 3),
            "ttft_p95_ms": round(self.ttft_p95_ms, 3),
            "ttft_p99_ms": round(self.ttft_p99_ms, 3),
            "tpot_p50_ms": round(self.tpot_p50_ms, 3),
            "tpot_p95_ms": round(self.tpot_p95_ms, 3),
            "tpot_p99_ms": round(self.tpot_p99_ms, 3),
            "cache_hit_rate": round(self.cache_hit_rate, 4),
            "total_cost_usd": round(self.total_cost_usd, 8),
            "baseline_uncached_cost_usd": round(self.baseline_uncached_cost_usd, 8),
            "cost_savings_usd": round(self.cost_savings_usd, 8),
            "cost_savings_pct": round(self.cost_savings_pct, 2),
        }


class GatewayEvaluator:
    """Computes P50/P95/P99 TTFT, TPOT, cache hit rate, and unit cost savings from traces."""

    def evaluate(
        self,
        traces: Sequence[GatewayTrace],
        *,
        uncached_input_per_1k_usd: float = 0.003,
        output_per_1k_usd: float = 0.015,
    ) -> GatewayMetricsReport:
        if not traces:
            return GatewayMetricsReport(
                total_requests=0,
                error_count=0,
                error_rate=0.0,
                ttft_p50_ms=0.0,
                ttft_p95_ms=0.0,
                ttft_p99_ms=0.0,
                tpot_p50_ms=0.0,
                tpot_p95_ms=0.0,
                tpot_p99_ms=0.0,
                cache_hit_rate=0.0,
                total_cost_usd=0.0,
                baseline_uncached_cost_usd=0.0,
                cost_savings_usd=0.0,
                cost_savings_pct=0.0,
            )

        total = len(traces)
        errors = sum(1 for t in traces if t.status_code >= 400 or t.error_code is not None)
        ttfts = [t.ttft_ms for t in traces]
        tpots = [t.tpot_ms for t in traces]
        cache_hits = sum(1 for t in traces if t.cache_hit)

        actual_cost = sum(t.cost_usd for t in traces)
        baseline_cost = sum(
            (t.usage.prompt_tokens / 1000.0) * uncached_input_per_1k_usd
            + (t.usage.completion_tokens / 1000.0) * output_per_1k_usd
            for t in traces
        )
        savings = max(0.0, baseline_cost - actual_cost)
        savings_pct = (savings / baseline_cost * 100.0) if baseline_cost > 0.0 else 0.0

        return GatewayMetricsReport(
            total_requests=total,
            error_count=errors,
            error_rate=errors / float(total),
            ttft_p50_ms=percentile(ttfts, 50.0),
            ttft_p95_ms=percentile(ttfts, 95.0),
            ttft_p99_ms=percentile(ttfts, 99.0),
            tpot_p50_ms=percentile(tpots, 50.0),
            tpot_p95_ms=percentile(tpots, 95.0),
            tpot_p99_ms=percentile(tpots, 99.0),
            cache_hit_rate=cache_hits / float(total),
            total_cost_usd=round(actual_cost, 8),
            baseline_uncached_cost_usd=round(baseline_cost, 8),
            cost_savings_usd=round(savings, 8),
            cost_savings_pct=round(savings_pct, 2),
        )


@dataclass(frozen=True)
class ShadowComparison:
    """Non-blocking comparison record between primary and shadow model executions."""

    request_id: str
    primary_model: str
    shadow_model: str
    primary_latency_ms: float
    shadow_latency_ms: float
    user_perceived_latency_ms: float
    primary_cost_usd: float
    shadow_cost_usd: float
    quality_agreement_score: float
    shadow_failed: bool
    shadow_error: Optional[str] = None


def _default_quality_agreement(primary_text: str, shadow_text: str) -> float:
    p_tokens = set(primary_text.lower().split())
    s_tokens = set(shadow_text.lower().split())
    if not p_tokens and not s_tokens:
        return 1.0
    if not p_tokens or not s_tokens:
        return 0.0
    return len(p_tokens & s_tokens) / float(len(p_tokens | s_tokens))


class ShadowTrafficMirror:
    """Mirrors requests to a shadow model offline without impacting primary user latency or errors."""

    def __init__(self) -> None:
        self._records: List[ShadowComparison] = []

    @property
    def records(self) -> Tuple[ShadowComparison, ...]:
        return tuple(self._records)

    def mirror(
        self,
        *,
        request_id: str,
        primary_model: str,
        shadow_model: str,
        primary_fn: Callable[[], Dict[str, Any]],
        shadow_fn: Callable[[], Dict[str, Any]],
        quality_scorer: Optional[Callable[[str, str], float]] = None,
    ) -> Tuple[Dict[str, Any], ShadowComparison]:
        """Run primary response for user and isolate shadow execution failures/latency."""
        primary_result = primary_fn()
        primary_latency_ms = float(primary_result.get("latency_ms", 0.0))
        primary_cost_usd = float(primary_result.get("cost_usd", 0.0))
        primary_text = str(primary_result.get("text", ""))

        shadow_latency_ms = 0.0
        shadow_cost_usd = 0.0
        quality_score = 0.0
        shadow_failed = False
        shadow_error: Optional[str] = None

        try:
            shadow_result = shadow_fn()
            shadow_latency_ms = float(shadow_result.get("latency_ms", 0.0))
            shadow_cost_usd = float(shadow_result.get("cost_usd", 0.0))
            shadow_text = str(shadow_result.get("text", ""))
            scorer = quality_scorer if quality_scorer is not None else _default_quality_agreement
            quality_score = max(0.0, min(1.0, float(scorer(primary_text, shadow_text))))
        except Exception as exc:  # Shadow failures must NEVER propagate to user path.
            shadow_failed = True
            shadow_error = f"{type(exc).__name__}: {exc}"

        comp = ShadowComparison(
            request_id=request_id,
            primary_model=primary_model,
            shadow_model=shadow_model,
            primary_latency_ms=primary_latency_ms,
            shadow_latency_ms=shadow_latency_ms,
            user_perceived_latency_ms=primary_latency_ms,
            primary_cost_usd=primary_cost_usd,
            shadow_cost_usd=shadow_cost_usd,
            quality_agreement_score=round(quality_score, 4),
            shadow_failed=shadow_failed,
            shadow_error=shadow_error,
        )
        self._records.append(comp)
        return primary_result, comp

    def summary(self) -> Dict[str, Any]:
        if not self._records:
            return {
                "total_mirrored": 0,
                "shadow_error_rate": 0.0,
                "avg_quality_agreement": 0.0,
                "primary_total_cost_usd": 0.0,
                "shadow_total_cost_usd": 0.0,
                "cost_delta_pct": 0.0,
            }
        total = len(self._records)
        failed = sum(1 for r in self._records if r.shadow_failed)
        ok_records = [r for r in self._records if not r.shadow_failed]
        avg_quality = (
            sum(r.quality_agreement_score for r in ok_records) / float(len(ok_records))
            if ok_records
            else 0.0
        )
        p_cost = sum(r.primary_cost_usd for r in self._records)
        s_cost = sum(r.shadow_cost_usd for r in ok_records)
        delta_pct = ((s_cost - p_cost) / p_cost * 100.0) if p_cost > 0.0 else 0.0
        return {
            "total_mirrored": total,
            "shadow_error_rate": round(failed / float(total), 4),
            "avg_quality_agreement": round(avg_quality, 4),
            "primary_total_cost_usd": round(p_cost, 8),
            "shadow_total_cost_usd": round(s_cost, 8),
            "cost_delta_pct": round(delta_pct, 2),
        }


class ChaosScenario(str, Enum):
    """Deterministic chaos injection profiles for inference gateway drills."""

    PROVIDER_OUTAGE = "provider_outage"
    RATE_LIMIT_STORM = "rate_limit_storm"


@dataclass(frozen=True)
class ChaosDrillReport:
    """Verification report from a multi-region failover chaos drill."""

    scenario: ChaosScenario
    faulted_region: str
    total_requests: int
    succeeded_requests: int
    failed_requests: int
    failover_count: int
    regions_served: Tuple[str, ...]
    primary_region_tripped: bool
    availability_rate: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "scenario": self.scenario.value,
            "faulted_region": self.faulted_region,
            "total_requests": self.total_requests,
            "succeeded_requests": self.succeeded_requests,
            "failed_requests": self.failed_requests,
            "failover_count": self.failover_count,
            "regions_served": list(self.regions_served),
            "primary_region_tripped": self.primary_region_tripped,
            "availability_rate": round(self.availability_rate, 4),
        }


class ChaosGatewayDrill:
    """Injects regional provider outage or 429 storms to verify automatic multi-region failover."""

    def run_drill(
        self,
        router: AdaptiveModelRouter,
        requests: Sequence[InferenceRequest],
        *,
        scenario: ChaosScenario,
        faulted_region: str,
    ) -> ChaosDrillReport:
        status_code = 503 if scenario == ChaosScenario.PROVIDER_OUTAGE else 429
        fault_msg = (
            "injected regional outage"
            if scenario == ChaosScenario.PROVIDER_OUTAGE
            else "injected 429 rate-limit storm"
        )

        def _invoker(ep: ProviderEndpoint, req: InferenceRequest) -> str:
            if ep.region == faulted_region:
                raise UpstreamProviderError(ep.provider, ep.model, status_code, fault_msg)
            return f"ok:{ep.region}:{ep.provider}:{req.request_id}"

        succeeded = 0
        failed = 0
        failovers = 0
        regions: List[str] = []

        for req in requests:
            try:
                outcome = router.execute_with_fallback(req, _invoker)
                succeeded += 1
                if outcome.fallback_used:
                    failovers += 1
                if outcome.region not in regions:
                    regions.append(outcome.region)
            except AllProvidersUnavailableError:
                failed += 1

        faulted_keys = [ep.route_key for ep in router.endpoints if ep.region == faulted_region]
        primary_tripped = any(
            router.breaker.state(key).value == "open" for key in faulted_keys
        )
        total = len(requests)
        availability = (succeeded / float(total)) if total > 0 else 1.0
        return ChaosDrillReport(
            scenario=scenario,
            faulted_region=faulted_region,
            total_requests=total,
            succeeded_requests=succeeded,
            failed_requests=failed,
            failover_count=failovers,
            regions_served=tuple(regions),
            primary_region_tripped=primary_tripped,
            availability_rate=availability,
        )


class CanaryAction(str, Enum):
    """Automated rollout gate action for gateway canary releases."""

    PROMOTE = "PROMOTE"
    HOLD = "HOLD"
    ROLLBACK = "ROLLBACK"


@dataclass(frozen=True)
class GatewayCanaryDecision:
    """Decision record emitted by evaluate_gateway_canary."""

    action: CanaryAction
    reasons: Tuple[str, ...]
    metrics: Dict[str, float]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action.value,
            "reasons": list(self.reasons),
            "metrics": dict(self.metrics),
        }


def evaluate_gateway_canary(
    baseline_err: float,
    canary_err: float,
    ttft_p95_ratio: float,
    cost_delta_pct: float,
    *,
    max_hold_err_delta: float = 0.01,
    max_rollback_err_delta: float = 0.03,
    max_hold_ttft_ratio: float = 1.15,
    max_rollback_ttft_ratio: float = 1.35,
    max_hold_cost_delta_pct: float = 10.0,
    max_rollback_cost_delta_pct: float = 25.0,
) -> GatewayCanaryDecision:
    """Evaluate gateway canary error rate, TTFT P95 regression, and unit cost delta."""
    if baseline_err < 0.0 or canary_err < 0.0 or ttft_p95_ratio <= 0.0:
        raise ValueError("baseline_err/canary_err must be >= 0 and ttft_p95_ratio must be > 0")

    err_delta = canary_err - baseline_err
    metrics = {
        "baseline_err": round(baseline_err, 5),
        "canary_err": round(canary_err, 5),
        "err_delta": round(err_delta, 5),
        "ttft_p95_ratio": round(ttft_p95_ratio, 4),
        "cost_delta_pct": round(cost_delta_pct, 2),
    }

    rollback_reasons: List[str] = []
    if canary_err >= 0.05:
        rollback_reasons.append(f"canary_err_hard_cap:{canary_err:.4f}>=0.0500")
    if err_delta >= max_rollback_err_delta:
        rollback_reasons.append(f"err_delta_severe:{err_delta:.4f}>={max_rollback_err_delta:.4f}")
    if ttft_p95_ratio >= max_rollback_ttft_ratio:
        rollback_reasons.append(
            f"ttft_p95_ratio_severe:{ttft_p95_ratio:.3f}>={max_rollback_ttft_ratio:.3f}"
        )
    if cost_delta_pct >= max_rollback_cost_delta_pct:
        rollback_reasons.append(
            f"cost_delta_severe:{cost_delta_pct:.2f}%>={max_rollback_cost_delta_pct:.2f}%"
        )
    if rollback_reasons:
        return GatewayCanaryDecision(
            action=CanaryAction.ROLLBACK,
            reasons=tuple(rollback_reasons),
            metrics=metrics,
        )

    hold_reasons: List[str] = []
    if err_delta > max_hold_err_delta:
        hold_reasons.append(f"err_delta_elevated:{err_delta:.4f}>{max_hold_err_delta:.4f}")
    if ttft_p95_ratio > max_hold_ttft_ratio:
        hold_reasons.append(
            f"ttft_p95_ratio_elevated:{ttft_p95_ratio:.3f}>{max_hold_ttft_ratio:.3f}"
        )
    if cost_delta_pct > max_hold_cost_delta_pct:
        hold_reasons.append(
            f"cost_delta_elevated:{cost_delta_pct:.2f}%>{max_hold_cost_delta_pct:.2f}%"
        )
    if hold_reasons:
        return GatewayCanaryDecision(
            action=CanaryAction.HOLD,
            reasons=tuple(hold_reasons),
            metrics=metrics,
        )

    return GatewayCanaryDecision(
        action=CanaryAction.PROMOTE,
        reasons=("all_gateway_canary_gates_passed",),
        metrics=metrics,
    )
