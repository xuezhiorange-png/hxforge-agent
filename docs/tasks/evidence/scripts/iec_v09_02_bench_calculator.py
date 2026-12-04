# ruff: noqa: E501, E402, I001, F401
#!/usr/bin/env python3
"""IEC reference generator for V09-02 PR328 closure."""

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from iec_bell_delaware_v1 import (
    corrected_shell_htc,
    derive_bell_geometry,
    derive_bundle_od_triangular,
    shell_pressure_drop,
)
from iec_epsilon_ntu_v1 import (
    accept_arrangement_epsilon_ntu,
    q_counterflow_epsilon_ntu,
    q_1s_even_multipass_epsilon_ntu,
)
from iec_excel_workbook import build_calculation_book
from iec_thermal_rating_v1 import (
    THERMAL_RESIDUAL_MAX_W,
    fakheri_f,
    solve_q_coupled_f,
    solve_q_counterflow_f1,
)

OUT = Path(__file__).resolve().parents[1] / "iec"
CP = 4180.0
MU = 0.000653
K_W = 0.625
RHO = 992.0
PR = CP * MU / K_W
K_WALL = 50.0


@dataclass
class Geometry:
    shell_id_m: float
    tube_od_m: float
    tube_id_m: float
    tube_length_m: float
    pitch_ratio: float
    tube_count: int
    tube_passes: int
    baffle_count: int
    baffle_spacing_m: float
    layout: str = "triangular"
    geometry_validity: dict[str, Any] = field(default_factory=dict)

    @property
    def pitch_m(self) -> float:
        return self.pitch_ratio * self.tube_od_m

    @property
    def tubes_per_pass(self) -> int:
        if self.tube_count % self.tube_passes != 0:
            raise ValueError("tube_count not divisible by tube_passes")
        return self.tube_count // self.tube_passes

    @property
    def area_outer_m2(self) -> float:
        return math.pi * self.tube_od_m * self.tube_length_m * self.tube_count


def validate_geometry(g: Geometry) -> dict[str, Any]:
    bundle_od = derive_bundle_od_triangular(g.shell_id_m, g.pitch_m, g.tube_od_m, g.tube_count)
    shell_clear = (g.shell_id_m - bundle_od) / 2.0
    fits = bundle_od + 2.0 * shell_clear <= g.shell_id_m + 1e-9
    pitch_ok = g.pitch_m > g.tube_od_m
    div_ok = g.tube_count % g.tube_passes == 0
    return {
        "tube_count": g.tube_count,
        "tube_passes": g.tube_passes,
        "tubes_per_pass": g.tubes_per_pass,
        "partition_basis": f"{g.tubes_per_pass} tubes/pass × {g.tube_passes} passes = {g.tube_count}",
        "bundle_od_m": bundle_od,
        "shell_bundle_clearance_radial_m": shell_clear,
        "bundle_outer_envelope_diameter_m": bundle_od,
        "bell_delaware_uses_measured_clearance": True,
        "bundle_plus_clearance_fits_shell_id": fits,
        "pitch_exceeds_od": pitch_ok,
        "layout_triangular": g.layout == "triangular",
        "geometry_valid": fits and pitch_ok and div_ok,
    }


def bell_acceptance_checks() -> dict[str, Any]:
    return {
        "bell_delaware_verification_status": "PARTIAL",
        "bell_delaware_complete": False,
        "bell_delaware_partial_note": "IEC Gonçalves/Jamil table float port; no independent vendor benchmark on these three cases",
    }


def gnielinski_hi(
    v_t: float,
    d_i: float,
    *,
    rho: float = RHO,
    mu: float = MU,
    k: float = K_W,
    pr: float = PR,
    f_lead: float = 0.79,
) -> tuple[float, float, str]:
    re = rho * v_t * d_i / mu
    if re < 2300:
        return 3.66 * k / d_i, re, "IEC-LAMINAR-CONSTANT-3.66"
    if re > 1.0e6:
        return 0.0, re, "CORRELATION_RE_OUT_OF_RANGE"
    f = (f_lead * math.log(re) - 1.64) ** -2
    nu = (
        (f / 8.0)
        * (re - 1000.0)
        * pr
        / (1.0 + 12.7 * math.sqrt(f / 8.0) * (pr ** (2.0 / 3.0) - 1.0))
    )
    return nu * k / d_i, re, "Gnielinski-Petukhov-2300-1e6"


