"""ModelPort Rust production contract bridge — Starter lab skeleton.

Complete `# TODO(chapter-1)` and `# TODO(chapter-5)` to enforce ModelPort's
real production egress boundary (`src/governance.rs`) and invoice-grade cost
provenance (`src/pricing.rs`).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import os
from pathlib import Path
from typing import Dict, Optional, Tuple

from .contracts import TokenUsage

UPSTREAM_BASELINE_COMMIT = "7bee0fb829f7f9b68cba335d377db349aacc251f"

REQUIRED_RUST_FILES: Tuple[str, ...] = (
    "Cargo.toml",
    "src/exchange.rs",
    "src/fidelity.rs",
    "src/tool_use.rs",
    "src/policy.rs",
    "src/governance.rs",
    "src/smart_router.rs",
    "src/provider_status.rs",
    "src/stream_lifecycle.rs",
    "src/pricing.rs",
    "src/finalization.rs",
    "src/metrics.rs",
    "migrations/0007_smart_routing_decisions.sql",
)

REQUIRED_RUST_SYMBOLS: Dict[str, Tuple[str, ...]] = {
    "src/exchange.rs": ("struct ExchangeRequest", "enum ClientRequest"),
    "src/fidelity.rs": ("fn validate_anthropic_to_openai_fidelity",),
    "src/tool_use.rs": ("struct ToolResponsePolicy", "fn validate_name"),
    "src/policy.rs": ("fn enforce_model_policy", "fn enforce_provider_policy", "fn enforce_ip_policy"),
    "src/governance.rs": ("enum HybridMode", "enum DataClassification", "fn forces_local"),
    "src/smart_router.rs": ("struct SmartRouter", "struct RoutingDecisionEvidence"),
    "src/provider_status.rs": ("fn provider_failure_guidance", "fn credential_cooldown_seconds"),
    "src/stream_lifecycle.rs": ("struct StreamLifecycle", "fn first_semantic_latency"),
    "src/pricing.rs": ("struct UsageCharge", "struct ModelPricingCard", "fn charge_with_evidence"),
    "src/finalization.rs": ("struct FinalizationTracker", "impl Drop for ActiveFinalization"),
    "src/metrics.rs": ("MAX_MESSAGE_SERIES", "OVERFLOW_PROVIDER_LABEL"),
    "migrations/0007_smart_routing_decisions.sql": (
        "CREATE TABLE modelport_routing_decisions",
        "shadow_disagreement",
    ),
}


class HybridMode(str, Enum):
    LOCAL_STRICT = "local_strict"
    LOCAL_FIRST = "local_first"
    BALANCED = "balanced"
    CLOUD_FIRST = "cloud_first"

    @property
    def egress_rank(self) -> int:
        return _HYBRID_MODE_RANK[self]


_HYBRID_MODE_RANK: Dict[HybridMode, int] = {
    HybridMode.LOCAL_STRICT: 0,
    HybridMode.LOCAL_FIRST: 1,
    HybridMode.BALANCED: 2,
    HybridMode.CLOUD_FIRST: 3,
}


class DataClassification(str, Enum):
    UNKNOWN = "unknown"
    SENSITIVE = "sensitive"
    INTERNAL = "internal"
    PUBLIC = "public"

    @property
    def forces_local(self) -> bool:
        return self in (DataClassification.UNKNOWN, DataClassification.SENSITIVE)


class PricingSource(str, Enum):
    PROVIDER_PUBLISHED = "provider_published"
    PROVIDER_CONTRACT = "provider_contract"
    INTERNAL_CHARGEBACK = "internal_chargeback"
    LEGACY_ESTIMATE = "legacy_estimate"


@dataclass(frozen=True)
class EgressDecision:
    allowed: bool
    effective_mode: HybridMode
    reason: str
    local_only_forced: bool

    def to_dict(self) -> Dict[str, object]:
        return {
            "allowed": self.allowed,
            "effective_mode": self.effective_mode.value,
            "reason": self.reason,
            "local_only_forced": self.local_only_forced,
        }


@dataclass(frozen=True)
class GovernedPricingCard:
    provider: str
    model: str
    version: str
    effective_at: str
    source: PricingSource
    input_per_million: float
    output_per_million: float
    cache_read_per_million: float
    evidence: str = ""

    def is_governed_rate_card(self) -> bool:
        return (
            self.source != PricingSource.LEGACY_ESTIMATE
            and bool(self.version.strip())
            and bool(self.effective_at.strip())
            and bool(self.evidence.strip())
        )


@dataclass(frozen=True)
class GovernedUsageCharge:
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cost_estimate: float
    actual_cost: Optional[float]
    billable_cost: Optional[float]
    pricing_method: Optional[str]

    def to_dict(self) -> Dict[str, object]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_tokens": self.cache_read_tokens,
            "cost_estimate": round(self.cost_estimate, 8),
            "actual_cost": None if self.actual_cost is None else round(self.actual_cost, 8),
            "billable_cost": None if self.billable_cost is None else round(self.billable_cost, 8),
            "pricing_method": self.pricing_method,
        }


def resolve_modelport_rust_root(start_path: Optional[Path] = None) -> Optional[Path]:
    env_override = os.environ.get("MODELPORT_RUST_ROOT", "").strip()
    if env_override:
        cand = Path(env_override).resolve()
        if (cand / "Cargo.toml").is_file() and (cand / "src" / "smart_router.rs").is_file():
            return cand

    anchor = (start_path or Path(__file__)).resolve()
    candidates = [
        anchor.parent.parent.parent / "snapshot",
        anchor.parent.parent / "snapshot",
        anchor.parent.parent.parent.parent,
        anchor.parent.parent.parent,
    ]
    for cand in candidates:
        if (cand / "Cargo.toml").is_file() and (cand / "src" / "smart_router.rs").is_file():
            return cand
    return None


def verify_rust_snapshot_symbols(rust_root: Path) -> Dict[str, object]:
    missing_files = [rel for rel in REQUIRED_RUST_FILES if not (rust_root / rel).is_file()]
    missing_symbols: Dict[str, Tuple[str, ...]] = {}
    for rel, symbols in REQUIRED_RUST_SYMBOLS.items():
        path = rust_root / rel
        if not path.is_file():
            missing_symbols[rel] = symbols
            continue
        text = path.read_text(encoding="utf-8")
        absent = tuple(sym for sym in symbols if sym not in text)
        if absent:
            missing_symbols[rel] = absent
    return {
        "rust_root": str(rust_root),
        "baseline_commit": UPSTREAM_BASELINE_COMMIT,
        "checked_files": len(REQUIRED_RUST_FILES),
        "missing_files": missing_files,
        "missing_symbols": missing_symbols,
        "ok": not missing_files and not missing_symbols,
    }


def evaluate_egress_governance(
    *,
    data_classification: DataClassification,
    requested_mode: HybridMode,
    project_max_mode: HybridMode,
    target_is_cloud: bool,
) -> EgressDecision:
    """Enforce ModelPort's fail-closed egress boundary (`src/governance.rs`)."""
    # TODO(chapter-1): Reject requested_mode > project_max_mode, force local-only when
    # data_classification is UNKNOWN/SENSITIVE or requested_mode is LOCAL_STRICT, and
    # deny cloud egress Fail-Closed.
    raise NotImplementedError("TODO(chapter-1): implement evaluate_egress_governance")


def evaluate_pricing_evidence(
    usage: TokenUsage,
    card: GovernedPricingCard,
    *,
    provider_reported_cost: Optional[float] = None,
) -> GovernedUsageCharge:
    """Enforce ModelPort's invoice-grade cost provenance (`src/pricing.rs::UsageCharge`)."""
    # TODO(chapter-5): Compute cost_estimate from uncached/cached/output rates, populate
    # actual_cost/billable_cost only for provider_reported_cost or a governed rate card,
    # and keep legacy estimates strictly non-billable (None).
    raise NotImplementedError("TODO(chapter-5): implement evaluate_pricing_evidence")
