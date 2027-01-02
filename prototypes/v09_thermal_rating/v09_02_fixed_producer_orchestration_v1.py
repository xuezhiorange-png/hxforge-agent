"""V09-02 fixed-geometry producer orchestration (no Task168 search / no layout regeneration)."""

# ruff: noqa: E501

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

from hexagent.exchangers.shell_tube.manufacturable_candidates import (
    service as task168_materializers,
)
from hexagent.exchangers.shell_tube.manufacturable_candidates.canonical import (
    evaluation_input_authority_hash,
    request_hash,
)
from hexagent.exchangers.shell_tube.manufacturable_candidates.models import (
    DIMENSION_ORDER,
    CandidateSpec,
)
from hexagent.exchangers.shell_tube.manufacturable_candidates.v09_fixed_geometry_r1 import (
    V09_02_FIXED_BAFFLE_TEMPLATE_AUTHORITY_R1,
    V09_02_FIXED_GEOMETRY_AXIAL_END_ZONES_R1,
    V09_02_FIXED_GEOMETRY_PRODUCER_ORCHESTRATION_R1,
    V09_02_PHYSICAL_BAFFLE_ORIENTATION_SEQUENCE_R1,
    V09_02_STRAIGHT_TUBE_EVEN_MULTIPASS_TUBE_SIDE_R1,
)
from hexagent.exchangers.shell_tube.producer_orchestration import (
    ProducerChainOutcome,
    execute_shell_tube_producer_chain_for_fixed_candidate,
    execution_bundle_public,
)
from hexagent.properties.base import PropertyProvider
from prototypes.v08_general_user_case.pipeline import V08SolverHandoffV1
from prototypes.v08_general_user_case.user_design_case import NormalizedUserDesignCase
from prototypes.v08_geometry_candidate_generation.discrete_space import load_v08_discrete_space
from prototypes.v08_geometry_candidate_generation.structural_bundles import (
    V08StructuralGeometryBundle,
)
from prototypes.v08_geometry_candidate_generation.task168_builder import build_v08_task168_request
from prototypes.v09_thermal_rating.v09_02_geometry_supplement_v1 import load_geometry_supplement

_REPO = Path(__file__).resolve().parents[2]
_DISCRETE_BY_IEC = {
    "IEC-BENCH-001": _REPO / "docs/tasks/evidence/V09-02-iec-bench-001-discrete-space-r1.json",
    "IEC-BENCH-002": _REPO / "docs/tasks/evidence/V09-02-iec-bench-002-discrete-space-r1.json",
    "IEC-BENCH-003": _REPO / "docs/tasks/evidence/V09-02-iec-bench-003-discrete-space-r1.json",
}
_ORCHESTRATION_AUTHORITY = V09_02_FIXED_GEOMETRY_PRODUCER_ORCHESTRATION_R1


@dataclass(frozen=True)
class FixedProducerOutcome:
    structural: V08StructuralGeometryBundle | None
    producer: ProducerChainOutcome
    physical_tube_count: int | None
    area_inner_m2: str | None
    area_outer_m2: str | None
    placement_envelope_m: str | None
    task168_digest: str | None
    disclosure: tuple[str, ...]
    relative_roughness: str | None = None
    property_density_kg_m3: str | None = None


def _discrete_path(iec_id: str) -> Path:
    path = _DISCRETE_BY_IEC.get(iec_id)
    if path is None or not path.is_file():
        raise FileNotFoundError(f"missing discrete space for {iec_id}")
    return path


def _fixed_candidate_spec(
    t168_request: Any,
    *,
    shell_record: Any,
) -> CandidateSpec:
    auth = task168_materializers._authority_map(t168_request)
    combo = tuple(
        task168_materializers._sort_values(auth[role].values)[0]
        for role in DIMENSION_ORDER
        if role != "SHELL_GEOMETRY_ID"
    )
    return task168_materializers._candidate(t168_request, auth, shell_record, combo)


def _patch_task021_envelope(
    t168: Any,
    envelope_m: Decimal,
    *,
    evidence_refs: tuple[str, ...],
) -> Any:
    ev = t168.evaluation_input_authority
    tmpl = dict(cast(dict[str, Any], deepcopy(ev.task021_request_template)))
    pe = dict(cast(dict[str, Any], tmpl.get("placement_envelope") or {}))
    pe["tube_center_envelope_diameter_m"] = format(envelope_m, "f")
    pe["evidence_refs"] = list(evidence_refs)
    tmpl["placement_envelope"] = pe
    ev2 = replace(ev, task021_request_template=tmpl, canonical_hash="")
    ev2 = replace(ev2, canonical_hash=evaluation_input_authority_hash(ev2))
    # Do not opt into VARIABLE_SHELL 0.9×shell envelope override here: fixed IEC layouts
    # supply an explicit tube-center envelope diameter that must match layout evidence.
    return replace(t168, evaluation_input_authority=ev2)