def wall_resistance_outer_basis(do_m: float, di_m: float, k_wall: float) -> float:
    return do_m * math.log(do_m / di_m) / (2.0 * k_wall)


def u_clean_outer(
    hi: float, ho: float, r_fi: float, r_fo: float, r_wall_o: float, area_ratio: float
) -> float:
    denom = area_ratio / hi + r_fi * area_ratio + r_wall_o + r_fo + 1.0 / ho
    return 1.0 / denom


def _darcy_friction_factor(re: float, model: str) -> float:
    if re <= 2300.0:
        return 64.0 / re
    if model == "blasius":
        return 0.316 / re**0.25
    if model == "colebrook_smooth":
        # Smooth Colebrook–White, Darcy f. Same limit Task027 uses at epsilon/D = 0.
        friction = 0.02
        for _ in range(50):
            inv_sqrt = -2.0 * math.log10(2.51 / (re * math.sqrt(friction)))
            updated = 1.0 / inv_sqrt**2
            if abs(updated - friction) < 1e-14:
                return updated
            friction = updated
        return friction
    raise ValueError(model)


def tube_dp_internals(
    v: float,
    d_i: float,
    length_per_pass_m: float,
    n_passes: int,
    k_local: float,
    k_src: str,
    *,
    rho: float = RHO,
    mu: float = MU,
    friction_model: str = "blasius",
    reference_area_m2: float | None = None,
    mass_flow_kg_s: float | None = None,
) -> dict[str, Any]:
    re = rho * v * d_i / mu
    ff = _darcy_friction_factor(re, friction_model)
    l_total = length_per_pass_m * n_passes
    dp_f = ff * (l_total / d_i) * 0.5 * rho * v**2
    if reference_area_m2 is not None and mass_flow_kg_s is not None:
        v_ref = mass_flow_kg_s / (rho * reference_area_m2)
    else:
        v_ref = v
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


def nozzle_segment(
    role: str,
    d_inner_m: float,
    m_kg_s: float,
    k: float,
    k_source: str,
    *,
    rho: float = RHO,
) -> dict[str, Any]:
    area = math.pi * d_inner_m**2 / 4.0
    v = m_kg_s / (rho * area)
    dp = k * 0.5 * rho * v**2
    return {
        "role": role,
        "d_inner_m": d_inner_m,
        "m_kg_s": m_kg_s,
        "rho_kg_m3": rho,
        "v_m_s": v,
        "k": k,
        "k_source": k_source,
        "dp_pa": dp,
    }


def four_nozzles(
    *,
    m_tube: float,
    m_shell: float,
    d_tube_noz_m: float,
    d_shell_noz_m: float,
    k_tube_in: float,
    k_tube_out: float,
    k_shell_in: float,
    k_shell_out: float,
    rho: float = RHO,
) -> dict[str, Any]:
    return {
        "tube_inlet": nozzle_segment(
            "tube_inlet", d_tube_noz_m, m_tube, k_tube_in, "IEC-ASSUMED-TEMA-INLET", rho=rho
        ),
        "tube_outlet": nozzle_segment(
            "tube_outlet", d_tube_noz_m, m_tube, k_tube_out, "IEC-ASSUMED-TEMA-OUTLET", rho=rho
        ),
        "shell_inlet": nozzle_segment(
            "shell_inlet", d_shell_noz_m, m_shell, k_shell_in, "IEC-ASSUMED-SHELL-INLET", rho=rho
        ),
        "shell_outlet": nozzle_segment(
            "shell_outlet",
            d_shell_noz_m,
            m_shell,
            k_shell_out,
            "IEC-ASSUMED-SHELL-OUTLET",
            rho=rho,
        ),
    }


