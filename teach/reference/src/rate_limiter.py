from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Callable, Dict, Optional, Tuple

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


@dataclass
class _TenantBucketState:
    quota: TenantQuota
    rpm_tokens: float
    tpm_tokens: float
    last_refill_s: float
    admitted_count: int = 0
    rejected_count: int = 0
    shed_count: int = 0


class DualTokenBucketLimiter:
    """Per-tenant dual RPM/TPM token bucket with reservation reconciliation and priority shedding."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._buckets: Dict[str, _TenantBucketState] = {}
        self._reservations: Dict[str, Tuple[str, int]] = {}
        self._settled: Dict[str, ReconcileResult] = {}

    def register_tenant(self, quota: TenantQuota, *, now_s: Optional[float] = None) -> None:
        now = self._clock() if now_s is None else float(now_s)
        self._buckets[quota.tenant_id] = _TenantBucketState(
            quota=quota,
            rpm_tokens=quota.effective_rpm_capacity,
            tpm_tokens=quota.effective_tpm_capacity,
            last_refill_s=now,
        )

    def _get_state(self, tenant_id: str) -> _TenantBucketState:
        state = self._buckets.get(tenant_id)
        if state is None:
            raise KeyError(f"Unregistered tenant_id: {tenant_id}")
        return state

    def _refill(self, state: _TenantBucketState, now_s: float) -> None:
        elapsed = now_s - state.last_refill_s
        if elapsed <= 0.0:
            return
        rpm_rate = state.quota.rpm_limit / 60.0
        tpm_rate = state.quota.tpm_limit / 60.0
        state.rpm_tokens = min(
            state.quota.effective_rpm_capacity,
            state.rpm_tokens + elapsed * rpm_rate,
        )
        state.tpm_tokens = min(
            state.quota.effective_tpm_capacity,
            state.tpm_tokens + elapsed * tpm_rate,
        )
        state.last_refill_s = now_s

    def _retry_after_for_ratio(self, state: _TenantBucketState, target_ratio: float) -> float:
        rpm_cap = state.quota.effective_rpm_capacity
        tpm_cap = state.quota.effective_tpm_capacity
        rpm_deficit = max(0.0, target_ratio * rpm_cap - state.rpm_tokens)
        tpm_deficit = max(0.0, target_ratio * tpm_cap - state.tpm_tokens)
        wait_rpm = rpm_deficit / (state.quota.rpm_limit / 60.0) if rpm_deficit > 0 else 0.0
        wait_tpm = tpm_deficit / (state.quota.tpm_limit / 60.0) if tpm_deficit > 0 else 0.0
        return max(wait_rpm, wait_tpm)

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
        """Evaluate priority shedding and dual RPM+TPM admission atomically."""
        if not request_id.strip():
            raise ValueError("request_id must be non-empty")
        if estimated_tokens <= 0:
            raise ValueError("estimated_tokens must be positive")

        state = self._get_state(tenant_id)
        now = self._clock() if now_s is None else float(now_s)
        self._refill(state, now)

        rpm_ratio = max(0.0, state.rpm_tokens) / state.quota.effective_rpm_capacity
        tpm_ratio = max(0.0, state.tpm_tokens) / state.quota.effective_tpm_capacity
        min_ratio = min(rpm_ratio, tpm_ratio)

        # Priority admission control sheds lower-tier traffic before exhausting P0 headroom.
        if priority == RequestPriority.P2_BATCH and min_ratio < state.quota.shed_p2_below_ratio:
            state.rejected_count += 1
            state.shed_count += 1
            retry_after = self._retry_after_for_ratio(state, state.quota.shed_p2_below_ratio)
            decision = AdmissionDecision(
                allowed=False,
                tenant_id=tenant_id,
                request_id=request_id,
                priority=priority,
                reserved_tokens=0,
                remaining_rpm=state.rpm_tokens,
                remaining_tpm=state.tpm_tokens,
                reason="priority_shed_p2",
                retry_after_s=retry_after,
                shed_by_priority=True,
            )
            if raise_on_reject:
                raise RateLimitExceededError(tenant_id, decision.reason, retry_after)
            return decision

        if priority == RequestPriority.P1_STANDARD and min_ratio < state.quota.shed_p1_below_ratio:
            state.rejected_count += 1
            state.shed_count += 1
            retry_after = self._retry_after_for_ratio(state, state.quota.shed_p1_below_ratio)
            decision = AdmissionDecision(
                allowed=False,
                tenant_id=tenant_id,
                request_id=request_id,
                priority=priority,
                reserved_tokens=0,
                remaining_rpm=state.rpm_tokens,
                remaining_tpm=state.tpm_tokens,
                reason="priority_shed_p1",
                retry_after_s=retry_after,
                shed_by_priority=True,
            )
            if raise_on_reject:
                raise RateLimitExceededError(tenant_id, decision.reason, retry_after)
            return decision

        rpm_shortfall = max(0.0, 1.0 - state.rpm_tokens)
        tpm_shortfall = max(0.0, float(estimated_tokens) - state.tpm_tokens)
        if rpm_shortfall > 0.0 or tpm_shortfall > 0.0:
            state.rejected_count += 1
            wait_rpm = rpm_shortfall / (state.quota.rpm_limit / 60.0) if rpm_shortfall > 0 else 0.0
            wait_tpm = tpm_shortfall / (state.quota.tpm_limit / 60.0) if tpm_shortfall > 0 else 0.0
            if rpm_shortfall > 0.0 and tpm_shortfall > 0.0:
                reason = "rpm_and_tpm_exhausted"
            elif rpm_shortfall > 0.0:
                reason = "rpm_exhausted"
            else:
                reason = "tpm_exhausted"
            retry_after = max(wait_rpm, wait_tpm)
            decision = AdmissionDecision(
                allowed=False,
                tenant_id=tenant_id,
                request_id=request_id,
                priority=priority,
                reserved_tokens=0,
                remaining_rpm=state.rpm_tokens,
                remaining_tpm=state.tpm_tokens,
                reason=reason,
                retry_after_s=retry_after,
                shed_by_priority=False,
            )
            if raise_on_reject:
                raise RateLimitExceededError(tenant_id, decision.reason, retry_after)
            return decision

        state.rpm_tokens -= 1.0
        state.tpm_tokens -= float(estimated_tokens)
        state.admitted_count += 1
        self._reservations[request_id] = (tenant_id, estimated_tokens)
        return AdmissionDecision(
            allowed=True,
            tenant_id=tenant_id,
            request_id=request_id,
            priority=priority,
            reserved_tokens=estimated_tokens,
            remaining_rpm=state.rpm_tokens,
            remaining_tpm=state.tpm_tokens,
            reason="admitted",
            retry_after_s=0.0,
            shed_by_priority=False,
        )

    def settle_tokens(
        self,
        request_id: str,
        actual_tokens: int,
        *,
        now_s: Optional[float] = None,
    ) -> ReconcileResult:
        """Reconcile reserved vs actual tokens post-stream idempotently."""
        if actual_tokens < 0:
            raise ValueError("actual_tokens cannot be negative")
        if request_id in self._settled:
            prev = self._settled[request_id]
            return ReconcileResult(
                request_id=prev.request_id,
                tenant_id=prev.tenant_id,
                reserved_tokens=prev.reserved_tokens,
                actual_tokens=prev.actual_tokens,
                delta_tokens=prev.delta_tokens,
                remaining_tpm=prev.remaining_tpm,
                already_settled=True,
            )
        reservation = self._reservations.pop(request_id, None)
        if reservation is None:
            raise KeyError(f"No active token reservation for request_id={request_id!r}")

        tenant_id, reserved_tokens = reservation
        state = self._get_state(tenant_id)
        now = self._clock() if now_s is None else float(now_s)
        self._refill(state, now)

        # Positive delta refunds unused tokens; negative delta charges actual overage.
        delta = reserved_tokens - actual_tokens
        state.tpm_tokens = min(
            state.quota.effective_tpm_capacity,
            state.tpm_tokens + float(delta),
        )
        result = ReconcileResult(
            request_id=request_id,
            tenant_id=tenant_id,
            reserved_tokens=reserved_tokens,
            actual_tokens=actual_tokens,
            delta_tokens=delta,
            remaining_tpm=state.tpm_tokens,
            already_settled=False,
        )
        self._settled[request_id] = result
        return result

    def snapshot(self, tenant_id: str, *, now_s: Optional[float] = None) -> Dict[str, Any]:
        state = self._get_state(tenant_id)
        now = self._clock() if now_s is None else float(now_s)
        self._refill(state, now)
        return {
            "tenant_id": tenant_id,
            "rpm_tokens": round(state.rpm_tokens, 3),
            "tpm_tokens": round(state.tpm_tokens, 3),
            "rpm_capacity": state.quota.effective_rpm_capacity,
            "tpm_capacity": state.quota.effective_tpm_capacity,
            "admitted_count": state.admitted_count,
            "rejected_count": state.rejected_count,
            "shed_count": state.shed_count,
        }
