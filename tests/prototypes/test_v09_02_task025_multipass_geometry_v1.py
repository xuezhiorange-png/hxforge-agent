"""V09-02 Task025 multi-pass hydraulic geometry gates (002/003)."""

from __future__ import annotations

from decimal import Decimal
from math import pi

from hexagent.exchangers.shell_tube.manufacturable_candidates import service as mc_svc
from hexagent.exchangers.shell_tube.tube_side import evaluate_task025
from hexagent.exchangers.shell_tube.tube_side.valid_result import Task025ValidResult


def _task025_payload(iec_id: str) -> dict[str, object]:
    bench = iec_id.split("-")[-1]
    from pathlib import Path

    from hexagent.exchangers.shell_tube.producer_orchestration.fixed_candidate import (
        import_tube_layout_for_fixed_rating,
    )
    from hexagent.properties.coolprop_provider import CoolPropProvider
    from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
    from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
    from prototypes.v08_geometry_candidate_generation.discrete_space import load_v08_discrete_space
    from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import (
        load_iec_fixed_geometry_spec,
    )
    from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import (
        _discrete_path,
        _fixed_candidate_spec,
        _patch_task025_multipass_evidence,
        build_v08_task168_request,
    )
    from prototypes.v09_thermal_rating.v09_02_geometry_supplement_v1 import load_geometry_supplement

    supplement = load_geometry_supplement(iec_id)
    geom = supplement["geometry_scalars"]
    case = load_general_user_design_case_json(
        Path(f"tests/fixtures/v09_iec_bench_{bench}_pinned_case.json").read_text(encoding="utf-8")
    )
    pipe = validate_and_build_solver_handoff(case, provider=CoolPropProvider())
    spec = load_iec_fixed_geometry_spec(iec_id)
    from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import (
        _patch_task021_envelope,
    )

    t168 = build_v08_task168_request(
        pipe.normalized, pipe.handoff, load_v08_discrete_space(_discrete_path(iec_id))
    )
    t168 = _patch_task025_multipass_evidence(t168, tube_pass_count=spec.tube_passes)
    t168 = _patch_task021_envelope(
        t168,
        Decimal(str(geom["placement_envelope_diameter_m"])),
        evidence_refs=(supplement["authority_id"],),
    )
    record = t168.shell_geometry_catalog.records[0]
    amend = supplement.get("reference_geometry_amendment_candidate") or {}
    if amend.get("shell_id_m"):
        from dataclasses import replace

        record = replace(
            record,
            shell_inside_diameter_m=format(Decimal(str(amend["shell_id_m"])), "f"),
        )
    candidate = _fixed_candidate_spec(t168, shell_record=record)
    layout = import_tube_layout_for_fixed_rating(
        t168,
        candidate,
        iec_id=iec_id,
        expected_tube_count=int(geom["tube_count"]),
    )
    configuration = mc_svc._materialize_candidate_configuration(
        t168.task020_configuration,
        candidate,
    )
    return mc_svc._task025_payload(
        t168.evaluation_input_authority.task025_request_template,
        candidate,
        configuration,
        layout,
        mc_svc.CandidateStage.TUBE_SIDE,
        "test",
    )


def _assert_close(actual: Decimal, expected: float, *, rel: float = 1e-4) -> None:
    assert abs(float(actual) - expected) / expected <= rel


def test_bench_002_task025_multipass_geometry_gate() -> None:
    payload = _task025_payload("IEC-BENCH-002")
    result = evaluate_task025(payload)
    assert isinstance(result, Task025ValidResult)
    di = 0.01575
    n_parallel = 446
    n_total = 892
    l_single = 3.6585
    l_flow = 7.317
    a_flow = n_parallel * pi * di**2 / 4
    a_inner = n_total * pi * di * l_single
    assert result.internal_flow_authority.length_m == Decimal(str(l_flow))
    assert result.heat_transfer_authority.length_m == Decimal(str(l_single))
    _assert_close(result.total_parallel_flow_area_m2, a_flow)
    _assert_close(result.internal_heat_transfer_surface_area_m2, a_inner)


def test_bench_003_task025_multipass_geometry_gate() -> None:
    payload = _task025_payload("IEC-BENCH-003")
    result = evaluate_task025(payload)
    assert isinstance(result, Task025ValidResult)
    di = 0.01575
    n_parallel = 100
    n_total = 400
    l_single = 4.877
    l_flow = 19.508
    a_flow = n_parallel * pi * di**2 / 4
    a_inner = n_total * pi * di * l_single
    assert float(result.internal_flow_authority.length_m) == l_flow
    assert float(result.heat_transfer_authority.length_m) == l_single
    _assert_close(result.total_parallel_flow_area_m2, a_flow)
    _assert_close(result.internal_heat_transfer_surface_area_m2, a_inner)
