from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import sys

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REFERENCE_DIR = PROJECT_ROOT / "reference"
SRC_DIR = Path(os.environ.get("MODELPORT_SRC_DIR", str(REFERENCE_DIR / "src"))).resolve()


def _load_pkg(pkg_name: str, pkg_dir: Path):
    spec = importlib.util.spec_from_file_location(
        pkg_name,
        str(pkg_dir / "__init__.py"),
        submodule_search_locations=[str(pkg_dir)],
    )
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[pkg_name] = mod
    spec.loader.exec_module(mod)
    return mod


def _load_mod(mod_name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(mod_name, str(file_path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return mod


_pkg = _load_pkg("modelport_src", SRC_DIR)
verify_mod = _load_mod("modelport_verify", REFERENCE_DIR / "verify.py")

AdaptiveModelRouter = _pkg.AdaptiveModelRouter
AllProvidersUnavailableError = _pkg.AllProvidersUnavailableError
BackendWorker = _pkg.BackendWorker
BillingConflictError = _pkg.BillingConflictError
CanaryAction = _pkg.CanaryAction
ChaosGatewayDrill = _pkg.ChaosGatewayDrill
ChaosScenario = _pkg.ChaosScenario
CircuitState = _pkg.CircuitState
DualTokenBucketLimiter = _pkg.DualTokenBucketLimiter
GatewayEvaluator = _pkg.GatewayEvaluator
GatewayTrace = _pkg.GatewayTrace
InferenceRequest = _pkg.InferenceRequest
ModelPricing = _pkg.ModelPricing
NoAvailableWorkerError = _pkg.NoAvailableWorkerError
PrefixAwareRouter = _pkg.PrefixAwareRouter
ProviderCircuitBreaker = _pkg.ProviderCircuitBreaker
ProviderEndpoint = _pkg.ProviderEndpoint
RateLimitExceededError = _pkg.RateLimitExceededError
RequestPriority = _pkg.RequestPriority
SSEChunkFramer = _pkg.SSEChunkFramer
ShadowTrafficMirror = _pkg.ShadowTrafficMirror
StreamBillingLedger = _pkg.StreamBillingLedger
TenantQuota = _pkg.TenantQuota
TokenUsage = _pkg.TokenUsage
UpstreamProviderError = _pkg.UpstreamProviderError
WorkerHealth = _pkg.WorkerHealth
compute_cached_cost_usd = _pkg.compute_cached_cost_usd
compute_prefix_hash = _pkg.compute_prefix_hash
evaluate_gateway_canary = _pkg.evaluate_gateway_canary
percentile = _pkg.percentile
DataClassification = _pkg.DataClassification
GovernedPricingCard = _pkg.GovernedPricingCard
HybridMode = _pkg.HybridMode
PricingSource = _pkg.PricingSource
evaluate_egress_governance = _pkg.evaluate_egress_governance
evaluate_pricing_evidence = _pkg.evaluate_pricing_evidence
resolve_modelport_rust_root = _pkg.resolve_modelport_rust_root
verify_rust_snapshot_symbols = _pkg.verify_rust_snapshot_symbols


def _make_workers(count: int = 4, *, slots: int = 8, capacity: int = 4) -> list[BackendWorker]:
    return [
        BackendWorker(
            worker_id=f"gpu-worker-{i}",
            provider="vllm-cluster",
            model="qwen-72b",
            region="us-east",
            capacity_inflight=capacity,
            kv_cache_slots=slots,
            base_ttft_ms=140.0,
        )
        for i in range(1, count + 1)
    ]


# ---------------------------------------------------------------------------
# Rubric 1: prefix-routing-locality (4 tests)
# ---------------------------------------------------------------------------


def test_prefix_hash_determinism_and_normalization():
    fp_a = compute_prefix_hash(
        "You are an SRE assistant.\r\nFollow strict JSON output.   ",
        prefix_messages=(
            {"role": "User", "content": "Cluster handbook v3  \r\nSection 1"},
            {"role": "ASSISTANT", "content": "Understood."},
        ),
    )
    fp_b = compute_prefix_hash(
        "You are an SRE assistant.\nFollow strict JSON output.",
        prefix_messages=(
            {"role": "user", "content": "Cluster handbook v3\nSection 1"},
            {"role": "assistant", "content": "Understood."},
        ),
    )
    fp_diff = compute_prefix_hash(
        "You are an SRE assistant.\nFollow strict JSON output.",
        prefix_messages=(
            {"role": "user", "content": "Cluster handbook v4\nSection 1"},
            {"role": "assistant", "content": "Understood."},
        ),
    )
    assert len(fp_a.prefix_hash) == 64
    assert fp_a.prefix_hash == fp_b.prefix_hash
    assert fp_a.system_hash == fp_b.system_hash
    assert fp_a.message_count == 2
    assert fp_a.prefix_tokens_est > 0
    assert fp_a.prefix_hash != fp_diff.prefix_hash

    with pytest.raises(ValueError):
        compute_prefix_hash("sys", prefix_messages=({"role": "  ", "content": "bad"},))


def test_consistent_hash_locality_and_lru_eviction():
    router = PrefixAwareRouter(_make_workers(count=4, slots=2, capacity=8), vnodes=64)
    req1 = InferenceRequest(
        request_id="req-loc-1",
        tenant_id="tenant-a",
        model="qwen-72b",
        system_prompt="Shared enterprise coding policy v1",
        prefix_messages=({"role": "user", "content": "Repo index snapshot A"},),
        user_message="Explain module 1",
    )
    req2 = InferenceRequest(
        request_id="req-loc-2",
        tenant_id="tenant-a",
        model="qwen-72b",
        system_prompt="Shared enterprise coding policy v1",
        prefix_messages=({"role": "user", "content": "Repo index snapshot A"},),
        user_message="Explain module 2",
    )

    d1 = router.route(req1, record_inflight=False)
    d2 = router.route(req2, record_inflight=False)
    assert d1.selected_worker_id == d1.primary_worker_id
    assert d1.cache_hit_expected is False
    assert d2.selected_worker_id == d1.selected_worker_id
    assert d2.cache_hit_expected is True
    assert d2.estimated_ttft_ms < d1.estimated_ttft_ms

    # Warm two distinct extra prefixes on the same worker to trigger LRU eviction (slots=2).
    router.warm_prefix(d1.selected_worker_id, "prefix-extra-1")
    router.warm_prefix(d1.selected_worker_id, "prefix-extra-2")
    assert router.is_prefix_warm(d1.selected_worker_id, d1.prefix_hash) is False
    assert router.is_prefix_warm(d1.selected_worker_id, "prefix-extra-2") is True


def test_bounded_load_spillover_to_warm_secondary():
    router = PrefixAwareRouter(_make_workers(count=4, slots=8, capacity=6), vnodes=64, max_load_factor=1.25)
    req = InferenceRequest(
        request_id="req-spill-1",
        tenant_id="tenant-hot",
        model="qwen-72b",
        system_prompt="Hot agent system prompt",
        user_message="Run check",
    )
    fp = compute_prefix_hash(req.system_prompt, req.prefix_messages)
    order = router.ring_order_for_prefix(fp.prefix_hash, model="qwen-72b")
    primary, secondary, third = order[0], order[1], order[2]

    # Pre-warm third replica and saturate primary beyond bounded-load threshold.
    router.warm_prefix(third, fp.prefix_hash)
    router.set_inflight(primary, 5)
    router.set_inflight(secondary, 0)
    router.set_inflight(third, 0)

    decision = router.route(req, record_inflight=True)
    assert decision.primary_worker_id == primary
    assert decision.spilled_over is True
    assert decision.selected_worker_id == third
    assert decision.cache_hit_expected is True
    assert decision.reason == "bounded_load_spill_warm_replica"

    # Marking all workers unhealthy raises NoAvailableWorkerError.
    for wid in order:
        router.set_worker_health(wid, WorkerHealth.UNHEALTHY)
    with pytest.raises(NoAvailableWorkerError):
        router.route(req)


def test_prefix_router_hit_rate_vs_round_robin():
    # 6 workers, each holds 6 KV-Cache slots; 13 shared tenant prefixes (coprime to 6) repeated 8 times = 104 reqs.
    # Consistent hashing pins ~2-3 prefixes per worker (<= 6 slots -> high hit rate ~87.5%),
    # whereas naive round-robin sprays all 13 prefixes across every worker (> 6 slots -> LRU thrashing!).
    workers = _make_workers(count=6, slots=6, capacity=16)
    router = PrefixAwareRouter(workers, vnodes=64, max_load_factor=1.25)

    requests = []
    for round_idx in range(8):
        for p_idx in range(13):
            requests.append(
                InferenceRequest(
                    request_id=f"sim-{round_idx}-{p_idx}",
                    tenant_id=f"tenant-{p_idx}",
                    model="qwen-72b",
                    system_prompt=f"Large system prompt template #{p_idx} with shared policy rules.",
                    prefix_messages=({"role": "user", "content": f"Shared knowledge doc #{p_idx}"},),
                    user_message=f"Turn {round_idx} question",
                )
            )

    sim = router.simulate_hit_rate_vs_round_robin(requests)
    assert sim.total_requests == 104
    assert sim.prefix_aware_hit_rate >= 0.80
    assert sim.round_robin_hit_rate <= 0.15
    assert sim.hit_rate_gain_pp >= 65.0


# ---------------------------------------------------------------------------
# Rubric 2: dual-rate-limit-shedding (3 tests)
# ---------------------------------------------------------------------------


def test_dual_bucket_rpm_tpm_enforcement_and_refill():
    now = [1000.0]
    limiter = DualTokenBucketLimiter(clock=lambda: now[0])
    limiter.register_tenant(
        TenantQuota(
            tenant_id="acme",
            rpm_limit=60,
            tpm_limit=6000,
            rpm_burst=2,
            tpm_burst=1000,
            shed_p2_below_ratio=0.0,
            shed_p1_below_ratio=0.0,
        )
    )

    # First call consumes 1 RPM and 800 TPM (succeeds).
    d1 = limiter.admit("acme", "r1", estimated_tokens=800, priority=RequestPriority.P0_INTERACTIVE)
    assert d1.allowed is True
    assert d1.remaining_rpm == pytest.approx(1.0)
    assert d1.remaining_tpm == pytest.approx(200.0)

    # Second call needs 500 TPM (> 200 remaining) -> rejected by TPM with accurate retry_after_s.
    d2 = limiter.admit("acme", "r2", estimated_tokens=500, priority=RequestPriority.P0_INTERACTIVE)
    assert d2.allowed is False
    assert d2.reason == "tpm_exhausted"
    assert d2.retry_after_s == pytest.approx(3.0)  # 300 shortfall / (6000/60 = 100 tok/s)

    # Advance 3.0s -> TPM refills +300 (now 500), RPM refills +3 capped at 2.
    now[0] += 3.0
    d3 = limiter.admit("acme", "r3", estimated_tokens=500, priority=RequestPriority.P0_INTERACTIVE)
    assert d3.allowed is True

    # Advance 10.0s -> both buckets fully refilled (RPM=2, TPM=1000).
    # Drain RPM burst (2 -> 1 -> 0) with tiny token requests and confirm RPM rejection.
    now[0] += 10.0
    d4 = limiter.admit("acme", "r4", estimated_tokens=10, priority=RequestPriority.P0_INTERACTIVE)
    assert d4.allowed is True
    d5 = limiter.admit("acme", "r5", estimated_tokens=10, priority=RequestPriority.P0_INTERACTIVE)
    assert d5.allowed is True
    with pytest.raises(RateLimitExceededError) as exc_info:
        limiter.admit(
            "acme",
            "r6",
            estimated_tokens=10,
            priority=RequestPriority.P0_INTERACTIVE,
            raise_on_reject=True,
        )
    assert exc_info.value.reason == "rpm_exhausted"
    assert exc_info.value.retry_after_s == pytest.approx(1.0)


def test_token_reconcile_post_stream_and_idempotent_settle():
    now = [500.0]
    limiter = DualTokenBucketLimiter(clock=lambda: now[0])
    limiter.register_tenant(
        TenantQuota(
            tenant_id="beta",
            rpm_limit=120,
            tpm_limit=10000,
            rpm_burst=10,
            tpm_burst=2000,
        )
    )

    # Reserve 1000 tokens, actual stream only uses 350 -> refund 650 tokens.
    admit1 = limiter.admit("beta", "req-refund", estimated_tokens=1000)
    assert admit1.allowed is True
    assert admit1.remaining_tpm == pytest.approx(1000.0)

    rec1 = limiter.settle_tokens("req-refund", actual_tokens=350)
    assert rec1.delta_tokens == 650
    assert rec1.remaining_tpm == pytest.approx(1650.0)
    assert rec1.already_settled is False

    # Re-settling same request_id is strictly idempotent (no double refund!).
    rec1_dup = limiter.settle_tokens("req-refund", actual_tokens=350)
    assert rec1_dup.already_settled is True
    assert limiter.snapshot("beta")["tpm_tokens"] == pytest.approx(1650.0)

    # Under-estimation case: reserve 500, actual uses 800 -> deduct extra 300 tokens.
    admit2 = limiter.admit("beta", "req-overage", estimated_tokens=500)
    assert admit2.allowed is True
    rec2 = limiter.settle_tokens("req-overage", actual_tokens=800)
    assert rec2.delta_tokens == -300
    assert rec2.remaining_tpm == pytest.approx(850.0)


def test_priority_shedding_under_congestion():
    now = [200.0]
    limiter = DualTokenBucketLimiter(clock=lambda: now[0])
    limiter.register_tenant(
        TenantQuota(
            tenant_id="gamma",
            rpm_limit=60,
            tpm_limit=6000,
            rpm_burst=10,
            tpm_burst=1000,
            shed_p2_below_ratio=0.25,
            shed_p1_below_ratio=0.10,
        )
    )

    # Consume 800/1000 TPM -> remaining ratio = 0.20 (< 0.25 P2 shed threshold, >= 0.10 P1 threshold).
    assert limiter.admit("gamma", "warm-1", estimated_tokens=800, priority=RequestPriority.P0_INTERACTIVE).allowed

    p2_denied = limiter.admit("gamma", "batch-1", estimated_tokens=50, priority=RequestPriority.P2_BATCH)
    assert p2_denied.allowed is False
    assert p2_denied.shed_by_priority is True
    assert p2_denied.reason == "priority_shed_p2"

    # P1_STANDARD is still admitted while ratio is 0.20 >= 0.10.
    p1_ok = limiter.admit("gamma", "std-1", estimated_tokens=120, priority=RequestPriority.P1_STANDARD)
    assert p1_ok.allowed is True

    # Remaining TPM = 80/1000 = 0.08 (< 0.10) -> P1 is now shed, while P0_INTERACTIVE still gets through!
    p1_denied = limiter.admit("gamma", "std-2", estimated_tokens=40, priority=RequestPriority.P1_STANDARD)
    assert p1_denied.allowed is False
    assert p1_denied.shed_by_priority is True
    assert p1_denied.reason == "priority_shed_p1"

    p0_ok = limiter.admit("gamma", "vip-1", estimated_tokens=50, priority=RequestPriority.P0_INTERACTIVE)
    assert p0_ok.allowed is True
    assert limiter.snapshot("gamma")["shed_count"] == 2


# ---------------------------------------------------------------------------
# Rubric 3: resilience-streaming-billing (4 tests)
# ---------------------------------------------------------------------------


def test_circuit_breaker_three_state_transitions():
    now = [100.0]
    breaker = ProviderCircuitBreaker(
        failure_threshold=2,
        recovery_timeout_s=30.0,
        half_open_max_probes=1,
        clock=lambda: now[0],
    )
    key = "openai:gpt-4o:us-east"
    assert breaker.state(key) == CircuitState.CLOSED
    assert breaker.allow(key) is True

    breaker.record_failure(key)
    assert breaker.state(key) == CircuitState.CLOSED
    breaker.record_failure(key)
    assert breaker.state(key) == CircuitState.OPEN
    assert breaker.allow(key) is False

    # Advance past recovery timeout -> HALF_OPEN allows exactly 1 probe.
    now[0] += 31.0
    assert breaker.state(key) == CircuitState.HALF_OPEN
    assert breaker.allow(key) is True
    assert breaker.allow(key) is False  # Second concurrent probe blocked.

    # Failed probe re-opens circuit immediately.
    breaker.record_failure(key)
    assert breaker.state(key) == CircuitState.OPEN
    assert breaker.allow(key) is False

    # Advance again -> probe succeeds -> transitions cleanly back to CLOSED.
    now[0] += 35.0
    assert breaker.allow(key) is True
    breaker.record_success(key)
    assert breaker.state(key) == CircuitState.CLOSED
    assert breaker.allow(key) is True


def test_adaptive_router_capability_safe_fallback_and_fail_closed():
    now = [10.0]
    breaker = ProviderCircuitBreaker(failure_threshold=1, recovery_timeout_s=60.0, clock=lambda: now[0])
    endpoints = (
        ProviderEndpoint(
            provider="cheap-text",
            model="llama-8b",
            region="us-east",
            input_cost_per_1k=0.0002,
            output_cost_per_1k=0.0004,
            avg_ttft_ms=60.0,
            supports_json_mode=False,
            supports_tool_calling=False,
        ),
        ProviderEndpoint(
            provider="primary-pro",
            model="claude-sonnet",
            region="us-east",
            input_cost_per_1k=0.003,
            output_cost_per_1k=0.015,
            avg_ttft_ms=140.0,
            supports_json_mode=True,
            supports_tool_calling=True,
        ),
        ProviderEndpoint(
            provider="backup-pro",
            model="gpt-4o",
            region="us-west",
            input_cost_per_1k=0.005,
            output_cost_per_1k=0.015,
            avg_ttft_ms=170.0,
            supports_json_mode=True,
            supports_tool_calling=True,
        ),
    )
    router = AdaptiveModelRouter(endpoints, breaker=breaker)
    req = InferenceRequest(
        request_id="req-cap-1",
        tenant_id="tenant-1",
        model="auto-pro",
        system_prompt="Return structured JSON tool calls",
        estimated_prompt_tokens=1000,
        max_tokens=200,
        require_json_mode=True,
        require_tool_calling=True,
        max_ttft_ms=200.0,
    )

    # cheap-text must be excluded because it lacks json_mode and tool_calling!
    candidates = router.select_candidates(req)
    assert [c.provider for c in candidates] == ["primary-pro", "backup-pro"]

    # Primary returns 429 -> trips breaker -> automatically falls back to backup-pro.
    def _flaky_invoker(ep: ProviderEndpoint, r: InferenceRequest) -> str:
        if ep.provider == "primary-pro":
            raise UpstreamProviderError(ep.provider, ep.model, 429, "rate limited")
        return f"json-ok:{ep.provider}:{r.request_id}"

    outcome = router.execute_with_fallback(req, _flaky_invoker)
    assert outcome.provider == "backup-pro"
    assert outcome.fallback_used is True
    assert breaker.state("primary-pro:claude-sonnet:us-east") == CircuitState.OPEN

    # Fail-closed when all compliant providers fail (never silently downgrade to cheap-text!).
    def _all_down(ep: ProviderEndpoint, r: InferenceRequest) -> str:
        raise UpstreamProviderError(ep.provider, ep.model, 503, "unavailable")

    with pytest.raises(AllProvidersUnavailableError) as exc_info:
        router.execute_with_fallback(req, _all_down)
    assert "cheap-text:llama-8b:us-east" not in exc_info.value.attempted_routes


def test_sse_framing_monotonic_seq_and_cancel_partial_billing():
    pricing = ModelPricing(
        provider="anthropic",
        model="claude-3-7-sonnet",
        input_per_1k_usd=0.003,
        output_per_1k_usd=0.015,
        cached_input_per_1k_usd=0.0003,
    )
    framer = SSEChunkFramer(start_seq=1)
    chunks = ["Hello world", "from prefix", "cached gateway", "streaming engine"]

    frames, usage, cancelled = framer.stream_response(
        chunks,
        request_id="stream-ok",
        model=pricing.model,
        prompt_tokens=1000,
        cached_tokens=800,
        pricing=pricing,
    )
    assert cancelled is False
    assert [f.seq for f in frames] == [1, 2, 3, 4, 5, 6]
    assert frames[0].raw.startswith("id: 1\nevent: delta\ndata: ")
    assert frames[-2].event == "usage"
    assert frames[-1].event == "done" and frames[-1].data == "[DONE]"
    assert usage.completion_tokens == 8

    # Client disconnects after 2 chunks -> exact partial completion tokens (4), no [DONE] frame.
    cancel_framer = SSEChunkFramer(start_seq=1)
    c_frames, c_usage, c_cancelled = cancel_framer.stream_response(
        chunks,
        request_id="stream-cancel",
        model=pricing.model,
        prompt_tokens=1000,
        cached_tokens=800,
        pricing=pricing,
        cancel_after_chunks=2,
    )
    assert c_cancelled is True
    assert len(c_frames) == 2
    assert c_usage.completion_tokens == 4

    ledger = StreamBillingLedger(clock=lambda: 1234.0)
    partial_entry = ledger.settle_stream(
        request_id="stream-cancel",
        tenant_id="tenant-stream",
        pricing=pricing,
        usage=c_usage,
        cancelled=True,
    )
    assert partial_entry.status == "cancelled_partial"
    assert partial_entry.usage.completion_tokens == 4
    expected_partial_cost = compute_cached_cost_usd(1000, 800, 4, pricing)
    assert partial_entry.cost_usd == pytest.approx(expected_partial_cost)


def test_billing_ledger_cached_discount_and_idempotent_conflict():
    pricing = ModelPricing(
        provider="openai",
        model="gpt-4o",
        input_per_1k_usd=0.005,
        output_per_1k_usd=0.015,
        cached_input_per_1k_usd=0.0025,
    )
    # 2000 prompt tokens (1500 cached, 500 uncached) + 400 completion tokens:
    # 0.5 * 0.005 + 1.5 * 0.0025 + 0.4 * 0.015 = 0.0025 + 0.00375 + 0.006 = 0.01225 USD
    cost = compute_cached_cost_usd(2000, 1500, 400, pricing)
    assert cost == pytest.approx(0.01225)

    ledger = StreamBillingLedger(clock=lambda: 900.0)
    usage = TokenUsage(prompt_tokens=2000, cached_tokens=1500, completion_tokens=400)

    e1 = ledger.settle_stream(
        request_id="req-bill-1",
        tenant_id="tenant-pay",
        pricing=pricing,
        usage=usage,
        idempotency_key="idem-bill-1",
    )
    # Duplicate settlement retry must be idempotent and NOT double-charge.
    e2 = ledger.settle_stream(
        request_id="req-bill-1",
        tenant_id="tenant-pay",
        pricing=pricing,
        usage=usage,
        idempotency_key="idem-bill-1",
    )
    assert e1 == e2
    assert ledger.tenant_spend_usd("tenant-pay") == pytest.approx(0.01225)
    assert ledger.reconcile_summary()["total_entries"] == 1
    assert ledger.reconcile_summary()["total_cached_savings_usd"] == pytest.approx(0.00375)

    # Reusing the same idempotency_key with different usage must raise BillingConflictError!
    with pytest.raises(BillingConflictError):
        ledger.settle_stream(
            request_id="req-bill-1",
            tenant_id="tenant-pay",
            pricing=pricing,
            usage=TokenUsage(prompt_tokens=2000, cached_tokens=0, completion_tokens=400),
            idempotency_key="idem-bill-1",
        )


# ---------------------------------------------------------------------------
# Rubric 4: observability-chaos-canary (5 tests)
# ---------------------------------------------------------------------------


def test_observability_metrics_ttft_tpot_and_savings():
    traces = []
    for i in range(1, 21):
        cached = i <= 15
        prompt = 2000
        cached_tok = 1600 if cached else 0
        comp = 200
        # Uncached baseline per req: 2*0.003 + 0.2*0.015 = 0.009 USD
        # Cached actual per req (75% discount on cached): 0.4*0.003 + 1.6*0.00075 + 0.003 = 0.0054 USD
        cost = 0.0054 if cached else 0.009
        traces.append(
            GatewayTrace(
                request_id=f"tr-{i}",
                tenant_id="tenant-obs",
                provider="vllm",
                model="qwen-72b",
                region="us-east",
                worker_id="gpu-1",
                ttft_ms=float(50 + i * 10),   # 60..250 ms
                tpot_ms=float(10 + i),        # 11..30 ms
                total_latency_ms=float(400 + i * 20),
                usage=TokenUsage(prompt_tokens=prompt, cached_tokens=cached_tok, completion_tokens=comp),
                cost_usd=cost,
                cache_hit=cached,
                status_code=503 if i == 20 else 200,
                error_code="upstream_503" if i == 20 else None,
            )
        )

    evaluator = GatewayEvaluator()
    report = evaluator.evaluate(traces, uncached_input_per_1k_usd=0.003, output_per_1k_usd=0.015)
    assert report.total_requests == 20
    assert report.error_count == 1
    assert report.error_rate == pytest.approx(0.05)
    assert report.ttft_p50_ms == pytest.approx(percentile([t.ttft_ms for t in traces], 50.0))
    assert report.ttft_p95_ms == pytest.approx(240.0)
    assert report.ttft_p99_ms == pytest.approx(250.0)
    assert report.tpot_p95_ms == pytest.approx(29.0)
    assert report.cache_hit_rate == pytest.approx(0.75)
    assert report.cost_savings_usd == pytest.approx(15 * (0.009 - 0.0054))
    assert report.cost_savings_pct == pytest.approx(30.0)


def test_shadow_mirror_isolation_on_shadow_failure():
    mirror = ShadowTrafficMirror()

    # 1. Healthy shadow comparison: primary user latency unaffected even if shadow is slower.
    primary_out, comp_ok = mirror.mirror(
        request_id="sh-1",
        primary_model="claude-3-7-sonnet",
        shadow_model="qwen-72b-canary",
        primary_fn=lambda: {"text": "kv cache prefix routing reduces ttft", "latency_ms": 85.0, "cost_usd": 0.010},
        shadow_fn=lambda: {"text": "kv cache prefix routing lowers ttft", "latency_ms": 310.0, "cost_usd": 0.004},
    )
    assert primary_out["text"] == "kv cache prefix routing reduces ttft"
    assert comp_ok.user_perceived_latency_ms == pytest.approx(85.0)
    assert comp_ok.shadow_failed is False
    assert comp_ok.quality_agreement_score >= 0.65

    # 2. Shadow crashes -> primary response still succeeds cleanly and error is captured.
    def _broken_shadow():
        raise RuntimeError("shadow gpu OOM")

    primary_out_2, comp_fail = mirror.mirror(
        request_id="sh-2",
        primary_model="claude-3-7-sonnet",
        shadow_model="qwen-72b-canary",
        primary_fn=lambda: {"text": "stable answer", "latency_ms": 72.0, "cost_usd": 0.008},
        shadow_fn=_broken_shadow,
    )
    assert primary_out_2["text"] == "stable answer"
    assert comp_fail.user_perceived_latency_ms == pytest.approx(72.0)
    assert comp_fail.shadow_failed is True
    assert "RuntimeError" in (comp_fail.shadow_error or "")

    summary = mirror.summary()
    assert summary["total_mirrored"] == 2
    assert summary["shadow_error_rate"] == pytest.approx(0.5)


def test_chaos_drill_outage_and_rate_limit_multi_region_failover():
    now = [0.0]
    breaker = ProviderCircuitBreaker(failure_threshold=2, recovery_timeout_s=60.0, clock=lambda: now[0])
    endpoints = (
        ProviderEndpoint(
            provider="primary-cloud",
            model="qwen-72b",
            region="us-east",
            input_cost_per_1k=0.002,
            output_cost_per_1k=0.006,
            avg_ttft_ms=90.0,
        ),
        ProviderEndpoint(
            provider="secondary-cloud",
            model="qwen-72b",
            region="eu-west",
            input_cost_per_1k=0.0025,
            output_cost_per_1k=0.007,
            avg_ttft_ms=110.0,
        ),
    )
    router = AdaptiveModelRouter(endpoints, breaker=breaker)
    reqs = [
        InferenceRequest(
            request_id=f"chaos-{i}",
            tenant_id="tenant-ha",
            model="qwen-72b",
            system_prompt="HA policy",
            region="us-east",
        )
        for i in range(6)
    ]

    drill = ChaosGatewayDrill()
    outage_report = drill.run_drill(
        router,
        reqs,
        scenario=ChaosScenario.PROVIDER_OUTAGE,
        faulted_region="us-east",
    )
    assert outage_report.availability_rate == pytest.approx(1.0)
    assert outage_report.succeeded_requests == 6
    assert outage_report.failover_count == 6
    assert outage_report.primary_region_tripped is True
    assert outage_report.regions_served == ("eu-west",)

    # Fresh breaker + 429 rate-limit storm in us-east -> still 100% available via eu-west.
    breaker2 = ProviderCircuitBreaker(failure_threshold=2, recovery_timeout_s=60.0, clock=lambda: now[0])
    router2 = AdaptiveModelRouter(endpoints, breaker=breaker2)
    storm_report = drill.run_drill(
        router2,
        reqs,
        scenario=ChaosScenario.RATE_LIMIT_STORM,
        faulted_region="us-east",
    )
    assert storm_report.availability_rate == pytest.approx(1.0)
    assert storm_report.primary_region_tripped is True
    assert storm_report.regions_served == ("eu-west",)


def test_canary_gate_promote_hold_and_rollback():
    promote = evaluate_gateway_canary(
        baseline_err=0.005,
        canary_err=0.008,
        ttft_p95_ratio=1.06,
        cost_delta_pct=3.5,
    )
    assert promote.action == CanaryAction.PROMOTE
    assert promote.to_dict()["action"] == "PROMOTE"

    hold = evaluate_gateway_canary(
        baseline_err=0.005,
        canary_err=0.020,
        ttft_p95_ratio=1.20,
        cost_delta_pct=12.0,
    )
    assert hold.action == CanaryAction.HOLD
    assert len(hold.reasons) == 3

    rollback_ttft = evaluate_gateway_canary(
        baseline_err=0.005,
        canary_err=0.006,
        ttft_p95_ratio=1.42,
        cost_delta_pct=1.0,
    )
    assert rollback_ttft.action == CanaryAction.ROLLBACK
    assert any("ttft_p95_ratio_severe" in r for r in rollback_ttft.reasons)

    rollback_cost = evaluate_gateway_canary(
        baseline_err=0.005,
        canary_err=0.045,
        ttft_p95_ratio=1.05,
        cost_delta_pct=28.0,
    )
    assert rollback_cost.action == CanaryAction.ROLLBACK
    assert len(rollback_cost.reasons) >= 2


def test_verify_script_emits_schema_2_report(tmp_path: Path):
    assert callable(verify_mod.run_verification)
    assert sum(spec[1] for spec in verify_mod.RUBRIC_SPECS) == 100
    assert [spec[0] for spec in verify_mod.RUBRIC_SPECS] == [
        "prefix-routing-locality",
        "dual-rate-limit-shedding",
        "resilience-streaming-billing",
        "observability-chaos-canary",
    ]

    synthetic_cases = {
        "test_prefix_hash_determinism_and_normalization": True,
        "test_dual_bucket_rpm_tpm_enforcement_and_refill": True,
        "test_circuit_breaker_three_state_transitions": True,
        "test_canary_gate_promote_hold_and_rollback": True,
    }
    built = verify_mod.build_verification_report(
        REFERENCE_DIR,
        synthetic_cases,
        command="pytest -v",
        combined_out="4 passed",
        returncode=0,
    )
    assert built["schema_version"] == "2.0"
    assert built["project_slug"] == "modelport"
    assert built["passed"] is True
    assert built["score"] == 100.0
    assert len(built["workspace_digest"]) == 64

    # When invoked directly via pytest (not nested inside verify.py), verify full end-to-end report emission.
    if os.environ.get("MODELPORT_VERIFY_ACTIVE") != "1":
        out_path = tmp_path / "verification-report.json"
        report = verify_mod.run_verification(out_path)
        assert out_path.exists()
        parsed = json.loads(out_path.read_text(encoding="utf-8"))
        assert parsed["schema_version"] == "2.0"
        assert parsed["project_slug"] == "modelport"
        assert parsed["passed"] is True
        assert parsed["score"] == 100.0
        assert parsed["total_tests"] == 18
        assert parsed["passed_tests"] == 18
        assert report["failed_tests"] == 0


# ---------------------------------------------------------------------------
# ModelPort Production Rust Governance & Pricing Evidence Bridge (2 tests)
# ---------------------------------------------------------------------------


def test_modelport_rust_snapshot_and_egress_governance():
    rust_root = resolve_modelport_rust_root(PROJECT_ROOT)
    if rust_root is not None:
        audit = verify_rust_snapshot_symbols(rust_root)
        assert audit["ok"] is True, f"ModelPort Rust snapshot check failed: {audit}"
        assert audit["checked_files"] >= 13

    # Unknown and Sensitive data must ALWAYS be blocked from cloud egress (Fail-Closed).
    for sensitive_cls in (DataClassification.UNKNOWN, DataClassification.SENSITIVE):
        denied = evaluate_egress_governance(
            data_classification=sensitive_cls,
            requested_mode=HybridMode.CLOUD_FIRST,
            project_max_mode=HybridMode.CLOUD_FIRST,
            target_is_cloud=True,
        )
        assert denied.allowed is False
        assert denied.local_only_forced is True
        assert denied.effective_mode == HybridMode.LOCAL_STRICT

        local_ok = evaluate_egress_governance(
            data_classification=sensitive_cls,
            requested_mode=HybridMode.LOCAL_FIRST,
            project_max_mode=HybridMode.BALANCED,
            target_is_cloud=False,
        )
        assert local_ok.allowed is True
        assert local_ok.local_only_forced is True

    # Requested mode exceeding project maximum must be rejected Fail-Closed.
    exceeded = evaluate_egress_governance(
        data_classification=DataClassification.PUBLIC,
        requested_mode=HybridMode.CLOUD_FIRST,
        project_max_mode=HybridMode.LOCAL_FIRST,
        target_is_cloud=False,
    )
    assert exceeded.allowed is False
    assert "exceeds_project_max" in exceeded.reason

    # Explicitly classified internal/public data under balanced/cloud_first may use cloud.
    permitted = evaluate_egress_governance(
        data_classification=DataClassification.INTERNAL,
        requested_mode=HybridMode.BALANCED,
        project_max_mode=HybridMode.CLOUD_FIRST,
        target_is_cloud=True,
    )
    assert permitted.allowed is True
    assert permitted.local_only_forced is False


def test_modelport_pricing_evidence_separation():
    usage = TokenUsage(prompt_tokens=1_000_000, cached_tokens=600_000, completion_tokens=100_000)

    # 1. Legacy estimate must NEVER silently become billable_cost or actual_cost.
    legacy_card = GovernedPricingCard(
        provider="deepseek",
        model="deepseek-v4-flash",
        version="",
        effective_at="",
        source=PricingSource.LEGACY_ESTIMATE,
        input_per_million=2.0,
        output_per_million=8.0,
        cache_read_per_million=0.5,
        evidence="",
    )
    legacy_charge = evaluate_pricing_evidence(usage, legacy_card)
    assert legacy_charge.cost_estimate == pytest.approx(1.9, rel=1e-6)
    assert legacy_charge.actual_cost is None
    assert legacy_charge.billable_cost is None
    assert legacy_charge.pricing_method is None

    # 2. Versioned exact rate card with provenance unlocks governed billable_cost.
    governed_card = GovernedPricingCard(
        provider="deepseek",
        model="deepseek-v4-flash",
        version="2026-09-01",
        effective_at="2026-09-01T00:00:00Z",
        source=PricingSource.PROVIDER_PUBLISHED,
        input_per_million=2.0,
        output_per_million=8.0,
        cache_read_per_million=0.5,
        evidence="https://api-docs.deepseek.com/quick_start/pricing",
    )
    exact_charge = evaluate_pricing_evidence(usage, governed_card)
    assert exact_charge.actual_cost == pytest.approx(1.9, rel=1e-6)
    assert exact_charge.billable_cost == pytest.approx(1.9, rel=1e-6)
    assert exact_charge.pricing_method == "exact_rate_card"

    # 3. Provider-reported cost overrides exact rate card for invoice-grade actual/billable cost.
    reported_charge = evaluate_pricing_evidence(usage, legacy_card, provider_reported_cost=1.8425)
    assert reported_charge.cost_estimate == pytest.approx(1.9, rel=1e-6)
    assert reported_charge.actual_cost == pytest.approx(1.8425, rel=1e-6)
    assert reported_charge.billable_cost == pytest.approx(1.8425, rel=1e-6)
    assert reported_charge.pricing_method == "provider_reported"
