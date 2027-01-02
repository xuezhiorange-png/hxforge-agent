"""Limited admission of the existing Churchill 1977 Darcy friction factor.

The formula is not reimplemented for production use. This module calls
``churchill_1977_darcy_friction_factor`` and checks it against a separate
evaluation of the same published expression. Admission is only the open
interval 2000 < Re < 4000, single-phase ordinary water, and a circular tube.
Task027 laminar and turbulent correlations are unchanged.
"""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

from hexagent.exchangers.shell_tube.tube_side.friction_pressure_drop import (
    LAMINAR_UPPER_RE,
    TURBULENT_LOWER_RE,
    classify_reynolds,
    compute_pressure_drop,
)
from prototypes.v07_general_rating_sizing_mvp.experimental_transitional_tube_hydraulic import (
    FRICTION_CORRELATION_ID,
    FRICTION_FACTOR_CONVENTION,
    churchill_1977_darcy_friction_factor,
)

CORRELATION_ID = FRICTION_CORRELATION_ID
FRICTION_CONVENTION = FRICTION_FACTOR_CONVENTION
WATER_FLUIDS = frozenset({"PURE_ORDINARY_WATER", "WATER", "Water"})
# IEC-BENCH-002 Task027 roughness authority resolves to a smooth wall.
BENCH_002_RELATIVE_ROUGHNESS = Decimal("0")
# Task027 accepts this absolute roughness as a positive in-envelope example.
# It is a formula check point, not the bench roughness.
FORMULA_CHECK_ABSOLUTE_ROUGHNESS_M = Decimal("0.000045")
FORMULA_CHECK_DIAMETER_M = Decimal("0.01575")
CROSSCHECK_RELATIVE_LIMIT = Decimal("1e-6")
ENTRANCE_K = Decimal("0.5")
ENTRANCE_REFERENCE_AREA_M2 = Decimal("0.007854")
ENTRANCE_K_SOURCE = "TASK028-ENTRANCE-K0.5"
UNCERTAINTY_DISCLOSURE = (
    "Churchill 1977 Darcy friction factor is admitted only for single-phase ordinary water "
    "in a circular tube while 2000 < Re < 4000. IEC-BENCH-002 uses the Task027 smooth "
    "roughness authority, relative roughness 0. An independent evaluation of the same "
    "published expression is the numerical cross-check. The admission does not extend any "
    "other correlation, and it is not a measured-equipment friction factor."
)


def independent_churchill_darcy(reynolds: float, relative_roughness: float) -> float:
    """Separate evaluation of Churchill 1977. Not the production implementation."""
    term_inner = (7.0 / reynolds) ** 0.9 + 0.27 * relative_roughness
    series_a = (-2.457 * math.log(term_inner)) ** 16
    series_b = (37530.0 / reynolds) ** 16
    inner = (8.0 / reynolds) ** 12 + (series_a + series_b) ** (-1.5)
    return 8.0 * (inner ** (1.0 / 12.0))


