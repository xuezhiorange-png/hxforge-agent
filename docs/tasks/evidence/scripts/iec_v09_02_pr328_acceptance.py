#!/usr/bin/env python3
"""PR328 targeted gate verification (verify mode only — does not rewrite sealed JSON)."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

try:
    import openpyxl
except ImportError:
    print("BLOCKER: openpyxl missing", file=sys.stderr)
    sys.exit(2)

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent


def repo_root() -> Path:
    return Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())


def rel(repo: Path, *parts: str) -> Path:
    return repo.joinpath(*parts)


def sha256_manifest(manifest_path: Path, repo: Path) -> bool:
    if not manifest_path.is_file():
        return False
    m = json.loads(manifest_path.read_text())
    for row in m["files"]:
        p = repo / row["path"]
        if not p.is_file():
            return False
        if hashlib.sha256(p.read_bytes()).hexdigest() != row["sha256"]:
            return False
    return True


def excel_json_parity(bench: dict, xlsx: Path) -> bool:
    wb = openpyxl.load_workbook(xlsx, data_only=False)
    th = wb["Thermal"]
    q_json = bench["thermal_results"]["q_w"]
    if abs(float(th["B6"].value) - q_json) > 0.05:
        return False
    ua, f, lm = float(th["B2"].value), float(th["B3"].value), float(th["B4"].value)
    return abs(q_json - ua * f * lm) <= 0.01


def bench_eligible(b: dict) -> bool:
    c = b.get("acceptance_checks", {})
    return bool(
        c.get("geometry_valid")
        and c.get("thermal_residual_pass")
        and c.get("epsilon_ntu_arrangement_accept")
        and c.get("approved_q_match")
        and c.get("four_nozzles_complete")
        and c.get("tube_full_path_sum_pass")
        and c.get("shell_full_path_sum_pass")
        and c.get("bell_delaware_complete")
        and c.get("energy_balance_pass")
    )


def a2_invalid_boundary_pass(repo: Path) -> bool:
    a2 = json.loads((repo / "docs/tasks/evidence/V09-02-a2-f-factor-reference-r3.json").read_text())
    for row in a2["rows"]:
        if row["case_id"] == "A2-P-INFEASIBLE-HIGH":
            return row["f_status"] == "ENTHALPY_INFEASIBLE_COLD_RISE_EXCEEDS_HOT_DROP" and row["f_fakheri_n_shell_1"] is None
    return False


def bell_geometry_consistency(benches: list[dict]) -> bool:
    for b in benches:
        g = b["geometry"]
        val = g.get("validity", {})
        bell = g.get("bell_delaware_inputs", {})
        if abs(val.get("bundle_od_m", 0) - bell.get("bundle_od_m", -1)) > 1e-6:
            return False
        if not bell.get("geometry_consistent_with_validity_block", True):
            return False
    return True


def run_verify(repo: Path) -> dict:
    iec = repo / "docs/tasks/evidence/iec"
    benches = [json.loads((iec / f"IEC-BENCH-00{i}-reference.json").read_text()) for i in (1, 2, 3)]
    out: dict = {}
    out["MATCHED_EPSILON_NTU_PASS_COUNT"] = sum(1 for b in benches if b["acceptance_checks"].get("epsilon_ntu_arrangement_accept"))
    out["THERMAL_EQUATION_RESIDUAL_PASS_COUNT"] = sum(1 for b in benches if b["acceptance_checks"].get("thermal_residual_pass"))
    out["GEOMETRY_VALID_COUNT"] = sum(1 for b in benches if b["acceptance_checks"].get("geometry_valid"))
    out["FOUR_NOZZLE_COMPLETE_COUNT"] = sum(1 for b in benches if b["acceptance_checks"].get("four_nozzles_complete"))
    out["FULL_PATH_HYDRAULIC_COMPLETE_COUNT"] = sum(
        1
        for b in benches
        if b["acceptance_checks"].get("tube_full_path_sum_pass") and b["acceptance_checks"].get("shell_full_path_sum_pass")
    )
    out["EXCEL_JSON_PARITY_PASS_COUNT"] = sum(
        1 for b in benches if excel_json_parity(b, iec / f"{b['iec_id']}-calculation-book.xlsx")
    )
    out["BELL_GEOMETRY_CONSISTENCY"] = bell_geometry_consistency(benches)
    out["A2_INVALID_BOUNDARY_PASS"] = a2_invalid_boundary_pass(repo)
    manifest = repo / "docs/tasks/evidence/V09-02-iec-review-and-sha256-manifest-r4.json"
    out["SHA256_MANIFEST_VERIFIED"] = sha256_manifest(manifest, repo)
    out["BENCH_ELIGIBLE_COUNT"] = sum(1 for b in benches if bench_eligible(b))
    ext = json.loads((repo / "docs/tasks/evidence/V09-02-external-cross-validation-matrix-r3.json").read_text())
    out["EXTERNAL_MATCHED_NUMERIC_VALIDATION_COUNT"] = ext.get("matched_count", 0)
    out["A1_FREEZE_ELIGIBLE"] = out["MATCHED_EPSILON_NTU_PASS_COUNT"] >= 3 and out["THERMAL_EQUATION_RESIDUAL_PASS_COUNT"] >= 3
    out["A2_FREEZE_ELIGIBLE"] = out["A2_INVALID_BOUNDARY_PASS"]
    out["F_MODEL_IMPLEMENTATION_ELIGIBLE"] = False
    out["A3_FREEZE_ELIGIBLE"] = out["BELL_GEOMETRY_CONSISTENCY"] and all(
        b["acceptance_checks"].get("bell_delaware_complete") for b in benches
    )
    out["A4_FREEZE_ELIGIBLE"] = out["FULL_PATH_HYDRAULIC_COMPLETE_COUNT"] == 3
    out["A1_A2_FREEZE_ELIGIBLE"] = out["A1_FREEZE_ELIGIBLE"] and out["A2_FREEZE_ELIGIBLE"]
    blockers = []
    if not out["F_MODEL_IMPLEMENTATION_ELIGIBLE"]:
        blockers.append("FULL_MODEL_IMPLEMENTATION_AUTHORIZED=false")
    if not out["A4_FREEZE_ELIGIBLE"]:
        blockers.append("A4_full_path_items_need_owner_signoff")
    out["A3_A4_REMAINING_BLOCKERS"] = blockers + (["BENCH003_dp_allowance_note_resolved"] if benches[2]["acceptance_checks"].get("dp_tube_full_within_allowance", True) else [])
    out["NEW_HEAD_SHA"] = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    try:
        pr_json = subprocess.check_output(
            ["gh", "pr", "view", "328", "--json", "statusCheckRollup"],
            cwd=repo,
            text=True,
        )
        rollup = json.loads(pr_json).get("statusCheckRollup") or []
        runs = [r for r in rollup if r.get("__typename") == "CheckRun"]
        if runs:
            latest = runs[0]
            out["CI_RUN_ID"] = str(latest.get("detailsUrl", "").rsplit("/", 1)[-1] or latest.get("name"))
            out["CI_STATUS"] = latest.get("conclusion") or latest.get("status")
        else:
            out["CI_RUN_ID"] = None
            out["CI_STATUS"] = "unknown"
    except Exception:
        out["CI_RUN_ID"] = None
        out["CI_STATUS"] = "unknown"
    gates = [
        out["MATCHED_EPSILON_NTU_PASS_COUNT"] == 3,
        out["A2_INVALID_BOUNDARY_PASS"],
        out["BELL_GEOMETRY_CONSISTENCY"],
        out["FOUR_NOZZLE_COMPLETE_COUNT"] == 3,
        out["FULL_PATH_HYDRAULIC_COMPLETE_COUNT"] == 3,
        out["EXCEL_JSON_PARITY_PASS_COUNT"] == 3,
        out["SHA256_MANIFEST_VERIFIED"],
        out["BENCH_ELIGIBLE_COUNT"] == 3,
    ]
    out["FINAL_GATE"] = all(gates)
    return out


def write_manifest_r4(repo: Path) -> None:
    """Write manifest once after regen; verify mode must not call this."""
    paths = [
        "docs/tasks/evidence/scripts/iec_v09_02_bench_calculator.py",
        "docs/tasks/evidence/scripts/iec_bell_delaware_v1.py",
        "docs/tasks/evidence/scripts/iec_epsilon_ntu_v1.py",
        "docs/tasks/evidence/scripts/iec_thermal_rating_v1.py",
        "docs/tasks/evidence/scripts/iec_excel_workbook.py",
        "docs/tasks/evidence/scripts/iec_v09_02_pr328_acceptance.py",
        "docs/tasks/evidence/V09-02-a2-f-factor-reference-r3.json",
        "docs/tasks/evidence/V09-02-external-cross-validation-matrix-r3.json",
        "docs/tasks/evidence/iec/IEC-BENCH-001-reference.json",
        "docs/tasks/evidence/iec/IEC-BENCH-002-reference.json",
        "docs/tasks/evidence/iec/IEC-BENCH-003-reference.json",
        "docs/tasks/evidence/iec/IEC-BENCH-001-calculation-book.xlsx",
        "docs/tasks/evidence/iec/IEC-BENCH-002-calculation-book.xlsx",
        "docs/tasks/evidence/iec/IEC-BENCH-003-calculation-book.xlsx",
        "docs/tasks/evidence/V09-02-pr328-gate-acceptance-result.json",
    ]
    manifest = repo / "docs/tasks/evidence/V09-02-iec-review-and-sha256-manifest-r4.json"
    manifest.write_text(
        json.dumps(
            {
                "manifest_id": "V09-02-IEC-REVIEW-AND-SHA256-MANIFEST-R4",
                "files": [{"path": p, "sha256": hashlib.sha256((repo / p).read_bytes()).hexdigest()} for p in paths],
            },
            indent=2,
        )
        + "\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--regenerate", action="store_true", help="Run calculator + witness + write manifest r4")
    args = parser.parse_args()
    repo = repo_root()
    if args.regenerate:
        subprocess.check_call([sys.executable, str(SCRIPTS / "iec_v09_02_bench_calculator.py")], cwd=str(SCRIPTS))
        subprocess.check_call([sys.executable, str(SCRIPTS / "v09_02_independent_reference_witness.py")], cwd=str(SCRIPTS))
        out = run_verify(repo)
        (repo / "docs/tasks/evidence/V09-02-pr328-gate-acceptance-result.json").write_text(json.dumps(out, indent=2) + "\n")
        write_manifest_r4(repo)
        out["SHA256_MANIFEST_VERIFIED"] = sha256_manifest(
            repo / "docs/tasks/evidence/V09-02-iec-review-and-sha256-manifest-r4.json", repo
        )
        out["FINAL_GATE"] = all(
            [
                out["MATCHED_EPSILON_NTU_PASS_COUNT"] == 3,
                out["A2_INVALID_BOUNDARY_PASS"],
                out["BELL_GEOMETRY_CONSISTENCY"],
                out["FOUR_NOZZLE_COMPLETE_COUNT"] == 3,
                out["FULL_PATH_HYDRAULIC_COMPLETE_COUNT"] == 3,
                out["EXCEL_JSON_PARITY_PASS_COUNT"] == 3,
                out["SHA256_MANIFEST_VERIFIED"],
                out["BENCH_ELIGIBLE_COUNT"] == 3,
            ]
        )
        (repo / "docs/tasks/evidence/V09-02-pr328-gate-acceptance-result.json").write_text(json.dumps(out, indent=2) + "\n")
    else:
        out = run_verify(repo)
    print(json.dumps(out, indent=2))
    return 0 if out.get("FINAL_GATE") else 1


if __name__ == "__main__":
    raise SystemExit(main())