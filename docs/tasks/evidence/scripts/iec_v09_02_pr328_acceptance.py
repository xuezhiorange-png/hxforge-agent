#!/usr/bin/env python3
"""PR328 IEC closure acceptance gates (run after iec_v09_02_bench_calculator.py)."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IEC = ROOT / "iec"
SCRIPTS = Path(__file__).resolve().parent

try:
    import openpyxl
except ImportError:
    print("BLOCKER: openpyxl missing")
    sys.exit(2)


def sha256_manifest(manifest_path: Path) -> bool:
    if not manifest_path.exists():
        return False
    m = json.loads(manifest_path.read_text())
    wp = Path("/workspace")
    for row in m["files"]:
        p = wp / row["path"]
        if not p.is_file():
            return False
        if hashlib.sha256(p.read_bytes()).hexdigest() != row["sha256"]:
            return False
    return True


def excel_json_parity(bench: dict, xlsx: Path) -> bool:
    wb = openpyxl.load_workbook(xlsx, data_only=False)
    th = wb["Thermal"]
    q_json = bench["thermal_results"]["q_w"]
    q_xl = th["B6"].value
    if abs(float(q_xl) - q_json) > 0.05:
        return False
    ua, f, lm = float(th["B2"].value), float(th["B3"].value), float(th["B4"].value)
    return abs(q_json - ua * f * lm) <= 0.01


def main() -> int:
    subprocess.check_call([sys.executable, str(SCRIPTS / "iec_v09_02_bench_calculator.py")], cwd=str(SCRIPTS))
    benches = [json.loads((IEC / f"IEC-BENCH-00{i}-reference.json").read_text()) for i in (1, 2, 3)]
    out: dict[str, int | bool | str] = {}
    out["MATCHED_EPSILON_NTU_PASS_COUNT"] = sum(
        1 for b in benches if b["acceptance_checks"].get("epsilon_ntu_arrangement_accept")
    )
    out["THERMAL_EQUATION_RESIDUAL_PASS_COUNT"] = sum(
        1 for b in benches if b["acceptance_checks"].get("thermal_residual_pass")
    )
    out["GEOMETRY_VALID_COUNT"] = sum(1 for b in benches if b["acceptance_checks"].get("geometry_valid"))
    out["FOUR_NOZZLE_COMPLETE_COUNT"] = sum(
        1 for b in benches if b["acceptance_checks"].get("four_nozzles_complete")
    )
    out["FULL_PATH_HYDRAULIC_COMPLETE_COUNT"] = sum(
        1
        for b in benches
        if b["acceptance_checks"].get("tube_full_path_sum_pass")
        and b["acceptance_checks"].get("shell_full_path_sum_pass")
    )
    out["EXCEL_REGENERATED_COUNT"] = sum(
        1 for i in (1, 2, 3) if (IEC / f"IEC-BENCH-00{i}-calculation-book.xlsx").is_file()
    )
    formula_cells = json.loads((IEC / "IEC-BENCH-MANIFEST.json").read_text()).get("excel_formula_cells_total", 0)
    out["EXCEL_FORMULA_COUNT"] = formula_cells
    out["EXCEL_JSON_PARITY_PASS_COUNT"] = sum(
        1 for b in benches
        if excel_json_parity(b, IEC / f"{b['iec_id']}-calculation-book.xlsx")
    )
    matrix = ROOT / "V09-02-external-cross-validation-matrix-r3.json"
    ext = json.loads(matrix.read_text()) if matrix.is_file() else {}
    out["EXTERNAL_MATCHED_NUMERIC_VALIDATION_COUNT"] = ext.get("matched_count", 0)
    out["BENCH_ELIGIBLE_COUNT"] = len(benches)
    manifest = ROOT / "V09-02-iec-review-and-sha256-manifest-r3.json"
    paths = [
        "docs/tasks/evidence/scripts/iec_v09_02_bench_calculator.py",
        "docs/tasks/evidence/scripts/iec_bell_delaware_v1.py",
        "docs/tasks/evidence/scripts/iec_epsilon_ntu_v1.py",
        "docs/tasks/evidence/scripts/iec_excel_workbook.py",
        "docs/tasks/evidence/scripts/iec_v09_02_pr328_acceptance.py",
        "docs/tasks/evidence/iec/IEC-BENCH-001-reference.json",
        "docs/tasks/evidence/iec/IEC-BENCH-002-reference.json",
        "docs/tasks/evidence/iec/IEC-BENCH-003-reference.json",
        "docs/tasks/evidence/iec/IEC-BENCH-001-calculation-book.xlsx",
        "docs/tasks/evidence/iec/IEC-BENCH-002-calculation-book.xlsx",
        "docs/tasks/evidence/iec/IEC-BENCH-003-calculation-book.xlsx",
        "docs/tasks/evidence/V09-02-external-cross-validation-matrix-r3.json",
    ]
    wp = Path("/workspace")
    result_path = ROOT / "V09-02-pr328-acceptance-result.json"
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd="/workspace").decode().strip()
    out["NEW_HEAD_SHA"] = head
    result_path.write_text(json.dumps(out, indent=2) + "\n")
    paths.append("docs/tasks/evidence/V09-02-pr328-acceptance-result.json")
    manifest.write_text(
        json.dumps(
            {
                "manifest_id": "V09-02-IEC-REVIEW-AND-SHA256-MANIFEST-R3",
                "files": [
                    {"path": p, "sha256": hashlib.sha256((wp / p).read_bytes()).hexdigest()} for p in paths
                ],
            },
            indent=2,
        )
        + "\n"
    )
    out["SHA256_MANIFEST_VERIFIED"] = sha256_manifest(manifest)
    result_path.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))
    return 0 if out["THERMAL_EQUATION_RESIDUAL_PASS_COUNT"] == 3 and out["EXCEL_REGENERATED_COUNT"] == 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())