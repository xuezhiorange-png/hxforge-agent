"""V09 shared thermal kernel (no pseudo bindings on fixed path)."""

from __future__ import annotations

from pathlib import Path

from hexagent.exchangers.shell_tube.overall_heat_transfer_resistance import evaluate_task037
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
from prototypes.v08_thermal_rating.v08_task037_experimental_authority_v08 import (
    build_v08_experimental_task037_request,
)
from prototypes.v09_thermal_rating.v09_02_fixed_full_rating_v1 import run_bench_full_rating
from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import (
    load_iec_fixed_geometry_spec,
)
from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import (
    execute_fixed_geometry_producers,
)
from prototypes.v09_thermal_rating.v09_independent_engineering_rating_kernel_v1 import (
    FixedGeometryThermalBindings,
    rate_fixed_geometry_engineering_kernel_v09,
)


def test_fixed_kernel_uses_passed_task037_not_binding_adapter() -> None:
    """Fixed path must use caller-supplied Task037 (fouling scenario isolated)."""
    root = Path(__file__).resolve().parents[2]
    case = load_general_user_design_case_json(
        (root / "tests/fixtures/v09_iec_bench_001_pinned_case.json").read_text(encoding="utf-8")
    )
    provider = CoolPropProvider()
    pipe = validate_and_build_solver_handoff(case, provider=provider)
    spec = load_iec_fixed_geometry_spec("IEC-BENCH-001")
    produced = execute_fixed_geometry_producers(
        "IEC-BENCH-001",
        spec,
        normalized=pipe.normalized,
        handoff=pipe.handoff,
        provider=provider,
    )
    assert produced.producer.bundle is not None
    bundle = produced.producer.bundle
    layout = bundle.task021_layout
    t037 = evaluate_task037(
        build_v08_experimental_task037_request("FOULED"), layout, bundle.task025_result
    ).success_result
    assert t037 is not None
    bindings = FixedGeometryThermalBindings(
        layout=layout,
        task025=bundle.task025_result,
        task026=bundle.task026_result,
        task166=bundle.task166_result,
        task037=t037,
        tube_outer_diameter_m=produced.structural.candidate.tube_outer_diameter_m,
        tube_pass_count=produced.structural.candidate.tube_pass_count,
        geometry_identity="test",
    )
    result = rate_fixed_geometry_engineering_kernel_v09(
        bindings, pipe.normalized, provider=provider, fouling_scenario="FOULED"
    )
    assert result.provenance.get("rating_binding_mode") == "ENGINEERING_THERMAL_RATING_INPUTS"
    assert result.provenance.get("task037_hash") == t037.result_hash
    assert "CANDIDATE_RATING_BINDINGS" not in str(result.provenance.get("rating_binding_mode"))


def test_full_rating_synthetic_bindings_flag_false() -> None:
    out = run_bench_full_rating("IEC-BENCH-001")
    assert out.provenance.get("synthetic_candidate_bindings_used") == "false"
    assert out.gates is not None
    assert out.gates.rating_computation_valid
    assert out.gates.thermal_solve_success


def test_g06_fouling_scenarios_and_illegal_task037_block() -> None:
    root = Path(__file__).resolve().parents[2]
    provider = CoolPropProvider()
    case = load_general_user_design_case_json(
        (root / "tests/fixtures/v09_iec_bench_001_pinned_case.json").read_text(encoding="utf-8")
    )
    pipe = validate_and_build_solver_handoff(case, provider=provider)
    spec = load_iec_fixed_geometry_spec("IEC-BENCH-001")
    produced = execute_fixed_geometry_producers(
        "IEC-BENCH-001",
        spec,
        normalized=pipe.normalized,
        handoff=pipe.handoff,
        provider=provider,
    )
    bundle = produced.producer.bundle
    assert bundle is not None
    layout = bundle.task021_layout
    for scenario in ("CLEAN", "FOULED"):
        t037 = evaluate_task037(
            build_v08_experimental_task037_request(scenario), layout, bundle.task025_result
        ).success_result
        assert t037 is not None
        bindings = FixedGeometryThermalBindings(
            layout=layout,
            task025=bundle.task025_result,
            task026=bundle.task026_result,
            task166=bundle.task166_result,
            task037=t037,
            tube_outer_diameter_m=produced.structural.candidate.tube_outer_diameter_m,
            tube_pass_count=produced.structural.candidate.tube_pass_count,
            geometry_identity="g06",
        )
        rated = rate_fixed_geometry_engineering_kernel_v09(
            bindings, pipe.normalized, provider=provider, fouling_scenario=scenario
        )
        assert rated.converged
        assert rated.provenance.get("task037_hash") == t037.result_hash
    from dataclasses import replace
    from decimal import Decimal

    clean = build_v08_experimental_task037_request("CLEAN")
    try:
        replace(
            clean,
            inside_fouling_authority=replace(
                clean.inside_fouling_authority,
                fouling_resistance_m2_k_w=Decimal("-1"),
            ),
        )
    except ValueError:
        return
    raise AssertionError("negative fouling must be rejected at Task037 request construction")
