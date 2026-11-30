"""V09 production Fakheri model — A1/A2 acceptance (not IEC witness runtime)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hexagent.exchangers.shell_tube.lmtd_correction.fakheri_v09 import (
    fakheri_v09_correction_factor,
    p_max_even_multipass,
)

EVIDENCE = Path(__file__).resolve().parents[3] / "docs/tasks/evidence"
A2_PATH = EVIDENCE / "V09-02-a2-f-factor-reference-r3.json"
A2_ABS_TOL = 0.02


def _row_temps(row: dict) -> tuple[float, float, float, float]:
    t = row["temperatures_celsius"]
    return t["shell_hot_in"], t["shell_hot_out"], t["tube_cold_in"], t["tube_cold_out"]


@pytest.mark.parametrize(
    "case_id,expected_status",
    [
        ("A2-HT-DOC", "OK"),
        ("A2-HIGH-P-FEASIBLE", "OK"),
        ("A2-P-INFEASIBLE-HIGH", "P_ABOVE_PMAX_EVEN_MULTIPASS"),
    ],
)
def test_a2_reference_rows(case_id: str, expected_status: str) -> None:
    doc = json.loads(A2_PATH.read_text())
    row = next(r for r in doc["rows"] if r["case_id"] == case_id)
    thi, tho, tci, tco = _row_temps(row)
    res = fakheri_v09_correction_factor(
        t_hot_in_k=thi,
        t_hot_out_k=tho,
        t_cold_in_k=tci,
        t_cold_out_k=tco,
        shell_pass_count=1,
        tube_pass_count=2,
    )
    assert res.status == expected_status
    if row.get("f_fakheri_n_shell_1") is not None and res.f_factor is not None:
        assert abs(res.f_factor - float(row["f_fakheri_n_shell_1"])) <= A2_ABS_TOL


def test_r_lt_one_feasible_ht_doc() -> None:
    res = fakheri_v09_correction_factor(
        t_hot_in_k=130.0,
        t_hot_out_k=110.0,
        t_cold_in_k=15.0,
        t_cold_out_k=85.0,
        tube_pass_count=2,
    )
    assert res.r is not None and res.r < 1.0
    assert res.status == "OK"


def test_pmax_domain_blocks_high_p() -> None:
    r = 0.46153846153846156
    pmax = p_max_even_multipass(r)
    assert pmax < 0.928
    res = fakheri_v09_correction_factor(
        t_hot_in_k=100.0,
        t_hot_out_k=70.0,
        t_cold_in_k=30.0,
        t_cold_out_k=95.0,
        tube_pass_count=2,
    )
    assert res.f_factor is None


def test_1s1p_unity() -> None:
    res = fakheri_v09_correction_factor(
        t_hot_in_k=80.0,
        t_hot_out_k=60.0,
        t_cold_in_k=20.0,
        t_cold_out_k=40.0,
        tube_pass_count=1,
    )
    assert res.status == "UNITY_COUNTERFLOW_1S1P"
    assert res.f_factor == 1.0


def test_odd_pass_blocked() -> None:
    res = fakheri_v09_correction_factor(
        t_hot_in_k=80.0,
        t_hot_out_k=60.0,
        t_cold_in_k=20.0,
        t_cold_out_k=40.0,
        tube_pass_count=3,
    )
    assert res.status == "MODEL_BLOCKED_ODD_TUBE_PASSES"
