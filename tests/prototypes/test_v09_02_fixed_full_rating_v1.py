"""V09-02 fixed-structure full rating (no Task168 candidate chain)."""

from __future__ import annotations

from pathlib import Path

from prototypes.v09_thermal_rating.v09_02_fixed_full_rating_v1 import run_bench_full_rating

ROOT = Path(__file__).resolve().parents[2]


def test_bench_001_full_rating_executes_without_task168_chain() -> None:
    out = run_bench_full_rating("IEC-BENCH-001")
    assert out.provenance.get("fixed_rating_calls_task168") == "false"
    assert out.provenance.get("fixed_rating_regenerates_layout") == "false"
    assert out.physical_tube_count == 87
    assert out.kernel_clean is not None
    assert out.kernel_clean.converged
    assert out.tube_dp_pa is not None
    assert out.shell_dp_pa is not None
    assert out.gates is not None
    assert out.gates.geometry_identity_pass
    assert out.gates.thermal_solve_success
    assert out.kernel_clean.status == "RATING_SUCCESS"
    assert out.kernel_clean.converged
    assert not out.gates.duty_target_met
    assert out.gates.design_constraints_pass is False
    assert out.provenance.get("synthetic_candidate_bindings_used") == "false"
    assert out.kernel_clean.resistance.area_outer_m2 is not None
    assert abs(float(out.kernel_clean.resistance.area_outer_m2) - 15.8700782453) < 1e-6
    assert out.accuracy_artifact_path is not None
    assert out.provenance.get("matched_geometry_reference_artifact")
    assert out.provenance.get("shell_htc_decomposition_artifact")
    assert out.gates.hydraulic_full_path_pass
    assert out.gates.pressure_property_domain_pass
    assert out.provenance.get("task174_experimental_pass") == "false"
