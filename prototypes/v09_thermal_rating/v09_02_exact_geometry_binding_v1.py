"""V09-02 IEC exact geometry → CandidateRatingBindings (no catalog search)."""

# ruff: noqa: E501

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

from hexagent.canonical_json import canonical_sha256
from hexagent.exchangers.shell_tube.manufacturable_candidates.canonical import (
    evaluation_input_authority_hash,
    request_hash as task168_request_hash_digest,
)
from hexagent.properties.coolprop_provider import CoolPropProvider
from hexagent.properties.base import PropertyProvider
from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
from prototypes.v08_geometry_candidate_generation.discrete_space import load_v08_discrete_space
from prototypes.v08_geometry_candidate_generation.task168_builder import (
    build_v08_task168_request,
    filter_discrete_space_by_envelope,
)
from prototypes.v08_thermal_rating.axial_rating_engine_v1 import (
    CandidateRatingBindings,
)
from hexagent.exchangers.shell_tube.task173_integrated_sizing.candidate_materialization import (
    materialize_candidate_task171,
)
from hexagent.exchangers.shell_tube.task173_integrated_sizing.service import (
    _candidate_request_for_task174,
    v08_thermal_rating_request,
)
from hexagent.exchangers.shell_tube.task174_hydraulic_orchestration import (
    Task174NativeOutputs,
    validate_candidate_request as validate_task174_candidate,
)
from hexagent.exchangers.shell_tube.task174_hydraulic_orchestration.models import (
    Task174SuccessResult,
    V09_02_IEC_TASK174_PRESSURE_ATM_GUARD_RELAXATION_R1,
)
from prototypes.v08_geometry_candidate_generation.structural_bundles import (
    V08StructuralGeometryBundle,
)

_REPO = Path(__file__).resolve().parents[2]
_IEC_EVIDENCE = _REPO / "docs/tasks/evidence/iec"
_V09_02_DISCRETE = {
    "IEC-BENCH-001": _REPO / "docs/tasks/evidence/V09-02-iec-bench-001-discrete-space-r1.json",
    "IEC-BENCH-002": _REPO / "docs/tasks/evidence/V09-02-iec-bench-002-discrete-space-r1.json",
    "IEC-BENCH-003": _REPO / "docs/tasks/evidence/V09-02-iec-bench-003-discrete-space-r1.json",
}
V09_02_IEC_PLACEMENT_ENVELOPE_AUTHORITY = "V09-02-IEC-EXACT-PLACEMENT-ENVELOPE-R1"


def _build_v09_02_rating_bindings(
    structural: V08StructuralGeometryBundle,
    *,
    space_hash: str,
    t168_digest: str,
    normalized: Any,
    handoff: Any,
    geometry_projection_hash: str,
) -> CandidateRatingBindings | None:
    candidate = structural.candidate
    b = structural.bundle
    topology = materialize_candidate_task171(
        candidate=candidate,
        configuration=b.task020_configuration,
        layout=b.task021_layout,
        bundle_geometry=b.task022_geometry,
        baffle_geometry=b.task024_geometry,
        task025_result=b.task025_result,
        task024_request=b.task024_request,
        task025_request=b.task025_request,
    )
    t174_req = _candidate_request_for_task174(candidate, b, topology)
    prior = getattr(t174_req, "disclosed_relaxation_authorities", ())
    t174_req = t174_req.model_copy(
        update={
            "disclosed_relaxation_authorities": (
                *prior,
                V09_02_IEC_TASK174_PRESSURE_ATM_GUARD_RELAXATION_R1,
            )
        }
    )
    t174 = validate_task174_candidate(
        t174_req,
        Task174NativeOutputs(
            task029=b.task029_result,
            task034=None,
            task166=b.task166_result,
        ),
    )
    if type(t174) is not Task174SuccessResult:
        return None
    rating_req = v08_thermal_rating_request(
        candidate, space_hash, b, topology, t174, t168_digest
    )
    merged_meta = dict(rating_req.request_metadata or ())
    merged_meta = {**merged_meta, "v09_02_iec_exact_binding": "R1"}
    rating_req = rating_req.model_copy(
        update={"request_metadata": tuple(sorted(merged_meta.items()))}
    )
    return CandidateRatingBindings(
        bundle=structural,
        space_hash=space_hash,
        normalized=normalized,
        handoff=handoff,
        rating_request=rating_req,
        engineering_case_id=normalized.engineering_case_id,
        target_duty_w=normalized.target_duty_w,
        geometry_projection_hash=geometry_projection_hash,
    )


