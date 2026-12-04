#!/usr/bin/env python3
"""Run automated verification checks for ModelPort and emit verification-report.json (Schema 2.0)."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Dict, List, Tuple

RUBRIC_SPECS: List[Tuple[str, int, str, Tuple[str, ...]]] = [
    (
        "prefix-routing-locality",
        25,
        "ModelPort Rust snapshot contracts, fail-closed egress governance, canonical prefix SHA-256 hashing, virtual-node consistent hash locality, bounded-load spill, and KV-Cache hit-rate gain verified.",
        ("modelport_rust", "prefix_hash", "consistent_hash", "bounded_load", "hit_rate"),
    ),
    (
        "dual-rate-limit-shedding",
        25,
        "Dual RPM/TPM token buckets, monotonic refill, post-stream token reconciliation, and P0>P1>P2 priority shedding verified.",
        ("dual_bucket", "token_reconcile", "priority_shedding"),
    ),
    (
        "resilience-streaming-billing",
        25,
        "3-state circuit breaker, capability-safe multi-provider failover, monotonic SSE framing, cached-prefix discount, idempotent partial billing, and ModelPort estimate-vs-billable separation verified.",
        ("circuit_breaker", "adaptive_router", "sse_framing", "billing_ledger", "pricing_evidence"),
    ),
    (
        "observability-chaos-canary",
        25,
        "TTFT/TPOT percentiles, shadow traffic isolation, multi-region chaos failover, canary rollout gate, and Schema 2.0 report verified.",
        ("observability_metrics", "shadow_mirror", "chaos_drill", "canary_gate", "verify_script"),
    ),
]


def compute_workspace_digest(target_dir: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(target_dir.rglob("*.py")):
        if "__pycache__" in p.parts:
            continue
        rel = p.relative_to(target_dir).as_posix()
        h.update(rel.encode("utf-8") + b"\x00" + p.read_bytes() + b"\x00")
    return h.hexdigest()


def parse_pytest_verbose_results(stdout_text: str) -> Dict[str, bool]:
    results: Dict[str, bool] = {}
    for line in stdout_text.splitlines():
        m = re.search(r"::(test_[A-Za-z0-9_]+)\s+(PASSED|FAILED|ERROR)", line)
        if m:
            results[m.group(1)] = m.group(2) == "PASSED"
    return results


def build_verification_report(
    workspace_dir: Path,
    case_results: Dict[str, bool],
    *,
    command: str,
    combined_out: str,
    returncode: int,
) -> dict:
    passed_count = sum(1 for ok in case_results.values() if ok)
    failed_count = sum(1 for ok in case_results.values() if not ok)
    if not case_results:
        passed_match = re.search(r"(\d+)\s+passed", combined_out)
        failed_match = re.search(r"(\d+)\s+failed", combined_out)
        passed_count = int(passed_match.group(1)) if passed_match else 0
        failed_count = int(failed_match.group(1)) if failed_match else (0 if returncode == 0 else 1)
    total_tests = passed_count + failed_count
    all_passed = returncode == 0 and total_tests > 0 and failed_count == 0

    rubric_results = []
    weighted_score = 0.0
    for rid, weight, notes, keywords in RUBRIC_SPECS:
        matched = [ok for name, ok in case_results.items() if any(k in name for k in keywords)]
        r_total = len(matched)
        r_passed = sum(1 for ok in matched if ok)
        r_ok = (r_total > 0 and r_passed == r_total) if case_results else all_passed
        if r_ok:
            weighted_score += float(weight)
        elif r_total > 0:
            weighted_score += float(weight) * (r_passed / r_total)
        rubric_results.append(
            {
                "id": rid,
                "passed": r_ok,
                "weight": weight,
                "passed_tests": r_passed,
                "total_tests": r_total,
                "notes": notes,
            }
        )

    return {
        "schema_version": "2.0",
        "project_slug": "modelport",
        "workspace_digest": compute_workspace_digest(workspace_dir),
        "passed": all_passed,
        "score": round(weighted_score, 2),
        "total_tests": total_tests,
        "passed_tests": passed_count,
        "failed_tests": failed_count,
        "command": command,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "python_version": sys.version.split()[0],
        "rubric_results": rubric_results,
        "stdout_tail": combined_out.strip().splitlines()[-15:],
    }


def run_verification(output_path: Path) -> dict:
    here = Path(__file__).resolve().parent
    tests_dir = here.parent / "tests"
    cmd = [sys.executable, "-m", "pytest", str(tests_dir / "test_modelport.py"), "-v", "--tb=short"]
    env = dict(os.environ)
    env["MODELPORT_SRC_DIR"] = str(here / "src")
    env["MODELPORT_VERIFY_ACTIVE"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(here), env=env)
    combined_out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    case_results = parse_pytest_verbose_results(combined_out)
    report = build_verification_report(
        here,
        case_results,
        command=" ".join(cmd),
        combined_out=combined_out,
        returncode=proc.returncode,
    )
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    out = Path(__file__).resolve().parent / "verification-report.json"
    if len(sys.argv) > 1:
        out = Path(sys.argv[1]).resolve()
    report = run_verification(out)
    print(json.dumps({"passed": report["passed"], "score": report["score"], "report": str(out)}, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
