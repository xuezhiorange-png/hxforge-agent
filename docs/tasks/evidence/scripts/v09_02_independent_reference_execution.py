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
    proc = subprocess.run(
        [sys.executable, str(SCRIPTS / "iec_v09_02_bench_calculator.py")],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    rows: list[dict] = []
    complete = 0
    for iec_id in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"):
        ref_path = IEC / f"{iec_id}-reference.json"
        xlsx_path = IEC / f"{iec_id}-calculation-book.xlsx"
        if not ref_path.is_file():
            rows.append({"iec_id": iec_id, "status": "NOT_RUN", "independent_reference_complete": False})
            continue
        ref = json.loads(ref_path.read_text(encoding="utf-8"))
        ok, missing = _bench_complete(ref)
        if ok:
            complete += 1
        rows.append(
            {
                "iec_id": iec_id,
                "independent_reference_complete": ok,
                "missing_acceptance_items": missing,
                "reference_json_path": str(ref_path.relative_to(REPO)),
                "reference_json_sha256": _sha256(ref_path),
                "calculation_book_path": str(xlsx_path.relative_to(REPO)) if xlsx_path.is_file() else None,
                "calculation_book_sha256": _sha256(xlsx_path),
                "thermal_q_w": ref.get("thermal_results", {}).get("q_w"),
                "fouling_m2_k_w": ref.get("fouling_m2_k_w"),
                "kernel": "iec_v09_02_bench_calculator (standalone)",
            }
        )
    payload = {
        "calculator_exit_code": proc.returncode,
        "INDEPENDENT_REFERENCE_COMPLETE_COUNT": complete,
        "INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES": rows,
        "status": "PASS" if complete == 3 and proc.returncode == 0 else "PARTIAL",
        "note": "Completion from acceptance_checks on regenerated reference, not run_bench_full_rating.",
    }
    out = REPO / "docs/tasks/evidence/V09-02-independent-reference-execution-r1.json"
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0 if complete == 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())