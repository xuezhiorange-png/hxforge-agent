# ruff: noqa: E501, E402, I001, F401
#!/usr/bin/env python3
"""PR328 physics-consistent gate verification."""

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

SCRIPTS = Path(__file__).resolve().parent

DIAGNOSTIC_Q_W = {
    "IEC-BENCH-001": 506916.131445,
    "IEC-BENCH-002": 779167.806062,
    "IEC-BENCH-003": 437455.780058,
}


def repo_root() -> Path:
    return Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())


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


def a2_physical_boundary_pass(repo: Path) -> bool:
    a2 = json.loads((repo / "docs/tasks/evidence/V09-02-a2-f-factor-reference-r3.json").read_text())
    for row in a2["rows"]:
        if row["case_id"] == "A2-P-INFEASIBLE-HIGH":
            return (
                row["f_status"] == "P_ABOVE_PMAX_EVEN_MULTIPASS"
                and row["f_fakheri_n_shell_1"] is None
            )
    return False


def a2_valid_r_lt_one_pass(repo: Path) -> bool:
    a2 = json.loads((repo / "docs/tasks/evidence/V09-02-a2-f-factor-reference-r3.json").read_text())
    skip = {"A2-P-INFEASIBLE-LOW", "A2-P-INFEASIBLE-HIGH", "A2-INVALID-CROSS"}
    for row in a2["rows"]:
        if row["case_id"] in skip:
            continue
        r = row.get("r")
        if r is not None and r < 1.0 - 1e-12 and not str(row["f_status"]).startswith("OK"):
            return False
    return True


def run_verify(repo: Path) -> dict:
    iec = repo / "docs/tasks/evidence/iec"
    benches = [json.loads((iec / f"IEC-BENCH-00{i}-reference.json").read_text()) for i in (1, 2, 3)]
    out: dict = {}
    out["UA_IDENTITY_PASS_COUNT"] = sum(
        1 for b in benches if b["acceptance_checks"].get("ua_identity_pass")
    )
    out["MATCHED_EPSILON_NTU_PASS_COUNT"] = sum(
        1 for b in benches if b["acceptance_checks"].get("epsilon_ntu_arrangement_accept")
    )
    out["THERMAL_EQUATION_RESIDUAL_PASS_COUNT"] = sum(
        1 for b in benches if b["acceptance_checks"].get("thermal_residual_pass")
    )
    out["FOUR_NOZZLE_COMPLETE_COUNT"] = sum(
        1 for b in benches if b["acceptance_checks"].get("four_nozzles_complete")
    )
    out["FULL_PATH_HYDRAULIC_COMPLETE_COUNT"] = sum(
        1
        for b in benches
        if b["acceptance_checks"].get("tube_full_path_sum_pass")
        and b["acceptance_checks"].get("shell_full_path_sum_pass")
    )
    out["EXCEL_JSON_PARITY_PASS_COUNT"] = sum(
        1 for b in benches if excel_json_parity(b, iec / f"{b['iec_id']}-calculation-book.xlsx")
    )
    out["A2_VALID_R_LT_ONE_PASS"] = a2_valid_r_lt_one_pass(repo)
    out["A2_PHYSICAL_BOUNDARY_PASS"] = a2_physical_boundary_pass(repo)
    manifest = repo / "docs/tasks/evidence/V09-02-iec-review-and-sha256-manifest-r4.json"
    out["SHA256_MANIFEST_VERIFIED"] = sha256_manifest(manifest, repo)
    out["A1_FREEZE_ELIGIBLE"] = (
        out["UA_IDENTITY_PASS_COUNT"] == 3
        and out["MATCHED_EPSILON_NTU_PASS_COUNT"] == 3
        and out["THERMAL_EQUATION_RESIDUAL_PASS_COUNT"] == 3
    )
    out["A2_FREEZE_ELIGIBLE"] = out["A2_VALID_R_LT_ONE_PASS"] and out["A2_PHYSICAL_BOUNDARY_PASS"]
    out["A1_A2_FREEZE_ELIGIBLE"] = out["A1_FREEZE_ELIGIBLE"] and out["A2_FREEZE_ELIGIBLE"]
    bell_partial = all(
        b["acceptance_checks"].get("bell_delaware_verification_status") == "PARTIAL"
        for b in benches
    )
    out["A3_A4_REFERENCE_STATUS"] = {
        "A3_bell_delaware": "PARTIAL_INDEPENDENT_VERIFICATION" if bell_partial else "INCOMPLETE",
        "A4_hydraulics_excel": out["FULL_PATH_HYDRAULIC_COMPLETE_COUNT"] == 3
        and out["EXCEL_JSON_PARITY_PASS_COUNT"] == 3,
    }
    out["F_MODEL_IMPLEMENTATION_ELIGIBLE"] = out["A1_A2_FREEZE_ELIGIBLE"]
    blockers: list[str] = []
    if not out["A3_A4_REFERENCE_STATUS"]["A3_bell_delaware"].startswith("PARTIAL"):
        blockers.append("A3_bell_delaware_not_marked_partial")
    diag_notes = []
    for b in benches:
        iid = b["iec_id"]
        q = b["thermal_results"]["q_w"]
        qd = DIAGNOSTIC_Q_W[iid]
        diag_notes.append(f"{iid}:Q={q:.6f} diagnostic_ref={qd:.6f} delta={q - qd:.6f}")
    out["DIAGNOSTIC_Q_ISOLATION"] = diag_notes
    if not out["SHA256_MANIFEST_VERIFIED"]:
        blockers.append("SHA256_MANIFEST")
    out["BLOCKERS"] = blockers
    out["NEW_HEAD_SHA"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=repo, text=True
    ).strip()
    try:
        runs = json.loads(
            subprocess.check_output(
                [
                    "gh",
                    "run",
                    "list",
                    "--branch",
                    "cursor/v09-02-iec-numeric-correction-1201",
                    "--limit",
                    "1",
                    "--json",
                    "databaseId,status,conclusion",
                ],
                cwd=repo,
                text=True,
            )
        )
        if runs:
            out["CI_RUN_ID"] = runs[0].get("databaseId")
            out["CI_STATUS"] = runs[0].get("conclusion") or runs[0].get("status")
        else:
            out["CI_STATUS"] = "unknown"
    except Exception:
        out["CI_STATUS"] = "unknown"
    gates = [
        out["UA_IDENTITY_PASS_COUNT"] == 3,
        out["MATCHED_EPSILON_NTU_PASS_COUNT"] == 3,
        out["A2_VALID_R_LT_ONE_PASS"],
        out["A2_PHYSICAL_BOUNDARY_PASS"],
        out["EXCEL_JSON_PARITY_PASS_COUNT"] == 3,
        out["SHA256_MANIFEST_VERIFIED"],
    ]
    out["FINAL_GATE"] = all(gates)
    return out


