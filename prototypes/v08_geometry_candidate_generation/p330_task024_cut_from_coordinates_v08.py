# ruff: noqa: E501
"""Derive Task024-valid baffle cut from Task021 layout (Stage-14), not discrete cut scan."""

from __future__ import annotations

import itertools
from dataclasses import replace
from decimal import Decimal
from typing import Any

from hexagent.exchangers.shell_tube.baffle_geometry import validate_request as validate_task024
from hexagent.exchangers.shell_tube.baffle_geometry.models import ValidationStatus
from hexagent.exchangers.shell_tube.manufacturable_candidates import service as mc
from hexagent.exchangers.shell_tube.manufacturable_candidates.models import CandidateSpec
from hexagent.exchangers.shell_tube.tube_side_thermal.request import TubeSideThermalRequest
from hexagent.exchangers.shell_tube.tube_side_thermal.stage_pipeline import (
    compute_tube_side_heat_transfer_coefficient,
)
from prototypes.v08_geometry_candidate_generation.baffle_cut_resolution_v08 import (
    enumerate_task024_valid_baffle_cuts,
    resolve_task024_valid_baffle_cut,
)

_VERSION = mc.TASK168_IMPLEMENTATION_SOFTWARE_VERSION
_GIT = "v09-02-p330-cut-from-coordinates"


def first_combo(request) -> tuple[Any, CandidateSpec]:
    auth = mc._authority_map(request)
    dims = tuple(
        mc._sort_values(auth[role].values)
        for role in mc.DIMENSION_ORDER
        if role != "SHELL_GEOMETRY_ID"
    )
    combo = next(itertools.product(request.shell_geometry_catalog.records, *dims))
    candidate = mc._candidate(request, auth, combo[0], tuple(combo[1:]))
    return combo[0], candidate


def layout_for_candidate(request, candidate: CandidateSpec, record) -> tuple[Any, Any]:
    configuration = mc._materialize_candidate_configuration(
        request.task020_configuration, candidate
    )
    layout_out = mc.validate_task021(
        mc._task021_payload(request.evaluation_input_authority, candidate, configuration),
        software_version=_VERSION,
        git_commit=_GIT,
    )
    if layout_out.layout is None:
        raise RuntimeError("TASK-021 did not yield layout")
    geom022 = mc.validate_task022(
        mc._task022_payload(
            request.evaluation_input_authority,
            candidate,
            configuration,
            layout_out.layout,
            record,
        ),
        software_version=_VERSION,
        git_commit=_GIT,
    )
    if geom022.geometry is None:
        raise RuntimeError("TASK-022 geometry missing")
    return layout_out.layout, geom022.geometry


def resolve_baffle_cut_from_coordinates(
    request,
    candidate: CandidateSpec,
    record,
    *,
    layout,
    tube_geometry,
) -> Decimal | None:
    configuration = mc._materialize_candidate_configuration(
        request.task020_configuration, candidate
    )

    def build_payload(cut: Decimal) -> dict[str, object]:
        patched = replace(candidate, baffle_cut_fraction=cut)
        return mc._task024_payload(
            request.evaluation_input_authority,
            patched,
            configuration,
            layout,
            tube_geometry,
            preserve_template_orientation_sequence=False,
        )

    valid_cuts = enumerate_task024_valid_baffle_cuts(build_payload)
    if not valid_cuts:
        return None
    resolved = resolve_task024_valid_baffle_cut(
        build_payload,
        prefer="anchor_nearest_valid",
        anchor=candidate.baffle_cut_fraction,
    )
    if resolved is not None:
        outcome = validate_task024(build_payload(resolved))
        if outcome.status == ValidationStatus.VALID:
            return resolved
    return None


def task026_blocker_detail(request, candidate: CandidateSpec, record) -> dict[str, Any]:
    layout, tube_geometry = layout_for_candidate(request, candidate, record)
    cut = resolve_baffle_cut_from_coordinates(
        request, candidate, record, layout=layout, tube_geometry=tube_geometry
    )
    if cut is None:
        return {
            "status": "NO_TASK024_VALID_CUT",
            "layout_tube_count": int(layout.physical_tube_count),
        }
    patched = replace(candidate, baffle_cut_fraction=cut)
    bundle, failure, last_ok = mc._execute_candidate_chain(
        request,
        patched,
        record,
        include_legacy_task162=False,
        include_legacy_task168_rating_dependencies=False,
    )
    detail: dict[str, Any] = {
        "baffle_cut_from_coordinates": str(cut),
        "layout_tube_count": int(layout.physical_tube_count),
        "producer_last_stage": last_ok.value if last_ok else None,
        "producer_failure": (
            {
                "stage": failure.stage.value,
                "code": failure.code,
                "field_path": failure.field_path,
            }
            if failure
            else None
        ),
    }
    if bundle and bundle.task025_result and failure and failure.field_path == "task026_result":
        raw = request.evaluation_input_authority.task026_request
        if type(raw) is TubeSideThermalRequest:
            req = raw
        else:
            req = mc.build_raw_tube_side_request_envelope(mc._public_value(raw))
        res = compute_tube_side_heat_transfer_coefficient(req, bundle.task025_result)
        detail["task026_result_type"] = type(res).__name__
        if type(res).__name__ == "TubeSideBlockedResult":
            detail["task026_blocker_codes"] = [str(b.code) for b in res.blockers[:8]]
    return detail


__all__ = (
    "resolve_baffle_cut_from_coordinates",
    "task026_blocker_detail",
    "layout_for_candidate",
    "first_combo",
)
