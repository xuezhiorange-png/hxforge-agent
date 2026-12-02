"""Run Task020–Task029 producer boundaries for one already-selected candidate spec.

This module is **not** Task168 discrete search or candidate enumeration. Callers
must supply the final ``CandidateSpec`` and shell record; no geometry is
regenerated or adjusted beyond what the producer templates encode.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from hexagent.exchangers.shell_tube.manufacturable_candidates.models import (
    CandidateSpec,
    CandidateStage,
    Task168Request,
)
from hexagent.exchangers.shell_tube.manufacturable_candidates.service import (
    _execute_candidate_chain,
    _ExecutionBundle,
)
from hexagent.shell_geometry_catalogs.models import ShellGeometryRecord


@dataclass(frozen=True, slots=True)
class ProducerChainStageFailure:
    stage: CandidateStage
    code: str
    field_path: str | None
    message: str


@dataclass(frozen=True, slots=True)
class ProducerChainOutcome:
    bundle: _ExecutionBundle | None
    failure: ProducerChainStageFailure | None
    last_successful_stage: CandidateStage | None


def execute_shell_tube_producer_chain_for_fixed_candidate(
    request: Task168Request,
    candidate: CandidateSpec,
    record: ShellGeometryRecord,
    *,
    include_legacy_task162: bool = False,
    include_legacy_task168_rating_dependencies: bool = False,
    preserve_baffle_orientation_sequence: bool = False,
) -> ProducerChainOutcome:
    """Invoke production producer stages for a fixed candidate (no Task168 search)."""
    bundle, failure, last_successful = _execute_candidate_chain(
        request,
        candidate,
        record,
        include_legacy_task162=include_legacy_task162,
        include_legacy_task168_rating_dependencies=include_legacy_task168_rating_dependencies,
        preserve_baffle_orientation_sequence=preserve_baffle_orientation_sequence,
    )
    if failure is not None:
        return ProducerChainOutcome(
            bundle=None,
            failure=ProducerChainStageFailure(
                stage=failure.stage,
                code=str(failure.code),
                field_path=failure.field_path,
                message=failure.message,
            ),
            last_successful_stage=last_successful,
        )
    return ProducerChainOutcome(
        bundle=bundle,
        failure=None,
        last_successful_stage=last_successful,
    )


def execution_bundle_public(bundle: _ExecutionBundle) -> dict[str, Any]:
    """Expose producer bundle fields for V09 fixed-rating evidence (read-only)."""
    return {
        "physical_tube_count": (
            int(bundle.task021_layout.physical_tube_count)
            if bundle.task021_layout is not None
            and hasattr(bundle.task021_layout, "physical_tube_count")
            else None
        ),
        "task025_internal_area_m2": (
            str(bundle.task025_result.internal_heat_transfer_surface_area_m2)
            if bundle.task025_result is not None
            and hasattr(bundle.task025_result, "internal_heat_transfer_surface_area_m2")
            else None
        ),
    }


__all__ = (
    "ProducerChainOutcome",
    "ProducerChainStageFailure",
    "execute_shell_tube_producer_chain_for_fixed_candidate",
    "execution_bundle_public",
)