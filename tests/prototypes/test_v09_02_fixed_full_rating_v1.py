"""V09-02 fixed-structure full rating (no Task168 candidate chain)."""

from __future__ import annotations

from pathlib import Path

from prototypes.v09_thermal_rating.v09_02_fixed_full_rating_v1 import run_bench_full_rating

ROOT = Path(__file__).resolve().parents[2]


def test_bench_001_full_rating_executes_without_task168_chain() -> None:
    out = run_bench_full_rating("IEC-BENCH-001")
    assert out.provenance.get("fixed_rating_calls_task168") == "false"
    assert out.physical_tube_count is not None and out.physical_tube_count > 0
    assert out.kernel_clean is not None
    assert out.kernel_clean.status in {"RATING_SUCCESS", "RATING_BLOCKED"}
    assert out.tube_dp_pa is not None
    assert out.shell_dp_pa is not None
    assert out.status == "FULL_RATING_SUCCESS"
    assert out.kernel_clean.status == "RATING_SUCCESS"
    assert out.kernel_clean.converged
    assert float(out.kernel_clean.q_w or "0") > 0