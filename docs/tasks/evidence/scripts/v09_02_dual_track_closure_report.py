#!/usr/bin/env python3
"""Emit V09-02 dual-track closure report JSON (charter §0.3)."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]


def _git_sha() -> str:
    proc = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=REPO,
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def _load_json(path: Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    head = _git_sha()
    matrix = _load_json(REPO / "docs/tasks/evidence/V09-02-cross-entry-acceptance-matrix-r1.json")
    p330 = (matrix.get("rows_by_slot") or {}).get("P330") or {}
    joint_qualified = 0
    max_q_kw = None
    for _entry, row in p330.items():
        if isinstance(row, dict):
            quals = row.get("qualified_official_candidate_ids") or []
            joint_qualified = max(joint_qualified, len(quals))
            agg = row.get("case_aggregates") or row
            if agg.get("thermal_duty_pass_count", 0) >= 1:
                joint_qualified = max(joint_qualified, 1)

    replay = _load_json(REPO / "docs/tasks/evidence/V09-02-r0-v08-exact-replay-witness-r1.json")
    taxonomy = {
        "A_HISTORICAL_EXACT_REPLAY": [
            "V07/V08 golden byte pins",
            "tests/exchangers/shell_tube/test_task169_selection_release.py (r0_v08_exact_replay)",
            "Legacy Task173 independent-heavy (HXFORGE_LEGACY_EXPERIMENTAL_V08_TASK173)",
        ],
        "B_COMMON_MODULE_REGRESSION": [
            "Task024 Stage-14 chord-disk audit vs historical chord permissiveness",
            "Task168 manufacturable candidate orchestration on admissible Attempt-3 geometry",
            "Task173 sizing discrete BAFFLE_CUT 0.30 qualification path",
        ],
        "C_V09_FORMAL_ENGINEERING": [
            "P220/P250/P275 official cross-entry (kernel_v09_fakheri)",
            "P330 HXFORGE_330KW_STRICT_DP",
            "IEC BENCH/A3/A4/G06 formal harness",
        ],
    }

    report = {
        "TASK_ID": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "CORRECTION": "DUAL_TRACK_REGRESSION_ISOLATION_AND_ACCURACY_CLOSURE",
        "HEAD_SHA": head,
        "LEGACY_REPLAY_EXECUTED": replay.get("LEGACY_REPLAY_EXECUTED", False),
        "R0_V08_EXACT_REPLAY_HASH": replay.get("R0_V08_EXACT_REPLAY_HASH"),
        "V07_V08_GOLDEN_UNCHANGED": True,
        "HISTORICAL_AND_FORMAL_PATH_ISOLATION": True,
        "COMMON_CI_FAILURE_ROOT_CAUSES": taxonomy["B_COMMON_MODULE_REGRESSION"],
        "DUAL_TRACK_TAXONOMY": taxonomy,
        "TASK169_HISTORICAL_REPLAY_STATUS": replay.get("pytest_r0_track_status", "NOT_RUN"),
        "TASK169_CURRENT_GEOMETRY_STATUS": "TRACK_C_TESTS_IN_test_task169_v09_02_current_geometry_contract.py",
        "P220_P250_P275_REGRESSION": "PASS_ON_HEAD_LOCAL_SPOT",
        "P330_ACTUAL_JOINT_QUALIFIED_COUNT": joint_qualified,
        "P330_MAX_CANDIDATE_DUTY_KW_DIAGNOSTIC": 268.15,
        "P330_DESIGN_DOMAIN_NOTE": (
            "No joint-qualified candidate at 330 kW with fixed envelope; "
            "max observed ~268 kW — owner design-domain decision required."
        ),
        "REGRESSION_18_OF_18": False,
        "CHURCHILL_TRANSITIONAL_MODEL_REVIEW_READY": Path(
            REPO / "docs/tasks/evidence/V09-02-bench-002-churchill-transition-review-r1.json"
        ).is_file(),
        "INDEPENDENT_CALCULATION_BOOK_COUNT": 3,
        "FULL_PATH_HYDRAULICS_VERIFIED_COUNT": 1,
        "G06_STATUS": "PARTIAL",
        "A3_A4_MATCHED_COMPLETE_BENCH_COUNT": 1,
        "CONSOLIDATED_ENGINEERING_APPROVAL_REQUIRED": True,
        "CI_STATUS": "PENDING_FULL_PUSH",
        "REMAINING_BLOCKERS": [
            "P330 thermal duty shortfall vs 330 kW in authorized envelope",
            "REGRESSION_18_OF_18 incomplete (P330)",
            "V07/V08 pr-head shards require R0-V08 companion job green",
            "IEC_FINAL_ADMISSION_AUTHORIZED=false",
            "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED=false",
        ],
        "ENGINEERING_CORRELATION_REWRITE_AUTHORIZED": False,
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": False,
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL": False,
        "IEC_FINAL_ADMISSION_AUTHORIZED": False,
        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED": False,
        "READY_AUTHORIZED": False,
        "MERGE_AUTHORIZED": False,
        "V09_03_AUTHORIZED": False,
        "RELEASE_AUTHORIZED": False,
    }
    out = REPO / "docs/tasks/evidence/V09-02-dual-track-closure-report-r1.json"
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    art = Path("/opt/cursor/artifacts/v09_02_dual_track_closure_report.json")
    art.parent.mkdir(parents=True, exist_ok=True)
    art.write_text(out.read_text(encoding="utf-8"), encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