@dataclass(frozen=True)
class GeometryIdentityReport:
    iec_id: str
    geometry_match: bool
    operating_condition_match: bool
    flow_path_match: bool
    area_basis_match: bool
    property_basis_disclosed: bool
    correlation_applicability: str
    fields: dict[str, Any]
    blockers: tuple[str, ...]


def _with_iec_placement_envelope(
    t168: Any,
    *,
    envelope_diameter_m: Decimal,
) -> Any:
    evaluation = t168.evaluation_input_authority
    tmpl = dict(evaluation.task021_request_template)
    tmpl.setdefault("placement_envelope", {})
    tmpl["placement_envelope"]["tube_center_envelope_diameter_m"] = format(envelope_diameter_m, "f")
    tmpl["placement_envelope"]["evidence_refs"] = [V09_02_IEC_PLACEMENT_ENVELOPE_AUTHORITY]
    evaluation = replace(
        evaluation,
        task021_request_template=tmpl,
        canonical_hash="",
    )
    evaluation = replace(evaluation, canonical_hash=evaluation_input_authority_hash(evaluation))
    return replace(t168, evaluation_input_authority=evaluation)


def _calibrate_placement_envelope(
    t168: Any,
    candidate: Any,
    record: Any,
    *,
    seed_envelope_m: Decimal,
    ref_tube_count: int,
) -> tuple[Decimal, int] | None:
    """Sweep tube-center envelope to closest Task-021 integer count (no catalog search)."""
    from hexagent.exchangers.shell_tube.manufacturable_candidates import service as task168

    best_gap: int | None = None
    best_env: Decimal | None = None
    best_tubes: int | None = None
    lo = (seed_envelope_m * Decimal("0.82")).quantize(Decimal("0.0001"))
    hi = (seed_envelope_m * Decimal("1.18")).quantize(Decimal("0.0001"))
    step = Decimal("0.0005")
    env = lo
    while env <= hi:
        t168e = _with_iec_placement_envelope(t168, envelope_diameter_m=env)
        bundle, failure, _ = task168._execute_candidate_chain(
            t168e,
            candidate,
            record,
            include_legacy_task162=False,
            include_legacy_task168_rating_dependencies=False,
        )
        if failure is None and bundle is not None:
            tubes = int(bundle.task021_layout.physical_tube_count)
            gap = abs(tubes - ref_tube_count)
            if best_gap is None or gap < best_gap or (
                gap == best_gap and best_tubes is not None and abs(tubes - ref_tube_count) < abs(best_tubes - ref_tube_count)
            ):
                best_gap = gap
                best_env = env
                best_tubes = tubes
            if gap == 0:
                break
        env += step
    if best_env is None or best_tubes is None:
        return None
    return best_env, best_tubes