def _patch_task025_multipass_evidence(t168: Any, *, tube_pass_count: int) -> Any:
    if tube_pass_count <= 1:
        return t168
    from collections.abc import Mapping

    ev = t168.evaluation_input_authority
    raw = ev.task025_request_template
    if not isinstance(raw, Mapping):
        return t168
    tmpl = dict(raw)
    refs = list(tmpl.get("evidence_refs") or ())
    for marker in (
        V09_02_STRAIGHT_TUBE_EVEN_MULTIPASS_TUBE_SIDE_R1,
        V09_02_FIXED_GEOMETRY_PRODUCER_ORCHESTRATION_R1,
    ):
        if marker not in refs:
            refs.append(marker)
    tmpl["evidence_refs"] = refs
    ev2 = replace(ev, task025_request_template=tmpl, canonical_hash="")
    ev2 = replace(ev2, canonical_hash=evaluation_input_authority_hash(ev2))
    return replace(t168, evaluation_input_authority=ev2)


def _ensure_baffle_template_authority(t168: Any) -> Any:
    ev = t168.evaluation_input_authority
    refs = tuple(ev.evidence_refs)
    if V09_02_FIXED_BAFFLE_TEMPLATE_AUTHORITY_R1 not in refs:
        ev = replace(
            ev,
            evidence_refs=refs + (V09_02_FIXED_BAFFLE_TEMPLATE_AUTHORITY_R1,),
            canonical_hash="",
        )
        ev = replace(ev, canonical_hash=evaluation_input_authority_hash(ev))
        t168 = replace(t168, evaluation_input_authority=ev)
    return t168


def _patch_task024_baffle_orientations(t168: Any, *, baffle_count: int) -> Any:
    from hexagent.exchangers.shell_tube.baffle_geometry.models import (
        BaffleGeometryRequest,
        BaffleOrientation,
    )

    ev = t168.evaluation_input_authority
    raw = ev.task024_request_template
    if not isinstance(raw, BaffleGeometryRequest) or baffle_count < 1:
        return t168
    sequence = tuple(
        BaffleOrientation.TOP if index % 2 == 0 else BaffleOrientation.BOTTOM
        for index in range(baffle_count)
    )
    design = raw.design_authority
    design_refs = tuple(design.evidence_refs)
    if V09_02_PHYSICAL_BAFFLE_ORIENTATION_SEQUENCE_R1 not in design_refs:
        design_refs = design_refs + (V09_02_PHYSICAL_BAFFLE_ORIENTATION_SEQUENCE_R1,)
    new_design = replace(
        design,
        orientation_sequence=sequence,
        evidence_refs=design_refs,
    )
    new_t024 = replace(raw, design_authority=new_design)
    ev2 = replace(ev, task024_request_template=new_t024, canonical_hash="")
    ev2 = replace(ev2, canonical_hash=evaluation_input_authority_hash(ev2))
    return replace(t168, evaluation_input_authority=ev2)


def _patch_task024_manufacturing_clearances(
    t168: Any,
    *,
    shell_to_baffle_diametral_clearance_m: Decimal,
    tube_to_baffle_hole_diametral_clearance_m: Decimal,
    evidence_refs: tuple[str, ...],
) -> Any:
    from hexagent.exchangers.shell_tube.baffle_geometry.models import BaffleGeometryRequest

    ev = t168.evaluation_input_authority
    raw = ev.task024_request_template
    if not isinstance(raw, BaffleGeometryRequest):
        return t168
    design = raw.design_authority
    new_design = replace(
        design,
        shell_to_baffle_diametral_clearance_m=format(shell_to_baffle_diametral_clearance_m, "f"),
        tube_to_baffle_hole_diametral_clearance_m=format(
            tube_to_baffle_hole_diametral_clearance_m, "f"
        ),
        evidence_refs=tuple(dict.fromkeys((*design.evidence_refs, *evidence_refs))),
    )
    new_t024 = replace(raw, design_authority=new_design)
    ev2 = replace(ev, task024_request_template=new_t024, canonical_hash="")
    ev2 = replace(ev2, canonical_hash=evaluation_input_authority_hash(ev2))
    return replace(t168, evaluation_input_authority=ev2)


def _patch_task024_baffle_cut(
    t168: Any,
    baffle_cut: Decimal,
    *,
    evidence_refs: tuple[str, ...],
) -> Any:
    from hexagent.exchangers.shell_tube.baffle_geometry.models import BaffleGeometryRequest

    ev = t168.evaluation_input_authority
    raw = ev.task024_request_template
    if not isinstance(raw, BaffleGeometryRequest):
        return t168
    design = raw.design_authority
    new_design = replace(
        design,
        baffle_cut_fraction=format(baffle_cut, "f"),
        evidence_refs=tuple(dict.fromkeys((*design.evidence_refs, *evidence_refs))),
    )
    new_t024 = replace(raw, design_authority=new_design)
    ev2 = replace(ev, task024_request_template=new_t024, canonical_hash="")
    ev2 = replace(ev2, canonical_hash=evaluation_input_authority_hash(ev2))
    return replace(t168, evaluation_input_authority=ev2)


