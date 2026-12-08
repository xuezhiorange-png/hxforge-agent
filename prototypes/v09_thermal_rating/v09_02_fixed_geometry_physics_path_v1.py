"""DEPRECATED — do not use in production fixed-geometry rating (called Task168 chain)."""

# ruff: noqa: E501

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

from hexagent.canonical_json import canonical_sha256
from hexagent.exchangers.shell_tube.manufacturable_candidates import service as task168
from hexagent.exchangers.shell_tube.manufacturable_candidates.canonical import (
    evaluation_input_authority_hash,
    request_hash,
)
from hexagent.exchangers.shell_tube.manufacturable_candidates.models import DIMENSION_ORDER
from hexagent.exchangers.shell_tube.manufacturable_candidates.variable_shell_r13 import (
    VARIABLE_SHELL_TASK021_PLACEMENT_ENVELOPE_OPT_IN_R13,
)
from hexagent.properties.base import PropertyProvider
from prototypes.v08_general_user_case.pipeline import V08SolverHandoffV1
from prototypes.v08_general_user_case.user_design_case import NormalizedUserDesignCase
from prototypes.v08_geometry_candidate_generation.discrete_space import (
    V08DiscreteSpaceAuthority,
    load_v08_discrete_space,
)
from prototypes.v08_geometry_candidate_generation.structural_bundles import (
    V08StructuralGeometryBundle,
)
from prototypes.v08_geometry_candidate_generation.task168_builder import build_v08_task168_request
from prototypes.v08_thermal_rating.axial_rating_engine_v1 import (
    CandidateRatingBindings,
    build_candidate_rating_bindings,
)

_REPO = Path(__file__).resolve().parents[2]
_DISCRETE_BY_IEC = {
    "IEC-BENCH-001": _REPO / "docs/tasks/evidence/V09-02-iec-bench-001-discrete-space-r1.json",
    "IEC-BENCH-002": _REPO / "docs/tasks/evidence/V09-02-iec-bench-002-discrete-space-r1.json",
    "IEC-BENCH-003": _REPO / "docs/tasks/evidence/V09-02-iec-bench-003-discrete-space-r1.json",
}
_SUPPLEMENT_SUFFIX = "-independent-geometry-supplement-r1.json"
_CHAIN_AUTHORITY = "V09-02-FIXED-GEOMETRY-PRODUCTION-CHAIN-R1"


@dataclass(frozen=True)
class ProductionChainOutcome:
    bindings: CandidateRatingBindings | None
    structural_bundle: V08StructuralGeometryBundle | None
    physical_tube_count: int | None
    area_inner_m2: str | None
    area_outer_m2: str | None
    stage_failure_code: str | None
    stage_failure_field: str | None
    task174_blocker: str | None
    placement_envelope_m: str | None
    disclosure: tuple[str, ...]


def load_geometry_supplement(iec_id: str) -> dict[str, Any]:
    path = _REPO / "docs/tasks/evidence/iec" / f"{iec_id}{_SUPPLEMENT_SUFFIX}"
    if not path.is_file():
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))


def _discrete_space_for_bench(iec_id: str, tube_length_m: Decimal) -> V08DiscreteSpaceAuthority:
    space = load_v08_discrete_space(_DISCRETE_BY_IEC[iec_id])
    axial = json.loads(
        (_REPO / "docs/tasks/evidence/iec" / f"{iec_id}{_SUPPLEMENT_SUFFIX}").read_text()
    )["axial_semantics"]
    if not axial.get("task168_axial_closure_satisfied"):
        ladder = []
        for step in space.tube_baffle_ladder:
            closed_count = int(tube_length_m / step.baffle_spacing_m) - 1
            if closed_count <= 0:
                closed_count = step.baffle_count
            ladder.append(replace(step, baffle_count=closed_count))
        space = replace(space, tube_baffle_ladder=tuple(ladder))
    return space


def _with_envelope(t168: Any, envelope_m: Decimal, *, evidence_refs: tuple[str, ...]) -> Any:
    ev = t168.evaluation_input_authority
    tmpl = dict(ev.task021_request_template)
    pe = dict(tmpl.get("placement_envelope") or {})
    pe["tube_center_envelope_diameter_m"] = format(envelope_m, "f")
    pe["evidence_refs"] = list(evidence_refs)
    tmpl["placement_envelope"] = pe
    ev2 = replace(ev, task021_request_template=tmpl, canonical_hash="")
    ev2 = replace(ev2, canonical_hash=evaluation_input_authority_hash(ev2))
    req = replace(t168, evaluation_input_authority=ev2)
    refs = tuple(ev2.evidence_refs)
    if VARIABLE_SHELL_TASK021_PLACEMENT_ENVELOPE_OPT_IN_R13 not in refs:
        ev2 = replace(
            ev2,
            evidence_refs=refs + (VARIABLE_SHELL_TASK021_PLACEMENT_ENVELOPE_OPT_IN_R13,),
            canonical_hash="",
        )
        ev2 = replace(ev2, canonical_hash=evaluation_input_authority_hash(ev2))
        req = replace(req, evaluation_input_authority=ev2)
    return req