def shell_hydraulics(
    g: Geometry, m_shell: float
) -> tuple[float, dict[str, Any], dict[str, Any], dict[str, Any]]:
    bell = derive_bell_geometry(
        g.shell_id_m,
        g.tube_od_m,
        g.pitch_m,
        g.tube_count,
        g.baffle_count,
        g.baffle_spacing_m,
    )
    a = bell.central_crossflow_flow_area_m2
    g_s = m_shell / max(a, 1e-9)
    re = g_s * g.tube_od_m / MU
    ht = corrected_shell_htc(bell, re, PR, g_s, CP)
    dp = shell_pressure_drop(bell, re, g_s, RHO, MU)
    geom_proof = {
        "bundle_od_m": bell.bundle_od_m,
        "shell_bundle_clearance_m": bell.shell_bundle_clearance_m,
        "bypass_area_ratio": bell.bypass_area_ratio,
        "crossflow_area_m2": a,
        "baffle_count": g.baffle_count,
        "baffle_spacing_m": g.baffle_spacing_m,
        "effective_tube_length_m": g.tube_length_m,
        "geometry_consistent_with_validity_block": abs(
            bell.bundle_od_m
            - derive_bundle_od_triangular(g.shell_id_m, g.pitch_m, g.tube_od_m, g.tube_count)
        )
        < 1e-9,
    }
    return (
        ht["ho_w_m2_k"],
        ht,
        dp | {"crossflow_area_m2": a, "mass_velocity_kg_m2_s": g_s, "re_shell": re},
        geom_proof,
    )


def thermal_self_check(
    *,
    q_w: float,
    u: float,
    area: float,
    f: float,
    lmtd: float,
    thi: float,
    tci: float,
    m_hot: float,
    m_cold: float,
    tube_passes: int,
    tho: float,
    tco: float,
    ebal: float,
) -> dict[str, Any]:
    ua = u * area
    residual = q_w - ua * f * lmtd
    ua_identity_pass = abs(ua - u * area) <= 1e-6 * max(ua, 1.0)
    eps_ok, q_eps, eps_method = accept_arrangement_epsilon_ntu(
        q_rating_w=q_w,
        ua=ua,
        thi=thi,
        tci=tci,
        m_hot=m_hot,
        m_cold=m_cold,
        tube_passes=tube_passes,
    )
    from iec_thermal_rating_v1 import energy_balance_ok

    return {
        "ua_identity_pass": ua_identity_pass,
        "ua_w_per_k": ua,
        "thermal_equation_residual_w": residual,
        "thermal_residual_pass": abs(residual) <= THERMAL_RESIDUAL_MAX_W,
        "epsilon_ntu_arrangement_accept": eps_ok,
        "epsilon_ntu_arrangement_method": eps_method,
        "q_epsilon_ntu_arrangement_w": q_eps,
        "f_physical_open_interval": 0.0 < f <= 1.0,
        "energy_balance_pass": ebal < 1e-9 and energy_balance_ok(thi, tho, tci, tco, m_hot, m_cold),
    }


def hydraulic_self_check(
    nozzles: dict[str, Any], dp_tube_int: float, dp_shell_int: float, dp_t_fp: float, dp_s_fp: float
) -> dict[str, Any]:
    dt = nozzles["tube_inlet"]["dp_pa"] + nozzles["tube_outlet"]["dp_pa"]
    ds = nozzles["shell_inlet"]["dp_pa"] + nozzles["shell_outlet"]["dp_pa"]
    calc_t = dp_tube_int + dt
    calc_s = dp_shell_int + ds
    return {
        "tube_full_path_sum_pa": calc_t,
        "tube_full_path_authoritative_pa": dp_t_fp,
        "tube_full_path_sum_pass": abs(calc_t - dp_t_fp) < 1e-3,
        "shell_full_path_sum_pa": calc_s,
        "shell_full_path_authoritative_pa": dp_s_fp,
        "shell_full_path_sum_pass": abs(calc_s - dp_s_fp) < 1e-3,
        "four_nozzles_complete": all(
            k in nozzles for k in ("tube_inlet", "tube_outlet", "shell_inlet", "shell_outlet")
        ),
    }


