from __future__ import annotations

from dataclasses import dataclass
import json
import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from .contracts import BillingEntry, TokenUsage


class BillingConflictError(ValueError):
    """Raised when an idempotency key is re-settled with conflicting usage or cost."""


@dataclass(frozen=True)
class ModelPricing:
    """Per-1K token pricing table including cached-prefix input discount."""

    provider: str
    model: str
    input_per_1k_usd: float
    output_per_1k_usd: float
    cached_input_per_1k_usd: float

    def __post_init__(self) -> None:
        if not self.provider.strip() or not self.model.strip():
            raise ValueError("provider and model must be non-empty")
        if (
            self.input_per_1k_usd < 0
            or self.output_per_1k_usd < 0
            or self.cached_input_per_1k_usd < 0
        ):
            raise ValueError("pricing rates cannot be negative")
        if self.cached_input_per_1k_usd > self.input_per_1k_usd:
            raise ValueError("cached_input_per_1k_usd cannot exceed input_per_1k_usd")


@dataclass(frozen=True)
class SSEFrame:
    """Single Server-Sent Events frame with monotonic sequence id."""

    seq: int
    event: str
    data: str
    raw: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seq": self.seq,
            "event": self.event,
            "data": self.data,
            "raw": self.raw,
        }


def count_chunk_tokens(text: str) -> int:
    """Deterministic lightweight tokenizer counting emitted completion tokens per SSE chunk."""
    stripped = text.strip()
    if not stripped:
        return 0
    return max(1, len(stripped.split()))


def compute_cached_cost_usd(
    prompt_tokens: int,
    cached_tokens: int,
    completion_tokens: int,
    pricing: ModelPricing,
) -> float:
    """Compute exact USD cost applying cached-prefix input discount."""
    usage = TokenUsage(
        prompt_tokens=prompt_tokens,
        cached_tokens=cached_tokens,
        completion_tokens=completion_tokens,
    )
    uncached_cost = (usage.uncached_prompt_tokens / 1000.0) * pricing.input_per_1k_usd
    cached_cost = (usage.cached_tokens / 1000.0) * pricing.cached_input_per_1k_usd
    completion_cost = (usage.completion_tokens / 1000.0) * pricing.output_per_1k_usd
    return round(uncached_cost + cached_cost + completion_cost, 8)


def compute_uncached_baseline_cost_usd(usage: TokenUsage, pricing: ModelPricing) -> float:
    """Compute what the same request would have cost with zero KV-Cache hits."""
    prompt_cost = (usage.prompt_tokens / 1000.0) * pricing.input_per_1k_usd
    completion_cost = (usage.completion_tokens / 1000.0) * pricing.output_per_1k_usd
    return round(prompt_cost + completion_cost, 8)


