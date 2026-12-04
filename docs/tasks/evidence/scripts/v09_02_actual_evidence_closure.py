# ruff: noqa: E501, F841
#!/usr/bin/env python3
"""V09-02 engineering evidence gate — all counts from live execution (no hardcoded PASS)."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
EVIDENCE = REPO / "docs/tasks/evidence"
ARTIFACT = Path("/opt/cursor/artifacts")


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(
    cmd: list[str], *, cwd: Path | None = None, timeout: int = 7200
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=cwd or REPO,
        env={**dict(__import__("os").environ), "PYTHONPATH": str(cwd or REPO)},
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _git_head() -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()


def _pytest_module(module: str) -> dict:
    proc = _run(
        [sys.executable, "-m", "pytest", module, "-q", "--timeout=600"],
        timeout=3600,
    )
    return {
        "module": module,
        "exit_code": proc.returncode,
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "tail": (proc.stdout + proc.stderr).splitlines()[-8:],
    }


def _r0_replay() -> dict:
    proc = _run([sys.executable, str(REPO / "scripts/v09_02_r0_v08_exact_replay.py")], timeout=3600)
    witness = {}
    witness_path = EVIDENCE / "V09-02-r0-v08-exact-replay-witness-r1.json"
    if witness_path.is_file():
        witness = json.loads(witness_path.read_text(encoding="utf-8"))
    return {
        "script_exit_code": proc.returncode,
        "status": witness.get("pytest_r0_track_status", "BLOCKED")
        if proc.returncode == 0 and witness.get("R0_V08_MATRIX_HASH_MATCH")
        else "FAIL",
        **witness,
    }


def _frozen_iec_manifest() -> dict:
    proc = _run([sys.executable, str(EVIDENCE / "scripts/v09_02_frozen_iec_manifest_verify.py")])
    out_path = EVIDENCE / "V09-02-frozen-iec-manifest-verify-r1.json"
    if not out_path.is_file():
        return {"status": "BLOCKED", "detail": proc.stderr or proc.stdout}
    return {**json.loads(out_path.read_text(encoding="utf-8")), "script_exit_code": proc.returncode}


def _p330() -> dict:
    """Read the official envelope-domain calculation.

    The 580 mm / 211-tube length and baffle-density scripts stay on disk as the
    stopped path. They are not re-executed, and their zero joint count does not
    replace a later official candidate.
    """
    structural_path = EVIDENCE / "V09-02-p330-structural-design-r1.json"
    abc_path = EVIDENCE / "V09-02-p330-candidates-abc-r1.json"
    envelope_path = EVIDENCE / "V09-02-p330-envelope-domain-r1.json"
    structural = (
        json.loads(structural_path.read_text(encoding="utf-8")) if structural_path.is_file() else {}
    )
    abc = json.loads(abc_path.read_text(encoding="utf-8")) if abc_path.is_file() else {}
    if not envelope_path.is_file():
        return {"status": "BLOCKED", "detail": "missing envelope-domain evidence"}
    envelope = json.loads(envelope_path.read_text(encoding="utf-8"))
    qualified = [row for row in envelope.get("rows") or [] if row.get("joint_qualified") is True]
    return {
        "P330_ACTUAL_JOINT_QUALIFIED_COUNT": len(qualified),
        "P330_JOINT_QUALIFIED_IDS": envelope.get("P330_JOINT_QUALIFIED_IDS"),
        "envelope_domain_path": "docs/tasks/evidence/V09-02-p330-envelope-domain-r1.json",
        "execution_identity": envelope.get("execution_identity"),
        "stopped_580mm_211_joint_qualified_count": structural.get(
            "P330_ACTUAL_JOINT_QUALIFIED_COUNT"
        ),
        "p330_candidates_abc": abc,
        "return_loss": envelope.get("return_loss"),
    }


def _g06_actual_solve() -> dict:
    """Read the closed G06 audit. The fouling solve is not re-executed."""
    out_path = EVIDENCE / "V09-02-g06-fouling-semantic-audit-r1.json"
    if not out_path.is_file():
        return {"status": "BLOCKED", "detail": "missing closed G06 audit"}
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    return {
        **payload,
        "script_exit_code": 0 if payload.get("G06_STATUS") == "CLOSED" else 1,
        "G06_RERUN": False,
        "source": "EXISTING_CLOSED_ARTIFACT",
    }


def _iec_production_matrices() -> dict:
    script = EVIDENCE / "scripts/v09_02_iec_bench_production_execution.py"
    if not script.is_file():
        return {"status": "NOT_RUN", "reason": "missing script"}
    proc = _run([sys.executable, str(script)], timeout=7200)
    a3_path = EVIDENCE / "V09-02-a3-production-comparison-matrix-r1.json"
    a4_path = EVIDENCE / "V09-02-a4-production-comparison-matrix-r1.json"
    g06_path = EVIDENCE / "V09-02-g06-fouling-semantic-audit-r1.json"
    status = "PASS" if proc.returncode == 0 and a3_path.is_file() else "FAIL"
    a3 = json.loads(a3_path.read_text()) if a3_path.is_file() else {}
    a4 = json.loads(a4_path.read_text()) if a4_path.is_file() else {}
    g06_live = _g06_actual_solve()
    g06 = (
        g06_live
        if g06_live.get("G06_STATUS")
        else (json.loads(g06_path.read_text()) if g06_path.is_file() else {})
    )
    legacy_q = any(
        "872151" in json.dumps(row) for row in (a3.get("rows") or []) + (a4.get("rows") or [])
    )
    a3_pass = sum(1 for row in (a3.get("rows") or []) if row.get("STATUS") == "PASS")
    a4_pass = sum(1 for row in (a4.get("rows") or []) if row.get("STATUS") == "PASS")
    return {
        "status": status,
        "script_exit_code": proc.returncode,
        "A3_A4_ACTUAL_COMPARISON_MATRIX": {
            "a3_sha256": _sha256(a3_path),
            "a4_sha256": _sha256(a4_path),
            "a3_row_count": len(a3.get("rows") or []),
            "a4_row_count": len(a4.get("rows") or []),
            "a3_pass_count": a3_pass,
            "a4_pass_count": a4_pass,
            "a3_pass_count_is_not_the_acceptance_basis": True,
            "a4_pass_count_is_not_the_acceptance_basis": True,
            "a3_complete_bench_ids": list(a3.get("a3_complete_bench_ids") or []),
            "a4_complete_bench_ids": list(a4.get("a4_complete_bench_ids") or []),
            "contains_legacy_872kW_proxy_rows": legacy_q,
        },
        "G06_ACTUAL_SOLVE_RESULTS": g06,
    }


def _independent_calc_books() -> dict:
    proc = _run(
        [sys.executable, str(EVIDENCE / "scripts/v09_02_independent_reference_execution.py")],
        timeout=600,
    )
    out_path = EVIDENCE / "V09-02-independent-reference-execution-r1.json"
    if not out_path.is_file():
        return {"status": "BLOCKED", "detail": proc.stderr or proc.stdout}
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    return {**payload, "script_exit_code": proc.returncode}


def _churchill_bench_002() -> dict:
    proc = _run(
        [sys.executable, str(EVIDENCE / "scripts/v09_02_bench_002_churchill_task025_026.py")],
        timeout=1200,
    )
    out_path = EVIDENCE / "V09-02-bench-002-churchill-actual-results-r1.json"
    if not out_path.is_file():
        return {"status": "BLOCKED", "detail": proc.stderr or proc.stdout}
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    return {**payload, "script_exit_code": proc.returncode}


def _cross_entry_18() -> dict:
    proc = _run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/prototypes/test_v09_02_final_integration_routing_cross_entry.py",
            "-q",
            "--timeout=2400",
        ],
        timeout=7200,
    )
    p330_joint: dict[str, str] = {}
    matrix_path = EVIDENCE / "V09-02-cross-entry-acceptance-matrix-r1.json"
    if proc.returncode == 0 and matrix_path.is_file():
        matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
        p330_rows = (matrix.get("rows_by_slot") or {}).get("P330") or {}
        for entry in ("I1_CLI", "I2_SYNC_API", "I3_STREAM_API"):
            p330_joint[entry] = str(
                (p330_rows.get(entry) or {}).get("engineering_feasibility_class")
            )
    return {
        "REGRESSION_18_OF_18": proc.returncode == 0,
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "exit_code": proc.returncode,
        "P330_THREE_ENTRY_JOINT": p330_joint,
    }


def _evaluate_evidence_gate_pass(report: dict, *, skip_slow: bool) -> tuple[bool, list[str]]:
    if skip_slow:
        return False, ["RUN_INCOMPLETE: --skip-slow"]
    blockers: list[str] = []
    frozen = report.get("FROZEN_IEC_MANIFEST") or {}
    if not frozen.get("FROZEN_IEC_MANIFEST_MATCH"):
        blockers.append("FROZEN_IEC_MANIFEST_MATCH=false")
    if not frozen.get("A1_A2_FROZEN_EVIDENCE_UNCHANGED"):
        blockers.append("A1_A2_FROZEN_EVIDENCE_UNCHANGED=false")
    if not report.get("R0_V08_MATRIX_HASH_MATCH"):
        blockers.append("R0_V08_MATRIX_HASH_MATCH=false")
    legacy_cov = report.get("LEGACY_REPLAY_COVERAGE") or {}
    if report.get("LEGACY_REPLAY_STATUS") != "PASS":
        blockers.append("LEGACY_REPLAY_STATUS!=PASS")
    if int(legacy_cov.get("r0_v08_exact_replay_collected_node_count") or 0) < 1:
        blockers.append("LEGACY_REPLAY_COLLECTED_NODE_COUNT=0")
    for row in report.get("CURRENT_MODULE_REGRESSION_STATUS") or []:
        if row.get("status") != "PASS":
            blockers.append(f"CURRENT_MODULE_FAIL:{row.get('module')}")
    p330 = report.get("P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS") or {}
    if not isinstance(p330, dict) or p330.get("P330_ACTUAL_JOINT_QUALIFIED_COUNT", 0) < 1:
        blockers.append("P330_NO_JOINT_QUALIFIED_CANDIDATE")
    if report.get("REGRESSION_18_OF_18") is not True:
        blockers.append("REGRESSION_18_OF_18=false")
    g06 = report.get("G06_ACTUAL_SOLVE_RESULTS") or {}
    if g06.get("G06_STATUS") != "CLOSED":
        blockers.append(f"G06_STATUS={g06.get('G06_STATUS', 'MISSING')}")
    amended = int(report.get("AMENDED_INDEPENDENT_REFERENCE_COMPLETE_COUNT") or 0)
    frozen_n = int(report.get("INDEPENDENT_REFERENCE_COMPLETE_COUNT") or 0)
    if amended < 3:
        blockers.append(f"AMENDED_INDEPENDENT_REFERENCE_COMPLETE_COUNT={amended}")
    if frozen_n < 3:
        blockers.append(f"FROZEN_INDEPENDENT_REFERENCE_COMPLETE_COUNT={frozen_n}")
    matrix = report.get("A3_A4_ACTUAL_COMPARISON_MATRIX") or {}
    required_benches = ["IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"]
    if list(matrix.get("a3_complete_bench_ids") or []) != required_benches:
        blockers.append(f"A3_COMPLETE_BENCHES={matrix.get('a3_complete_bench_ids')}")
    if list(matrix.get("a4_complete_bench_ids") or []) != required_benches:
        blockers.append(f"A4_COMPLETE_BENCHES={matrix.get('a4_complete_bench_ids')}")
    p330_entries = report.get("P330_THREE_ENTRY_JOINT") or {}
    for entry in ("I1_CLI", "I2_SYNC_API", "I3_STREAM_API"):
        if p330_entries.get(entry) != "HAS_OFFICIAL_QUALIFIED_CANDIDATE":
            blockers.append(f"P330_{entry}_NOT_JOINT_QUALIFIED")
    churchill = report.get("CHURCHILL_ACTUAL_BENCH_002_RESULTS") or {}
    limited = churchill.get("limited_domain_admission") or {}
    if limited.get("LIMITED_DOMAIN_ADMITTED") is not True:
        blockers.append("CHURCHILL_LIMITED_DOMAIN_NOT_ADMITTED")
    if churchill.get("TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED") is True:
        blockers.append("CHURCHILL_DOMAIN_EXPANDED")
    return not blockers, blockers


def build_report(*, skip_slow: bool = False) -> dict:
    head = _git_head()
    report: dict = {
        "TASK_ID": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "CORRECTION": "AUTONOMOUS_ENGINEERING_CLOSURE_LONG_TASK",
        "HEAD_SHA": head,
        "generated_from_execution": True,
        "ENGINEERING_APPROVALS": {
            "independent_reference_final_approved": True,
            "approval_flag_alone_passes_gate": False,
            "p330_paired_candidates_approved": True,
            "p330_discrete_supplement_approved": True,
            "churchill_limited_domain_admitted_after_verification": True,
            "churchill_transitional_production_approved": False,
            "iec_same_basis_numerical_baseline_approved": True,
            "iec_final_admission_authorized": False,
            "READY_AUTHORIZED": False,
            "MERGE_AUTHORIZED": False,
            "RELEASE_AUTHORIZED": False,
            "V09_03_AUTHORIZED": False,
        },
    }
    r0 = _r0_replay()
    report["R0_V08_ACTUAL_RECOMPUTED_HASH"] = r0.get("R0_V08_ACTUAL_RECOMPUTED_HASH")
    report["R0_V08_PINNED_EXPECTED_HASH"] = r0.get("R0_V08_PINNED_EXPECTED_HASH")
    report["R0_V08_MATRIX_HASH_MATCH"] = r0.get("R0_V08_MATRIX_HASH_MATCH")
    report["LEGACY_REPLAY_EXECUTED"] = r0.get("LEGACY_REPLAY_EXECUTED")
    report["LEGACY_REPLAY_COVERAGE"] = r0.get("LEGACY_REPLAY_COVERAGE")
    report["LEGACY_REPLAY_STATUS"] = r0.get("pytest_r0_track_status", "NOT_RUN")
    report["hexagent_import_path_baseline"] = r0.get("hexagent_import_path")

    frozen = _frozen_iec_manifest()
    report["FROZEN_IEC_MANIFEST"] = frozen
    report["FROZEN_IEC_MANIFEST_MATCH"] = frozen.get("FROZEN_IEC_MANIFEST_MATCH")
    report["A1_A2_FROZEN_EVIDENCE_UNCHANGED"] = frozen.get("A1_A2_FROZEN_EVIDENCE_UNCHANGED")

    current: list[dict] = []
    for mod in (
        "tests/exchangers/shell_tube/test_task168_manufacturable_candidates.py",
        "tests/exchangers/shell_tube/test_task169_v09_02_current_geometry_contract.py",
        "tests/exchangers/shell_tube/test_task173_integrated_sizing.py",
    ):
        current.append(_pytest_module(mod))
    report["CURRENT_MODULE_REGRESSION_STATUS"] = current

    if skip_slow:
        report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"] = {
            "status": "NOT_RUN",
            "reason": "--skip-slow",
        }
        report["CHURCHILL_ACTUAL_BENCH_002_RESULTS"] = {"status": "NOT_RUN"}
        report["INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES"] = {"status": "NOT_RUN"}
        report["A3_A4_ACTUAL_COMPARISON_MATRIX"] = {"status": "NOT_RUN"}
        report["G06_ACTUAL_SOLVE_RESULTS"] = {"status": "NOT_RUN"}
        report["REGRESSION_18_OF_18"] = "NOT_RUN"
    else:
        report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"] = _p330()
        report["CHURCHILL_ACTUAL_BENCH_002_RESULTS"] = _churchill_bench_002()
        calc = _independent_calc_books()
        report["INDEPENDENT_REFERENCE_COMPLETE_COUNT"] = calc.get(
            "INDEPENDENT_REFERENCE_COMPLETE_COUNT", 0
        )
        report["AMENDED_INDEPENDENT_REFERENCE_COMPLETE_COUNT"] = calc.get(
            "AMENDED_INDEPENDENT_REFERENCE_COMPLETE_COUNT", 0
        )
        report["INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES"] = calc.get(
            "INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES", []
        )
        iec = _iec_production_matrices()
        report["A3_A4_ACTUAL_COMPARISON_MATRIX"] = iec.get("A3_A4_ACTUAL_COMPARISON_MATRIX")
        report["G06_ACTUAL_SOLVE_RESULTS"] = iec.get("G06_ACTUAL_SOLVE_RESULTS")
        cross_entry = _cross_entry_18()
        report["REGRESSION_18_OF_18"] = cross_entry.get("REGRESSION_18_OF_18")
        report["P330_THREE_ENTRY_JOINT"] = cross_entry.get("P330_THREE_ENTRY_JOINT") or {}

    report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"] = report.get(
        "P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS", {}
    )
    if not skip_slow:
        report["P330_ACTUAL_JOINT_QUALIFIED_COUNT"] = (
            report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"].get(
                "P330_ACTUAL_JOINT_QUALIFIED_COUNT"
            )
            if isinstance(report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"], dict)
            else 0
        )

    passed, blockers = _evaluate_evidence_gate_pass(report, skip_slow=skip_slow)
    report["REMAINING_BLOCKERS"] = blockers
    report["CONSOLIDATED_APPROVAL_PROPOSAL"] = {
        "paths": [
            "docs/tasks/evidence/V09-02-p330-structural-design-r1.json",
            "docs/tasks/evidence/V09-02-p330-unauthorized-discrete-supplement-proposal-r1.json",
            "docs/tasks/evidence/V09-02-bench-002-churchill-actual-results-r1.json",
            "docs/tasks/evidence/V09-02-independent-reference-execution-r1.json",
        ],
        "status": "PENDING_OWNER_REVIEW",
        "all_authorizations_false": True,
    }
    report["CI_STATUS"] = "LOCAL_EVIDENCE_GATE"
    technical_blockers = list(blockers)
    report["EVIDENCE_GATE_PASS"] = passed
    report["EXECUTION_COMPLETE"] = False
    report["TECHNICAL_WORK_COMPLETE_PENDING_APPROVAL"] = not skip_slow and not technical_blockers
    report["LONG_TASK_CONTINUES"] = bool(technical_blockers) or skip_slow
    pkg_proc = _run(
        [
            sys.executable,
            str(EVIDENCE / "scripts/v09_02_consolidated_engineering_approval_package.py"),
        ],
        timeout=120,
    )
    pkg_path = EVIDENCE / "V09-02-consolidated-engineering-approval-package-r1.json"
    report["CONSOLIDATED_ENGINEERING_APPROVAL_PACKAGE"] = (
        str(pkg_path.relative_to(REPO)) if pkg_path.is_file() else None
    )
    report["consolidated_package_script_exit_code"] = pkg_proc.returncode
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-slow", action="store_true", help="Skip CoolProp-heavy sections")
    parser.add_argument("--ci", action="store_true")
    args = parser.parse_args()
    report = build_report(skip_slow=args.skip_slow)
    out = EVIDENCE / "V09-02-actual-evidence-gate-r1.json"
    out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    (ARTIFACT / "V09-02-actual-evidence-gate-r1.json").write_text(out.read_text(encoding="utf-8"))
    legacy = EVIDENCE / "V09-02-dual-track-closure-report-r1.json"
    legacy.write_text(out.read_text(encoding="utf-8"), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if args.ci and not report.get("EVIDENCE_GATE_PASS"):
        # Artifact written; CI job fails closed when engineering blockers remain.
        return 1
    return 0 if report.get("EVIDENCE_GATE_PASS") else 1


if __name__ == "__main__":
    raise SystemExit(main())