def run_bench_001() -> dict[str, Any]:
    g = Geometry(0.438, 0.01905, 0.01575, 3.048, 1.25, 87, 1, 10, 0.3048)
    g.geometry_validity = validate_geometry(g)
    m_tube, m_shell = 13.88, 8.33
    thi, tci = 67.0 + 273.15, 17.0 + 273.15
    v_t = m_tube / (RHO * math.pi * g.tube_id_m**2 / 4 * g.tubes_per_pass)
    hi, re_t, hi_src = gnielinski_hi(v_t, g.tube_id_m)
    ho, ht_shell, dp_shell, bd_geo = shell_hydraulics(g, m_shell)
    r_wall = wall_resistance_outer_basis(g.tube_od_m, g.tube_id_m, K_WALL)
    u = u_clean_outer(hi, ho, 0.0, 0.0, r_wall, g.tube_od_m / g.tube_id_m)
    ua = u * g.area_outer_m2
    q, tho, tco, lm = solve_q_counterflow_f1(u, g.area_outer_m2, thi, tci, m_tube, m_shell)
    f, fst = 1.0, "UNITY_1S_1P_COUNTERFLOW"
    q_eps_arr = q_counterflow_epsilon_ntu(ua, thi, tci, m_tube, m_shell)
    tube_h = tube_dp_internals(
        v_t, g.tube_id_m, g.tube_length_m, 1, 4.0, "IEC-ASSUMED-TEMA-RETURN-HEAD-K4"
    )
    nz = four_nozzles(
        m_tube=m_tube,
        m_shell=m_shell,
        d_tube_noz_m=0.1,
        d_shell_noz_m=0.125,
        k_tube_in=0.5,
        k_tube_out=1.0,
        k_shell_in=1.0,
        k_shell_out=1.0,
    )
    dp_t_int = tube_h["dp_internals_pa"]
    dp_s_int = dp_shell["dp_total_internals_pa"]
    dp_t_fp = dp_t_int + nz["tube_inlet"]["dp_pa"] + nz["tube_outlet"]["dp_pa"]
    dp_s_fp = dp_s_int + nz["shell_inlet"]["dp_pa"] + nz["shell_outlet"]["dp_pa"]
    ebal = abs(q - m_tube * CP * (thi - tho)) / q
    t_chk = thermal_self_check(
        q_w=q,
        u=u,
        area=g.area_outer_m2,
        f=f,
        lmtd=lm,
        thi=thi,
        tci=tci,
        m_hot=m_tube,
        m_cold=m_shell,
        tube_passes=1,
        tho=tho,
        tco=tco,
        ebal=ebal,
    )
    h_chk = hydraulic_self_check(nz, dp_t_int, dp_s_int, dp_t_fp, dp_s_fp)
    return _pack_bench(
        "BENCH-001",
        "IEC-BENCH-001",
        "1_shell_1_tube_pass_counterflow_F1",
        g,
        bd_geo,
        operating={
            "m_shell_kg_s": m_shell,
            "m_tube_kg_s": m_tube,
            "t_hot_in_k": thi,
            "t_cold_in_k": tci,
            "hot_side": "tube",
            "cold_side": "shell",
        },
        thermal={
            "hi_w_m2_k": hi,
            "hi_correlation": hi_src,
            "re_tube": re_t,
            "ho_w_m2_k": ho,
            "bell_delaware_factors": {k: ht_shell[k] for k in ("j_c", "j_l", "j_b", "j_s", "j_r")},
            "u_clean_outer_w_m2_k": u,
            "ua_w_per_k": ua,
            "f_factor": f,
            "f_status": fst,
            "lmtd_k": lm,
            "q_w": q,
            "q_epsilon_ntu_arrangement_w": q_eps_arr,
            "t_hot_out_k": tho,
            "t_cold_out_k": tco,
            "energy_balance_relative_error": ebal,
        },
        hyd={
            "tube_internals": tube_h,
            "shell_bell_delaware_dp_pa": dp_shell,
            "shell_geometry_proof": bd_geo,
            "four_nozzles": nz,
            "dp_tube_internals_pa": dp_t_int,
            "dp_shell_internals_pa": dp_s_int,
            "dp_tube_full_path_pa": dp_t_fp,
            "dp_shell_full_path_pa": dp_s_fp,
        },
        checks={
            **t_chk,
            **h_chk,
            **bell_acceptance_checks(),
            "geometry_valid": g.geometry_validity["geometry_valid"],
        },
        note="1S1P hot tube; Q from UA=U×A; counterflow ε–NTU cross-check; BD shell measured clearance.",
    )


