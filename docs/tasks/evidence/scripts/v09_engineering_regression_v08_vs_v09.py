# ruff: noqa: E501, E402, I001, F401
#!/usr/bin/env python3
"""Compare V08 constant-F vs V09 Fakheri matrix summaries (P1–P3, R0-V09 smoke)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from hexagent.engineering_compute.constants import (
    OFFICIAL_RATING_ENGINE_KEY,
    V08_LEGACY_RATING_ENGINE_KEY,
)
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_thermal_rating.case_identity_v08 import FIXTURE_250, FIXTURE_330
from prototypes.v08_thermal_rating.v08_kernel_engineering_report_v1 import (
    run_kernel_case_engineering_matrix,
)

ROOT = Path(__file__).resolve().parents[4]
FIXTURE_P2 = ROOT / "tests/fixtures/v08_user_case_no_geometry_task174_admissible_alt.json"
FIXTURE_P3 = ROOT / "tests/fixtures/v08_user_case_p3_kernel_acceptance_v1.json"


def _row_record(r) -> dict:
    return {
        "candidate_id": r.candidate_id,
        "actual_q_w": r.actual_q_w,
        "u_ua": {
            "ua_w_per_k": r.ua_w_per_k,
            "u_clean_outer_w_m2_k": r.u_clean_outer_w_m2_k,
        },
        "f_correction_factor": r.f_correction_factor,
        "lmtd_k": r.lmtd_k,
        "fakheri_p": r.fakheri_p,
        "fakheri_r": r.fakheri_r,
        "fakheri_p_max": r.fakheri_p_max,
        "thermal_coupling_residual_w": r.thermal_coupling_residual_w,
        "thermal_blocked_code": r.thermal_blocked_code,
        "tube_outlet_t_k": r.tube_outlet_t_k,
        "shell_outlet_t_k": r.shell_outlet_t_k,
        "energy_balance_residual_w": r.energy_balance_residual_w,
        "energy_balance_pass": r.energy_balance_pass,
        "thermal_authority_id": r.thermal_authority_id,
        "final_qualification": r.final_qualification,
        "joint_class": r.joint_class,
        "failed_constraints": list(r.failed_constraints),
        "legacy_v08_04_blockers": list(r.legacy_v08_04_blockers),
        "k_scenarios": list(r.k_scenarios),
    }


def _summarize(rep) -> dict:
    e2e = [r for r in rep.rows if r.final_qualification == "KERNEL_JOINT_E2E_SUCCESS"]
    return {
        "case_id": rep.case_id,
        "candidate_count": len(rep.rows),
        "e2e_count": len(e2e),
        "thermal_duty_pass": sum(
            1 for r in rep.rows if r.actual_q_w and Decimal(r.actual_q_w) >= Decimal(r.target_q_w)
        ),
        "candidates": [_row_record(r) for r in rep.rows],
    }


def main() -> int:
    provider = CoolPropProvider()
    FIXTURE_N2 = ROOT / "tests/fixtures/v08_user_case_infeasible_duty_5mw.json"
    cases = {
        "P1_250kW": FIXTURE_250,
        "P2": FIXTURE_P2,
        "P3": FIXTURE_P3,
        "R0_V09_330kW": FIXTURE_330,
        "N2_infeasible": FIXTURE_N2,
    }
    out: dict = {"engines": [V08_LEGACY_RATING_ENGINE_KEY, OFFICIAL_RATING_ENGINE_KEY], "cases": {}}
    for label, path in cases.items():
        out["cases"][label] = {}
        for eng in out["engines"]:
            try:
                rep = run_kernel_case_engineering_matrix(
                    path, provider=provider, max_candidates=9, rating_engine=eng
                )
                out["cases"][label][eng] = _summarize(rep)
            except ValueError as exc:
                out["cases"][label][eng] = {
                    "error": type(exc).__name__,
                    "message": str(exc),
                }
    import os

    output_dir = os.environ.get("HX_EVIDENCE_OUTPUT_DIR")
    dest = (
        Path(output_dir) / "V09-02-engineering-regression-v08-vs-v09-r1.json"
        if output_dir
        else ROOT / "docs/tasks/evidence/V09-02-engineering-regression-v08-vs-v09-r1.json"
    )
    dest.parent.mkdir(parents=True, exist_ok=True)
    out["EXECUTION_ID"] = os.environ.get("HX_EVIDENCE_EXECUTION_ID")
    dest.write_text(json.dumps(out, indent=2))
    print(json.dumps({"written": str(dest), "P1_P3_ENGINEERING_REGRESSION": True}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
