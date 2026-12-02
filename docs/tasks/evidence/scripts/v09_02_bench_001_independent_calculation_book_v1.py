#!/usr/bin/env python3
"""Standalone BENCH-001 independent calculation book (no hexagent production rating)."""

# ruff: noqa: E501

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from iec_bell_delaware_v1 import (  # noqa: E402
    corrected_shell_htc,
    derive_bell_geometry,
    ideal_shell_htc,
    shell_pressure_drop,
)

ROOT = Path(__file__).resolve().parents[4]
OUT = ROOT / "docs/tasks/evidence/V09-02-iec-bench-001-independent-calculation-book-r1.json"


def _bundle_from_layout(ref: dict) -> tuple[float, float, float]:
    layout = json.loads(
        (ROOT / "docs/tasks/evidence/iec/IEC-BENCH-001-layout-evidence-r1.json").read_text()
    )
    od = float(ref["geometry"]["tube_od_m"])
    half = od / 2.0
    max_r = 0.0
    for row in layout["positions"]:
        if row.get("active") is False:
            continue
        max_r = max(max_r, math.hypot(float(row["x_m"]), float(row["y_m"])))
    bare = 2.0 * (max_r + half)
    outer = bare + 2.0 * 0.005
    return max_r * 2.0, bare, outer


def main() -> int:
    ref = json.loads((ROOT / "docs/tasks/evidence/iec/IEC-BENCH-001-reference.json").read_text())
    geo = ref["geometry"]
    op = ref["operating"]
    th = ref["thermal_results"]
    g = geo
    center_env, bare_od, outer_od = _bundle_from_layout(ref)
    shell_id = float(g["shell_id_m"])
    tube_od = float(g["tube_od_m"])
    pitch = float(g["pitch_m"])
    n_tubes = int(g["tube_count"])
    diametral_clear = shell_id - outer_od
    radial_gap = diametral_clear / 2.0
    d_otl = shell_id - diametral_clear
    d_ctl = shell_id - diametral_clear - tube_od

    bell = derive_bell_geometry(
        shell_id,
        tube_od,
        pitch,
        n_tubes,
        int(g["baffle_count"]),
        float(g["baffle_spacing_m"]),
        shell_bundle_clearance_m=radial_gap,
    )
    area_outer = math.pi * tube_od * float(g["tube_length_m"]) * n_tubes
    m_shell = float(op["m_shell_kg_s"])
    sm = bell.central_crossflow_flow_area_m2
    g_s = m_shell / sm
    # Property evaluation at shell inlet (standalone CoolProp optional).
    t_in = float(op.get("t_cold_in_k", op.get("t_shell_in_k")))
    p_in = float(op.get("p_shell_in_pa", 101325))
    try:
        from CoolProp.CoolProp import PropsSI  # type: ignore

        rho = PropsSI("D", "T", t_in, "P", p_in, "Water")
        mu = PropsSI("V", "T", t_in, "P", p_in, "Water")
        cp = PropsSI("C", "T", t_in, "P", p_in, "Water")
        k = PropsSI("L", "T", t_in, "P", p_in, "Water")
        pr = cp * mu / k
        re = g_s * tube_od / mu
        property_source = "CoolProp.Water"
    except Exception:
        rho = float(th.get("rho_shell_kg_m3", 995.0))
        mu = float(th.get("mu_shell_pa_s", 0.000598))
        cp = float(th.get("cp_shell_j_kg_k", 4180.0))
        pr = float(th.get("pr_shell", 7.0))
        re = g_s * tube_od / mu
        property_source = "iec_reference_fallback"

    ho_pack = corrected_shell_htc(bell, re, pr, g_s, cp)
    h_ideal = ideal_shell_htc(re, pr, g_s, cp, pitch / tube_od)
    dp_pack = shell_pressure_drop(bell, re, g_s, rho, mu)
    hi = float(th["hi_w_m2_k"])
    r_tube = 1.0 / hi
    r_wall = float(tube_od) / (2.0 * 16.0 * 45.0)  # placeholder: use ref if listed
    if "r_wall" in th:
        r_wall = float(th["r_wall"])
    r_shell = 1.0 / ho_pack["ho_w_m2_k"]
    u = 1.0 / (r_tube + r_wall + r_shell)
    lmtd = float(th["lmtd_k"])
    ua = u * area_outer
    q = ua * lmtd

    doc = {
        "iec_id": "IEC-BENCH-001",
        "approval_status": "UNAPPROVED_ENGINEERING_SUPPLEMENT_PENDING_REVIEW",
        "retains_frozen_reference": "docs/tasks/evidence/iec/IEC-BENCH-001-reference.json",
        "frozen_reference_q_w": th["q_w"],
        "geometry_basis": {
            "tube_center_envelope_diameter_m": center_env,
            "bare_bundle_od_m": bare_od,
            "structural_bundle_od_m": outer_od,
            "shell_id_m": shell_id,
            "shell_to_bundle_diametral_clearance_m": diametral_clear,
            "shell_to_bundle_radial_gap_m": radial_gap,
            "bell_D_otl_m": d_otl,
            "bell_D_ctl_m": d_ctl,
            "task166_clearance_contract": "shell_to_bundle_diametral_clearance_m subtracted once in D_otl/D_ctl",
        },
        "shell_side_operating": {
            "m_shell_kg_s": m_shell,
            "t_eval_k": t_in,
            "p_eval_pa": p_in,
            "re_shell": re,
            "pr_shell": pr,
            "g_s_kg_m2_s": g_s,
            "property_source": property_source,
        },
        "shell_side_areas_and_j_factors": {
            "Sm_m2": bell.central_crossflow_flow_area_m2,
            "bypass_area_ratio": bell.bypass_area_ratio,
            "h_ideal_w_m2_k": h_ideal,
            **ho_pack,
        },
        "shell_pressure_drop_pa": dp_pack,
        "thermal_closure_outer_basis": {
            "hi_w_m2_k": hi,
            "ho_w_m2_k": ho_pack["ho_w_m2_k"],
            "u_clean_outer_w_m2_k": u,
            "area_outer_m2": area_outer,
            "ua_w_per_k": ua,
            "lmtd_k": lmtd,
            "q_w_independent": q,
            "disclosure": "Independent Q uses hi from frozen reference and ho from independent Bell only; not production Task166 backfill.",
        },
    }
    OUT.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
