# ruff: noqa: E501
"""Amended-reference Bell geometry with measured bundle OD (not in frozen manifest)."""

from __future__ import annotations

import math

from iec_bell_delaware_v1 import IecBellGeometry, derive_bundle_od_triangular


def derive_bell_geometry_measured(
    shell_id_m: float,
    tube_od_m: float,
    pitch_m: float,
    tube_count: int,
    baffle_count: int,
    baffle_spacing_m: float,
    *,
    baffle_cut: float = 0.25,
    bundle_od_m: float,
    shell_bundle_clearance_m: float,
    shell_baffle_clearance_m: float = 0.0048,
    tube_baffle_clearance_m: float = 0.0004,
    inlet_spacing_m: float | None = None,
    outlet_spacing_m: float | None = None,
) -> IecBellGeometry:
    """Bell geometry. ``shell_bundle_clearance_m`` is diametral Lbb.

    Gonçalves / TASK-166: Dotl = Ds - Lbb and Sm uses that diametral gap.
    A radial gap must not be stored in Lbb.
    """
    bundle_od = bundle_od_m
    lbb = shell_bundle_clearance_m
    if abs((shell_id_m - lbb) - bundle_od) > 1e-6:
        raise ValueError("Lbb must be the diametral gap Ds - Dotl")
    if bundle_od + lbb > shell_id_m + 1e-6 or lbb <= 0.0:
        raise ValueError("measured bundle exceeds shell — illegal geometry")
    l_bi = baffle_spacing_m if inlet_spacing_m is None else inlet_spacing_m
    l_bo = baffle_spacing_m if outlet_spacing_m is None else outlet_spacing_m
    d_ctl = shell_id_m - lbb - tube_od_m
    d_otl = shell_id_m - lbb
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
    sm = (baffle_spacing_m * (lbb + d_ctl) / effective_pitch) * (pitch_m - tube_od_m)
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
    if sm <= 0.0:
        raise ValueError("admitted central crossflow area Sm is not positive")
    _ = derive_bundle_od_triangular  # re-export anchor for lint
    return IecBellGeometry(
        shell_id_m=shell_id_m,
        bundle_od_m=bundle_od,
        tube_od_m=tube_od_m,
        tube_pitch_m=pitch_m,
        tube_count=tube_count,
        baffle_cut=baffle_cut,
        baffle_count=baffle_count,
        l_bi_m=l_bi,
        l_bc_m=baffle_spacing_m,
        l_bo_m=l_bo,
        shell_bundle_clearance_m=lbb,
        shell_baffle_clearance_m=shell_baffle_clearance_m,
        tube_baffle_clearance_m=tube_baffle_clearance_m,
        pure_crossflow_fraction=fc,
        shell_leakage_fraction=rs,
        leakage_area_ratio=rlm,
        bypass_area_ratio=fsbp,
        central_crossflow_tube_rows=ntcc,
        window_tube_rows=ntcw,
        total_crossflow_tube_rows=nc,
        central_crossflow_flow_area_m2=sm,
        window_flow_area_m2=sw,
        window_hydraulic_diameter_m=dw,
    )


__all__ = ("derive_bell_geometry_measured",)
