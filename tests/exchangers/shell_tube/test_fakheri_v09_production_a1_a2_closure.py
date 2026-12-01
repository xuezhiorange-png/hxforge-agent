"""V09 production A1/A2 closure on frozen references (no IEC witness import)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hexagent.exchangers.shell_tube.lmtd_correction.fakheri_v09 import (
    fakheri_v09_correction_factor,
    p_max_even_multipass,
)
from hexagent.exchangers.shell_tube.lmtd_correction.v09_epsilon_ntu import (
    epsilon_counterflow_ntu,
    epsilon_parallel_flow_ntu,
    epsilon_shell_one_even_tube_ntu,
)
from hexagent.exchangers.shell_tube.lmtd_correction.v09_thermal_outlet_feasibility import (
    v09_bisection_outlet_infeasible,
)

EVIDENCE = Path(__file__).resolve().parents[3] / "docs/tasks/evidence"
A1_PATH = EVIDENCE / "V09-02-a1-analytic-epsilon-ntu-reference-r2.json"
A2_PATH = EVIDENCE / "V09-02-a2-f-factor-reference-r3.json"
A2_ABS_TOL = 0.02
A1_EPS_TOL = 0.01
A1_Q_TOL_W = 0.01


def _load_a2_rows() -> list[dict]:
    return json.loads(A2_PATH.read_text())["rows"]


@pytest.mark.parametrize("row", _load_a2_rows(), ids=lambda r: r["case_id"])
def test_a2_frozen_row(row: dict) -> None:
    t = row["temperatures_celsius"]
    res = fakheri_v09_correction_factor(
        t_hot_in_k=t["shell_hot_in"],
        t_hot_out_k=t["shell_hot_out"],
        t_cold_in_k=t["tube_cold_in"],
        t_cold_out_k=t["tube_cold_out"],
        shell_pass_count=1,
        tube_pass_count=2,
    )
    assert res.status == row["f_status"]
    exp_f = row.get("f_fakheri_n_shell_1")
    if exp_f is None:
        assert res.f_factor is None
    else:
        assert res.f_factor is not None
        assert abs(res.f_factor - float(exp_f)) <= A2_ABS_TOL
        assert res.p is not None and res.r is not None
        if res.r > 0:
            assert res.p_max is not None
            assert res.p < res.p_max + 1e-9


_A1_CASES = json.loads(A1_PATH.read_text())["cases"]


@pytest.mark.parametrize("case", _A1_CASES, ids=lambda c: c["case_id"])
def test_a1_epsilon_ntu_reference(case: dict) -> None:
    inp = case["inputs_si"]
    ntu = case["ntu"]
    cr = case["cr"]
    arr = case["arrangement"]
    if arr == "pure_counterflow":
        eps = epsilon_counterflow_ntu(ntu, cr)
    elif arr == "parallel_flow":
        eps = epsilon_parallel_flow_ntu(ntu, cr)
    else:
        eps = epsilon_shell_one_even_tube_ntu(ntu, cr)
    assert abs(eps - case["epsilon_analytic"]) <= A1_EPS_TOL
    c_min = min(inp["m_hot_kg_s"], inp["m_cold_kg_s"]) * inp["cp_j_kg_k"]
    q = eps * c_min * (inp["t_hot_in_k"] - inp["t_cold_in_k"])
    assert abs(q - case["q_expected_w"]) <= A1_Q_TOL_W


def test_valid_outlet_temperature_cross_multipass() -> None:
    """Cold outlet above hot outlet — legal for 1S2P when P/R in domain."""
    thi, tho, tci, tco = 100.0, 60.0, 20.0, 70.0
    feas = v09_bisection_outlet_infeasible(
        t_hot_in_k=thi,
        t_hot_out_k=tho,
        t_cold_in_k=tci,
        t_cold_out_k=tco,
        tube_pass_count=2,
    )
    assert feas.blocked is False
    res = fakheri_v09_correction_factor(
        t_hot_in_k=thi,
        t_hot_out_k=tho,
        t_cold_in_k=tci,
        t_cold_out_k=tco,
        tube_pass_count=2,
    )
    assert res.status == "OK"
    assert res.f_factor is not None and 0.0 < res.f_factor <= 1.0


def test_v08_style_bulk_cross_not_used_for_multipass() -> None:
    """Old rule t_hot_out <= t_cold_out would block — V09 must allow."""
    assert 60.0 <= 70.0
    feas = v09_bisection_outlet_infeasible(
        t_hot_in_k=100.0,
        t_hot_out_k=60.0,
        t_cold_in_k=20.0,
        t_cold_out_k=70.0,
        tube_pass_count=2,
    )
    assert not feas.blocked


def test_invalid_no_driving_force() -> None:
    feas = v09_bisection_outlet_infeasible(
        t_hot_in_k=25.0,
        t_hot_out_k=24.0,
        t_cold_in_k=30.0,
        t_cold_out_k=35.0,
        tube_pass_count=2,
    )
    assert feas.blocked
    assert feas.status == "NO_THERMODYNAMIC_DRIVING_FORCE"


def test_r1_and_neighborhood_stable() -> None:
    row_r1 = next(r for r in _load_a2_rows() if r["case_id"] == "A2-R-EXACT-UNITY")
    t = row_r1["temperatures_celsius"]
    res = fakheri_v09_correction_factor(
        t_hot_in_k=t["shell_hot_in"],
        t_hot_out_k=t["shell_hot_out"],
        t_cold_in_k=t["tube_cold_in"],
        t_cold_out_k=t["tube_cold_out"],
        tube_pass_count=2,
    )
    assert res.status == "OK_R_UNITY_ANALYTIC"
    for cid in ("A2-R-NEAR-UNITY-HIGH", "A2-R-NEAR-UNITY-LOW"):
        row = next(r for r in _load_a2_rows() if r["case_id"] == cid)
        tt = row["temperatures_celsius"]
        r2 = fakheri_v09_correction_factor(
            t_hot_in_k=tt["shell_hot_in"],
            t_hot_out_k=tt["shell_hot_out"],
            t_cold_in_k=tt["tube_cold_in"],
            t_cold_out_k=tt["tube_cold_out"],
            tube_pass_count=2,
        )
        assert r2.status == "OK"
        assert abs(r2.f_factor - res.f_factor) < 0.01


def test_small_p_stable() -> None:
    p = 1e-6
    r = 0.5
    pmax = p_max_even_multipass(r)
    assert p < pmax
    # Synthesize temperatures for small P
    thi, tci = 100.0, 20.0
    dt_c = p * (thi - tci)
    dt_h = r * dt_c
    tco = tci + dt_c
    tho = thi - dt_h
    res = fakheri_v09_correction_factor(
        t_hot_in_k=thi,
        t_hot_out_k=tho,
        t_cold_in_k=tci,
        t_cold_out_k=tco,
        tube_pass_count=2,
    )
    assert res.status == "OK"
    assert res.f_factor is not None


def test_pmax_boundary_interior() -> None:
    row = next(r for r in _load_a2_rows() if r["case_id"] == "A2-HIGH-P-FEASIBLE")
    t = row["temperatures_celsius"]
    res = fakheri_v09_correction_factor(
        t_hot_in_k=t["shell_hot_in"],
        t_hot_out_k=t["shell_hot_out"],
        t_cold_in_k=t["tube_cold_in"],
        t_cold_out_k=t["tube_cold_out"],
        tube_pass_count=2,
    )
    assert res.p is not None and res.p_max is not None
    assert res.p < res.p_max - 1e-6
    assert res.status == "OK"


@pytest.mark.parametrize("tube_pass", [0, -1, 3, 5])
def test_unsupported_flow_blocked(tube_pass: int) -> None:
    res = fakheri_v09_correction_factor(
        t_hot_in_k=80.0,
        t_hot_out_k=60.0,
        t_cold_in_k=20.0,
        t_cold_out_k=40.0,
        tube_pass_count=tube_pass,
    )
    assert res.f_factor is None
    assert res.status != "OK"