def _patch_task024_axial_end_zones(
    t168: Any,
    *,
    baffle_count: int,
    tube_length_m: Decimal,
    central_spacing_m: Decimal,
    inlet_spacing_m: Decimal,
    outlet_spacing_m: Decimal,
) -> Any:
    from hexagent.exchangers.shell_tube.baffle_geometry.models import BaffleGeometryRequest

    ev = t168.evaluation_input_authority
    raw = ev.task024_request_template
    if not isinstance(raw, BaffleGeometryRequest):
        return t168
    if baffle_count < 1:
        return t168
    from hexagent.exchangers.shell_tube.manufacturable_candidates.v09_fixed_geometry_r1 import (
        V09_02_PHYSICAL_BAFFLE_SPACING_ORDER_R1,
    )

    # Physical axial order [L_in, B×(N_b−1), L_out] with span closure on tube_length_m.
    central_count = max(baffle_count - 1, 0)
    sequence = [format(inlet_spacing_m, "f")]
    sequence.extend(format(central_spacing_m, "f") for _ in range(central_count))
    sequence.append(format(outlet_spacing_m, "f"))
    drift = tube_length_m - sum(Decimal(item) for item in sequence)
    tolerance = Decimal("1e-9")
    if abs(drift) > tolerance:
        raise ValueError(
            "axial spacing sequence does not close tube_length_m without silent end-segment adjustment"
        )
    design = raw.design_authority
    design_refs = tuple(design.evidence_refs)
    if V09_02_PHYSICAL_BAFFLE_SPACING_ORDER_R1 not in design_refs:
        design_refs = design_refs + (V09_02_PHYSICAL_BAFFLE_SPACING_ORDER_R1,)
    new_design = replace(
        design,
        spacing_sequence_m=tuple(sequence),
        evidence_refs=design_refs,
    )
    new_t024 = replace(raw, design_authority=new_design)
    ev_refs = tuple(ev.evidence_refs)
    if V09_02_FIXED_GEOMETRY_AXIAL_END_ZONES_R1 not in ev_refs:
        ev_refs = ev_refs + (V09_02_FIXED_GEOMETRY_AXIAL_END_ZONES_R1,)
    ev2 = replace(
        ev,
        task024_request_template=new_t024,
        evidence_refs=ev_refs,
        canonical_hash="",
    )
    ev2 = replace(ev2, canonical_hash=evaluation_input_authority_hash(ev2))
    return replace(t168, evaluation_input_authority=ev2)


