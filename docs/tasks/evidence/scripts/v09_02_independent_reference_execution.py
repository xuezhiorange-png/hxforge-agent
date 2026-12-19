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
    import os

    _scripts = Path(__file__).resolve().parent
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))
    from v09_02_acceptance_integrity import (
        compare_reference_payload,
        compare_workbooks,
        evaluate_reference_execution,
        execution_id_from_env,
        reference_write_allowed,
    )

    AMENDED = REPO / "docs/tasks/evidence/iec-amended-r3"
    raw_out = os.environ.get("HX_REFERENCE_OUTPUT_DIR")
    execution_id = execution_id_from_env()
    if not raw_out or not execution_id:
        print(json.dumps({"BLOCKER_CODE": "REFERENCE_ISOLATION_ENV_MISSING"}))
        return 2
    regen = Path(raw_out)
    decision = reference_write_allowed(regen, REPO)
    if not decision["allowed"]:
        print(json.dumps(decision))
        return 2
    if regen.exists() and any(regen.iterdir()):
        print(json.dumps({"BLOCKER_CODE": "REFERENCE_OUTPUT_DIR_NOT_EMPTY"}))
        return 2
    regen.mkdir(parents=True, exist_ok=True)
    child_env = dict(os.environ)
    child_env["HX_REFERENCE_OUTPUT_DIR"] = str(regen)
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "v09_02_amended_independent_reference_compute_v1.py")],
        cwd=REPO,
        capture_output=True,
        text=True,
        env=child_env,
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
        am_ref = regen / f"{iec_id}-reference.json"
        am_xlsx = regen / f"{iec_id}-calculation-book.xlsx"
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
                    "reference_json_path": str(am_ref),
                    "reference_json_sha256": _sha256(am_ref),
                    "calculation_book_path": str(am_xlsx) if am_xlsx.is_file() else None,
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
        "amended_output_dir": str(regen),
        "registered_authority_dir": str(AMENDED.relative_to(REPO)),
        "REFERENCE_AUTHORITY_REPLACED": False,
        "status": "PASS" if amended_complete == 3 and proc.returncode == 0 else "PARTIAL",
        "note": "Regenerated books are verification output only. Scoring continues to use iec-amended-r3.",
    }
    from v09_02_acceptance_integrity import evidence_output_path

    manifest_path = regen / "IEC-BENCH-AMENDED-MANIFEST.json"
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    )
    consistency_rows = []
    consistency_pass = True
    required_files = []
    for iec_id in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"):
        regen_json = regen / f"{iec_id}-reference.json"
        regen_xlsx = regen / f"{iec_id}-calculation-book.xlsx"
        registered_json = AMENDED / f"{iec_id}-reference.json"
        registered_xlsx = AMENDED / f"{iec_id}-calculation-book.xlsx"
        file_id = manifest.get("EXECUTION_ID")
        required_files.append(
            {"name": regen_json.name, "present": regen_json.is_file(), "execution_id": file_id}
        )
        required_files.append(
            {"name": regen_xlsx.name, "present": regen_xlsx.is_file(), "execution_id": file_id}
        )
        payload_cmp = {"NUMERICAL_PAYLOAD_IDENTICAL": False}
        book_cmp = {"WORKSHEET_CONTENT_IDENTICAL": False, "FORMULA_IDENTICAL": False}
        if regen_json.is_file() and registered_json.is_file():
            payload_cmp = compare_reference_payload(
                json.loads(registered_json.read_text(encoding="utf-8")),
                json.loads(regen_json.read_text(encoding="utf-8")),
            )
        if regen_xlsx.is_file() and registered_xlsx.is_file():
            book_cmp = compare_workbooks(registered_xlsx, regen_xlsx)
        row_ok = (
            payload_cmp.get("NUMERICAL_PAYLOAD_IDENTICAL") is True
            and book_cmp.get("WORKSHEET_CONTENT_IDENTICAL") is True
            and book_cmp.get("FORMULA_IDENTICAL") is True
        )
        consistency_pass = consistency_pass and row_ok
        consistency_rows.append(
            {
                "iec_id": iec_id,
                "numerical": payload_cmp,
                "workbook": book_cmp,
                "consistent": row_ok,
            }
        )
    required_files.append(
        {
            "name": manifest_path.name,
            "present": manifest_path.is_file(),
            "execution_id": manifest.get("EXECUTION_ID"),
        }
    )
    nested = evaluate_reference_execution(
        inner_exit=proc.returncode,
        outer_exit=0
        if payload["status"] == "PASS" and consistency_pass and proc.returncode == 0
        else 1,
        reported_status=payload["status"] if consistency_pass else "PARTIAL",
        execution_id=execution_id,
        required_files=required_files,
        consistency_pass=consistency_pass,
    )
    payload["EXECUTION_ID"] = execution_id
    payload["calculator_failed"] = proc.returncode != 0
    payload["INNER_CALCULATOR_EXIT_CODE"] = proc.returncode
    payload["REFERENCE_CONSISTENCY"] = consistency_rows
    payload["NESTED_GATE"] = nested
    payload["calculator_stdout_tail"] = (proc.stdout or "")[-500:]
    payload["calculator_stderr_tail"] = (proc.stderr or "")[-500:]
    if nested["FINAL_GATE_RESULT"] != "PASS":
        payload["status"] = "PARTIAL"
    out = evidence_output_path(
        "V09-02-independent-reference-execution-r1.json", REPO / "docs/tasks/evidence"
    )
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if nested["FINAL_GATE_RESULT"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