def write_manifest_r4(repo: Path) -> None:
    paths = [
        "docs/tasks/evidence/scripts/iec_v09_02_bench_calculator.py",
        "docs/tasks/evidence/scripts/iec_bell_delaware_v1.py",
        "docs/tasks/evidence/scripts/iec_epsilon_ntu_v1.py",
        "docs/tasks/evidence/scripts/iec_thermal_rating_v1.py",
        "docs/tasks/evidence/scripts/iec_excel_workbook.py",
        "docs/tasks/evidence/scripts/iec_v09_02_pr328_acceptance.py",
        "docs/tasks/evidence/scripts/v09_02_independent_reference_witness.py",
        "docs/tasks/evidence/V09-02-a2-f-factor-reference-r3.json",
        "docs/tasks/evidence/V09-02-external-cross-validation-matrix-r3.json",
        "docs/tasks/evidence/iec/IEC-BENCH-001-reference.json",
        "docs/tasks/evidence/iec/IEC-BENCH-002-reference.json",
        "docs/tasks/evidence/iec/IEC-BENCH-003-reference.json",
        "docs/tasks/evidence/iec/IEC-BENCH-001-calculation-book.xlsx",
        "docs/tasks/evidence/iec/IEC-BENCH-002-calculation-book.xlsx",
        "docs/tasks/evidence/iec/IEC-BENCH-003-calculation-book.xlsx",
    ]
    manifest = repo / "docs/tasks/evidence/V09-02-iec-review-and-sha256-manifest-r4.json"
    manifest.write_text(
        json.dumps(
            {
                "manifest_id": "V09-02-IEC-REVIEW-AND-SHA256-MANIFEST-R4",
                "files": [
                    {"path": p, "sha256": hashlib.sha256((repo / p).read_bytes()).hexdigest()}
                    for p in paths
                ],
            },
            indent=2,
        )
        + "\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--regenerate", action="store_true")
    args = parser.parse_args()
    repo = repo_root()
    if args.regenerate:
        subprocess.check_call(
            [sys.executable, str(SCRIPTS / "iec_v09_02_bench_calculator.py")], cwd=str(SCRIPTS)
        )
        subprocess.check_call(
            [sys.executable, str(SCRIPTS / "v09_02_independent_reference_witness.py")],
            cwd=str(SCRIPTS),
        )
        write_manifest_r4(repo)
    out = run_verify(repo)
    if args.regenerate:
        (repo / "docs/tasks/evidence/V09-02-pr328-gate-acceptance-result.json").write_text(
            json.dumps(out, indent=2) + "\n"
        )
        out["SHA256_MANIFEST_VERIFIED"] = sha256_manifest(
            repo / "docs/tasks/evidence/V09-02-iec-review-and-sha256-manifest-r4.json", repo
        )
        gates = [
            out["UA_IDENTITY_PASS_COUNT"] == 3,
            out["MATCHED_EPSILON_NTU_PASS_COUNT"] == 3,
            out["A2_VALID_R_LT_ONE_PASS"],
            out["A2_PHYSICAL_BOUNDARY_PASS"],
            out["EXCEL_JSON_PARITY_PASS_COUNT"] == 3,
            out["SHA256_MANIFEST_VERIFIED"],
        ]
        out["FINAL_GATE"] = all(gates)
        (repo / "docs/tasks/evidence/V09-02-pr328-gate-acceptance-result.json").write_text(
            json.dumps(out, indent=2) + "\n"
        )
    print(json.dumps(out, indent=2))
    return 0 if out.get("FINAL_GATE") else 1


if __name__ == "__main__":
    raise SystemExit(main())
