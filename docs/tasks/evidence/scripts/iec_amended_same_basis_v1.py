# ruff: noqa: E501
"""Same-basis helpers for the amended IEC reference. Not part of the frozen IEC manifest."""

from __future__ import annotations

import math
from typing import Any


def gnielinski_hi(
    v_t: float,
    d_i: float,
    *,
    rho: float,
    mu: float,
    k: float,
    pr: float,
    f_lead: float = 0.790,
) -> tuple[float, float, str]:
    re = rho * v_t * d_i / mu
    if re < 2300:
        return 3.66 * k / d_i, re, "IEC-LAMINAR-CONSTANT-3.66"
    if re > 1.0e6:
        return 0.0, re, "CORRELATION_RE_OUT_OF_RANGE"
    friction = (f_lead * math.log(re) - 1.64) ** -2
    nu = (
        (friction / 8.0)
        * (re - 1000.0)
        * pr
        / (1.0 + 12.7 * math.sqrt(friction / 8.0) * (pr ** (2.0 / 3.0) - 1.0))
    )
    return nu * k / d_i, re, "Gnielinski-Petukhov-2300-1e6"


# Engineering assumption for a missing return-bend table. Bound by test to the
# R27B mid-band tube_channel_head_k. Not K=4/6/8 and not a measured coefficient.
DISCLOSED_RETURN_K_PER_TURN = 0.55
DISCLOSED_RETURN_K_SOURCE = (
    "R27B_ASSUMPTION_LOSS_COEFFICIENT_SCENARIOS mid_band tube_channel_head_k; "
    "engineering assumption for a missing return-bend table. Not a measured "
    "return coefficient and not the rejected K=4/6/8 values."
)


def _independent_churchill_darcy(re: float, relative_roughness: float) -> float:
    term_inner = (7.0 / re) ** 0.9 + 0.27 * relative_roughness
    series_a = (-2.457 * math.log(term_inner)) ** 16
    series_b = (37530.0 / re) ** 16
    inner = (8.0 / re) ** 12 + (series_a + series_b) ** (-1.5)
    return 8.0 * (inner ** (1.0 / 12.0))


def _colebrook_smooth_darcy(re: float) -> float:
    if re <= 2300.0:
        return 64.0 / re
    friction = 0.02
    for _ in range(50):
        inv_sqrt = -2.0 * math.log10(2.51 / (re * math.sqrt(friction)))
        updated = 1.0 / inv_sqrt**2
        if abs(updated - friction) < 1e-14:
            return updated
        friction = updated
    return friction


def tube_dp_internals_same_basis(
    v: float,
    d_i: float,
    length_per_pass_m: float,
    n_passes: int,
    k_local: float,
    k_src: str,
    *,
    rho: float,
    mu: float,
    reference_area_m2: float,
    mass_flow_kg_s: float,
) -> dict[str, Any]:
    """Friction plus one Task028 entrance loss on the reference area.

    The open transitional interval uses an independent Churchill 1977 evaluation
    at the smooth-wall relative roughness. Laminar and turbulent points stay on
    smooth Colebrook. The entrance loss is not a return loss.
    """
    re = rho * v * d_i / mu
    if 2000.0 < re < 4000.0:
        ff = _independent_churchill_darcy(re, 0.0)
        friction_model = "CHURCHILL_1977_DARCY_SMOOTH_TRANSITION"
    else:
        ff = _colebrook_smooth_darcy(re)
        friction_model = "COLEBROOK_SMOOTH"
    l_total = length_per_pass_m * n_passes
    dp_f = ff * (l_total / d_i) * 0.5 * rho * v**2
    v_ref = mass_flow_kg_s / (rho * reference_area_m2)
    dp_loc = k_local * 0.5 * rho * v_ref**2
    return {
        "re_tube": re,
        "length_serpentine_m": l_total,
        "length_per_pass_m": length_per_pass_m,
        "dp_friction_pa": dp_f,
        "dp_local_pa": dp_loc,
        "k_local": k_local,
        "k_local_source": k_src,
        "friction_model": friction_model,
        "relative_roughness": 0.0 if friction_model.startswith("CHURCHILL") else None,
        "dp_internals_pa": dp_f + dp_loc,
    }
