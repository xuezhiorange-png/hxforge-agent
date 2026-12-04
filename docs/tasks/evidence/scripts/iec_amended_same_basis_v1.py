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
    """Smooth Colebrook friction plus one Task028 entrance loss on the reference area."""
    re = rho * v * d_i / mu
    ff = _colebrook_smooth_darcy(re)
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
        "dp_internals_pa": dp_f + dp_loc,
    }
