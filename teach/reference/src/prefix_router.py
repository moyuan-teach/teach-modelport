from __future__ import annotations

import bisect
from collections import OrderedDict
from dataclasses import dataclass, replace
import hashlib
import math
from typing import Dict, List, Optional, Sequence, Tuple

from .contracts import (
    BackendWorker,
    InferenceRequest,
    RouteDecision,
    WorkerHealth,
    compute_prefix_hash,
)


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


def _ring_position(key: str) -> int:
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], byteorder="big", signed=False)


class PrefixAwareRouter:
    """KV-Cache prefix-affinity router built on virtual-node bounded-load consistent hashing."""

    def __init__(
        self,
        workers: Sequence[BackendWorker],
        *,
        vnodes: int = 64,
        max_load_factor: float = 1.25,
    ) -> None:
        if vnodes <= 0:
            raise ValueError("vnodes must be positive")
        if max_load_factor < 1.0:
            raise ValueError("max_load_factor must be >= 1.0")
        self._vnodes = vnodes
        self._max_load_factor = max_load_factor
        self._workers: Dict[str, BackendWorker] = {}
        self._inflight: Dict[str, int] = {}
        self._kv_caches: Dict[str, OrderedDict[str, int]] = {}
        self._ring_keys: List[int] = []
        self._ring_workers: List[str] = []
        self._access_tick = 0

        for worker in workers:
            self.add_worker(worker)

    @property
    def vnodes(self) -> int:
        return self._vnodes

    @property
    def max_load_factor(self) -> float:
        return self._max_load_factor

    def add_worker(self, worker: BackendWorker) -> None:
        if worker.worker_id in self._workers:
            raise ValueError(f"Duplicate worker_id: {worker.worker_id}")
        self._workers[worker.worker_id] = worker
        self._inflight[worker.worker_id] = worker.current_inflight
        self._kv_caches[worker.worker_id] = OrderedDict()
        self._rebuild_ring()

    def remove_worker(self, worker_id: str) -> None:
        if worker_id not in self._workers:
            raise KeyError(f"Unknown worker_id: {worker_id}")
        del self._workers[worker_id]
        del self._inflight[worker_id]
        del self._kv_caches[worker_id]
        self._rebuild_ring()

    def set_worker_health(self, worker_id: str, health: WorkerHealth) -> None:
        if worker_id not in self._workers:
            raise KeyError(f"Unknown worker_id: {worker_id}")
        self._workers[worker_id] = replace(self._workers[worker_id], health=health)

    def set_inflight(self, worker_id: str, inflight: int) -> None:
        if worker_id not in self._workers:
            raise KeyError(f"Unknown worker_id: {worker_id}")
        if inflight < 0:
            raise ValueError("inflight cannot be negative")
        self._inflight[worker_id] = inflight

    def get_inflight(self, worker_id: str) -> int:
        if worker_id not in self._inflight:
            raise KeyError(f"Unknown worker_id: {worker_id}")
        return self._inflight[worker_id]

    def release_worker(self, worker_id: str) -> None:
        if worker_id not in self._inflight:
            raise KeyError(f"Unknown worker_id: {worker_id}")
        if self._inflight[worker_id] > 0:
            self._inflight[worker_id] -= 1

    def _rebuild_ring(self) -> None:
        entries: List[Tuple[int, str]] = []
        for worker_id in sorted(self._workers.keys()):
            for vn in range(self._vnodes):
                pos = _ring_position(f"{worker_id}#vn{vn}")
                entries.append((pos, worker_id))
        entries.sort(key=lambda item: (item[0], item[1]))
        self._ring_keys = [item[0] for item in entries]
        self._ring_workers = [item[1] for item in entries]

    def ring_order_for_prefix(
        self,
        prefix_hash: str,
        *,
        model: Optional[str] = None,
    ) -> Tuple[str, ...]:
        """Return distinct eligible worker IDs in clockwise consistent-hash order."""
        if not self._ring_keys:
            return ()
        target = _ring_position(prefix_hash)
        start_idx = bisect.bisect_left(self._ring_keys, target)
        total_nodes = len(self._ring_keys)
        ordered: List[str] = []
        seen = set()
        for offset in range(total_nodes):
            wid = self._ring_workers[(start_idx + offset) % total_nodes]
            if wid in seen:
                continue
            worker = self._workers[wid]
            if worker.health == WorkerHealth.UNHEALTHY:
                continue
            if model is not None and worker.model != model:
                continue
            seen.add(wid)
            ordered.append(wid)
        return tuple(ordered)

    def is_prefix_warm(self, worker_id: str, prefix_hash: str) -> bool:
        cache = self._kv_caches.get(worker_id)
        return cache is not None and prefix_hash in cache

    def warm_prefix(self, worker_id: str, prefix_hash: str) -> None:
        """Record prefix_hash in the worker's bounded LRU KV-Cache table."""
        if worker_id not in self._workers:
            raise KeyError(f"Unknown worker_id: {worker_id}")
        cache = self._kv_caches[worker_id]
        self._access_tick += 1
        if prefix_hash in cache:
            cache.move_to_end(prefix_hash)
            cache[prefix_hash] = self._access_tick
            return
        cache[prefix_hash] = self._access_tick
        max_slots = self._workers[worker_id].kv_cache_slots
        while len(cache) > max_slots:
            cache.popitem(last=False)

    def _bounded_load_cap(self, eligible_ids: Sequence[str]) -> int:
        total_inflight = sum(self._inflight[wid] for wid in eligible_ids)
        mean_plus_one = (total_inflight + 1.0) / float(len(eligible_ids))
        return max(1, int(math.ceil(mean_plus_one * self._max_load_factor)))

    def _can_accept(self, worker_id: str, dynamic_cap: int) -> bool:
        worker = self._workers[worker_id]
        inflight = self._inflight[worker_id]
        return inflight < worker.capacity_inflight and inflight < dynamic_cap

    def route(
        self,
        request: InferenceRequest,
        *,
        record_inflight: bool = True,
        warm_cache: bool = True,
    ) -> RouteDecision:
        """Route request to its KV-Cache affine primary worker or bounded-load secondary replica."""
        request.validate()
        fp = compute_prefix_hash(request.system_prompt, request.prefix_messages)
        candidates = self.ring_order_for_prefix(fp.prefix_hash, model=request.model)
        if not candidates:
            raise NoAvailableWorkerError(
                f"No healthy workers registered for model={request.model!r}"
            )

        primary_id = candidates[0]
        dynamic_cap = self._bounded_load_cap(candidates)

        selected_id: Optional[str] = None
        spilled_over = False
        probe_count = 1
        reason = "primary_prefix_affinity"

        if self._can_accept(primary_id, dynamic_cap):
            selected_id = primary_id
        else:
            spilled_over = True
            # First prefer a warm secondary replica within bounded load.
            for idx, wid in enumerate(candidates[1:], start=2):
                if self._can_accept(wid, dynamic_cap) and self.is_prefix_warm(wid, fp.prefix_hash):
                    selected_id = wid
                    probe_count = idx
                    reason = "bounded_load_spill_warm_replica"
                    break
            # Otherwise take the first clockwise secondary within bounded load.
            if selected_id is None:
                for idx, wid in enumerate(candidates[1:], start=2):
                    if self._can_accept(wid, dynamic_cap):
                        selected_id = wid
                        probe_count = idx
                        reason = "bounded_load_spill_secondary"
                        break
            # Fallback if all workers exceed dynamic_cap: pick least-loaded worker with hard capacity.
            if selected_id is None:
                with_hard_cap = [
                    wid
                    for wid in candidates
                    if self._inflight[wid] < self._workers[wid].capacity_inflight
                ]
                if not with_hard_cap:
                    raise NoAvailableWorkerError(
                        f"All {len(candidates)} workers for model={request.model!r} are at hard capacity"
                    )
                selected_id = min(with_hard_cap, key=lambda wid: (self._inflight[wid], wid))
                probe_count = len(candidates)
                reason = "least_loaded_fallback"

        cache_hit_expected = self.is_prefix_warm(selected_id, fp.prefix_hash)
        worker = self._workers[selected_id]
        load_ratio = self._inflight[selected_id] / float(worker.capacity_inflight)
        cache_factor = 0.35 if cache_hit_expected else 1.0
        estimated_ttft_ms = worker.base_ttft_ms * cache_factor * (1.0 + 0.5 * load_ratio)

        if warm_cache:
            self.warm_prefix(selected_id, fp.prefix_hash)
        if record_inflight:
            self._inflight[selected_id] += 1

        return RouteDecision(
            request_id=request.request_id,
            prefix_hash=fp.prefix_hash,
            selected_worker_id=selected_id,
            primary_worker_id=primary_id,
            cache_hit_expected=cache_hit_expected,
            spilled_over=spilled_over,
            reason=reason,
            ring_probe_count=probe_count,
            estimated_ttft_ms=round(estimated_ttft_ms, 3),
        )

    def simulate_hit_rate_vs_round_robin(
        self,
        requests: Sequence[InferenceRequest],
    ) -> PrefixRoutingSimulation:
        """Benchmark prefix-aware routing vs naive round-robin on fresh cloned worker caches."""
        if not requests:
            return PrefixRoutingSimulation(
                total_requests=0,
                prefix_aware_hits=0,
                round_robin_hits=0,
                prefix_aware_hit_rate=0.0,
                round_robin_hit_rate=0.0,
                hit_rate_gain_pp=0.0,
                spillover_count=0,
            )

        clean_workers = [replace(w, current_inflight=0) for w in self._workers.values()]
        sim_router = PrefixAwareRouter(
            clean_workers,
            vnodes=self._vnodes,
            max_load_factor=self._max_load_factor,
        )

        # Round-robin state per model using identical KV-Cache LRU slot sizes.
        rr_caches: Dict[str, OrderedDict[str, int]] = {
            w.worker_id: OrderedDict() for w in clean_workers
        }
        rr_pools: Dict[str, List[BackendWorker]] = {}
        for w in sorted(clean_workers, key=lambda item: item.worker_id):
            if w.health != WorkerHealth.UNHEALTHY:
                rr_pools.setdefault(w.model, []).append(w)
        rr_cursors: Dict[str, int] = {m: 0 for m in rr_pools}

        pa_hits = 0
        rr_hits = 0
        spillovers = 0

        for tick, req in enumerate(requests, start=1):
            decision = sim_router.route(req, record_inflight=False, warm_cache=True)
            if decision.cache_hit_expected:
                pa_hits += 1
            if decision.spilled_over:
                spillovers += 1

            pool = rr_pools.get(req.model, [])
            if not pool:
                raise NoAvailableWorkerError(f"No healthy workers for model={req.model!r}")
            cursor = rr_cursors[req.model]
            rr_worker = pool[cursor % len(pool)]
            rr_cursors[req.model] = cursor + 1

            cache = rr_caches[rr_worker.worker_id]
            if decision.prefix_hash in cache:
                rr_hits += 1
                cache.move_to_end(decision.prefix_hash)
                cache[decision.prefix_hash] = tick
            else:
                cache[decision.prefix_hash] = tick
                while len(cache) > rr_worker.kv_cache_slots:
                    cache.popitem(last=False)

        total = len(requests)
        pa_rate = pa_hits / float(total)
        rr_rate = rr_hits / float(total)
        return PrefixRoutingSimulation(
            total_requests=total,
            prefix_aware_hits=pa_hits,
            round_robin_hits=rr_hits,
            prefix_aware_hit_rate=pa_rate,
            round_robin_hit_rate=rr_rate,
            hit_rate_gain_pp=(pa_rate - rr_rate) * 100.0,
            spillover_count=spillovers,
        )
