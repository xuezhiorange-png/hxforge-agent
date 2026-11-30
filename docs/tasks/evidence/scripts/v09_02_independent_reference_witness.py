# ruff: noqa: E501, E402, I001, F401
"""One-off witness generator for V09-02 frozen references (not production runtime)."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from iec_thermal_rating_v1 import fakheri_f, p_max_even_multipass

OUT = Path(__file__).resolve().parents[1]


def bowman_1s_2p(thi: float, tho: float, tci: float, tco: float) -> float | None:
    """Bowman 1 shell pass, even tube passes (Lienhard-style); hot=T shell."""
    dt_c = tco - tci
    if dt_c <= 0 or thi <= tci:
        return None
    p = dt_c / (thi - tci)
    r = (thi - tho) / dt_c
    if abs(r - 1.0) < 1e-9:
        return None
    sr = math.sqrt(r * r + 1.0)
    ratio = (1.0 - p) / (1.0 - p * r)
    if ratio <= 0:
        return None
    num = sr * math.log(ratio)
    den1 = 2.0 - p * (r + 1.0 - sr)
    den2 = 2.0 - p * (r + 1.0 + sr)
    if den1 <= 0 or den2 <= 0:
        return None
    den = (r - 1.0) * math.log(den1 / den2)
    if abs(den) < 1e-30:
        return None
    return num / den


def eps_counterflow(ntu: float, cr: float) -> float:
    if cr < 1.0 - 1e-12:
        return (1.0 - math.exp(-ntu * (1.0 - cr))) / (1.0 - cr * math.exp(-ntu * (1.0 - cr)))
    return ntu / (1.0 + ntu)


def eps_parallel(ntu: float, cr: float) -> float:
    return (1.0 - math.exp(-ntu * (1.0 + cr))) / (1.0 + cr)


def row(
    cid: str,
    note: str,
    thi: float,
    tho: float,
    tci: float,
    tco: float,
) -> dict[str, Any]:
    status, ft, p, r = fakheri_f(thi, tho, tci, tco, n_shell=1, enforce_even_multipass_domain=True)
    bow = bowman_1s_2p(thi, tho, tci, tco)
    return {
        "case_id": cid,
        "note": note,
        "temperatures_celsius": {
            "shell_hot_in": thi,
            "shell_hot_out": tho,
            "tube_cold_in": tci,
            "tube_cold_out": tco,
        },
        "p": p,
        "r": r,
        "f_fakheri_n_shell_1": ft,
        "f_status": status,
        "f_bowman_1s_even_tube": bow,
        "f_agreement_abs": None if ft is None or bow is None else abs(ft - bow),
    }


def main() -> None:
    a1 = {
        "contract_id": "V09-02-A1-ANALYTIC-EPSILON-NTU-R2",
        "references": [
            {"id": "LIT-LIENHARD-AHTT-6", "section": "Ch.3 ε-NTU", "url": "https://ahtt.mit.edu/"},
        ],
        "cases": [
            {
                "case_id": "A1-CF-001",
                "arrangement": "pure_counterflow",
                "inputs_si": {
                    "u_w_m2_k": 800.0,
                    "area_m2": 12.0,
                    "t_hot_in_k": 353.15,
                    "t_cold_in_k": 293.15,
                    "m_hot_kg_s": 2.0,
                    "m_cold_kg_s": 3.0,
                    "cp_j_kg_k": 4180.0,
                },
                "ntu": 12.0 * 800.0 / (2.0 * 4180.0),
                "cr": 2.0 / 3.0,
                "epsilon_analytic": eps_counterflow(12.0 * 800.0 / (2.0 * 4180.0), 2.0 / 3.0),
                "q_expected_w": min(2.0, 3.0)
                * 4180.0
                * (353.15 - 293.15)
                * eps_counterflow(12.0 * 800.0 / (2.0 * 4180.0), 2.0 / 3.0),
            },
            {
                "case_id": "A1-PF-001",
                "arrangement": "parallel_flow",
                "inputs_si": {
                    "u_w_m2_k": 600.0,
                    "area_m2": 10.0,
                    "t_hot_in_k": 343.15,
                    "t_cold_in_k": 283.15,
                    "m_hot_kg_s": 1.5,
                    "m_cold_kg_s": 2.5,
                    "cp_j_kg_k": 4180.0,
                },
                "ntu": 10.0 * 600.0 / (1.5 * 4180.0),
                "cr": 1.5 / 2.5,
                "epsilon_analytic": eps_parallel(10.0 * 600.0 / (1.5 * 4180.0), 1.5 / 2.5),
                "q_expected_w": min(1.5, 2.5)
                * 4180.0
                * (343.15 - 283.15)
                * eps_parallel(10.0 * 600.0 / (1.5 * 4180.0), 1.5 / 2.5),
            },
        ],
    }

    rows = [
        row("A2-HT-DOC", "ht.hx doc example", 130.0, 110.0, 15.0, 85.0),
        row("A2-BOWMAN-WEB", "FireCAD Bowman worked example", 150.0, 90.0, 30.0, 70.0),
        row("A2-R-EXACT-UNITY", "R=1 exact: deltaTh=deltaTc", 100.0, 80.0, 20.0, 40.0),
        row("A2-R-NEAR-UNITY-HIGH", "R→1+ from above (1.002)", 100.0, 79.96, 20.0, 40.01),
        row("A2-R-NEAR-UNITY-LOW", "R→1- from below (0.998)", 100.0, 80.04, 20.0, 39.99),
        row("A2-HIGH-P-FEASIBLE", "P≈0.529 feasible", 200.0, 150.0, 30.0, 120.0),
        row("A2-P-NEAR-UNITY", "P→1- interior", 120.0, 90.0, 25.0, 94.0),
        row("A2-P-INFEASIBLE-LOW", "P→0 cold no rise", 100.0, 70.0, 30.0, 30.0),
        row("A2-P-INFEASIBLE-HIGH", "P≥1 cold rise exceeds hot span", 100.0, 70.0, 30.0, 95.0),
        row("A2-INVALID-CROSS", "hot outlet above inlet", 50.0, 60.0, 40.0, 55.0),
    ]

    a2 = {
        "contract_id": "V09-02-A2-F-FACTOR-NUMERIC-R3",
        "f_model_primary": "Fakheri_JHT_2003_N_shell_even_tube",
        "f_domain_policy": {
            "mathematical_domain": "0<P<1 with monotonic hot/cold bulk temperatures",
            "numeric_feasibility": "finite real F from Fakheri or documented R=1 limit branch",
            "engineering_guidance_only": "F below typical textbook design bands may warrant WARNING only — not a hard block unless owner authorizes",
            "f_min_hard_block": "unset — F_MIN=0.75 NOT authorized",
            "even_multipass_p_domain": "R>0 and 0<P<Pmax with Pmax=2/(1+R+sqrt(1+R²))",
            "energy_basis": "enthalpy balance via m·cp·ΔT — R<1 is normal for unequal flows",
            "q_iteration_feasible_region": "P in (0,Pmax) for even tube passes; Fakheri OK*; no temperature cross",
        },
        "cross_checks": [
            "Bowman_1S_even_tube_analytic",
            "ht.hx.F_LMTD_Fakheri",
            "Lienhard_AHTT_Fig_3_14_chart_read",
        ],
        "tube_pass_policy": {
            "supported": "even_positive_integer",
            "blocked": "odd_tube_passes_unless_future_citation",
        },
        "rows": rows,
    }

    a1_path = OUT / "V09-02-a1-analytic-epsilon-ntu-reference-r2.json"
    a2_path = OUT / "V09-02-a2-f-factor-reference-r3.json"
    a1_path.write_text(json.dumps(a1, indent=2) + "\n", encoding="utf-8")
    a2_path.write_text(json.dumps(a2, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    json.loads(a2_path.read_text())  # validate strict JSON
    print("wrote", a1_path.name, a2_path.name)


if __name__ == "__main__":
    main()
