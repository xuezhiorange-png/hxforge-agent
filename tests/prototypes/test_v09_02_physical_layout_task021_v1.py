"""Task021 physical layout import gates for IEC benches 002/003."""

from __future__ import annotations

from decimal import Decimal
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
    _patch_task021_envelope,
    _patch_task024_axial_end_zones,
    _patch_task024_baffle_cut,
    build_v08_task168_request,
)
from prototypes.v09_thermal_rating.v09_02_geometry_supplement_v1 import load_geometry_supplement


def _import_layout(iec_id: str) -> int:
    from dataclasses import replace

    spec = load_iec_fixed_geometry_spec(iec_id)
    supp = load_geometry_supplement(iec_id)
    case = load_general_user_design_case_json(
        Path(
            f"tests/fixtures/v09_iec_bench_{iec_id.split('-')[-1].lower()}_pinned_case.json"
        ).read_text()
    )
    pipe = validate_and_build_solver_handoff(case, provider=CoolPropProvider())
    space = load_v08_discrete_space(_discrete_path(iec_id))
    t168 = build_v08_task168_request(pipe.normalized, pipe.handoff, space)
    env = Decimal(str(supp["geometry_scalars"]["placement_envelope_diameter_m"]))
    t168 = _patch_task021_envelope(t168, env, evidence_refs=(supp["authority_id"],))
    axial = supp.get("axial_end_zones_m") or {}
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
    amend = supp.get("reference_geometry_amendment_candidate") or {}
    if amend.get("baffle_cut_fraction"):
        t168 = _patch_task024_baffle_cut(
            t168,
            Decimal(str(amend["baffle_cut_fraction"])),
            evidence_refs=("V09-02-REFERENCE-GEOMETRY-AMENDMENT-CANDIDATE-R1",),
        )
    record = t168.shell_geometry_catalog.records[0]
    if amend.get("shell_id_m"):
        record = replace(record, shell_inside_diameter_m=str(amend["shell_id_m"]))
    cand = _fixed_candidate_spec(t168, shell_record=record)
    expected = int(supp["geometry_scalars"]["tube_count"])
    layout = import_tube_layout_for_fixed_rating(
        t168, cand, iec_id=iec_id, expected_tube_count=expected
    )
    return int(layout.physical_tube_count)


def test_bench_002_task021_accepts_full_tube_count() -> None:
    assert _import_layout("IEC-BENCH-002") == 892


def test_bench_003_task021_accepts_full_tube_count() -> None:
    assert _import_layout("IEC-BENCH-003") == 400