class SSEChunkFramer:
    """Formats monotonic id:/event:/data: SSE frames and tracks exact streamed token usage."""

    def __init__(self, start_seq: int = 1) -> None:
        if start_seq <= 0:
            raise ValueError("start_seq must be positive")
        self._next_seq = start_seq

    @property
    def next_seq(self) -> int:
        return self._next_seq

    def _emit(self, event: str, data: str) -> SSEFrame:
        seq = self._next_seq
        self._next_seq += 1
        raw = f"id: {seq}\nevent: {event}\ndata: {data}\n\n"
        return SSEFrame(seq=seq, event=event, data=data, raw=raw)

    def format_delta(
        self,
        content: str,
        *,
        request_id: str,
        model: str,
        completion_tokens_so_far: int,
    ) -> SSEFrame:
        payload = json.dumps(
            {
                "request_id": request_id,
                "model": model,
                "delta": content,
                "completion_tokens": completion_tokens_so_far,
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return self._emit("delta", payload)

    def format_usage(
        self,
        usage: TokenUsage,
        *,
        request_id: str,
        cost_usd: float,
    ) -> SSEFrame:
        payload = json.dumps(
            {
                "request_id": request_id,
                "usage": usage.to_dict(),
                "cost_usd": round(cost_usd, 8),
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return self._emit("usage", payload)

    def format_done(self, request_id: str, *, finish_reason: str = "stop") -> SSEFrame:
        _ = (request_id, finish_reason)
        return self._emit("done", "[DONE]")

    def stream_response(
        self,
        chunks: Iterable[str],
        *,
        request_id: str,
        model: str,
        prompt_tokens: int,
        cached_tokens: int,
        pricing: ModelPricing,
        cancel_after_chunks: Optional[int] = None,
    ) -> Tuple[Tuple[SSEFrame, ...], TokenUsage, bool]:
        """Emit SSE delta frames, honoring client disconnect/cancel while accounting exact tokens."""
        if cancel_after_chunks is not None and cancel_after_chunks < 0:
            raise ValueError("cancel_after_chunks cannot be negative")

        frames: List[SSEFrame] = []
        emitted_chunks = 0
        completion_tokens = 0
        cancelled = False

        for chunk in chunks:
            if cancel_after_chunks is not None and emitted_chunks >= cancel_after_chunks:
                cancelled = True
                break
            completion_tokens += count_chunk_tokens(chunk)
            emitted_chunks += 1
            frames.append(
                self.format_delta(
                    chunk,
                    request_id=request_id,
                    model=model,
                    completion_tokens_so_far=completion_tokens,
                )
            )

        usage = TokenUsage(
            prompt_tokens=prompt_tokens,
            cached_tokens=cached_tokens,
            completion_tokens=completion_tokens,
        )
        if not cancelled:
            cost_usd = compute_cached_cost_usd(
                usage.prompt_tokens,
                usage.cached_tokens,
                usage.completion_tokens,
                pricing,
            )
            frames.append(self.format_usage(usage, request_id=request_id, cost_usd=cost_usd))
            frames.append(self.format_done(request_id))

        return tuple(frames), usage, cancelled


class StreamBillingLedger:
    """Idempotent stream billing ledger settling completed or client-cancelled requests exactly once."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._entries_by_key: Dict[str, BillingEntry] = {}
        self._entries_order: List[BillingEntry] = []
        self._savings_by_key: Dict[str, float] = {}
        self._seq = 0

    def settle_stream(
        self,
        *,
        request_id: str,
        tenant_id: str,
        pricing: ModelPricing,
        usage: TokenUsage,
        cancelled: bool = False,
        idempotency_key: Optional[str] = None,
        now_s: Optional[float] = None,
    ) -> BillingEntry:
        """Record billing entry idempotently; identical retries return the original entry."""
        if not request_id.strip() or not tenant_id.strip():
            raise ValueError("request_id and tenant_id must be non-empty")

        key = idempotency_key if idempotency_key is not None else f"{tenant_id}:{request_id}"
        if not key.strip():
            raise ValueError("idempotency_key must be non-empty")

        status = "cancelled_partial" if cancelled else "settled"
        cost_usd = compute_cached_cost_usd(
            usage.prompt_tokens,
            usage.cached_tokens,
            usage.completion_tokens,
            pricing,
        )

        existing = self._entries_by_key.get(key)
        if existing is not None:
            if (
                existing.request_id == request_id
                and existing.tenant_id == tenant_id
                and existing.provider == pricing.provider
                and existing.model == pricing.model
                and existing.usage == usage
                and existing.status == status
                and existing.cost_usd == cost_usd
            ):
                return existing
            raise BillingConflictError(
                f"Idempotency key {key!r} already settled with different billing payload"
            )

        self._seq += 1
        recorded_at = self._clock() if now_s is None else float(now_s)
        entry = BillingEntry(
            entry_id=f"bill-{self._seq:06d}",
            request_id=request_id,
            tenant_id=tenant_id,
            provider=pricing.provider,
            model=pricing.model,
            usage=usage,
            cost_usd=cost_usd,
            status=status,
            recorded_at_s=recorded_at,
            idempotency_key=key,
        )
        baseline_cost = compute_uncached_baseline_cost_usd(usage, pricing)
        self._entries_by_key[key] = entry
        self._entries_order.append(entry)
        self._savings_by_key[key] = round(max(0.0, baseline_cost - cost_usd), 8)
        return entry

    def get_entry(self, idempotency_key: str) -> Optional[BillingEntry]:
        return self._entries_by_key.get(idempotency_key)

    def entries_for_tenant(self, tenant_id: str) -> Tuple[BillingEntry, ...]:
        return tuple(e for e in self._entries_order if e.tenant_id == tenant_id)

    def tenant_spend_usd(self, tenant_id: str) -> float:
        return round(sum(e.cost_usd for e in self._entries_order if e.tenant_id == tenant_id), 8)

    def reconcile_summary(self) -> Dict[str, Any]:
        settled_count = sum(1 for e in self._entries_order if e.status == "settled")
        cancelled_count = sum(1 for e in self._entries_order if e.status == "cancelled_partial")
        total_spend = round(sum(e.cost_usd for e in self._entries_order), 8)
        total_savings = round(sum(self._savings_by_key.values()), 8)
        return {
            "total_entries": len(self._entries_order),
            "settled_count": settled_count,
            "cancelled_partial_count": cancelled_count,
            "total_spend_usd": total_spend,
            "total_cached_savings_usd": total_savings,
        }
