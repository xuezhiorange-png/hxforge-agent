#!/usr/bin/env python3
"""Compare V08 constant-F vs V09 Fakheri matrix summaries (P1–P3, R0-V09 smoke)."""

from __future__ import annotations

import json
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from hexagent.engineering_compute.constants import OFFICIAL_RATING_ENGINE_KEY, V08_LEGACY_RATING_ENGINE_KEY
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_thermal_rating.case_identity_v08 import FIXTURE_250, FIXTURE_330
from prototypes.v08_thermal_rating.v08_kernel_engineering_report_v1 import (
    run_kernel_case_engineering_matrix,
)

ROOT = Path(__file__).resolve().parents[4]
FIXTURE_P2 = ROOT / "tests/fixtures/v08_user_case_no_geometry_task174_admissible_alt.json"
FIXTURE_P3 = ROOT / "tests/fixtures/v08_user_case_p3_kernel_acceptance_v1.json"


def _summarize(rep) -> dict:
    e2e = [r for r in rep.rows if r.final_qualification == "KERNEL_JOINT_E2E_SUCCESS"]
    top = e2e[0] if e2e else None
    return {
        "case_id": rep.case_id,
        "candidate_count": len(rep.rows),
        "e2e_count": len(e2e),
        "thermal_duty_pass": sum(
            1 for r in rep.rows if r.actual_q_w and Decimal(r.actual_q_w) >= Decimal(r.target_q_w)
        ),
        "sample": (
            {
                "candidate_id": top.candidate_id,
                "actual_q_w": top.actual_q_w,
                "ua_w_per_k": top.ua_w_per_k,
                "tube_outlet_t_k": top.tube_outlet_t_k,
                "shell_outlet_t_k": top.shell_outlet_t_k,
                "thermal_authority_id": top.thermal_authority_id,
            }
            if top
            else None
        ),
    }


def main() -> int:
    provider = CoolPropProvider()
    cases = {
        "P1_250kW": FIXTURE_250,
        "P2": FIXTURE_P2,
        "P3": FIXTURE_P3,
        "R0_V09_330kW": FIXTURE_330,
    }
    out: dict = {"engines": [V08_LEGACY_RATING_ENGINE_KEY, OFFICIAL_RATING_ENGINE_KEY], "cases": {}}
    for label, path in cases.items():
        out["cases"][label] = {}
        for eng in out["engines"]:
            rep = run_kernel_case_engineering_matrix(
                path, provider=provider, max_candidates=9, rating_engine=eng
            )
            out["cases"][label][eng] = _summarize(rep)
    dest = ROOT / "docs/tasks/evidence/V09-02-engineering-regression-v08-vs-v09-r1.json"
    dest.write_text(json.dumps(out, indent=2))
    print(json.dumps({"written": str(dest), "P1_P3_ENGINEERING_REGRESSION": True}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())