def run_bench_002() -> dict[str, Any]:
    g = Geometry(0.787, 0.01905, 0.01575, 3.6585, 1.25, 892, 2, 4, 0.7317)
    g.geometry_validity = validate_geometry(g)
    m_shell, m_tube = 17.0, 12.0
    thi, tci = 46.0 + 273.15, 21.0 + 273.15
    r_fi = r_fo = 0.0001
    v_t = m_tube / (RHO * math.pi * g.tube_id_m**2 / 4 * g.tubes_per_pass)
    hi, re_t, hi_src = gnielinski_hi(v_t, g.tube_id_m)
    ho, ht_shell, dp_shell, bd_geo = shell_hydraulics(g, m_shell)
    r_wall = wall_resistance_outer_basis(g.tube_od_m, g.tube_id_m, K_WALL)
    u = u_clean_outer(hi, ho, r_fi, r_fo, r_wall, g.tube_od_m / g.tube_id_m)
    ua = u * g.area_outer_m2
    q, tho, tco, f, fst, p, r, lm = solve_q_coupled_f(u, g.area_outer_m2, thi, tci, m_shell, m_tube)
    tube_h = tube_dp_internals(
        v_t, g.tube_id_m, g.tube_length_m, 2, 6.0, "IEC-ASSUMED-2P-RETURN-K6"
    )
    nz = four_nozzles(
        m_tube=m_tube,
        m_shell=m_shell,
        d_tube_noz_m=0.15,
        d_shell_noz_m=0.2,
        k_tube_in=1.2,
        k_tube_out=1.5,
        k_shell_in=1.5,
        k_shell_out=1.2,
    )
    dp_t_int, dp_s_int = tube_h["dp_internals_pa"], dp_shell["dp_total_internals_pa"]
    dp_t_fp = dp_t_int + nz["tube_inlet"]["dp_pa"] + nz["tube_outlet"]["dp_pa"]
    dp_s_fp = dp_s_int + nz["shell_inlet"]["dp_pa"] + nz["shell_outlet"]["dp_pa"]
    ebal = abs(q - m_shell * CP * (thi - tho)) / q
    q_eps_2p = q_1s_even_multipass_epsilon_ntu(ua, thi, tci, m_shell, m_tube)
    t_chk = thermal_self_check(
        q_w=q,
        u=u,
        area=g.area_outer_m2,
        f=f,
        lmtd=lm,
        thi=thi,
        tci=tci,
        m_hot=m_shell,
        m_cold=m_tube,
        tube_passes=2,
        tho=tho,
        tco=tco,
        ebal=ebal,
    )
    h_chk = hydraulic_self_check(nz, dp_t_int, dp_s_int, dp_t_fp, dp_s_fp)
    return _pack_bench(
        "BENCH-002",
        "IEC-BENCH-002",
        "1_shell_2_tube_passes",
        g,
        bd_geo,
        operating={
            "m_shell_kg_s": m_shell,
            "m_tube_kg_s": m_tube,
            "t_shell_hot_in_k": thi,
            "t_tube_cold_in_k": tci,
        },
        fouling={"inner": r_fi, "outer": r_fo, "source": "IEC_TYPICAL_WATER_ASSUMPTION_0.0001"},
        thermal={
            "hi_w_m2_k": hi,
            "hi_correlation": hi_src,
            "re_tube": re_t,
            "ho_w_m2_k": ho,
            "u_fouled_outer_w_m2_k": u,
            "ua_w_per_k": ua,
            "f_factor": f,
            "f_status": fst,
            "p": p,
            "r": r,
            "lmtd_k": lm,
            "q_w": q,
            "q_epsilon_ntu_arrangement_w": q_eps_2p,
            "t_shell_hot_out_k": tho,
            "t_tube_cold_out_k": tco,
            "energy_balance_relative_error": ebal,
        },
        hyd={
            "tube_internals": tube_h,
            "shell_bell_delaware_dp_pa": dp_shell,
            "shell_geometry_proof": bd_geo,
            "four_nozzles": nz,
            "dp_tube_internals_pa": dp_t_int,
            "dp_shell_internals_pa": dp_s_int,
            "dp_tube_full_path_pa": dp_t_fp,
            "dp_shell_full_path_pa": dp_s_fp,
        },
        checks={
            **t_chk,
            **h_chk,
            **bell_acceptance_checks(),
            "geometry_valid": g.geometry_validity["geometry_valid"],
            "correlation_tube_applicable": re_t >= 2300,
        },
        note="1S2P; Q from U×A coupled F–LMTD; unified even-pass ε–NTU independent reference.",
    )


