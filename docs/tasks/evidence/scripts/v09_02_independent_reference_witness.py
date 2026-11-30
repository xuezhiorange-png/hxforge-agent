"""One-off witness generator for V09-02 frozen references (not production runtime)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

OUT = Path(__file__).resolve().parents[1]


def fakheri_ft(
    thi: float,
    tho: float,
    tci: float,
    tco: float,
    *,
    n_shell: int = 1,
) -> tuple[str, float | None, float | None, float | None]:
    """Fakheri 2003 / ht.hx F_LMTD_Fakheri (hot=shell-side T, cold=tube-side t)."""
    if tco <= tci:
        return "INVALID_COLD_DRIVING", None, None, None
    if thi <= tci:
        return "TEMPERATURE_CROSS", None, None, None
    if tho >= thi:
        return "INVALID_HOT_MONOTONIC", None, None, None
    dt_c = tco - tci
    if abs(dt_c) < 1e-9:
        r = 1.0
    else:
        r = (thi - tho) / dt_c
    p = dt_c / (thi - tci)
    if p <= 0 or p >= 1:
        return "P_OUT_OF_OPEN_UNIT_INTERVAL", None, p, r
    r_eval = r
    if abs(r - 1.0) < 1e-8:
        r_eval = 1.0 - 1e-10 if r <= 1.0 else 1.0 + 1e-10
    if abs(r - 1.0) < 1e-8:
        w = ((1.0 - p * r_eval) / (1.0 - p)) ** (1.0 / n_shell)
        s = math.sqrt(r_eval * r_eval + 1.0) / (r_eval - 1.0)
        k = (1.0 + w - s + s * w) / (1.0 + w + s - s * w)
        if k <= 1e-6 or abs(k - 1.0) < 1e-6:
            return "F_LOG_ARGUMENT_INVALID", None, p, r
        ft = s * math.log(w) / math.log(k)
        return "OK_R_UNITY_LIMIT", min(max(ft, 0.0), 1.0), p, r
    w = ((1.0 - p * r) / (1.0 - p)) ** (1.0 / n_shell)
    s = math.sqrt(r * r + 1.0) / (r - 1.0)
    k = (1.0 + w - s + s * w) / (1.0 + w + s - s * w)
    if k <= 0.001 or 0.999 < k < 1.001:
        a = n_shell - n_shell * p
        w2 = a / (a + p)
        j = w2 / (1.0 - w2)
        kk = (j + 2**-0.5) / (j - 2**-0.5)
        ft = 1.0 if kk <= 1 else (2**0.5 * j) / math.log(kk)
        return "OK_FALLBACK_LOG", ft, p, r
    ft = s * math.log(w) / math.log(k)
    if ft > 1.0:
        ft = 1.0
    return "OK", ft, p, r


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
    status, ft, p, r = fakheri_ft(thi, tho, tci, tco, n_shell=1)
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
            "q_iteration_feasible_region": "Intersect enthalpy-solvable Q with P in (0,1) and f_status in OK*, no temperature cross",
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