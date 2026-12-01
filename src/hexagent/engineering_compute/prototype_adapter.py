"""Sole import boundary for legacy ``prototypes`` (V08 runtime). Official service must use this module only."""

# ruff: noqa: E501, I001

from __future__ import annotations

from dataclasses import asdict
from typing import Any, TypeAlias, cast

from hexagent.engineering_compute.boundary_types import (
    CaseValidationBlocked,
    KernelMatrixReportView,
    ParsedUserDesignCase,
    SolverHandoffPipelineView,
)
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_thermal_rating.v08_independent_engineering_rating_kernel_v1 import (
    KernelThermalRatingResult as V08KernelThermalRatingResult,
)
from prototypes.v09_thermal_rating.v09_independent_engineering_rating_kernel_v1 import (
    KernelThermalRatingResult as V09KernelThermalRatingResult,
)

OfficialKernelThermalRatingResult: TypeAlias = (
    V08KernelThermalRatingResult | V09KernelThermalRatingResult
)

# Authority IDs re-exported for provenance on the official side (values sourced from V08 kernel).
KERNEL_AUTHORITY_ID: str
V09_KERNEL_AUTHORITY_ID: str
V08_KERNEL_AUTHORITY_ID: str
HYDRAULIC_AUTHORITY_ID: str

from hexagent.engineering_compute.constants import (  # noqa: E402
    OFFICIAL_RATING_ENGINE_KEY,
    V08_LEGACY_RATING_ENGINE_KEY,
)
from prototypes.v08_thermal_rating.v08_independent_engineering_rating_kernel_v1 import (  # noqa: E402
    KERNEL_AUTHORITY_ID as _V08_KERNEL_AUTHORITY_ID,
    rate_candidate_engineering_kernel_v1 as _rate_v08,
)
from prototypes.v08_thermal_rating.v08_kernel_hydraulic_integration_v1 import (  # noqa: E402
    HYDRAULIC_AUTHORITY_ID as _HYDRAULIC_AUTHORITY_ID,
)
from prototypes.v09_thermal_rating.v09_independent_engineering_rating_kernel_v1 import (  # noqa: E402
    KERNEL_AUTHORITY_ID as _V09_KERNEL_AUTHORITY_ID,
    rate_candidate_engineering_kernel_v09 as _rate_v09,
)

V08_KERNEL_AUTHORITY_ID = _V08_KERNEL_AUTHORITY_ID
V09_KERNEL_AUTHORITY_ID = _V09_KERNEL_AUTHORITY_ID
KERNEL_AUTHORITY_ID = _V09_KERNEL_AUTHORITY_ID
HYDRAULIC_AUTHORITY_ID = _HYDRAULIC_AUTHORITY_ID


def rate_candidate_for_official_engine(
    bindings: Any,
    normalized: Any,
    *,
    provider: CoolPropProvider,
    rating_engine: str,
) -> OfficialKernelThermalRatingResult:
    """Single thermal rating entry — shared by CLI, API, and SSE."""
    key = (
        rating_engine
        if rating_engine in (OFFICIAL_RATING_ENGINE_KEY, V08_LEGACY_RATING_ENGINE_KEY)
        else OFFICIAL_RATING_ENGINE_KEY
    )
    if key == V08_LEGACY_RATING_ENGINE_KEY:
        return cast(
            OfficialKernelThermalRatingResult, _rate_v08(bindings, normalized, provider=provider)
        )
    return cast(
        OfficialKernelThermalRatingResult, _rate_v09(bindings, normalized, provider=provider)
    )


def form_fields_to_case_json(form_fields: dict[str, Any]) -> str:
    from prototypes.v08_thermal_rating.web.case_builder import form_to_case_json

    return cast(str, form_to_case_json(form_fields))


def load_parsed_user_design_case(case_json_text: str) -> ParsedUserDesignCase:
    from prototypes.v08_general_user_case.loader import load_general_user_design_case_json

    return load_general_user_design_case_json(case_json_text)


def build_solver_handoff_pipeline(
    case: ParsedUserDesignCase,
    *,
    provider: CoolPropProvider,
) -> SolverHandoffPipelineView:
    from prototypes.v08_general_user_case.errors import V08UserCaseValidationError
    from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff

    try:
        pipeline = validate_and_build_solver_handoff(case, provider=provider)
    except V08UserCaseValidationError as exc:
        raise CaseValidationBlocked(tuple(issue.as_dict() for issue in exc.issues)) from exc
    return SolverHandoffPipelineView(
        normalized_input_snapshot=pipeline.normalized.input_snapshot_dict(),
        handoff_dict=pipeline.handoff.as_dict(),
        _normalized=pipeline.normalized,
        _handoff=pipeline.handoff,
    )


def run_kernel_matrix_for_pipeline(
    pipeline: SolverHandoffPipelineView,
    *,
    source_label: str,
    provider: CoolPropProvider,
    max_candidates: int,
    rating_engine: str = OFFICIAL_RATING_ENGINE_KEY,
) -> KernelMatrixReportView:
    from prototypes.v08_thermal_rating.v08_kernel_engineering_report_v1 import (
        _run_kernel_case_engineering_matrix_core,
    )

    report = _run_kernel_case_engineering_matrix_core(
        pipeline._normalized,
        pipeline._handoff,
        source_label=source_label,
        provider=provider,
        max_candidates=max_candidates,
        rating_engine=rating_engine,
    )
    rows = tuple(asdict(r) for r in report.rows)
    return KernelMatrixReportView(
        case_id=report.case_id,
        candidate_space_hash=report.candidate_space_hash,
        report_hash=report.report_hash,
        successful_e2e_count=report.successful_e2e_count,
        thermal_duty_pass_count=report.thermal_duty_pass_count,
        hydraulic_pass_count=report.hydraulic_pass_count,
        nozzle_velocity_pass_count=report.nozzle_velocity_pass_count,
        joint_hard_constraint_pass_count=report.joint_hard_constraint_pass_count,
        first_successful_e2e_candidate_id=report.first_successful_e2e_candidate_id,
        structural_candidate_rows=rows,
    )


def run_experimental_prescreen_payload(
    case_json_text: str,
    *,
    provider: CoolPropProvider,
    max_candidates: int,
    run_mdot_on_recommendation: bool,
) -> dict[str, Any]:
    from prototypes.v08_thermal_rating.v08_05_qualified_top_n_engineering_report import (
        merged_web_api_payload,
        render_v08_05_markdown,
        run_v08_05_qualified_selection,
    )

    report = run_v08_05_qualified_selection(
        case_json_text,
        provider=provider,
        max_candidates=max_candidates,
        run_mdot_on_recommendation=run_mdot_on_recommendation,
    )
    payload = merged_web_api_payload(report)
    payload["markdown_report"] = render_v08_05_markdown(report)
    return cast(dict[str, Any], payload)


__all__ = [
    "HYDRAULIC_AUTHORITY_ID",
    "KERNEL_AUTHORITY_ID",
    "build_solver_handoff_pipeline",
    "form_fields_to_case_json",
    "load_parsed_user_design_case",
    "run_experimental_prescreen_payload",
    "run_kernel_matrix_for_pipeline",
]
