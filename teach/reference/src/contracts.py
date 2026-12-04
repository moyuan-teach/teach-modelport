from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import hashlib
import json
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple


class RequestPriority(str, Enum):
    """Traffic priority tiers used for congestion-aware load shedding."""

    P0_INTERACTIVE = "P0_INTERACTIVE"
    P1_STANDARD = "P1_STANDARD"
    P2_BATCH = "P2_BATCH"

    @property
    def rank(self) -> int:
        """Lower rank means higher scheduling and admission priority."""
        return _PRIORITY_RANK[self]


_PRIORITY_RANK: Dict[RequestPriority, int] = {
    RequestPriority.P0_INTERACTIVE: 0,
    RequestPriority.P1_STANDARD: 1,
    RequestPriority.P2_BATCH: 2,
}


class WorkerHealth(str, Enum):
    """Runtime health status of an inference backend worker."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


@dataclass(frozen=True)
class PrefixFingerprint:
    """Canonical fingerprint of a request's cacheable KV-Cache prompt prefix."""

    prefix_hash: str
    prefix_chars: int
    prefix_tokens_est: int
    system_hash: str
    message_count: int

    def to_dict(self) -> Dict[str, Any]:
        return {
            "prefix_hash": self.prefix_hash,
            "prefix_chars": self.prefix_chars,
            "prefix_tokens_est": self.prefix_tokens_est,
            "system_hash": self.system_hash,
            "message_count": self.message_count,
        }


@dataclass(frozen=True)
class InferenceRequest:
    """Typed gateway inference request with prefix, capability, and latency constraints."""

    request_id: str
    tenant_id: str
    model: str
    system_prompt: str
    prefix_messages: Tuple[Mapping[str, str], ...] = ()
    user_message: str = ""
    max_tokens: int = 512
    estimated_prompt_tokens: int = 0
    priority: RequestPriority = RequestPriority.P1_STANDARD
    stream: bool = True
    require_json_mode: bool = False
    require_tool_calling: bool = False
    max_ttft_ms: Optional[float] = None
    region: str = "us-east"

    def validate(self) -> None:
        if not self.request_id.strip():
            raise ValueError("request_id must be non-empty")
        if not self.tenant_id.strip():
            raise ValueError("tenant_id must be non-empty")
        if not self.model.strip():
            raise ValueError("model must be non-empty")
        if self.max_tokens <= 0:
            raise ValueError("max_tokens must be positive")
        if self.estimated_prompt_tokens < 0:
            raise ValueError("estimated_prompt_tokens cannot be negative")
        if self.max_ttft_ms is not None and self.max_ttft_ms <= 0:
            raise ValueError("max_ttft_ms must be positive when specified")

    def estimated_total_tokens(self) -> int:
        prompt_est = self.estimated_prompt_tokens
        if prompt_est == 0:
            fp = compute_prefix_hash(self.system_prompt, self.prefix_messages)
            user_est = max(1, len(self.user_message.strip()) // 4) if self.user_message.strip() else 0
            prompt_est = fp.prefix_tokens_est + user_est
        return prompt_est + self.max_tokens

    def to_dict(self) -> Dict[str, Any]:
        return {
            "request_id": self.request_id,
            "tenant_id": self.tenant_id,
            "model": self.model,
            "priority": self.priority.value,
            "max_tokens": self.max_tokens,
            "estimated_prompt_tokens": self.estimated_prompt_tokens,
            "stream": self.stream,
            "require_json_mode": self.require_json_mode,
            "require_tool_calling": self.require_tool_calling,
            "max_ttft_ms": self.max_ttft_ms,
            "region": self.region,
        }


@dataclass(frozen=True)
class BackendWorker:
    """Immutable descriptor for an inference engine replica hosting KV-Cache slots."""

    worker_id: str
    provider: str
    model: str
    region: str = "us-east"
    capacity_inflight: int = 32
    current_inflight: int = 0
    kv_cache_slots: int = 64
    base_ttft_ms: float = 120.0
    health: WorkerHealth = WorkerHealth.HEALTHY

    def __post_init__(self) -> None:
        if not self.worker_id.strip():
            raise ValueError("worker_id must be non-empty")
        if self.capacity_inflight <= 0:
            raise ValueError("capacity_inflight must be positive")
        if self.current_inflight < 0:
            raise ValueError("current_inflight cannot be negative")
        if self.kv_cache_slots <= 0:
            raise ValueError("kv_cache_slots must be positive")
        if self.base_ttft_ms <= 0:
            raise ValueError("base_ttft_ms must be positive")

    @property
    def load_ratio(self) -> float:
        return self.current_inflight / float(self.capacity_inflight)

    def is_available(self) -> bool:
        return self.health != WorkerHealth.UNHEALTHY and self.current_inflight < self.capacity_inflight

    def to_dict(self) -> Dict[str, Any]:
        return {
            "worker_id": self.worker_id,
            "provider": self.provider,
            "model": self.model,
            "region": self.region,
            "capacity_inflight": self.capacity_inflight,
            "current_inflight": self.current_inflight,
            "kv_cache_slots": self.kv_cache_slots,
            "base_ttft_ms": self.base_ttft_ms,
            "health": self.health.value,
        }


@dataclass(frozen=True)
class RouteDecision:
    """Audit record returned by PrefixAwareRouter for a single inference request."""

    request_id: str
    prefix_hash: str
    selected_worker_id: str
    primary_worker_id: str
    cache_hit_expected: bool
    spilled_over: bool
    reason: str
    ring_probe_count: int = 1
    estimated_ttft_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "request_id": self.request_id,
            "prefix_hash": self.prefix_hash,
            "selected_worker_id": self.selected_worker_id,
            "primary_worker_id": self.primary_worker_id,
            "cache_hit_expected": self.cache_hit_expected,
            "spilled_over": self.spilled_over,
            "reason": self.reason,
            "ring_probe_count": self.ring_probe_count,
            "estimated_ttft_ms": round(self.estimated_ttft_ms, 3),
        }


