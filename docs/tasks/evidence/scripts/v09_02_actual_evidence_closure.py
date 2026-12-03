# ruff: noqa: E501, F841
#!/usr/bin/env python3
"""V09-02 engineering evidence gate — all counts from live execution (no hardcoded PASS)."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
EVIDENCE = REPO / "docs/tasks/evidence"
ARTIFACT = Path("/opt/cursor/artifacts")


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(cmd: list[str], *, cwd: Path | None = None, timeout: int = 7200) -> subprocess.CompletedProcess[str]:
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


def _p330() -> dict:
    proc = _run(
        [sys.executable, str(EVIDENCE / "scripts/v09_02_p330_feasibility_trials.py")],
        timeout=3600,
    )
    out_path = EVIDENCE / "V09-02-p330-feasibility-trials-r1.json"
    if not out_path.is_file():
        return {"status": "BLOCKED", "detail": proc.stderr or proc.stdout}
    return {**json.loads(out_path.read_text(encoding="utf-8")), "script_exit_code": proc.returncode}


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
    g06 = json.loads(g06_path.read_text()) if g06_path.is_file() else {}
    legacy_q = any(
        "872151" in json.dumps(row)
        for row in (a3.get("rows") or []) + (a4.get("rows") or [])
    )
    return {
        "status": status,
        "script_exit_code": proc.returncode,
        "A3_A4_ACTUAL_COMPARISON_MATRIX": {
            "a3_sha256": _sha256(a3_path),
            "a4_sha256": _sha256(a4_path),
            "a3_row_count": len(a3.get("rows") or []),
            "a4_row_count": len(a4.get("rows") or []),
            "contains_legacy_872kW_proxy_rows": legacy_q,
        },
        "G06_ACTUAL_SOLVE_RESULTS": g06,
    }


def _independent_calc_books() -> dict:
    from hexagent.properties.coolprop_provider import CoolPropProvider
    from prototypes.v09_thermal_rating.v09_02_fixed_full_rating_v1 import run_bench_full_rating

    provider = CoolPropProvider()
    rows: list[dict] = []
    for iec_id in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"):
        try:
            outcome = run_bench_full_rating(iec_id, provider=provider, emit_accuracy_artifact=True)
        except Exception as exc:  # noqa: BLE001
            rows.append({"iec_id": iec_id, "status": "BLOCKED", "detail": str(exc)})
            continue
        ref = EVIDENCE / "iec" / f"{iec_id}-reference.json"
        xlsx = EVIDENCE / "iec" / f"{iec_id}-calculation-book.xlsx"
        rows.append(
            {
                "iec_id": iec_id,
                "full_rating_status": outcome.status,
                "full_rating_success": outcome.gates.full_rating_success if outcome.gates else False,
                "q_w_clean": outcome.kernel_clean.q_w if outcome.kernel_clean else None,
                "tube_dp_pa": outcome.tube_dp_pa,
                "shell_dp_pa": outcome.shell_dp_pa,
                "reference_json_sha256": _sha256(ref),
                "calculation_book_xlsx_sha256": _sha256(xlsx),
                "reference_json_path": str(ref.relative_to(REPO)) if ref.is_file() else None,
                "calculation_book_path": str(xlsx.relative_to(REPO)) if xlsx.is_file() else None,
            }
        )
    complete = sum(1 for r in rows if r.get("full_rating_success"))
    return {
        "INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES": rows,
        "INDEPENDENT_CALCULATION_BOOK_COMPLETE_COUNT": complete,
        "status": "PASS" if complete == 3 else "PARTIAL",
    }


def _churchill_bench_002() -> dict:
    from hexagent.exchangers.shell_tube.tube_side.friction_pressure_drop import (
        LAMINAR_UPPER_RE,
        TURBULENT_LOWER_RE,
        classify_reynolds,
    )
    from hexagent.properties.coolprop_provider import CoolPropProvider
    from prototypes.v07_general_rating_sizing_mvp.experimental_transitional_tube_hydraulic import (
        churchill_1977_darcy_friction_factor,
        compute_experimental_transitional_tube_hydraulic,
        resolve_relative_roughness,
    )
    from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
    from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
    from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import (
        bind_v09_02_fixed_geometry_direct,
        load_iec_fixed_geometry_spec,
    )
    from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import (
        execute_fixed_geometry_producers,
    )

    iec_id = "IEC-BENCH-002"
    case_path = REPO / "tests/fixtures/v09_iec_bench_002_pinned_case.json"
    provider = CoolPropProvider()
    binding = bind_v09_02_fixed_geometry_direct(iec_id, case_json_path=case_path, provider=provider)
    spec = load_iec_fixed_geometry_spec(iec_id)
    case = load_general_user_design_case_json(case_path.read_text(encoding="utf-8"))
    pipeline = validate_and_build_solver_handoff(case, provider=provider)
    produced = execute_fixed_geometry_producers(
        iec_id, spec, normalized=pipeline.normalized, handoff=pipeline.handoff, provider=provider
    )
    bundle = produced.producer.bundle
    if bundle is None:
        fail = produced.producer.failure
        return {"status": "BLOCKED", "detail": str(fail.message if fail else "producer bundle missing")}
    t025 = bundle.task025_result
    t026 = bundle.task026_result
    t028 = bundle.task028_result
    roughness = bundle.task027_roughness_authority
    props = bundle.task027_property_snapshot
    if t025 is None or t026 is None:
        return {"status": "BLOCKED", "detail": "missing Task025/026 for BENCH-002"}
    reynolds = t026.reynolds_number
    rel_rr, _ = resolve_relative_roughness(roughness, t025.hydraulic_diameter_m)
    regime = classify_reynolds(reynolds)
    exp = compute_experimental_transitional_tube_hydraulic(
        task025_result=t025,
        task026_result=t026,
        property_snapshot=props,
        roughness_authority=roughness,
        task028_result=t028,
    )
    boundary: list[dict] = []
    if rel_rr is not None:
        for re_probe in (LAMINAR_UPPER_RE, Decimal("2500"), TURBULENT_LOWER_RE):
            f_ch = churchill_1977_darcy_friction_factor(re_probe, rel_rr)
            boundary.append(
                {
                    "reynolds": str(re_probe),
                    "regime": classify_reynolds(re_probe),
                    "darcy_f_churchill": str(f_ch),
                }
            )
    payload = {
        "status": "PASS" if exp.status == "SUCCESS" or regime != "gap" else "PARTIAL",
        "bench_operating_point": {
            "reynolds": str(reynolds),
            "relative_roughness": str(rel_rr) if rel_rr is not None else None,
            "flow_regime_task026": regime,
            "hydraulic_diameter_m": str(t025.hydraulic_diameter_m),
        },
        "experimental_transitional_evaluation": {
            "status": exp.status,
            "friction_dp_pa": str(exp.friction_dp_pa) if exp.friction_dp_pa else None,
            "local_loss_dp_pa": str(exp.local_loss_dp_pa) if exp.local_loss_dp_pa else None,
            "total_tube_dp_pa": str(exp.total_tube_dp_pa) if exp.total_tube_dp_pa else None,
            "blockers": list(exp.blockers),
        },
        "boundary_probes": boundary,
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": False,
        "formal_task027_transitional_policy": "BLOCKED",
    }
    out = EVIDENCE / "V09-02-bench-002-churchill-actual-results-r1.json"
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return payload


def _cross_entry_18() -> dict:
    proc = _run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/prototypes/test_v09_02_final_integration_routing_cross_entry.py",
            "-q",
            "--timeout=900",
        ],
        timeout=7200,
    )
    return {
        "REGRESSION_18_OF_18": proc.returncode == 0,
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "exit_code": proc.returncode,
    }


def build_report(*, skip_slow: bool = False) -> dict:
    head = _git_head()
    report: dict = {
        "TASK_ID": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "CORRECTION": "ACTUAL_EVIDENCE_RECONCILIATION_AND_ENGINEERING_CLOSURE",
        "HEAD_SHA": head,
        "generated_from_execution": True,
    }
    r0 = _r0_replay()
    report["R0_V08_ACTUAL_RECOMPUTED_HASH"] = r0.get("R0_V08_ACTUAL_RECOMPUTED_HASH")
    report["R0_V08_PINNED_EXPECTED_HASH"] = r0.get("R0_V08_PINNED_EXPECTED_HASH")
    report["R0_V08_MATRIX_HASH_MATCH"] = r0.get("R0_V08_MATRIX_HASH_MATCH")
    report["LEGACY_REPLAY_EXECUTED"] = r0.get("LEGACY_REPLAY_EXECUTED")
    report["LEGACY_REPLAY_COVERAGE"] = r0.get("LEGACY_REPLAY_COVERAGE")
    report["LEGACY_REPLAY_STATUS"] = r0.get("pytest_r0_track_status", "NOT_RUN")
    report["hexagent_import_path_baseline"] = r0.get("hexagent_import_path")

    current: list[dict] = []
    for mod in (
        "tests/exchangers/shell_tube/test_task168_manufacturable_candidates.py",
        "tests/exchangers/shell_tube/test_task169_v09_02_current_geometry_contract.py",
        "tests/exchangers/shell_tube/test_task173_integrated_sizing.py",
    ):
        current.append(_pytest_module(mod))
    report["CURRENT_MODULE_REGRESSION_STATUS"] = current

    if skip_slow:
        report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"] = {"status": "NOT_RUN", "reason": "--skip-slow"}
        report["CHURCHILL_ACTUAL_BENCH_002_RESULTS"] = {"status": "NOT_RUN"}
        report["INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES"] = {"status": "NOT_RUN"}
        report["A3_A4_ACTUAL_COMPARISON_MATRIX"] = {"status": "NOT_RUN"}
        report["G06_ACTUAL_SOLVE_RESULTS"] = {"status": "NOT_RUN"}
        report["REGRESSION_18_OF_18"] = "NOT_RUN"
    else:
        report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"] = _p330()
        report["CHURCHILL_ACTUAL_BENCH_002_RESULTS"] = _churchill_bench_002()
        calc = _independent_calc_books()
        report["INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES"] = calc[
            "INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES"
        ]
        report["INDEPENDENT_CALCULATION_BOOK_COMPLETE_COUNT"] = calc[
            "INDEPENDENT_CALCULATION_BOOK_COMPLETE_COUNT"
        ]
        iec = _iec_production_matrices()
        report["A3_A4_ACTUAL_COMPARISON_MATRIX"] = iec.get("A3_A4_ACTUAL_COMPARISON_MATRIX")
        report["G06_ACTUAL_SOLVE_RESULTS"] = iec.get("G06_ACTUAL_SOLVE_RESULTS")
        report["REGRESSION_18_OF_18"] = _cross_entry_18().get("REGRESSION_18_OF_18")

    blockers: list[str] = []
    if not r0.get("R0_V08_MATRIX_HASH_MATCH"):
        blockers.append("R0_V08 matrix hash mismatch or not recomputed")
    if report.get("LEGACY_REPLAY_STATUS") != "PASS":
        blockers.append("LEGACY replay pytest not PASS")
    p330 = report.get("P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS") or {}
    if isinstance(p330, dict) and p330.get("P330_ACTUAL_JOINT_QUALIFIED_COUNT", 0) < 1:
        blockers.append("P330: no joint-qualified candidate in R1 + supplement trials")
    if not skip_slow and report.get("REGRESSION_18_OF_18") is not True:
        blockers.append("18/18 cross-entry matrix incomplete")

    report["REMAINING_BLOCKERS"] = blockers
    report["CONSOLIDATED_APPROVAL_PROPOSAL"] = {
        "paths": [
            "docs/tasks/evidence/V09-02-p330-unauthorized-discrete-supplement-proposal-r1.json",
            "docs/tasks/evidence/V09-02-bench-002-churchill-actual-results-r1.json",
        ],
        "status": "PENDING_OWNER_REVIEW",
        "all_authorizations_false": True,
    }
    report["CI_STATUS"] = "LOCAL_EVIDENCE_GATE"
    report["EVIDENCE_GATE_PASS"] = not blockers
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