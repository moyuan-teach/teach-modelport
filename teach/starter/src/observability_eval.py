from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

from .contracts import GatewayTrace, InferenceRequest
from .resilience_router import AdaptiveModelRouter


def percentile(values: Sequence[float], pct: float) -> float:
    # TODO(chapter-6): 实现最近秩分位数计算（覆盖 P50 / P95 / P99）。
    raise NotImplementedError("Implement percentile in Chapter 6")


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
        # TODO(chapter-6): 汇总 GatewayTrace 的 TTFT/TPOT 分位数、缓存命中率与缓存节省比例。
        raise NotImplementedError("Implement GatewayEvaluator.evaluate in Chapter 6")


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


class ShadowTrafficMirror:
    """Mirrors requests to a shadow model offline without impacting primary user latency or errors."""

    def __init__(self) -> None:
        self._records: list[ShadowComparison] = []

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
        # TODO(chapter-6): 执行主链路并离线对比影子模型质量与成本，彻底吞掉影子异常且不增加用户感知延迟。
        raise NotImplementedError("Implement ShadowTrafficMirror.mirror in Chapter 6")

    def summary(self) -> Dict[str, Any]:
        # TODO(chapter-6): 汇总影子镜像成功率、平均质量一致度与成本差值百分比。
        raise NotImplementedError("Implement ShadowTrafficMirror.summary in Chapter 6")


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
        # TODO(chapter-7): 对 faulted_region 注入 503 宕机或 429 限流风暴，验证跨区域自动切换与熔断状态。
        raise NotImplementedError("Implement ChaosGatewayDrill.run_drill in Chapter 7")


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
    # TODO(chapter-7): 基于错误率增量、TTFT P95 退化比与单位成本增幅输出 PROMOTE / HOLD / ROLLBACK。
    raise NotImplementedError("Implement evaluate_gateway_canary in Chapter 7")