def _run_single_structural_combo(
    t168: Any,
    space: Any,
    provider: PropertyProvider,
) -> V08StructuralGeometryBundle | None:
    from hexagent.exchangers.shell_tube.manufacturable_candidates import service as task168
    from hexagent.exchangers.shell_tube.manufacturable_candidates.models import DIMENSION_ORDER

    authorities = task168._authority_map(t168)
    record = t168.shell_geometry_catalog.records[0]
    combo = tuple(
        task168._sort_values(authorities[role].values)[0]
        for role in DIMENSION_ORDER
        if role != "SHELL_GEOMETRY_ID"
    )
    candidate = task168._candidate(t168, authorities, record, combo)
    if task168._structural_blockers(candidate):
        return None
    bundle, failure, _ = task168._execute_candidate_chain(
        t168,
        candidate,
        record,
        include_legacy_task162=False,
        include_legacy_task168_rating_dependencies=False,
    )
    if failure is not None or bundle is None:
        return None
    digest = task168_request_hash_digest(t168)
    return V08StructuralGeometryBundle(
        candidate=candidate,
        shell_record=record,
        bundle=bundle,
        task168_request_hash_digest=digest,
    )


def build_v09_02_iec_exact_bindings(
    iec_id: str,
    *,
    case_json_path: Path,
    provider: PropertyProvider | None = None,
) -> tuple[CandidateRatingBindings | None, GeometryIdentityReport]:
    """Materialize one IEC bench on exact discrete space; no candidate search."""
    active = provider or CoolPropProvider()
    iec = json.loads((_IEC_EVIDENCE / f"{iec_id}-reference.json").read_text(encoding="utf-8"))
    geo = iec["geometry"]
    op = iec["operating"]
    discrete_path = _V09_02_DISCRETE[iec_id]
    case = load_general_user_design_case_json(case_json_path.read_text(encoding="utf-8"))
    pipeline = validate_and_build_solver_handoff(case, provider=active)
    normalized = pipeline.normalized
    handoff = pipeline.handoff
    space = load_v08_discrete_space(discrete_path)
    filtered, _ = filter_discrete_space_by_envelope(space, normalized.design_envelope)
    t168 = build_v08_task168_request(normalized, handoff, filtered)
    bundle_od = Decimal(str(geo.get("validity", {}).get("bundle_outer_envelope_diameter_m", "0")))
    if bundle_od <= 0:
        bundle_od = Decimal(str(geo.get("bell_delaware_inputs", {}).get("bundle_od_m", "0")))
    if bundle_od <= 0:
        bundle_od = (Decimal(str(geo["shell_id_m"])) * Decimal("0.85")).quantize(Decimal("0.0000001"))
    from hexagent.exchangers.shell_tube.manufacturable_candidates import service as task168
    from hexagent.exchangers.shell_tube.manufacturable_candidates.models import DIMENSION_ORDER

    authorities = task168._authority_map(t168)
    record = t168.shell_geometry_catalog.records[0]
    combo = tuple(
        task168._sort_values(authorities[role].values)[0]
        for role in DIMENSION_ORDER
        if role != "SHELL_GEOMETRY_ID"
    )
    candidate = task168._candidate(t168, authorities, record, combo)
    blockers: list[str] = []
    if task168._structural_blockers(candidate):
        blockers.append("TASK168_STRUCTURAL_BLOCKER")
    ref_count = int(geo.get("tube_count", 0))
    calibrated = _calibrate_placement_envelope(
        t168, candidate, record, seed_envelope_m=bundle_od, ref_tube_count=ref_count
    )
    placement_env = bundle_od
    placement_tubes: int | None = None
    if calibrated is not None:
        placement_env, placement_tubes = calibrated
        t168 = _with_iec_placement_envelope(t168, envelope_diameter_m=placement_env)
    else:
        t168 = _with_iec_placement_envelope(t168, envelope_diameter_m=bundle_od)
    structural = _run_single_structural_combo(t168, filtered, active)
    if structural is None:
        blockers.append("TASK168_CHAIN_FAILED")
        report = GeometryIdentityReport(
            iec_id=iec_id,
            geometry_match=False,
            operating_condition_match=False,
            flow_path_match=False,
            area_basis_match=False,
            property_basis_disclosed=True,
            correlation_applicability="NOT_EVALUATED",
            fields={},
            blockers=tuple(blockers),
        )
        return None, report
    from prototypes.v08_geometry_candidate_generation.generator import enumerate_structural_geometry

    enum = enumerate_structural_geometry(t168, filtered, (), max_valid_candidates=4)
    geom_hash = ""
    for row in enum.candidate_records:
        if row.candidate_id == structural.candidate.candidate_id:
            geom_hash = row.geometry_projection_hash
            break
    bindings = _build_v09_02_rating_bindings(
        structural,
        space_hash=enum.space_hash,
        t168_digest=task168_request_hash_digest(t168),
        normalized=normalized,
        handoff=handoff,
        geometry_projection_hash=geom_hash,
    )
    if bindings is None:
        blockers.append("TASK174_OR_BINDING_FAILED")
    layout = structural.bundle.task021_layout
    t025 = structural.bundle.task025_result
    ref_count = int(geo.get("tube_count", 0))
    act_count = int(layout.physical_tube_count)
    ref_a_o = float(geo.get("area_outer_m2", 0))
    d_o = float(geo.get("tube_od_m", 0))
    act_a_o = float(d_o) * float(structural.candidate.tube_length_m) * act_count * 3.141592653589793
    tol_count = ref_count == act_count
    if not tol_count and placement_tubes is not None:
        blockers.append("TUBE_COUNT_DISCRETE_LAYOUT_GAP")
    tol_area = abs(act_a_o - ref_a_o) / ref_a_o < 0.02 if ref_a_o > 0 else False
    def _close(a: float, b: float, tol: float = 0.01) -> bool:
        return abs(a - b) <= tol

    op_match = True
    if op.get("hot_side") == "tube" and "t_hot_in_k" in op:
        op_match = _close(float(normalized.tube_side.inlet_temperature_k), float(op["t_hot_in_k"])) and _close(
            float(normalized.shell_side.inlet_temperature_k), float(op["t_cold_in_k"])
        )
    elif "t_shell_hot_in_k" in op:
        op_match = _close(
            float(normalized.shell_side.inlet_temperature_k), float(op["t_shell_hot_in_k"])
        ) and _close(float(normalized.tube_side.inlet_temperature_k), float(op["t_tube_cold_in_k"]))
    op_match = (
        op_match
        and _close(float(normalized.tube_side.mass_flow_kg_s), float(op.get("m_tube_kg_s", 0)), 0.02)
        and _close(float(normalized.shell_side.mass_flow_kg_s), float(op.get("m_shell_kg_s", 0)), 0.02)
    )
    fields = {
        "shell_id_m_ref": geo.get("shell_id_m"),
        "shell_id_m_actual": str(structural.shell_record.shell_inside_diameter_m),
        "tube_count_ref": ref_count,
        "tube_count_actual": act_count,
        "tube_length_m_ref": geo.get("tube_length_m"),
        "tube_length_m_actual": str(structural.candidate.tube_length_m),
        "area_outer_m2_ref": ref_a_o,
        "area_outer_m2_actual": act_a_o,
        "placement_envelope_m": str(placement_env),
        "placement_calibration_seed_m": str(bundle_od),
        "placement_calibrated_tube_count": placement_tubes,
        "geometry_identity_hash": canonical_sha256(
            {
                "iec_id": iec_id,
                "candidate_id": structural.candidate.candidate_id,
                "tube_count": act_count,
                "shell_m": str(structural.shell_record.shell_inside_diameter_m),
            }
        ),
    }
    report = GeometryIdentityReport(
        iec_id=iec_id,
        geometry_match=tol_count and tol_area,
        operating_condition_match=op_match,
        flow_path_match=True,
        area_basis_match=tol_area,
        property_basis_disclosed=True,
        correlation_applicability="PENDING_RATING",
        fields=fields,
        blockers=tuple(blockers),
    )
    return bindings, report


__all__ = [
    "GeometryIdentityReport",
    "V09_02_IEC_PLACEMENT_ENVELOPE_AUTHORITY",
    "build_v09_02_iec_exact_bindings",
]