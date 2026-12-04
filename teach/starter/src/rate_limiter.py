from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Callable, Dict, Optional

from .contracts import RequestPriority


class RateLimitExceededError(RuntimeError):
    """Raised when a tenant exceeds RPM/TPM quota or is shed by priority admission control."""

    def __init__(self, tenant_id: str, reason: str, retry_after_s: float) -> None:
        super().__init__(
            f"Rate limit rejected for tenant={tenant_id!r} reason={reason!r} retry_after_s={retry_after_s:.3f}"
        )
        self.tenant_id = tenant_id
        self.reason = reason
        self.retry_after_s = retry_after_s


@dataclass(frozen=True)
class TenantQuota:
    """Dual-dimension RPM + TPM quota with congestion-based priority shedding thresholds."""

    tenant_id: str
    rpm_limit: int
    tpm_limit: int
    rpm_burst: Optional[int] = None
    tpm_burst: Optional[int] = None
    shed_p2_below_ratio: float = 0.25
    shed_p1_below_ratio: float = 0.10

    def __post_init__(self) -> None:
        if not self.tenant_id.strip():
            raise ValueError("tenant_id must be non-empty")
        if self.rpm_limit <= 0 or self.tpm_limit <= 0:
            raise ValueError("rpm_limit and tpm_limit must be positive")
        if self.rpm_burst is not None and self.rpm_burst <= 0:
            raise ValueError("rpm_burst must be positive when set")
        if self.tpm_burst is not None and self.tpm_burst <= 0:
            raise ValueError("tpm_burst must be positive when set")
        if not (0.0 <= self.shed_p1_below_ratio <= self.shed_p2_below_ratio <= 1.0):
            raise ValueError("Require 0.0 <= shed_p1_below_ratio <= shed_p2_below_ratio <= 1.0")

    @property
    def effective_rpm_capacity(self) -> float:
        return float(self.rpm_burst if self.rpm_burst is not None else self.rpm_limit)

    @property
    def effective_tpm_capacity(self) -> float:
        return float(self.tpm_burst if self.tpm_burst is not None else self.tpm_limit)


@dataclass(frozen=True)
class AdmissionDecision:
    """Outcome of a dual-bucket rate-limit and priority admission check."""

    allowed: bool
    tenant_id: str
    request_id: str
    priority: RequestPriority
    reserved_tokens: int
    remaining_rpm: float
    remaining_tpm: float
    reason: str
    retry_after_s: float = 0.0
    shed_by_priority: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "allowed": self.allowed,
            "tenant_id": self.tenant_id,
            "request_id": self.request_id,
            "priority": self.priority.value,
            "reserved_tokens": self.reserved_tokens,
            "remaining_rpm": round(self.remaining_rpm, 3),
            "remaining_tpm": round(self.remaining_tpm, 3),
            "reason": self.reason,
            "retry_after_s": round(self.retry_after_s, 4),
            "shed_by_priority": self.shed_by_priority,
        }


@dataclass(frozen=True)
class ReconcileResult:
    """Post-stream token settlement result reconciling reserved vs actual usage."""

    request_id: str
    tenant_id: str
    reserved_tokens: int
    actual_tokens: int
    delta_tokens: int
    remaining_tpm: float
    already_settled: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "request_id": self.request_id,
            "tenant_id": self.tenant_id,
            "reserved_tokens": self.reserved_tokens,
            "actual_tokens": self.actual_tokens,
            "delta_tokens": self.delta_tokens,
            "remaining_tpm": round(self.remaining_tpm, 3),
            "already_settled": self.already_settled,
        }


class DualTokenBucketLimiter:
    """Per-tenant dual RPM/TPM token bucket with reservation reconciliation and priority shedding."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock

    def register_tenant(self, quota: TenantQuota, *, now_s: Optional[float] = None) -> None:
        # TODO(chapter-3): 初始化租户的 RPM 与 TPM 双令牌桶及单调时钟基准。
        raise NotImplementedError("Implement DualTokenBucketLimiter.register_tenant in Chapter 3")

    def admit(
        self,
        tenant_id: str,
        request_id: str,
        estimated_tokens: int,
        *,
        priority: RequestPriority = RequestPriority.P1_STANDARD,
        now_s: Optional[float] = None,
        raise_on_reject: bool = False,
    ) -> AdmissionDecision:
        # TODO(chapter-3): 按单调时钟补充双桶；拥塞时按 P0 > P1 > P2 主动卸载低优流量；
        # 原子检查并扣减 RPM 与 TPM 预留额度，不足时计算精确 retry_after_s。
        raise NotImplementedError("Implement DualTokenBucketLimiter.admit in Chapter 3")

    def settle_tokens(
        self,
        request_id: str,
        actual_tokens: int,
        *,
        now_s: Optional[float] = None,
    ) -> ReconcileResult:
        # TODO(chapter-3): 流式结束后按 reserved - actual 多退少补 TPM 桶，且对重复调用保持幂等。
        raise NotImplementedError("Implement DualTokenBucketLimiter.settle_tokens in Chapter 3")

    def snapshot(self, tenant_id: str, *, now_s: Optional[float] = None) -> Dict[str, Any]:
        # TODO(chapter-3): 返回刷新后的租户双桶余额与准入/卸载统计快照。
        raise NotImplementedError("Implement DualTokenBucketLimiter.snapshot in Chapter 3")
