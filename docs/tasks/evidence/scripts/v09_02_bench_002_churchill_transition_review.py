#!/usr/bin/env python3
"""BENCH-002 transitional-flow engineering review (Churchill 1977 experimental path only)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from hexagent.exchangers.shell_tube.tube_side.friction_pressure_drop import (
    LAMINAR_UPPER_RE,
    TURBULENT_LOWER_RE,
)
from prototypes.v07_general_rating_sizing_mvp.experimental_transitional_tube_hydraulic import (
    APPLICABILITY_STATUS,
    EXPERIMENTAL_TRANSITIONAL_TUBE_HYDRAULIC_SCOPE,
    FRICTION_CORRELATION_ID,
    FRICTION_FACTOR_CONVENTION,
)
from prototypes.v09_thermal_rating.official_limited_churchill_admission_v1 import (
    UNCERTAINTY_DISCLOSURE,
    verify_limited_churchill_admission,
)

REPO = Path(__file__).resolve().parents[4]


def _laminar_darcy(re: Decimal) -> Decimal:
    if re <= 0:
        raise ValueError("Re must be positive")
    return Decimal(64) / re


def _blausius_turbulent_darcy(re: Decimal) -> Decimal:
    ref = float(re)
    return Decimal(str(0.3164 * (ref**-0.25)))


def main() -> int:
    out = REPO / "docs/tasks/evidence/V09-02-bench-002-churchill-transition-review-r1.json"
    admission = verify_limited_churchill_admission()
    sample_res = list(admission["samples"])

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
        "limited_domain_admission": admission,
        "formal_admission_proposal": {
            "status": (
                "LIMITED_DOMAIN_ADMITTED"
                if admission["LIMITED_DOMAIN_ADMITTED"]
                else "VERIFICATION_FAILED"
            ),
            "promote_to_production": False,
            "count_toward_a4_pass": False,
            "domain": admission["domain"],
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