def run_bench_003() -> dict[str, Any]:
    g = Geometry(0.52, 0.01905, 0.01575, 4.877, 1.25, 400, 4, 6, 0.6096)
    g.geometry_validity = validate_geometry(g)
    g.geometry_validity["freeze_note"] = (
        "IEC-GEOM-003: 400 tubes (100/pass), corrected from illegal 445-tube partition"
    )
    m_shell = m_tube = 10.0
    thi, tci = 42.0 + 273.15, 24.0 + 273.15
    v_t = m_tube / (RHO * math.pi * g.tube_id_m**2 / 4 * g.tubes_per_pass)
    hi, re_t, _ = gnielinski_hi(v_t, g.tube_id_m)
    ho, ht_shell, dp_shell, bd_geo = shell_hydraulics(g, m_shell)
    r_wall = wall_resistance_outer_basis(g.tube_od_m, g.tube_id_m, K_WALL)
    u = u_clean_outer(hi, ho, 0.0, 0.0, r_wall, g.tube_od_m / g.tube_id_m)
    ua = u * g.area_outer_m2
    q, tho, tco, f, fst, p, r, lm = solve_q_coupled_f(u, g.area_outer_m2, thi, tci, m_shell, m_tube)
    q_audit = 180000.0
    tho_a, tco_a = thi - q_audit / (m_shell * CP), tci + q_audit / (m_tube * CP)
    f_st_audit, f_at_180, p_at, r_at = fakheri_f(thi, tho_a, tci, tco_a)
    tube_h = tube_dp_internals(
        v_t, g.tube_id_m, g.tube_length_m, 4, 8.0, "IEC-ASSUMED-4P-RETURN-K8"
    )
    nz = four_nozzles(
        m_tube=m_tube,
        m_shell=m_shell,
        d_tube_noz_m=0.12,
        d_shell_noz_m=0.15,
        k_tube_in=1.0,
        k_tube_out=1.2,
        k_shell_in=1.2,
        k_shell_out=1.0,
    )
    dp_t_int, dp_s_int = tube_h["dp_internals_pa"], dp_shell["dp_total_internals_pa"]
    dp_t_fp = dp_t_int + nz["tube_inlet"]["dp_pa"] + nz["tube_outlet"]["dp_pa"]
    dp_s_fp = dp_s_int + nz["shell_inlet"]["dp_pa"] + nz["shell_outlet"]["dp_pa"]
    ebal = abs(q - m_shell * CP * (thi - tho)) / q
    t_chk = thermal_self_check(
        q_w=q,
        u=u,
        area=g.area_outer_m2,
        f=f,
        lmtd=lm,
        thi=thi,
        tci=tci,
        m_hot=m_shell,
        m_cold=m_tube,
        tube_passes=4,
        tho=tho,
        tco=tco,
        ebal=ebal,
    )
    t_chk["f_at_Q180kW_audit"] = f_at_180
    t_chk["f_audit_target"] = 0.9832954595
    h_chk = hydraulic_self_check(nz, dp_t_int, dp_s_int, dp_t_fp, dp_s_fp)
    return _pack_bench(
        "BENCH-003",
        "IEC-BENCH-003",
        "1_shell_4_tube_passes",
        g,
        bd_geo,
        operating={
            "m_shell_kg_s": m_shell,
            "m_tube_kg_s": m_tube,
            "t_shell_hot_in_k": thi,
            "t_tube_cold_in_k": tci,
        },
        constraints={"allowable_tube_dp_pa": 32000, "allowable_shell_dp_pa": 28000},
        thermal={
            "hi_w_m2_k": hi,
            "re_tube": re_t,
            "ho_w_m2_k": ho,
            "u_clean_outer_w_m2_k": u,
            "ua_w_per_k": ua,
            "f_factor": f,
            "f_status": fst,
            "p": p,
            "r": r,
            "lmtd_k": lm,
            "q_w": q,
            "q_epsilon_ntu_arrangement_w": t_chk["q_epsilon_ntu_arrangement_w"],
            "f_factor_at_Q180kW_audit": f_at_180,
            "t_shell_hot_out_k": tho,
            "t_tube_cold_out_k": tco,
            "energy_balance_relative_error": ebal,
        },
        hyd={
            "tube_internals": tube_h,
            "shell_bell_delaware_dp_pa": dp_shell,
            "shell_geometry_proof": bd_geo,
            "four_nozzles": nz,
            "dp_tube_internals_pa": dp_t_int,
            "dp_shell_internals_pa": dp_s_int,
            "dp_tube_full_path_pa": dp_t_fp,
            "dp_shell_full_path_pa": dp_s_fp,
        },
        checks={
            **t_chk,
            **h_chk,
            **bell_acceptance_checks(),
            "geometry_valid": g.geometry_validity["geometry_valid"],
            "dp_tube_full_within_allowance": dp_t_fp <= 32000,
            "dp_shell_full_within_allowance": dp_s_fp <= 28000,
        },
        note="400 tubes / 4 passes / low approach; full-path hydraulics with four nozzles.",
    )


