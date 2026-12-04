from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Callable, Dict, Iterable, Optional, Tuple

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
    # TODO(chapter-5): 确定性统计每个 SSE 文本块产出的 completion token 数。
    raise NotImplementedError("Implement count_chunk_tokens in Chapter 5")


def compute_cached_cost_usd(
    prompt_tokens: int,
    cached_tokens: int,
    completion_tokens: int,
    pricing: ModelPricing,
) -> float:
    # TODO(chapter-5): 拆分未命中 prompt 与命中 cached_tokens，按折扣单价精准计算美元费用。
    raise NotImplementedError("Implement compute_cached_cost_usd in Chapter 5")


def compute_uncached_baseline_cost_usd(usage: TokenUsage, pricing: ModelPricing) -> float:
    # TODO(chapter-5): 计算零 KV-Cache 命中时的基线费用用于核对节省额。
    raise NotImplementedError("Implement compute_uncached_baseline_cost_usd in Chapter 5")


class SSEChunkFramer:
    """Formats monotonic id:/event:/data: SSE frames and tracks exact streamed token usage."""

    def __init__(self, start_seq: int = 1) -> None:
        self._next_seq = start_seq

    @property
    def next_seq(self) -> int:
        return self._next_seq

    def format_delta(
        self,
        content: str,
        *,
        request_id: str,
        model: str,
        completion_tokens_so_far: int,
    ) -> SSEFrame:
        # TODO(chapter-5): 生成单调递增 id 的 event: delta 帧。
        raise NotImplementedError("Implement SSEChunkFramer.format_delta in Chapter 5")

    def format_usage(
        self,
        usage: TokenUsage,
        *,
        request_id: str,
        cost_usd: float,
    ) -> SSEFrame:
        # TODO(chapter-5): 生成包含 TokenUsage 与 cost_usd 的 event: usage 帧。
        raise NotImplementedError("Implement SSEChunkFramer.format_usage in Chapter 5")

    def format_done(self, request_id: str, *, finish_reason: str = "stop") -> SSEFrame:
        # TODO(chapter-5): 生成终结 [DONE] 帧。
        raise NotImplementedError("Implement SSEChunkFramer.format_done in Chapter 5")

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
        # TODO(chapter-5): 逐块封装 SSE 帧；支持客户端中途断连取消并精确统计已发送部分 Token。
        raise NotImplementedError("Implement SSEChunkFramer.stream_response in Chapter 5")


class StreamBillingLedger:
    """Idempotent stream billing ledger settling completed or client-cancelled requests exactly once."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock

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
        # TODO(chapter-5): 基于 idempotency_key 幂等入账（含断连部分计费），
        # 同键同账单直接返回原记录不重复扣款，同键异账单抛出 BillingConflictError。
        raise NotImplementedError("Implement StreamBillingLedger.settle_stream in Chapter 5")

    def get_entry(self, idempotency_key: str) -> Optional[BillingEntry]:
        raise NotImplementedError("Implement StreamBillingLedger.get_entry in Chapter 5")

    def entries_for_tenant(self, tenant_id: str) -> Tuple[BillingEntry, ...]:
        raise NotImplementedError("Implement StreamBillingLedger.entries_for_tenant in Chapter 5")

    def tenant_spend_usd(self, tenant_id: str) -> float:
        raise NotImplementedError("Implement StreamBillingLedger.tenant_spend_usd in Chapter 5")

    def reconcile_summary(self) -> Dict[str, Any]:
        raise NotImplementedError("Implement StreamBillingLedger.reconcile_summary in Chapter 5")
