from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional, Sequence, Tuple

from .contracts import BackendWorker, InferenceRequest, RouteDecision, WorkerHealth


class NoAvailableWorkerError(RuntimeError):
    """Raised when no healthy worker can serve the requested model."""


@dataclass(frozen=True)
class PrefixRoutingSimulation:
    """Comparative KV-Cache hit-rate benchmark: PrefixAwareRouter vs naive round-robin."""

    total_requests: int
    prefix_aware_hits: int
    round_robin_hits: int
    prefix_aware_hit_rate: float
    round_robin_hit_rate: float
    hit_rate_gain_pp: float
    spillover_count: int

    def to_dict(self) -> Dict[str, float | int]:
        return {
            "total_requests": self.total_requests,
            "prefix_aware_hits": self.prefix_aware_hits,
            "round_robin_hits": self.round_robin_hits,
            "prefix_aware_hit_rate": round(self.prefix_aware_hit_rate, 4),
            "round_robin_hit_rate": round(self.round_robin_hit_rate, 4),
            "hit_rate_gain_pp": round(self.hit_rate_gain_pp, 2),
            "spillover_count": self.spillover_count,
        }


class PrefixAwareRouter:
    """KV-Cache prefix-affinity router built on virtual-node bounded-load consistent hashing."""

    def __init__(
        self,
        workers: Sequence[BackendWorker],
        *,
        vnodes: int = 64,
        max_load_factor: float = 1.25,
    ) -> None:
        self._vnodes = vnodes
        self._max_load_factor = max_load_factor
        self._workers: Dict[str, BackendWorker] = {}
        for worker in workers:
            self._workers[worker.worker_id] = worker

    @property
    def vnodes(self) -> int:
        return self._vnodes

    @property
    def max_load_factor(self) -> float:
        return self._max_load_factor

    def add_worker(self, worker: BackendWorker) -> None:
        # TODO(chapter-2): 注册推理节点、初始化 LRU KV-Cache 与 inflight 计数并重建虚拟节点哈希环。
        raise NotImplementedError("Implement PrefixAwareRouter.add_worker in Chapter 2")

    def remove_worker(self, worker_id: str) -> None:
        # TODO(chapter-2): 移除节点并重建一致性哈希环。
        raise NotImplementedError("Implement PrefixAwareRouter.remove_worker in Chapter 2")

    def set_worker_health(self, worker_id: str, health: WorkerHealth) -> None:
        # TODO(chapter-2): 更新节点健康状态（UNHEALTHY 节点不参与路由）。
        raise NotImplementedError("Implement PrefixAwareRouter.set_worker_health in Chapter 2")

    def set_inflight(self, worker_id: str, inflight: int) -> None:
        # TODO(chapter-2): 设置指定节点的在途并发数，用于模拟热点负载与溢出测试。
        raise NotImplementedError("Implement PrefixAwareRouter.set_inflight in Chapter 2")

    def get_inflight(self, worker_id: str) -> int:
        # TODO(chapter-2): 返回指定节点的当前在途并发数。
        raise NotImplementedError("Implement PrefixAwareRouter.get_inflight in Chapter 2")

    def release_worker(self, worker_id: str) -> None:
        # TODO(chapter-2): 请求结束后递减在途并发数（不低于 0）。
        raise NotImplementedError("Implement PrefixAwareRouter.release_worker in Chapter 2")

    def ring_order_for_prefix(
        self,
        prefix_hash: str,
        *,
        model: Optional[str] = None,
    ) -> Tuple[str, ...]:
        # TODO(chapter-2): 从 prefix_hash 在环上的顺时针位置出发，返回去重且健康匹配的候选节点顺序。
        raise NotImplementedError("Implement PrefixAwareRouter.ring_order_for_prefix in Chapter 2")

    def is_prefix_warm(self, worker_id: str, prefix_hash: str) -> bool:
        # TODO(chapter-2): 查询 prefix_hash 是否命中该节点的本地 LRU KV-Cache。
        raise NotImplementedError("Implement PrefixAwareRouter.is_prefix_warm in Chapter 2")

    def warm_prefix(self, worker_id: str, prefix_hash: str) -> None:
        # TODO(chapter-2): 写入/刷新节点 LRU KV-Cache，并在超过 kv_cache_slots 时淘汰最久未用前缀。
        raise NotImplementedError("Implement PrefixAwareRouter.warm_prefix in Chapter 2")

    def route(
        self,
        request: InferenceRequest,
        *,
        record_inflight: bool = True,
        warm_cache: bool = True,
    ) -> RouteDecision:
        # TODO(chapter-2): 计算 prefix_hash、按有界负载上限（max_load_factor）优先路由主节点，
        # 主节点过载时优先溢出至已预热的次级副本或顺时针可用节点，并返回 RouteDecision。
        raise NotImplementedError("Implement PrefixAwareRouter.route in Chapter 2")

    def simulate_hit_rate_vs_round_robin(
        self,
        requests: Sequence[InferenceRequest],
    ) -> PrefixRoutingSimulation:
        # TODO(chapter-2): 在独立克隆的冷启动节点池上对比 PrefixAwareRouter 与朴素轮询的缓存命中率。
        raise NotImplementedError("Implement PrefixAwareRouter.simulate_hit_rate_vs_round_robin in Chapter 2")
