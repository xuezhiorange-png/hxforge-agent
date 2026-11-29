#!/usr/bin/env python3
"""
IEC (Independent Engineering Calculation) reference generator for V09-02.
NO imports from hexagent, prototypes, or CoolProp — constant-cp water only.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "iec"
CP = 4180.0
MU = 0.000653  # Pa·s at ~40 °C
K_W = 0.625
RHO = 992.0
PR = CP * MU / K_W


@dataclass(frozen=True)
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
    layout: str

    @property
    def pitch_m(self) -> float:
        return self.pitch_ratio * self.tube_od_m

    @property
    def area_outer_m2(self) -> float:
        return math.pi * self.tube_od_m * self.tube_length_m * self.tube_count

    @property
    def area_inner_m2(self) -> float:
        return math.pi * self.tube_id_m * self.tube_length_m * self.tube_count

    @property
    def area_ratio_o_i(self) -> float:
        return self.tube_od_m / self.tube_id_m


def dittus_boelter_hi(v_t: float, d_i: float) -> float:
    re = RHO * v_t * d_i / MU
    pr = PR
    nu = 0.023 * re**0.8 * pr**0.4
    return nu * K_W / d_i


def kern_ho(v_s: float, d_o: float, de: float) -> float:
    """Kern-style crossflow HTC (IEC documented simplification)."""
    re = RHO * v_s * d_o / MU
    pr = PR
    nu = 0.36 * re**0.55 * pr**0.33
    return nu * K_W / de


def equivalent_diameter_triangular(pitch: float, d_o: float) -> float:
    return 4 * (pitch**2 * math.sqrt(3) / 2 - math.pi * d_o**2 / 4) / (math.pi * d_o)


def fakheri_f(thi: float, tho: float, tci: float, tco: float, n_shell: int = 1) -> tuple[str, float | None]:
    if tco <= tci or thi <= tci or tho >= thi:
        return "BLOCKED", None
    dt_c = tco - tci
    r = (thi - tho) / dt_c
    p = dt_c / (thi - tci)
    if not (0 < p < 1):
        return "P_OUT_OF_RANGE", None
    if 0.999 < r < 1.001:
        a = n_shell - n_shell * p
        w = a / (a + p)
        j = w / (1.0 - w)
        kk = (j + 2**-0.5) / (j - 2**-0.5)
        ft = 1.0 if kk <= 1 else (2**0.5 * j) / math.log(kk)
        return "OK_R_UNITY", ft
    w = ((1.0 - p * r) / (1.0 - p)) ** (1.0 / n_shell)
    s = math.sqrt(r * r + 1.0) / (r - 1.0)
    k = (1.0 + w - s + s * w) / (1.0 + w + s - s * w)
    if k <= 0.001 or 0.999 < k < 1.001:
        return "LOG_FALLBACK", None
    ft = s * math.log(w) / math.log(k)
    return "OK", min(ft, 1.0)


def solve_outlets_counterflow(
    q: float, thi: float, tci: float, mh: float, mc: float
) -> tuple[float, float]:
    tho = thi - q / (mh * CP)
    tco = tci + q / (mc * CP)
    return tho, tco


def solve_q_lmtd_f(
    u: float,
    area: float,
    thi: float,
    tci: float,
    mh: float,
    mc: float,
    f: float,
    *,
    max_iter: int = 60,
) -> tuple[float, float, float]:
    qmax = min(mh, mc) * CP * (thi - tci)
    lo, hi = 0.0, qmax * 0.999
    for _ in range(max_iter):
        mid = (lo + hi) / 2
        tho, tco = solve_outlets_counterflow(mid, thi, tci, mh, mc)
        d1 = thi - tco
        d2 = tho - tci
        if d1 <= 1e-9 or d2 <= 1e-9:
            hi = mid
            continue
        lm = d1 if abs(d1 - d2) < 1e-9 else (d1 - d2) / math.log(d1 / d2)
        q_model = u * area * f * lm
        if q_model > mid:
            lo = mid
        else:
            hi = mid
    q = (lo + hi) / 2
    tho, tco = solve_outlets_counterflow(q, thi, tci, mh, mc)
    return q, tho, tco


def u_outer(
    hi: float,
    ho: float,
    r_fi: float,
    r_fo: float,
    r_wall: float,
    area_ratio: float,
) -> float:
    r_i = area_ratio / hi
    r_o = 1.0 / ho
    rfi = r_fi * area_ratio
    denom = r_i + rfi + r_wall + r_fo + r_o
    return 1.0 / denom


def tube_dp(v: float, d_i: float, l_per_pass: float, k_local: float) -> float:
    re = RHO * v * d_i / MU
    f = 0.316 / re**0.25 if re > 2300 else 64.0 / re
    dp_friction = f * (l_per_pass / d_i) * 0.5 * RHO * v**2
    dp_local = k_local * 0.5 * RHO * v**2
    return dp_friction + dp_local


def shell_dp(v_s: float, de: float, n_baffles: int, spacing: float, k_entrance: float) -> float:
    re = RHO * v_s * de / MU
    f = 0.5 * math.exp(-0.25 * math.log(re)) if re > 100 else 1.0
    n_cross = max(n_baffles, 1)
    dp_cross = n_cross * f * n_cross * 0.5 * RHO * v_s**2 * (spacing / de)  # IEC bundle factor 1.0
    return dp_cross + k_entrance * 0.5 * RHO * v_s**2


def run_bench_001() -> dict:
    """1S-1P clean counterflow — geometry frozen before calculation (IEC-geom-001)."""
    g = Geometry(
        shell_id_m=0.438,
        tube_od_m=0.01905,
        tube_id_m=0.01575,
        tube_length_m=3.048,
        pitch_ratio=1.25,
        tube_count=87,
        tube_passes=1,
        baffle_count=10,
        baffle_spacing_m=0.3048,
        layout="triangular",
    )
    m_tube_hot = 13.88
    m_shell_cold = 8.33
    t_tube_in = 67.0 + 273.15
    t_shell_in = 17.0 + 273.15
    tubes_per_pass = g.tube_count // g.tube_passes
    v_t = m_tube_hot / (RHO * (math.pi * g.tube_id_m**2 / 4) * tubes_per_pass)
    a_shell = max(math.pi * (g.shell_id_m**2 - g.tube_count * g.tube_od_m**2 / 4) / 4, 0.01)
    v_s = m_shell_cold / (RHO * a_shell)
    de = equivalent_diameter_triangular(g.pitch_m, g.tube_od_m)
    hi = dittus_boelter_hi(v_t, g.tube_id_m)
    ho = kern_ho(v_s, g.tube_od_m, de)
    r_wall = (g.tube_od_m - g.tube_id_m) / (2 * 50.0) * g.area_ratio_o_i
    u = u_outer(hi, ho, 0.0, 0.0, r_wall, g.area_ratio_o_i)
    f = 1.0
    q, t_tube_out, t_shell_out = solve_q_lmtd_f(
        u, g.area_outer_m2, t_tube_in, t_shell_in, m_tube_hot, m_shell_cold, f
    )
    dp_t = tube_dp(v_t, g.tube_id_m, g.tube_length_m, k_local=4.0)
    dp_s = shell_dp(v_s, de, g.baffle_count, g.baffle_spacing_m, k_entrance=1.5)
    ebal = abs(q - m_tube_hot * CP * (t_tube_in - t_tube_out)) / max(q, 1.0)
    return {
        "bench_id": "BENCH-001",
        "iec_id": "IEC-BENCH-001",
        "evidence_class": "IEC",
        "arrangement": "1_shell_1_tube_pass_counterflow_F1",
        "fouling_scenario": "CLEAN",
        "geometry_freeze_id": "IEC-GEOM-FREEZE-001",
        "geometry": g.__dict__ | {"pitch_m": g.pitch_m, "area_outer_m2": g.area_outer_m2},
        "operating": {
            "m_shell_kg_s": m_shell_cold,
            "m_tube_kg_s": m_tube_hot,
            "t_tube_in_k": t_tube_in,
            "t_shell_in_k": t_shell_in,
            "hot_side": "tube",
            "cold_side": "shell",
        },
        "thermal_results": {
            "hi_w_m2_k": hi,
            "ho_w_m2_k": ho,
            "u_clean_outer_w_m2_k": u,
            "ua_w_per_k": u * g.area_outer_m2,
            "f_factor": f,
            "f_status": "UNITY_1S_1P",
            "p": (t_shell_out - t_shell_in) / (t_tube_in - t_shell_in),
            "r": (t_tube_in - t_tube_out) / (t_shell_out - t_shell_in)
            if t_shell_out > t_shell_in
            else None,
            "lmtd_k": (t_tube_in - t_shell_out - (t_tube_out - t_shell_in))
            / math.log((t_tube_in - t_shell_out) / (t_tube_out - t_shell_in))
            if t_tube_out > t_shell_in and t_tube_in > t_shell_out
            else None,
            "q_w": q,
            "t_tube_out_k": t_tube_out,
            "t_shell_out_k": t_shell_out,
            "energy_balance_relative_error": ebal,
        },
        "hydraulic_results": {
            "dp_tube_internals_pa": dp_t,
            "dp_shell_internals_pa": dp_s,
            "dp_tube_full_path_pa": dp_t + 0.5 * RHO * (1.5**2),
            "dp_shell_full_path_pa": dp_s + 0.5 * RHO * (2.0**2),
            "k_local_tube_source": "IEC-ASSUMED-TEMA-RETURN-HEAD-K4",
            "k_entrance_shell_source": "IEC-ASSUMED-1.5",
        },
        "design_basis_note": "87-tube / rp=1.25 geometry frozen; Costa&Queiroz service direction (hot tube); independent IEC — not HXForge replay.",
    }


def run_bench_002() -> dict:
    g = Geometry(
        shell_id_m=0.787,
        tube_od_m=0.01905,
        tube_id_m=0.01575,
        tube_length_m=3.6585,
        pitch_ratio=1.25,
        tube_count=892,
        tube_passes=2,
        baffle_count=4,
        baffle_spacing_m=0.7317,
        layout="triangular",
    )
    m_tube = 12.0
    m_shell = 17.0
    thi, tci = 46.0 + 273.15, 21.0 + 273.15
    r_fi = 0.0001
    r_fo = 0.0001
    tubes_per_pass = g.tube_count // g.tube_passes
    v_t = m_tube / (RHO * (math.pi * g.tube_id_m**2 / 4) * tubes_per_pass)
    a_shell = max(math.pi * g.shell_id_m**2 / 4 * 0.35, 0.01)
    v_s = m_shell / (RHO * a_shell)
    de = equivalent_diameter_triangular(g.pitch_m, g.tube_od_m)
    hi = dittus_boelter_hi(v_t, g.tube_id_m)
    ho = kern_ho(v_s, g.tube_od_m, de)
    r_wall = (g.tube_od_m - g.tube_id_m) / (2 * 50.0) * g.area_ratio_o_i
    u = u_outer(hi, ho, r_fi, r_fo, r_wall, g.area_ratio_o_i)
    q_guess = 220000.0
    tho, tco = solve_outlets_counterflow(q_guess, thi, tci, m_shell, m_tube)
    fst, f = fakheri_f(thi, tho, tci, tco, 1)
    q, tho, tco = solve_q_lmtd_f(u, g.area_outer_m2, thi, tci, m_shell, m_tube, f if f else 0.9)
    dp_t = tube_dp(v_t, g.tube_id_m, g.tube_length_m / 2, k_local=6.0)
    dp_s = shell_dp(v_s, de, g.baffle_count, g.baffle_spacing_m, 2.0)
    return {
        "bench_id": "BENCH-002",
        "iec_id": "IEC-BENCH-002",
        "evidence_class": "IEC",
        "arrangement": "1_shell_2_tube_passes",
        "fouling_scenario": "DESIGN_FOULING_IEC",
        "geometry": g.__dict__ | {"pitch_m": g.pitch_m, "area_outer_m2": g.area_outer_m2},
        "operating": {"m_shell_kg_s": m_shell, "m_tube_kg_s": m_tube, "t_shell_in_k": thi, "t_tube_in_k": tci},
        "fouling_m2_k_w": {"inner": r_fi, "outer": r_fo, "source": "IEC_TYPICAL_WATER_ASSUMPTION_0.0001"},
        "thermal_results": {
            "hi_w_m2_k": hi,
            "ho_w_m2_k": ho,
            "u_fouled_outer_w_m2_k": u,
            "ua_w_per_k": u * g.area_outer_m2,
            "f_factor": f,
            "f_status": fst,
            "q_w": q,
            "t_shell_out_k": tho,
            "t_tube_out_k": tco,
        },
        "hydraulic_results": {
            "dp_tube_internals_pa": dp_t,
            "dp_shell_internals_pa": dp_s,
        },
        "design_basis_note": "Flow imbalance (P5-class); fouling IEC assumption, not T039 demo hash.",
    }


def run_bench_003() -> dict:
    g = Geometry(
        shell_id_m=0.52,
        tube_od_m=0.01905,
        tube_id_m=0.01575,
        tube_length_m=4.877,
        pitch_ratio=1.25,
        tube_count=445,
        tube_passes=4,
        baffle_count=6,
        baffle_spacing_m=0.6096,
        layout="triangular",
    )
    m_tube = m_shell = 10.0
    thi, tci = 42.0 + 273.15, 24.0 + 273.15
    tubes_per_pass = g.tube_count // g.tube_passes
    v_t = m_tube / (RHO * (math.pi * g.tube_id_m**2 / 4) * tubes_per_pass)
    a_shell = math.pi * g.shell_id_m**2 / 4 * 0.4
    v_s = m_shell / (RHO * a_shell)
    de = equivalent_diameter_triangular(g.pitch_m, g.tube_od_m)
    hi = dittus_boelter_hi(v_t, g.tube_id_m)
    ho = kern_ho(v_s, g.tube_od_m, de)
    r_wall = (g.tube_od_m - g.tube_id_m) / (2 * 50.0) * g.area_ratio_o_i
    u = u_outer(hi, ho, 0.0, 0.0, r_wall, g.area_ratio_o_i)
    q_guess = 180000.0
    tho, tco = solve_outlets_counterflow(q_guess, thi, tci, m_shell, m_tube)
    fst, f = fakheri_f(thi, tho, tci, tco, 1)
    f_use = f if f is not None else 0.85
    q, tho, tco = solve_q_lmtd_f(u, g.area_outer_m2, thi, tci, m_shell, m_tube, f_use)
    dp_t = tube_dp(v_t, g.tube_id_m, g.tube_length_m / 4, k_local=8.0)
    dp_s = shell_dp(v_s, de, g.baffle_count, g.baffle_spacing_m, 2.5)
    return {
        "bench_id": "BENCH-003",
        "iec_id": "IEC-BENCH-003",
        "evidence_class": "IEC",
        "arrangement": "1_shell_4_tube_passes",
        "fouling_scenario": "CLEAN",
        "geometry": g.__dict__ | {"pitch_m": g.pitch_m, "area_outer_m2": g.area_outer_m2},
        "operating": {"m_shell_kg_s": m_shell, "m_tube_kg_s": m_tube, "t_shell_in_k": thi, "t_tube_in_k": tci},
        "hydraulic_constraints": {"allowable_tube_dp_pa": 32000, "allowable_shell_dp_pa": 28000},
        "thermal_results": {
            "hi_w_m2_k": hi,
            "ho_w_m2_k": ho,
            "u_clean_outer_w_m2_k": u,
            "f_factor": f,
            "f_status": fst,
            "q_w": q,
            "t_shell_out_k": tho,
            "t_tube_out_k": tco,
        },
        "hydraulic_results": {
            "dp_tube_internals_pa": dp_t,
            "dp_shell_internals_pa": dp_s,
            "dp_tube_within_allowance": dp_t <= 32000,
            "dp_shell_within_allowance": dp_s <= 28000,
        },
        "design_basis_note": "Low approach (18 K inlet delta); P6/P7 stress class without HXForge tuning.",
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    benches = [run_bench_001(), run_bench_002(), run_bench_003()]
    for b in benches:
        path = OUT / f"{b['iec_id']}-reference.json"
        path.write_text(json.dumps(b, indent=2) + "\n", encoding="utf-8")
        print("wrote", path)
    (OUT / "IEC-BENCH-MANIFEST.json").write_text(
        json.dumps({"benches": [b["iec_id"] for b in benches], "evidence_class": "IEC"}, indent=2)
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()