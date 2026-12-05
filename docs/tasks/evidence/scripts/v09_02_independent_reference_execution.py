# ruff: noqa: E501
#!/usr/bin/env python3
"""Run IEC independent reference calculator (off production kernel) and attest completion."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
IEC = REPO / "docs/tasks/evidence/iec"
SCRIPTS = REPO / "docs/tasks/evidence/scripts"


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


_REQUIRED_CHECKS = (
    "ua_identity_pass",
    "thermal_residual_pass",
    "epsilon_ntu_arrangement_accept",
    "energy_balance_pass",
    "tube_full_path_sum_pass",
    "shell_full_path_sum_pass",
)


def _bench_complete(ref: dict) -> tuple[bool, list[str]]:
    missing: list[str] = []
    checks = ref.get("acceptance_checks") or {}
    for key in _REQUIRED_CHECKS:
        if not checks.get(key):
            missing.append(key)
    tr = ref.get("thermal_results") or {}
    if not tr.get("q_w") or not tr.get("f_factor") or not tr.get("lmtd_k"):
        missing.append("thermal_q_f_lmtd")
    return not missing, missing


def main() -> int:
    AMENDED = REPO / "docs/tasks/evidence/iec-amended-r3"
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "v09_02_amended_independent_reference_compute_v1.py")],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    FROZEN_XLSX_SHA = {
        "IEC-BENCH-001": "55e6bcb30626b7e6f1c24d86bfa105fc32bf06fdbb8d11da69f17b70fb598296",
        "IEC-BENCH-002": "a72c50233214064c7979a8ad5d85f86b81c88f24255f911b8a284410594d2300",
        "IEC-BENCH-003": "216255a1ce32bd9ab6c1cb8ae5266a33935b5f802e37a77e521105b879dd63ed",
    }
    frozen_rows: list[dict] = []
    amended_rows: list[dict] = []
    frozen_complete = 0
    amended_complete = 0
    for iec_id in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"):
        ref_path = IEC / f"{iec_id}-reference.json"
        xlsx_path = IEC / f"{iec_id}-calculation-book.xlsx"
        if ref_path.is_file():
            ref = json.loads(ref_path.read_text(encoding="utf-8"))
            ok, missing = _bench_complete(ref)
            if ok:
                frozen_complete += 1
            xsha = _sha256(xlsx_path)
            frozen_rows.append(
                {
                    "iec_id": iec_id,
                    "layer": "FROZEN_HISTORICAL",
                    "independent_reference_complete": ok,
                    "missing_acceptance_items": missing,
                    "reference_json_path": str(ref_path.relative_to(REPO)),
                    "reference_json_sha256": _sha256(ref_path),
                    "calculation_book_path": str(xlsx_path.relative_to(REPO))
                    if xlsx_path.is_file()
                    else None,
                    "calculation_book_sha256": xsha,
                    "frozen_xlsx_sha256_match": xsha in (FROZEN_XLSX_SHA.get(iec_id),),
                }
            )
        am_ref = AMENDED / f"{iec_id}-reference.json"
        am_xlsx = AMENDED / f"{iec_id}-calculation-book.xlsx"
        frozen_ref = IEC / f"{iec_id}-reference.json"
        if am_ref.is_file():
            ref = json.loads(am_ref.read_text(encoding="utf-8"))
            ok, missing = _bench_complete(ref)
            differs = (
                am_ref.read_bytes() != frozen_ref.read_bytes() if frozen_ref.is_file() else True
            )
            if ok and differs:
                amended_complete += 1
            amended_rows.append(
                {
                    "iec_id": iec_id,
                    "layer": "AMENDED_R3",
                    "independent_reference_complete": ok and differs,
                    "differs_from_frozen_reference_json": differs,
                    "missing_acceptance_items": missing,
                    "reference_json_path": str(am_ref.relative_to(REPO)),
                    "reference_json_sha256": _sha256(am_ref),
                    "calculation_book_path": str(am_xlsx.relative_to(REPO))
                    if am_xlsx.is_file()
                    else None,
                    "calculation_book_sha256": _sha256(am_xlsx),
                    "thermal_q_w": ref.get("thermal_results", {}).get("q_w"),
                }
            )
    payload = {
        "calculator_exit_code": proc.returncode,
        "INDEPENDENT_REFERENCE_COMPLETE_COUNT": frozen_complete,
        "AMENDED_INDEPENDENT_REFERENCE_COMPLETE_COUNT": amended_complete,
        "FROZEN_IEC_XLSX_UNTOUCHED": all(
            row.get("frozen_xlsx_sha256_match")
            for row in frozen_rows
            if row.get("calculation_book_sha256")
        ),
        "INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES": frozen_rows + amended_rows,
        "amended_output_dir": str(AMENDED.relative_to(REPO)),
        "status": "PASS" if amended_complete == 3 and proc.returncode == 0 else "PARTIAL",
        "note": "Amended books must differ from frozen iec/*-reference.json; output iec-amended-r3/.",
    }
    out = REPO / "docs/tasks/evidence/V09-02-independent-reference-execution-r1.json"
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if amended_complete == 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())