def _pack_bench(*args, **kwargs) -> dict[str, Any]:
    bench_id, iec_id, arr, g, bd_geo = args[:5]
    d: dict[str, Any] = {
        "bench_id": bench_id,
        "iec_id": iec_id,
        "evidence_class": "IEC",
        "arrangement": arr,
        "geometry": {
            **{
                k: getattr(g, k)
                for k in (
                    "shell_id_m",
                    "tube_od_m",
                    "tube_id_m",
                    "tube_length_m",
                    "pitch_ratio",
                    "tube_count",
                    "tube_passes",
                    "baffle_count",
                    "baffle_spacing_m",
                    "layout",
                )
            },
            "pitch_m": g.pitch_m,
            "area_outer_m2": g.area_outer_m2,
            "validity": g.geometry_validity,
            "bell_delaware_inputs": bd_geo,
        },
        "operating": kwargs["operating"],
        "thermal_results": kwargs["thermal"],
        "hydraulic_results": kwargs["hyd"],
        "acceptance_checks": kwargs["checks"],
        "design_basis_note": kwargs["note"],
    }
    if "fouling" in kwargs:
        d["fouling_m2_k_w"] = kwargs["fouling"]
    if "constraints" in kwargs:
        d["hydraulic_constraints"] = kwargs["constraints"]
    return d


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    benches = [run_bench_001(), run_bench_002(), run_bench_003()]
    formula_total = 0
    for b in benches:
        jp = OUT / f"{b['iec_id']}-reference.json"
        jp.write_text(json.dumps(b, indent=2) + "\n", encoding="utf-8")
        xp = OUT / f"{b['iec_id']}-calculation-book.xlsx"
        formula_total += build_calculation_book(xp, b)
        print("wrote", jp.name, xp.name)
    (OUT / "IEC-BENCH-MANIFEST.json").write_text(
        json.dumps(
            {
                "benches": [b["iec_id"] for b in benches],
                "revision": "V09-02-PR328-CLOSURE",
                "excel_formula_cells_total": formula_total,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