def execute_fixed_geometry_production_chain(
    iec_id: str,
    spec: Any,
    *,
    normalized: NormalizedUserDesignCase,
    handoff: V08SolverHandoffV1,
    provider: PropertyProvider,
) -> ProductionChainOutcome:
    """Run Task168 _execute_candidate_chain once with independent-design envelope (no enumeration)."""
    supplement = load_geometry_supplement(iec_id)
    geom = supplement["geometry_scalars"]
    envelope_m = Decimal(str(geom["placement_envelope_diameter_m"]))
    disclosures: list[str] = (
        supplement.get("approval_status", ""),
        supplement["axial_semantics"]["disclosure"],
    )
    space = _discrete_space_for_bench(iec_id, spec.tube_length_m)
    t168 = build_v08_task168_request(normalized, handoff, space)
    digest = request_hash(t168)
    t168 = _with_envelope(
        t168, envelope_m, evidence_refs=(supplement["authority_id"], _CHAIN_AUTHORITY)
    )
    auth = task168._authority_map(t168)
    combo = tuple(
        task168._sort_values(auth[role].values)[0]
        for role in DIMENSION_ORDER
        if role != "SHELL_GEOMETRY_ID"
    )
    record = t168.shell_geometry_catalog.records[0]
    cand = task168._candidate(t168, auth, record, combo)
    bundle, failure, _ = task168._execute_candidate_chain(
        t168,
        cand,
        record,
        include_legacy_task162=False,
        include_legacy_task168_rating_dependencies=False,
    )
    if failure is not None:
        return ProductionChainOutcome(
            bindings=None,
            structural_bundle=None,
            physical_tube_count=None,
            area_inner_m2=None,
            area_outer_m2=None,
            stage_failure_code=str(failure.code),
            stage_failure_field=failure.field_path or "",
            task174_blocker=None,
            placement_envelope_m=str(envelope_m),
            disclosure=tuple(disclosures),
        )
    n_tubes = int(bundle.task021_layout.physical_tube_count)
    t025 = bundle.task025_result
    a_i = str(getattr(t025, "internal_heat_transfer_surface_area_m2", ""))
    from hexagent.exchangers.shell_tube.overall_heat_transfer_resistance.engineering import (
        compute_outer_to_inner_area_ratio,
    )

    d_o = Decimal(cand.tube_outer_diameter_m)
    d_i = d_o - Decimal("2") * Decimal(cand.tube_wall_thickness_m)
    ratio = compute_outer_to_inner_area_ratio(d_i, d_o)
    a_o = str(Decimal(a_i) * ratio) if a_i else None
    struct = V08StructuralGeometryBundle(
        candidate=cand,
        shell_record=record,
        bundle=bundle,
        task168_request_hash_digest=digest,
    )
    ghash = canonical_sha256(
        {
            "iec_id": iec_id,
            "envelope_m": str(envelope_m),
            "physical_tube_count": n_tubes,
            "authority": _CHAIN_AUTHORITY,
        }
    )
    bindings = build_candidate_rating_bindings(
        struct,
        space_hash=space.content_hash,
        t168_digest=digest,
        normalized=normalized,
        handoff=handoff,
        provider=provider,
        geometry_projection_hash=ghash,
    )
    t174_blocker = None
    if bindings is None:
        t174_blocker = "CANDIDATE_RATING_BINDINGS_BLOCKED"
    return ProductionChainOutcome(
        bindings=bindings,
        structural_bundle=struct,
        physical_tube_count=n_tubes,
        area_inner_m2=a_i,
        area_outer_m2=a_o,
        stage_failure_code=None,
        stage_failure_field=None,
        task174_blocker=t174_blocker,
        placement_envelope_m=str(envelope_m),
        disclosure=tuple(disclosures),
    )


__all__ = [
    "ProductionChainOutcome",
    "execute_fixed_geometry_production_chain",
    "load_geometry_supplement",
]
