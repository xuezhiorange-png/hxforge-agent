# ruff: noqa: E501, E402, I001, F401
"""
Independent Bell–Delaware (Gonçalves / Jamil et al. Task-166 public tables).
Does not import hexagent — float re-implementation for IEC reference only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

_A_30 = (
    (1.400, -0.667, 1.450, 0.519),
    (1.360, -0.657, 1.450, 0.519),
    (0.593, -0.477, 1.450, 0.519),
    (0.321, -0.388, 1.450, 0.519),
    (0.321, -0.388, 1.450, 0.519),
)
_B_30 = (
    (48.000, -1.000, 7.00, 0.500),
    (45.100, -0.973, 7.00, 0.500),
    (4.570, -0.476, 7.00, 0.500),
    (0.486, -0.152, 7.00, 0.500),
    (0.372, -0.123, 7.00, 0.500),
)

_RE_ROWS = ((0, 10), (10, 100), (100, 1000), (1000, 10000), (10000, 100000))


def _re_row(re: float) -> int:
    for i, (lo, hi) in enumerate(_RE_ROWS):
        if lo <= re < hi or (i == len(_RE_ROWS) - 1 and re >= hi):
            return i
    return len(_RE_ROWS) - 1


@dataclass(frozen=True)
class IecBellGeometry:
    shell_id_m: float
    bundle_od_m: float
    tube_od_m: float
    tube_pitch_m: float
    tube_count: int
    baffle_cut: float
    baffle_count: int
    l_bi_m: float
    l_bc_m: float
    l_bo_m: float
    shell_bundle_clearance_m: float
    shell_baffle_clearance_m: float
    tube_baffle_clearance_m: float
    layout_angle: str = "LAYOUT_30_DEG"
    pure_crossflow_fraction: float = 0.0
    shell_leakage_fraction: float = 0.0
    leakage_area_ratio: float = 0.0
    bypass_area_ratio: float = 0.0
    central_crossflow_tube_rows: float = 0.0
    window_tube_rows: float = 0.0
    total_crossflow_tube_rows: float = 0.0
    central_crossflow_flow_area_m2: float = 0.0
    window_flow_area_m2: float = 0.0
    window_hydraulic_diameter_m: float = 0.0


def derive_bundle_od_triangular(
    shell_id: float, pitch: float, tube_od: float, n_tubes: int
) -> float:
    """TEMA triangular bundle OD (square-pitch equivalent factor 0.907)."""
    _ = shell_id
    return pitch * (math.sqrt(max(n_tubes, 1) / 0.907) - 1.0) + tube_od


def derive_bell_geometry(
    shell_id_m: float,
    tube_od_m: float,
    pitch_m: float,
    tube_count: int,
    baffle_count: int,
    baffle_spacing_m: float,
    baffle_cut: float = 0.25,
    shell_bundle_clearance_m: float | None = None,
    shell_baffle_clearance_m: float = 0.0048,
    tube_baffle_clearance_m: float = 0.0004,
    bundle_od_m: float | None = None,
) -> IecBellGeometry:
    bundle_od = (
        bundle_od_m
        if bundle_od_m is not None
        else derive_bundle_od_triangular(shell_id_m, pitch_m, tube_od_m, tube_count)
    )
    if shell_bundle_clearance_m is None:
        shell_bundle_clearance_m = max((shell_id_m - bundle_od) / 2.0, tube_od_m * 0.05)
    if bundle_od + 2.0 * shell_bundle_clearance_m > shell_id_m + 1e-9:
        raise ValueError("bundle exceeds shell — illegal geometry")
    d_ctl = shell_id_m - shell_bundle_clearance_m - tube_od_m
    d_otl = shell_id_m - shell_bundle_clearance_m
    two = 2.0
    theta_ds = two * math.acos(1.0 - two * baffle_cut)
    arg_ctl = min(1.0, max(-1.0, (shell_id_m / max(d_ctl, 1e-9)) * (1.0 - two * baffle_cut)))
    theta_ctl = two * math.acos(arg_ctl)
    lpp = 0.866 * pitch_m
    effective_pitch = pitch_m
    ntcc = shell_id_m / lpp * (1.0 - two * baffle_cut)
    ntcw = 0.8 / lpp * (shell_id_m * baffle_cut - (shell_id_m - d_ctl) / 2.0)
    nc = (ntcc + ntcw) * (baffle_count + 1)
    fw = (theta_ctl - math.sin(theta_ctl)) / (two * math.pi)
    fc = 1.0 - two * fw
    sm = (baffle_spacing_m * (shell_bundle_clearance_m + d_ctl) / effective_pitch) * (
        pitch_m - tube_od_m
    )
    ntw = tube_count * fw
    swg = (math.pi / 4.0) * shell_id_m**2 * ((theta_ds - math.sin(theta_ds)) / (two * math.pi))
    swt = ntw * math.pi / 4.0 * tube_od_m**2
    sw = swg - swt
    ssb = math.pi * shell_id_m * shell_baffle_clearance_m / 2.0 * (1.0 - theta_ds / (two * math.pi))
    stb = (
        tube_count
        * (1.0 - fw)
        * math.pi
        / 4.0
        * ((tube_od_m + tube_baffle_clearance_m) ** 2 - tube_od_m**2)
    )
    sb = baffle_spacing_m * (shell_id_m - d_otl)
    rs = ssb / (ssb + stb) if (ssb + stb) > 0 else 0.0
    rlm = (ssb + stb) / sm if sm > 0 else 0.0
    fsbp = sb / sm if sm > 0 else 0.0
    dw_den = math.pi * tube_od_m * ntw + math.pi * shell_id_m * theta_ds / (two * math.pi)
    dw = 4.0 * sw / dw_den if dw_den > 0 else 0.0
    a_central = baffle_spacing_m * (d_ctl - tube_od_m) * (pitch_m - tube_od_m) / pitch_m
    if a_central <= 0:
        a_central = sw / max(baffle_count, 1)
    return IecBellGeometry(
        shell_id_m=shell_id_m,
        bundle_od_m=bundle_od,
        tube_od_m=tube_od_m,
        tube_pitch_m=pitch_m,
        tube_count=tube_count,
        baffle_cut=baffle_cut,
        baffle_count=baffle_count,
        l_bi_m=baffle_spacing_m,
        l_bc_m=baffle_spacing_m,
        l_bo_m=baffle_spacing_m,
        shell_bundle_clearance_m=shell_bundle_clearance_m,
        shell_baffle_clearance_m=shell_baffle_clearance_m,
        tube_baffle_clearance_m=tube_baffle_clearance_m,
        pure_crossflow_fraction=fc,
        shell_leakage_fraction=rs,
        leakage_area_ratio=rlm,
        bypass_area_ratio=fsbp,
        central_crossflow_tube_rows=ntcc,
        window_tube_rows=ntcw,
        total_crossflow_tube_rows=nc,
        central_crossflow_flow_area_m2=a_central,
        window_flow_area_m2=sw,
        window_hydraulic_diameter_m=dw,
    )


def ideal_shell_htc(re: float, pr: float, g_s: float, cp: float, pitch_ratio: float) -> float:
    idx = _re_row(re)
    a1, a2, a3, a4 = _A_30[idx]
    exp_a = a3 / (1.0 + 0.14 * re**a4)
    ji = a1 * (1.33 / pitch_ratio) ** exp_a * re**a2
    return ji * cp * g_s * pr ** (-2.0 / 3.0)


def corrected_shell_htc(
    geom: IecBellGeometry, re: float, pr: float, g_s: float, cp: float
) -> dict[str, Any]:
    pitch_ratio = geom.tube_pitch_m / geom.tube_od_m
    h_ideal = ideal_shell_htc(re, pr, g_s, cp, pitch_ratio)
    jc = 0.55 + 0.72 * geom.pure_crossflow_fraction
    jl = 0.44 * (1.0 - geom.shell_leakage_fraction) + (
        1.0 - 0.44 * (1.0 - geom.shell_leakage_fraction)
    ) * math.exp(-2.2 * geom.leakage_area_ratio)
    c_bh = 1.35 if re <= 100 else 1.25
    jb = math.exp(-c_bh * geom.bypass_area_ratio)
    n1 = 0.6 if re >= 100 else 1.0 / 3.0
    if abs(geom.l_bi_m - geom.l_bc_m) < 1e-9 and abs(geom.l_bo_m - geom.l_bc_m) < 1e-9:
        js = 1.0
    else:
        den = geom.baffle_count - 1 + geom.l_bi_m / geom.l_bc_m + geom.l_bo_m / geom.l_bc_m
        num = (
            geom.baffle_count
            - 1
            + (geom.l_bi_m / geom.l_bc_m) ** (1.0 - n1)
            + (geom.l_bo_m / geom.l_bc_m) ** (1.0 - n1)
        )
        js = num / den if den > 0 else 1.0
    jr1 = (
        10.0 / geom.central_crossflow_tube_rows**0.18
        if geom.central_crossflow_tube_rows > 0
        else 1.0
    )
    if re <= 20:
        jr = jr1
    elif re <= 100:
        jr = jr1 + (20.0 - re) / 80.0 * (jr1 - 1.0)
    else:
        jr = 1.0
    ho = h_ideal * jc * jl * jb * js * jr
    return {
        "h_ideal_w_m2_k": h_ideal,
        "ho_w_m2_k": ho,
        "j_c": jc,
        "j_l": jl,
        "j_b": jb,
        "j_s": js,
        "j_r": jr,
        "parameter_row": f"LAYOUT_30_DEG:{_RE_ROWS[_re_row(re)][1]}",
    }


def shell_pressure_drop(
    geom: IecBellGeometry, re: float, g_s: float, rho: float, mu: float
) -> dict[str, float]:
    idx = _re_row(re)
    b1, b2, b3, b4 = _B_30[idx]
    pitch_ratio = geom.tube_pitch_m / geom.tube_od_m
    exp_b = b3 / (1.0 + 0.14 * re**b4)
    f_ideal = b1 * (1.33 / pitch_ratio) ** exp_b * re**b2
    dp_ideal = 2.0 * f_ideal * geom.central_crossflow_tube_rows * g_s**2 / rho
    c_bp = 4.5 if re <= 100 else 3.7
    rb = math.exp(-c_bp * geom.bypass_area_ratio)
    exp_p = -0.15 * (1.0 + geom.shell_leakage_fraction) + 0.8
    rl = math.exp(-1.33 * (1.0 + geom.shell_leakage_fraction) * geom.leakage_area_ratio**exp_p)
    n_spacing = 1.0 if re < 100 else 0.2
    rs = (geom.l_bc_m / geom.l_bo_m) ** (2.0 - n_spacing) + (geom.l_bc_m / geom.l_bi_m) ** (
        2.0 - n_spacing
    )
    dp_cross = dp_ideal * max(geom.baffle_count - 1, 0) * rb * rl
    a_prod = geom.central_crossflow_flow_area_m2 * geom.window_flow_area_m2
    g_w = g_s if a_prod <= 0 else (g_s * geom.central_crossflow_flow_area_m2) / math.sqrt(a_prod)
    if re < 100:
        dp_window = (
            geom.baffle_count
            * rl
            * (
                26.0
                * g_w
                * mu
                / rho
                * geom.window_tube_rows
                * (geom.tube_pitch_m - geom.tube_od_m + geom.l_bc_m)
                / max(geom.window_hydraulic_diameter_m, 1e-6) ** 2
                + 2.0 * g_w**2 / rho
            )
        )
    else:
        dp_window = (
            geom.baffle_count * rl * (2.0 + 0.6 * geom.window_tube_rows) * g_w**2 / (2.0 * rho)
        )
    end_base = (
        dp_ideal * (1.0 + geom.window_tube_rows / max(geom.central_crossflow_tube_rows, 1e-6)) * rb
    )
    dp_entrance = end_base * (geom.l_bc_m / geom.l_bi_m) ** (2.0 - n_spacing)
    dp_exit = end_base * (geom.l_bc_m / geom.l_bo_m) ** (2.0 - n_spacing)
    dp_end = dp_entrance + dp_exit
    dp_total = dp_cross + dp_window + dp_end
    return {
        "dp_ideal_crossflow_pa": dp_ideal,
        "dp_crossflow_pa": dp_cross,
        "dp_window_pa": dp_window,
        "dp_end_zone_pa": dp_end,
        "dp_entrance_zone_pa": dp_entrance,
        "dp_exit_zone_pa": dp_exit,
        "dp_total_internals_pa": dp_total,
        "r_l": rl,
        "r_b": rb,
        "r_s": rs,
    }
