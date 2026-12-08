"""Producer boundaries for fixed, pre-validated tube layouts (no Task168 search)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from hexagent.exchangers.shell_tube.manufacturable_candidates.models import (
    TASK168_IMPLEMENTATION_SOFTWARE_VERSION,
    CandidateSpec,
    CandidateStage,
    Task168Request,
)
from hexagent.exchangers.shell_tube.manufacturable_candidates.service import (
    _ExecutionBundle,
    _materialize_candidate_configuration,
    _StageFailure,
    _task021_payload,
    execute_producer_stages_from_validated_layout,
)
from hexagent.exchangers.shell_tube.tube_layout import (
    TubeLayout,
    ValidationStatus,
    import_validated_fixed_layout,
    load_positions_from_iec_evidence,
)
from hexagent.shell_geometry_catalogs.models import ShellGeometryRecord

_REPO_ROOT = Path(__file__).resolve().parents[5]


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
    imported_layout: TubeLayout | None = None


def _layout_evidence_path(iec_id: str) -> Path:
    mapping = {
        "IEC-BENCH-001": _REPO_ROOT
        / "docs/tasks/evidence/iec/IEC-BENCH-001-layout-evidence-r1.json",
        "IEC-BENCH-002": _REPO_ROOT
        / "docs/tasks/evidence/iec/IEC-BENCH-002-layout-evidence-r1.json",
        "IEC-BENCH-003": _REPO_ROOT
        / "docs/tasks/evidence/iec/IEC-BENCH-003-layout-evidence-r1.json",
        "P330-580MM-211": _REPO_ROOT
        / "docs/tasks/evidence/V09-02-p330-pinned-layout-580mm-211-r1.json",
    }
    path = mapping.get(iec_id)
    if path is None or not path.is_file():
        raise FileNotFoundError(f"missing layout evidence for {iec_id}")
    return path


def import_tube_layout_for_fixed_rating(
    request: Task168Request,
    candidate: CandidateSpec,
    *,
    iec_id: str,
    expected_tube_count: int,
) -> TubeLayout:
    """Validate and import a read-only fixed layout (Task021 import path)."""
    configuration = _materialize_candidate_configuration(
        request.task020_configuration,
        candidate,
    )
    payload = _task021_payload(
        request.evaluation_input_authority,
        candidate,
        configuration,
    )
    document = json.loads(_layout_evidence_path(iec_id).read_text(encoding="utf-8"))
    if int(document.get("physical_tube_count", expected_tube_count)) != expected_tube_count:
        raise ValueError("layout evidence physical_tube_count does not match expected import")
    positions = load_positions_from_iec_evidence(document)
    tube_passes = int(document.get("tube_passes") or configuration.tube_pass_count)
    per_pass = document.get("tubes_per_pass")
    expected_per_pass: tuple[int, ...] | None = None
    partition = document.get("pass_partition")
    if isinstance(partition, list) and partition:
        expected_per_pass = tuple(int(x) for x in partition)
    elif isinstance(per_pass, int) and tube_passes == 1:
        expected_per_pass = (per_pass,)
    outcome = import_validated_fixed_layout(
        payload,
        positions,
        expected_physical_tube_count=expected_tube_count,
        software_version=TASK168_IMPLEMENTATION_SOFTWARE_VERSION,
        git_commit="v09-02-fixed-layout-import",
        import_evidence_refs=(
            str(document.get("authority_id", "iec-layout-evidence")),
            "V09_02_VALIDATED_FIXED_LAYOUT_IMPORT_R1",
        ),
        tube_pass_count=tube_passes,
        expected_per_pass=expected_per_pass,
    )
    if outcome.status is not ValidationStatus.VALID or outcome.layout is None:
        blockers = ", ".join(entry.code for entry in outcome.blockers)
        raise RuntimeError(f"fixed layout import blocked: {blockers}")
    layout = outcome.layout
    if layout.physical_tube_count != expected_tube_count:
        raise AssertionError("imported TubeLayout physical_tube_count mismatch")
    return layout


def execute_producer_chain_for_validated_layout(
    request: Task168Request,
    candidate: CandidateSpec,
    record: ShellGeometryRecord,
    layout: TubeLayout,
    *,
    include_legacy_task162: bool = False,
    include_legacy_task168_rating_dependencies: bool = False,
    preserve_baffle_orientation_sequence: bool = False,
) -> ProducerChainOutcome:
    """Task022–Task167 producers on a validated layout (**no** Task021 enumeration)."""
    bundle, failure, last_successful = execute_producer_stages_from_validated_layout(
        request,
        candidate,
        record,
        layout,
        include_legacy_task162=include_legacy_task162,
        include_legacy_task168_rating_dependencies=include_legacy_task168_rating_dependencies,
        preserve_baffle_orientation_sequence=preserve_baffle_orientation_sequence,
    )
    if failure is not None:
        return ProducerChainOutcome(
            bundle=bundle,
            failure=ProducerChainStageFailure(
                stage=failure.stage,
                code=str(failure.code),
                field_path=failure.field_path,
                message=failure.message,
            ),
            last_successful_stage=last_successful,
            imported_layout=layout,
        )
    return ProducerChainOutcome(
        bundle=bundle,
        failure=None,
        last_successful_stage=last_successful,
        imported_layout=layout,
    )


def execute_shell_tube_producer_chain_for_fixed_candidate(
    request: Task168Request,
    candidate: CandidateSpec,
    record: ShellGeometryRecord,
    *,
    iec_id: str | None = None,
    expected_tube_count: int | None = None,
    prevalidated_layout: TubeLayout | None = None,
    include_legacy_task162: bool = False,
    include_legacy_task168_rating_dependencies: bool = False,
    preserve_baffle_orientation_sequence: bool = False,
) -> ProducerChainOutcome:
    """Fixed-structure producer path: validated layout import then Task022+ only."""
    layout = prevalidated_layout
    if layout is None:
        if iec_id is None or expected_tube_count is None:
            raise ValueError("iec_id and expected_tube_count required without prevalidated_layout")
        try:
            layout = import_tube_layout_for_fixed_rating(
                request,
                candidate,
                iec_id=iec_id,
                expected_tube_count=expected_tube_count,
            )
        except (_StageFailure, ValueError, RuntimeError) as exc:
            return ProducerChainOutcome(
                bundle=None,
                failure=ProducerChainStageFailure(
                    stage=CandidateStage.TUBE_LAYOUT,
                    code="FIXED_LAYOUT_IMPORT_FAILED",
                    field_path="tube_layout",
                    message=str(exc),
                ),
                last_successful_stage=None,
            )
    return execute_producer_chain_for_validated_layout(
        request,
        candidate,
        record,
        layout,
        include_legacy_task162=include_legacy_task162,
        include_legacy_task168_rating_dependencies=include_legacy_task168_rating_dependencies,
        preserve_baffle_orientation_sequence=preserve_baffle_orientation_sequence,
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
    "execute_producer_chain_for_validated_layout",
    "execute_shell_tube_producer_chain_for_fixed_candidate",
    "execution_bundle_public",
    "import_tube_layout_for_fixed_rating",
)
