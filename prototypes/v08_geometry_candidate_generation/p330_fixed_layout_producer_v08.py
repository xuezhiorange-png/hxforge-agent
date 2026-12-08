# ruff: noqa: E501
"""P330 ABC rating via pinned 211-tube layout import (fixed Task021 coordinates)."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from typing import Any

from hexagent.canonical_json import canonical_sha256
from hexagent.exchangers.shell_tube.manufacturable_candidates import service as mc
from hexagent.exchangers.shell_tube.manufacturable_candidates.models import CandidateSpec
from hexagent.exchangers.shell_tube.producer_orchestration.fixed_candidate import (
    execute_shell_tube_producer_chain_for_fixed_candidate,
    import_tube_layout_for_fixed_rating,
)
from prototypes.v08_geometry_candidate_generation.discrete_space import format_engineering_decimal
from prototypes.v08_geometry_candidate_generation.generator import _geometry_projection_hash
from prototypes.v08_geometry_candidate_generation.p330_task024_cut_from_coordinates_v08 import (
    resolve_baffle_cut_from_coordinates,
)
from prototypes.v08_geometry_candidate_generation.structural_bundles import (
    V08StructuralGeometryBundle,
)

P330_LAYOUT_IEC_ID = "P330-580MM-211"
P330_PHYSICAL_TUBE_COUNT = 211


def patch_candidate_from_spec(candidate: CandidateSpec, spec: dict[str, Any]) -> CandidateSpec:
    return replace(
        candidate,
        shell_inside_diameter_m=Decimal(spec["shell_m"]),
        tube_length_m=Decimal(spec["tube_length_m"]),
        baffle_count=int(spec["baffle_count"]),
        baffle_spacing_m=Decimal(spec["baffle_spacing_m"]),
    )


def run_fixed_layout_producer(
    t168_request,
    candidate: CandidateSpec,
    record,
    *,
    cut: Decimal,
) -> tuple[Any, Any | None]:
    patched = replace(candidate, baffle_cut_fraction=cut)
    return execute_shell_tube_producer_chain_for_fixed_candidate(
        t168_request,
        patched,
        record,
        iec_id=P330_LAYOUT_IEC_ID,
        expected_tube_count=P330_PHYSICAL_TUBE_COUNT,
        preserve_baffle_orientation_sequence=False,
    )


def resolve_bell_task024_cut(
    t168_request,
    candidate: CandidateSpec,
    record,
) -> tuple[Decimal | None, dict[str, Any]]:
    """Import pinned layout, scan Task024-valid cuts in Bell domain 0<cut<0.5."""
    probe = replace(candidate, baffle_cut_fraction=Decimal("0.25"))
    configuration = mc._materialize_candidate_configuration(
        t168_request.task020_configuration, probe
    )
    layout = import_tube_layout_for_fixed_rating(
        t168_request,
        probe,
        iec_id=P330_LAYOUT_IEC_ID,
        expected_tube_count=P330_PHYSICAL_TUBE_COUNT,
    )
    geom022 = mc.validate_task022(
        mc._task022_payload(
            t168_request.evaluation_input_authority,
            probe,
            configuration,
            layout,
            record,
        ),
        software_version=mc.TASK168_IMPLEMENTATION_SOFTWARE_VERSION,
        git_commit="v09-02-p330-pinned-layout",
    )
    if geom022.geometry is None:
        return None, {"layout_tube_count": layout.physical_tube_count, "error": "TASK-022_BLOCKED"}
    cut = resolve_baffle_cut_from_coordinates(
        t168_request,
        probe,
        record,
        layout=layout,
        tube_geometry=geom022.geometry,
    )
    meta = {
        "layout_tube_count": int(layout.physical_tube_count),
        "bell_cut_domain": "0<cut<0.5",
        "pinned_layout_authority": P330_LAYOUT_IEC_ID,
    }
    return cut, meta


def structural_bundle_for_rating(
    candidate: CandidateSpec,
    record,
    producer_bundle,
    t168_digest: str,
) -> V08StructuralGeometryBundle:
    return V08StructuralGeometryBundle(
        candidate=candidate,
        shell_record=record,
        bundle=producer_bundle,
        task168_request_hash_digest=t168_digest,
    )


def geometry_projection_hash_for(candidate: CandidateSpec, physical_tube_count: int) -> str:
    return _geometry_projection_hash(
        shell_inside_diameter_m=str(candidate.shell_inside_diameter_m),
        tube_length_m=format_engineering_decimal(candidate.tube_length_m),
        baffle_spacing_m=format_engineering_decimal(candidate.baffle_spacing_m),
        tube_pass_count=int(candidate.tube_pass_count),
        physical_tube_count=physical_tube_count,
    )


def space_hash(filtered_space) -> str:
    return canonical_sha256(
        {
            "authority_id": filtered_space.authority_id,
            "content_hash": filtered_space.content_hash,
            "layout": P330_LAYOUT_IEC_ID,
        }
    )


__all__ = (
    "run_fixed_layout_producer",
    "resolve_bell_task024_cut",
    "patch_candidate_from_spec",
    "structural_bundle_for_rating",
    "geometry_projection_hash_for",
    "space_hash",
    "P330_PHYSICAL_TUBE_COUNT",
    "P330_LAYOUT_IEC_ID",
)
