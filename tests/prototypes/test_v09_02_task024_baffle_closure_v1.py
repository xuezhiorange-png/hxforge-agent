"""Task024 baffle cut / orientation / clearance closure for IEC benches 002/003."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from hexagent.exchangers.shell_tube.baffle_geometry import validate_request as validate_task024
from hexagent.exchangers.shell_tube.baffle_geometry.models import ValidationStatus
from hexagent.exchangers.shell_tube.manufacturable_candidates import service as mc_svc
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
    _ensure_baffle_template_authority,
    _fixed_candidate_spec,
    _patch_task021_envelope,
    _patch_task024_axial_end_zones,
    _patch_task024_baffle_cut,
    _patch_task024_baffle_orientations,
    _patch_task024_manufacturing_clearances,
    build_v08_task168_request,
)
from prototypes.v09_thermal_rating.v09_02_geometry_supplement_v1 import load_geometry_supplement


def _task024_orchestration_payload(iec_id: str) -> dict[str, object]:
    bench = iec_id.split("-")[-1]
    supplement = load_geometry_supplement(iec_id)
    geom = supplement["geometry_scalars"]
    amend = supplement.get("reference_geometry_amendment_candidate") or {}
    case = load_general_user_design_case_json(
        Path(f"tests/fixtures/v09_iec_bench_{bench}_pinned_case.json").read_text(encoding="utf-8")
    )
    pipe = validate_and_build_solver_handoff(case, provider=CoolPropProvider())
    spec = load_iec_fixed_geometry_spec(iec_id)
    axial = supplement.get("axial_end_zones_m") or {}
    space = load_v08_discrete_space(_discrete_path(iec_id))
    t168 = build_v08_task168_request(pipe.normalized, pipe.handoff, space)
    t168 = _patch_task021_envelope(
        t168,
        Decimal(str(geom["placement_envelope_diameter_m"])),
        evidence_refs=(supplement["authority_id"],),
    )
    t168 = _patch_task024_axial_end_zones(
        t168,
        baffle_count=spec.baffle_count,
        tube_length_m=spec.tube_length_m,
        central_spacing_m=Decimal(
            str(axial.get("central_baffle_spacing_m", spec.baffle_spacing_m))
        ),
        inlet_spacing_m=Decimal(str(axial.get("inlet_end_zone_m", spec.baffle_spacing_m))),
        outlet_spacing_m=Decimal(str(axial.get("outlet_end_zone_m", spec.baffle_spacing_m))),
    )
    t168 = _patch_task024_manufacturing_clearances(
        t168,
        shell_to_baffle_diametral_clearance_m=Decimal(str(geom["shell_baffle_clearance_m"])),
        tube_to_baffle_hole_diametral_clearance_m=Decimal(str(geom["tube_baffle_clearance_m"])),
        evidence_refs=(supplement["authority_id"],),
    )
    t168 = _patch_task024_baffle_orientations(t168, baffle_count=spec.baffle_count)
    t168 = _ensure_baffle_template_authority(t168)
    cut = amend.get("baffle_cut_fraction")
    if cut:
        t168 = _patch_task024_baffle_cut(
            t168,
            Decimal(str(cut)),
            evidence_refs=(supplement["authority_id"],),
        )
    record = t168.shell_geometry_catalog.records[0]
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
    geom022 = mc_svc.validate_task022(
        mc_svc._task022_payload(
            t168.evaluation_input_authority,
            candidate,
            configuration,
            layout,
            record,
        ),
        software_version=mc_svc.TASK168_IMPLEMENTATION_SOFTWARE_VERSION,
        git_commit="v09-02-task024-test",
    )
    assert geom022.geometry is not None
    return mc_svc._task024_payload(
        t168.evaluation_input_authority,
        candidate,
        configuration,
        layout,
        geom022.geometry,
        preserve_template_orientation_sequence=True,
    )


_SEALED_TASK168_SHELL_DP_PA = "21432.745056594260080080062812081605952703880503725"


def test_official_identity_uses_admitted_sm_on_any_task168_request() -> None:
    """Bell Sm follows the official identity, not an IEC-only evidence token."""
    from hexagent.exchangers.shell_tube.manufacturable_candidates import (
        validate_request as validate_task168,
    )
    from hexagent.exchangers.shell_tube.manufacturable_candidates.service import (
        _official_v09_admitted_sm,
    )
    from hexagent.execution_identity import frozen_r0_v08_execution
    from tests.exchangers.shell_tube.test_task168_manufacturable_candidates import (
        _real_request,
    )

    request = _real_request()
    assert _official_v09_admitted_sm() is True
    official = validate_task168(request)
    assert official.valid is not None
    official_record = official.valid.candidate_records[0]
    assert official_record.stage.value == "BAFFLE_GEOMETRY"
    assert any(
        "BFG_BAFFLE_HOLE_DISK_INTERSECTS_CUT_BOUNDARY" in blocker.message
        for blocker in official_record.blockers
    )
    assert "shell_dp_pa" not in dict(official_record.metrics)
    with frozen_r0_v08_execution():
        assert _official_v09_admitted_sm() is False
        frozen = validate_task168(request)
    assert frozen.valid is not None
    frozen_dp = dict(frozen.valid.candidate_records[0].metrics)["shell_dp_pa"]
    assert frozen_dp == _SEALED_TASK168_SHELL_DP_PA


def iec_task168(iec_id: str):
    bench = iec_id.split("-")[-1]
    supplement = load_geometry_supplement(iec_id)
    case = load_general_user_design_case_json(
        Path(f"tests/fixtures/v09_iec_bench_{bench}_pinned_case.json").read_text(encoding="utf-8")
    )
    pipe = validate_and_build_solver_handoff(case, provider=CoolPropProvider())
    spec = load_iec_fixed_geometry_spec(iec_id)
    axial = supplement.get("axial_end_zones_m") or {}
    space = load_v08_discrete_space(_discrete_path(iec_id))
    t168 = build_v08_task168_request(pipe.normalized, pipe.handoff, space)
    t168 = _patch_task024_axial_end_zones(
        t168,
        baffle_count=spec.baffle_count,
        tube_length_m=spec.tube_length_m,
        central_spacing_m=Decimal(
            str(axial.get("central_baffle_spacing_m", spec.baffle_spacing_m))
        ),
        inlet_spacing_m=Decimal(str(axial.get("inlet_end_zone_m", spec.baffle_spacing_m))),
        outlet_spacing_m=Decimal(str(axial.get("outlet_end_zone_m", spec.baffle_spacing_m))),
    )
    return _patch_task024_baffle_orientations(t168, baffle_count=spec.baffle_count)


def test_bench_001_task024_independent_cut_passes() -> None:
    payload = _task024_orchestration_payload("IEC-BENCH-001")
    design = payload["design_authority"]
    assert design["baffle_cut_fraction"] == "0.2395290858723456040024757386"
    assert design["shell_to_baffle_diametral_clearance_m"] == "0.0048"
    assert design["tube_to_baffle_hole_diametral_clearance_m"] == "0.0004"
    outcome = validate_task024(payload)
    assert outcome.status == ValidationStatus.VALID
    assert outcome.geometry is not None


def test_bench_002_task024_independent_cut_and_alternating_orientation_passes() -> None:
    payload = _task024_orchestration_payload("IEC-BENCH-002")
    design = payload["design_authority"]
    assert design["baffle_cut_fraction"] == "0.24953848120685"
    assert design["shell_to_baffle_diametral_clearance_m"] == "0.0048"
    assert design["tube_to_baffle_hole_diametral_clearance_m"] == "0.0004"
    orientations = [getattr(o, "value", o) for o in design["orientation_sequence"]]
    assert orientations == ["TOP", "BOTTOM", "TOP", "BOTTOM"]
    outcome = validate_task024(payload)
    assert outcome.status == ValidationStatus.VALID
    assert outcome.geometry is not None


def test_bench_003_task024_amended_shell_and_cut_passes() -> None:
    payload = _task024_orchestration_payload("IEC-BENCH-003")
    design = payload["design_authority"]
    assert design["baffle_cut_fraction"] == "0.25592771303714"
    outcome = validate_task024(payload)
    assert outcome.status == ValidationStatus.VALID