def execute_fixed_geometry_producers(
    iec_id: str,
    spec: Any,
    *,
    normalized: NormalizedUserDesignCase,
    handoff: V08SolverHandoffV1,
    provider: PropertyProvider,
) -> FixedProducerOutcome:
    """Run Task021–Task029 producers using supplement envelope (no Task168 chain API)."""
    del provider  # reserved for future property-bound templates
    supplement = load_geometry_supplement(iec_id)
    geom = supplement["geometry_scalars"]
    envelope_m = Decimal(str(geom["placement_envelope_diameter_m"]))
    axial = supplement.get("axial_end_zones_m") or {}
    central_b = Decimal(str(axial.get("central_baffle_spacing_m", spec.baffle_spacing_m)))
    inlet_b = Decimal(str(axial.get("inlet_end_zone_m", central_b)))
    outlet_b = Decimal(str(axial.get("outlet_end_zone_m", central_b)))
    disclosures = (
        str(supplement.get("approval_status", "")),
        supplement.get("design_basis", ""),
    )
    space = load_v08_discrete_space(_discrete_path(iec_id))
    t168 = build_v08_task168_request(normalized, handoff, space)
    t168 = _patch_task025_multipass_evidence(t168, tube_pass_count=int(spec.tube_passes))
    t168 = _patch_task021_envelope(
        t168,
        envelope_m,
        evidence_refs=(supplement["authority_id"], _ORCHESTRATION_AUTHORITY),
    )
    t168 = _patch_task024_axial_end_zones(
        t168,
        baffle_count=spec.baffle_count,
        tube_length_m=spec.tube_length_m,
        central_spacing_m=central_b,
        inlet_spacing_m=inlet_b,
        outlet_spacing_m=outlet_b,
    )
    clearance_refs = (supplement["authority_id"], _ORCHESTRATION_AUTHORITY)
    shell_baffle_clear = Decimal(str(geom.get("shell_baffle_clearance_m", "0.0048")))
    tube_baffle_clear = Decimal(str(geom.get("tube_baffle_clearance_m", "0.0004")))
    t168 = _patch_task024_manufacturing_clearances(
        t168,
        shell_to_baffle_diametral_clearance_m=shell_baffle_clear,
        tube_to_baffle_hole_diametral_clearance_m=tube_baffle_clear,
        evidence_refs=clearance_refs,
    )
    amend = supplement.get("reference_geometry_amendment_candidate") or {}
    amend_refs = (supplement["authority_id"], "V09-02-REFERENCE-GEOMETRY-AMENDMENT-CANDIDATE-R1")
    t168 = _patch_task024_baffle_orientations(t168, baffle_count=spec.baffle_count)
    t168 = _ensure_baffle_template_authority(t168)
    cut_frac = amend.get("baffle_cut_fraction") or amend.get("independent_baffle_cut_fraction")
    if cut_frac:
        t168 = _patch_task024_baffle_cut(
            t168,
            Decimal(str(cut_frac)),
            evidence_refs=amend_refs,
        )
    digest = request_hash(t168)
    record = t168.shell_geometry_catalog.records[0]
    if amend.get("shell_id_m"):
        record = replace(
            record,
            shell_inside_diameter_m=format(Decimal(str(amend["shell_id_m"])), "f"),
        )
    candidate = _fixed_candidate_spec(t168, shell_record=record)
    producer = execute_shell_tube_producer_chain_for_fixed_candidate(
        t168,
        candidate,
        record,
        iec_id=iec_id,
        expected_tube_count=int(geom.get("tube_count") or 0),
        include_legacy_task162=False,
        include_legacy_task168_rating_dependencies=False,
        preserve_baffle_orientation_sequence=True,
    )
    relative_roughness = _relative_roughness(t168, producer.bundle)
    property_density = _property_density(t168)
    thermal_without_task027 = (
        producer.failure is not None
        and producer.bundle is not None
        and producer.failure.field_path == "task027.result"
        and producer.bundle.task025_result is not None
        and producer.bundle.task026_result is not None
        and producer.bundle.task166_result is not None
    )
    if (producer.failure is not None and not thermal_without_task027) or producer.bundle is None:
        return FixedProducerOutcome(
            structural=None,
            producer=producer,
            physical_tube_count=None,
            area_inner_m2=None,
            area_outer_m2=None,
            placement_envelope_m=str(envelope_m),
            task168_digest=digest,
            disclosure=disclosures,
            relative_roughness=relative_roughness,
            property_density_kg_m3=property_density,
        )
    pub = execution_bundle_public(producer.bundle)
    from hexagent.exchangers.shell_tube.overall_heat_transfer_resistance.engineering import (
        compute_outer_to_inner_area_ratio,
    )

    a_i = pub.get("task025_internal_area_m2")
    d_o = candidate.tube_outer_diameter_m
    d_i = d_o - Decimal("2") * candidate.tube_wall_thickness_m
    a_o = None
    if a_i:
        ratio = compute_outer_to_inner_area_ratio(d_i, d_o)
        a_o = str(Decimal(a_i) * ratio)
    struct = V08StructuralGeometryBundle(
        candidate=candidate,
        shell_record=record,
        bundle=producer.bundle,
        task168_request_hash_digest=digest,
    )
    return FixedProducerOutcome(
        structural=struct,
        producer=producer,
        physical_tube_count=pub.get("physical_tube_count"),
        area_inner_m2=a_i,
        area_outer_m2=a_o,
        placement_envelope_m=str(envelope_m),
        task168_digest=digest,
        disclosure=disclosures,
        relative_roughness=relative_roughness,
        property_density_kg_m3=property_density,
    )


def _relative_roughness(t168: Any, bundle: Any) -> str | None:
    t025 = getattr(bundle, "task025_result", None)
    authority = getattr(t168, "evaluation_input_authority", None)
    roughness = getattr(authority, "task027_roughness_authority", None)
    diameter = getattr(t025, "hydraulic_diameter_m", None)
    if roughness is None or diameter is None:
        return None
    from prototypes.v07_general_rating_sizing_mvp.experimental_transitional_tube_hydraulic import (
        resolve_relative_roughness,
    )

    relative, blockers = resolve_relative_roughness(roughness, diameter)
    if blockers or relative is None:
        return None
    return str(relative)


def _property_density(t168: Any) -> str | None:
    authority = getattr(t168, "evaluation_input_authority", None)
    props = getattr(authority, "task027_property_snapshot", None)
    density = getattr(props, "density_kg_m3", None)
    if density is None:
        return None
    return str(density)


__all__ = (
    "FixedProducerOutcome",
    "execute_fixed_geometry_producers",
)