def verify_limited_churchill_admission() -> dict[str, Any]:
    rough = FORMULA_CHECK_ABSOLUTE_ROUGHNESS_M / FORMULA_CHECK_DIAMETER_M
    samples = (
        (Decimal("2175.0836"), BENCH_002_RELATIVE_ROUGHNESS),
        (Decimal("2500"), BENCH_002_RELATIVE_ROUGHNESS),
        (Decimal("3500"), BENCH_002_RELATIVE_ROUGHNESS),
        (Decimal("2500"), rough),
    )
    rows: list[dict[str, str]] = []
    max_delta = Decimal(0)
    for reynolds, relative in samples:
        produced = churchill_1977_darcy_friction_factor(reynolds, relative)
        independent = Decimal(str(independent_churchill_darcy(float(reynolds), float(relative))))
        delta = abs(produced - independent) / produced
        max_delta = max(max_delta, delta)
        rows.append(
            {
                "reynolds": str(reynolds),
                "relative_roughness": str(relative),
                "production_darcy_f": str(produced),
                "independent_darcy_f": str(independent),
                "relative_delta": str(delta),
                "regime": classify_reynolds(reynolds),
            }
        )
    boundaries_hold = (
        classify_reynolds(LAMINAR_UPPER_RE) == "laminar"
        and classify_reynolds(TURBULENT_LOWER_RE) == "turbulent"
        and classify_reynolds(LAMINAR_UPPER_RE + Decimal("1")) == "gap"
        and classify_reynolds(TURBULENT_LOWER_RE - Decimal("1")) == "gap"
    )
    admitted = max_delta <= CROSSCHECK_RELATIVE_LIMIT and boundaries_hold
    return {
        "correlation_id": CORRELATION_ID,
        "friction_factor_convention": FRICTION_CONVENTION,
        "domain": "single-phase ordinary water, circular tube, 2000 < Re < 4000",
        "bench_002_relative_roughness": str(BENCH_002_RELATIVE_ROUGHNESS),
        "roughness_basis": "TASK027 smooth roughness authority on IEC-BENCH-002",
        "switch_boundaries": {
            "laminar_upper_re_inclusive": str(LAMINAR_UPPER_RE),
            "turbulent_lower_re_inclusive": str(TURBULENT_LOWER_RE),
            "admitted_interval": "open",
        },
        "samples": rows,
        "max_relative_delta": str(max_delta),
        "crosscheck_limit": str(CROSSCHECK_RELATIVE_LIMIT),
        "boundaries_hold": boundaries_hold,
        "LIMITED_DOMAIN_ADMITTED": admitted,
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": False,
        "uncertainty_disclosure": UNCERTAINTY_DISCLOSURE,
    }


def transitional_tube_internals_pa(
    *,
    fluid: str,
    reynolds: Decimal,
    relative_roughness: Decimal,
    hydraulic_diameter_m: Decimal,
    tube_inside_diameter_m: Decimal,
    friction_length_m: Decimal,
    density_kg_m3: Decimal,
    bulk_velocity_m_s: Decimal,
    mass_flow_kg_s: Decimal,
) -> dict[str, Any] | None:
    """Admitted transitional internals: Churchill friction plus one entrance loss."""
    verification = verify_limited_churchill_admission()
    if not verification["LIMITED_DOMAIN_ADMITTED"]:
        return None
    if fluid not in WATER_FLUIDS:
        return None
    if classify_reynolds(reynolds) != "gap":
        return None
    if relative_roughness < 0 or relative_roughness > Decimal("0.05"):
        return None
    if abs(hydraulic_diameter_m - tube_inside_diameter_m) > Decimal("0.000000001"):
        return None
    darcy_f = churchill_1977_darcy_friction_factor(reynolds, relative_roughness)
    friction_dp = compute_pressure_drop(
        darcy_friction_factor=darcy_f,
        friction_length_m=friction_length_m,
        hydraulic_diameter_m=hydraulic_diameter_m,
        density_kg_m3=density_kg_m3,
        bulk_velocity_m_s=bulk_velocity_m_s,
    )
    reference_velocity = mass_flow_kg_s / (density_kg_m3 * ENTRANCE_REFERENCE_AREA_M2)
    local_dp = ENTRANCE_K * Decimal("0.5") * density_kg_m3 * reference_velocity**2
    return {
        "darcy_friction_factor": darcy_f,
        "dp_friction_pa": friction_dp,
        "dp_local_pa": local_dp,
        "dp_internals_pa": friction_dp + local_dp,
        "k_local": ENTRANCE_K,
        "k_local_source": ENTRANCE_K_SOURCE,
        "relative_roughness": relative_roughness,
        "uncertainty_disclosure": UNCERTAINTY_DISCLOSURE,
        "count_as_task027_authority": False,
    }
