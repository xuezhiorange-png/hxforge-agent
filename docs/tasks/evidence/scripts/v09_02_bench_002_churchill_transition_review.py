#!/usr/bin/env python3
"""BENCH-002 transitional-flow engineering review (Churchill 1977 experimental path only)."""

from __future__ import annotations

import json
import math
import sys
from decimal import Decimal
from pathlib import Path

from hexagent.exchangers.shell_tube.tube_side.friction_pressure_drop import (
    LAMINAR_UPPER_RE,
    TURBULENT_LOWER_RE,
    classify_reynolds,
)
from prototypes.v07_general_rating_sizing_mvp.experimental_transitional_tube_hydraulic import (
    APPLICABILITY_STATUS,
    EXPERIMENTAL_TRANSITIONAL_TUBE_HYDRAULIC_SCOPE,
    FRICTION_CORRELATION_ID,
    FRICTION_FACTOR_CONVENTION,
    UNCERTAINTY_DISCLOSURE,
    churchill_1977_darcy_friction_factor,
)

REPO = Path(__file__).resolve().parents[4]


def _laminar_darcy(re: Decimal) -> Decimal:
    if re <= 0:
        raise ValueError("Re must be positive")
    return Decimal(64) / re


def _blausius_turbulent_darcy(re: Decimal) -> Decimal:
    ref = float(re)
    return Decimal(str(0.3164 * (ref**-0.25)))


def _independent_churchill_crosscheck(re: float, eps_d: float) -> float:
    term_inner = (7.0 / re) ** 0.9 + 0.27 * eps_d
    a = (-2.457 * math.log(term_inner)) ** 16
    b = (37530.0 / re) ** 16
    inner = (8.0 / re) ** 12 + (a + b) ** (-1.5)
    return 8.0 * (inner ** (1.0 / 12.0))


def main() -> int:
    out = REPO / "docs/tasks/evidence/V09-02-bench-002-churchill-transition-review-r1.json"
    rel_rough = Decimal("1.5e-5") / Decimal("0.01575")
    sample_res: list[dict[str, object]] = []
    for re in (Decimal("1900"), Decimal("2500"), Decimal("3500"), Decimal("3990")):
        f_d = churchill_1977_darcy_friction_factor(re, rel_rough)
        f_x = _independent_churchill_crosscheck(float(re), float(rel_rough))
        sample_res.append(
            {
                "reynolds": str(re),
                "relative_roughness": str(rel_rough),
                "darcy_friction_factor": str(f_d),
                "independent_crosscheck_darcy_f": repr(f_x),
                "relative_delta_vs_crosscheck": float(abs(f_d - Decimal(str(f_x))) / f_d),
                "regime_class": classify_reynolds(re),
            }
        )

    boundary_checks = {
        "laminar_upper_re": str(LAMINAR_UPPER_RE),
        "turbulent_lower_re": str(TURBULENT_LOWER_RE),
        "at_re_2000_laminar_64_over_re": str(_laminar_darcy(Decimal("2000"))),
        "at_re_4000_blausius_proxy_darcy_f": str(_blausius_turbulent_darcy(Decimal("4000"))),
        "transitional_band_blocked_by_task027_production": True,
    }

    payload = {
        "task_id": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "bench_id": "IEC-BENCH-002",
        "CHURCHILL_TRANSITIONAL_MODEL_REVIEW_READY": True,
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": False,
        "correlation_id": FRICTION_CORRELATION_ID,
        "friction_factor_convention": FRICTION_FACTOR_CONVENTION,
        "scope": EXPERIMENTAL_TRANSITIONAL_TUBE_HYDRAULIC_SCOPE,
        "applicability_status": APPLICABILITY_STATUS,
        "uncertainty_disclosure": UNCERTAINTY_DISCLOSURE,
        "implementation_module": (
            "prototypes/v07_general_rating_sizing_mvp/experimental_transitional_tube_hydraulic.py"
        ),
        "formal_task027_transitional_policy": "BLOCKED (no 64/Re production extrapolation)",
        "sample_evaluations": sample_res,
        "boundary_verification": boundary_checks,
        "formal_admission_proposal": {
            "status": "PROPOSAL_PENDING_OWNER_APPROVAL",
            "promote_to_production": False,
            "count_toward_a4_pass": False,
        },
    }
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    copy = Path("/opt/cursor/artifacts/v09_02_bench_002_churchill_transition_review.json")
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_text(out.read_text(encoding="utf-8"), encoding="utf-8")
    print(json.dumps({"written": str(out), "CHURCHILL_TRANSITIONAL_MODEL_REVIEW_READY": True}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