@dataclass(frozen=True)
class TokenUsage:
    """Exact token accounting split into prompt, cached-prefix, and completion tokens."""

    prompt_tokens: int
    cached_tokens: int
    completion_tokens: int

    def __post_init__(self) -> None:
        if self.prompt_tokens < 0 or self.cached_tokens < 0 or self.completion_tokens < 0:
            raise ValueError("Token counts cannot be negative")
        if self.cached_tokens > self.prompt_tokens:
            raise ValueError("cached_tokens cannot exceed prompt_tokens")

    @property
    def uncached_prompt_tokens(self) -> int:
        return self.prompt_tokens - self.cached_tokens

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def cache_hit_ratio(self) -> float:
        if self.prompt_tokens == 0:
            return 0.0
        return self.cached_tokens / float(self.prompt_tokens)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "prompt_tokens": self.prompt_tokens,
            "cached_tokens": self.cached_tokens,
            "uncached_prompt_tokens": self.uncached_prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "cache_hit_ratio": round(self.cache_hit_ratio, 4),
        }


@dataclass(frozen=True)
class BillingEntry:
    """Immutable idempotent billing ledger record for a completed or cancelled stream."""

    entry_id: str
    request_id: str
    tenant_id: str
    provider: str
    model: str
    usage: TokenUsage
    cost_usd: float
    status: str
    recorded_at_s: float
    idempotency_key: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "request_id": self.request_id,
            "tenant_id": self.tenant_id,
            "provider": self.provider,
            "model": self.model,
            "usage": self.usage.to_dict(),
            "cost_usd": round(self.cost_usd, 8),
            "status": self.status,
            "recorded_at_s": self.recorded_at_s,
            "idempotency_key": self.idempotency_key,
        }


@dataclass(frozen=True)
class GatewayTrace:
    """End-to-end observability trace captured for each gateway request."""

    request_id: str
    tenant_id: str
    provider: str
    model: str
    region: str
    worker_id: str
    ttft_ms: float
    tpot_ms: float
    total_latency_ms: float
    usage: TokenUsage
    cost_usd: float
    cache_hit: bool
    status_code: int = 200
    fallback_used: bool = False
    error_code: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "request_id": self.request_id,
            "tenant_id": self.tenant_id,
            "provider": self.provider,
            "model": self.model,
            "region": self.region,
            "worker_id": self.worker_id,
            "ttft_ms": round(self.ttft_ms, 3),
            "tpot_ms": round(self.tpot_ms, 3),
            "total_latency_ms": round(self.total_latency_ms, 3),
            "usage": self.usage.to_dict(),
            "cost_usd": round(self.cost_usd, 8),
            "cache_hit": self.cache_hit,
            "status_code": self.status_code,
            "fallback_used": self.fallback_used,
            "error_code": self.error_code,
        }


def _normalize_text(text: str) -> str:
    """Normalize line endings and strip trailing per-line spaces for stable prefix hashing."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in normalized.split("\n")]
    return "\n".join(lines).strip()


def compute_prefix_hash(
    system_prompt: str,
    prefix_messages: Sequence[Mapping[str, Any]] = (),
) -> PrefixFingerprint:
    """Compute a deterministic canonical SHA-256 fingerprint for KV-Cache prefix routing."""
    norm_system = _normalize_text(system_prompt)
    canonical_messages = []
    total_chars = len(norm_system)
    for idx, msg in enumerate(prefix_messages):
        if not isinstance(msg, Mapping):
            raise TypeError(f"prefix_messages[{idx}] must be a mapping")
        role = str(msg.get("role", "")).strip().lower()
        content = _normalize_text(str(msg.get("content", "")))
        if not role:
            raise ValueError(f"prefix_messages[{idx}] is missing a non-empty 'role'")
        canonical_messages.append({"role": role, "content": content})
        total_chars += len(role) + len(content)

    system_hash = hashlib.sha256(norm_system.encode("utf-8")).hexdigest()
    payload = {
        "system": norm_system,
        "prefix_messages": canonical_messages,
    }
    serialized = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    prefix_hash = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    tokens_est = max(1, (total_chars + 3) // 4) if total_chars > 0 else 0
    return PrefixFingerprint(
        prefix_hash=prefix_hash,
        prefix_chars=total_chars,
        prefix_tokens_est=tokens_est,
        system_hash=system_hash,
        message_count=len(canonical_messages),
    )
