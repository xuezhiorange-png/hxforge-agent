"""Unified official engineering compute service (V09-01)."""

# ruff: noqa: E501

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from hexagent.canonical_json import canonical_sha256
from hexagent.engineering_compute.boundary_types import (
    CaseValidationBlocked,
    KernelMatrixReportView,
)
from hexagent.engineering_compute.constants import (
    OFFICIAL_RATING_ENGINE_KEY,
    OFFICIAL_RESULT_SCHEMA,
    V08_LEGACY_RATING_ENGINE_KEY,
)
from hexagent.engineering_compute.models import (
    OfficialComputeRequest,
    OfficialComputeResponse,
    OfficialEngineeringResultV1,
    build_official_result,
)
from hexagent.engineering_compute.prototype_adapter import (
    HYDRAULIC_AUTHORITY_ID,
    KERNEL_AUTHORITY_ID,
    V08_KERNEL_AUTHORITY_ID,
    build_solver_handoff_pipeline,
    load_parsed_user_design_case,
    run_kernel_matrix_for_pipeline,
)
from hexagent.execution_identity import official_v09_active, official_v09_execution
from hexagent.properties.coolprop_provider import CoolPropProvider

SERVICE_TASK_ID = "V09-01"
SERVICE_BUILDER = "hexagent.engineering_compute.service.run_official_engineering_compute"


def _parse_case_id(case_json_text: str) -> str:
    try:
        doc = json.loads(case_json_text)
        if isinstance(doc, dict):
            return str(doc.get("engineering_case_id") or "UNKNOWN_CASE")
    except json.JSONDecodeError:
        pass
    return "UNKNOWN_CASE"


def _ingress_snapshot_hash(case_json_text: str) -> str:
    try:
        doc = json.loads(case_json_text)
        if isinstance(doc, dict):
            return canonical_sha256(doc)
    except json.JSONDecodeError:
        pass
    return canonical_sha256({"ingress_parse_failed": True, "byte_length": len(case_json_text)})


def _blocked_result(
    case_json_text: str,
    *,
    case_id: str,
    issues: tuple[dict[str, Any], ...],
    config: dict[str, Any],
) -> OfficialEngineeringResultV1:
    ingress_hash = _ingress_snapshot_hash(case_json_text)
    feasibility = "INPUT_BLOCKED"
    for issue in issues:
        code = str(issue.get("code") or "")
        if code == "THERMODYNAMICALLY_INFEASIBLE":
            feasibility = "THERMODYNAMICALLY_INFEASIBLE"
        elif code == "OUT_OF_ENVELOPE":
            feasibility = "OUT_OF_ENVELOPE"
    return build_official_result(
        engineering_case_id=case_id,
        normalized_input_hash=None,
        candidate_space_hash=None,
        compute_status="INPUT_BLOCKED",
        engineering_feasibility_class=feasibility,
        input_validation_ok=False,
        validation_blockers=issues,
        warnings=(),
        normalized_input_snapshot={"ingress_canonical_hash": ingress_hash},
        compute_config=config,
        property_provider_identity=None,
        structural_candidates=(),
        qualified_official_candidate_ids=(),
        case_aggregates={
            "successful_e2e_count": 0,
            "thermal_duty_pass_count": 0,
            "hydraulic_pass_count": 0,
        },
        provenance={
            "service_task_id": SERVICE_TASK_ID,
            "service_builder": SERVICE_BUILDER,
            "thermal_authority_id": KERNEL_AUTHORITY_ID,
            "hydraulic_authority_id": HYDRAULIC_AUTHORITY_ID,
            "rating_engine": OFFICIAL_RATING_ENGINE_KEY,
        },
        kernel_report_hash=None,
    )


def _feasibility_class(report: KernelMatrixReportView) -> str:
    if report.successful_e2e_count >= 1:
        return "HAS_OFFICIAL_QUALIFIED_CANDIDATE"
    if report.thermal_duty_pass_count >= 1:
        return "THERMAL_ONLY_NO_JOINT_QUALIFIED"
    if report.structural_candidate_rows:
        return "NO_FEASIBLE_OFFICIAL_CANDIDATE"
    return "NO_CANDIDATES_EVALUATED"


def _qualified_ids(report: KernelMatrixReportView) -> tuple[str, ...]:
    return tuple(
        sorted(
            str(r["candidate_id"])
            for r in report.structural_candidate_rows
            if r.get("final_qualification") == "KERNEL_JOINT_E2E_SUCCESS"
        )
    )


def _provenance(case_id: str, *, thermal_auth: str, rating_engine: str) -> dict[str, str]:
    provenance = {
        "service_task_id": SERVICE_TASK_ID,
        "service_builder": SERVICE_BUILDER,
        "thermal_authority_id": thermal_auth,
        "hydraulic_authority_id": HYDRAULIC_AUTHORITY_ID,
        "rating_engine": rating_engine,
    }
    if official_v09_active() and case_id == "HXFORGE_330KW_STRICT_DP":
        from prototypes.v08_geometry_candidate_generation.official_p330_paired_candidates_v1 import (
            admitted_pair_ids,
        )

        provenance["admitted_p330_pair_ids"] = admitted_pair_ids()
    return provenance


def _success_result(
    report: KernelMatrixReportView,
    *,
    handoff_dict: dict[str, Any],
    config: dict[str, Any],
) -> OfficialEngineeringResultV1:
    qualified = _qualified_ids(report)
    rating_engine = str(config.get("rating_engine", OFFICIAL_RATING_ENGINE_KEY))
    thermal_auth = KERNEL_AUTHORITY_ID
    if rating_engine == V08_LEGACY_RATING_ENGINE_KEY:
        thermal_auth = V08_KERNEL_AUTHORITY_ID
    elif report.structural_candidate_rows:
        rated_rows = [
            row
            for row in report.structural_candidate_rows
            if row.get("final_qualification") != "BINDINGS_BLOCKED"
        ]
        source_rows = rated_rows or list(report.structural_candidate_rows)
        tid = source_rows[0].get("thermal_authority_id")
        if isinstance(tid, str) and tid:
            thermal_auth = tid
    property_identity = handoff_dict.get("property_provider_identity")
    if isinstance(property_identity, dict):
        prop_id: dict[str, Any] | None = property_identity
    else:
        prop_id = None
    return build_official_result(
        engineering_case_id=report.case_id,
        normalized_input_hash=handoff_dict.get("normalized_input_hash"),
        candidate_space_hash=report.candidate_space_hash,
        compute_status="COMPUTE_COMPLETE",
        engineering_feasibility_class=_feasibility_class(report),
        input_validation_ok=True,
        validation_blockers=(),
        warnings=tuple(handoff_dict.get("warnings") or ()),
        normalized_input_snapshot=handoff_dict,
        compute_config=config,
        property_provider_identity=prop_id,
        structural_candidates=report.structural_candidate_rows,
        qualified_official_candidate_ids=qualified,
        case_aggregates={
            "successful_e2e_count": report.successful_e2e_count,
            "thermal_duty_pass_count": report.thermal_duty_pass_count,
            "hydraulic_pass_count": report.hydraulic_pass_count,
            "nozzle_velocity_pass_count": report.nozzle_velocity_pass_count,
            "joint_hard_constraint_pass_count": report.joint_hard_constraint_pass_count,
            "first_successful_e2e_candidate_id": report.first_successful_e2e_candidate_id,
        },
        provenance=_provenance(
            report.case_id,
            thermal_auth=thermal_auth,
            rating_engine=rating_engine,
        ),
        kernel_report_hash=report.report_hash,
    )


def _synthetic_blocked(
    case_json_text: str, message: str, config: dict[str, Any]
) -> OfficialEngineeringResultV1:
    issues = (
        {
            "code": "INVALID_INPUT",
            "field": "case",
            "message": message,
            "context": {},
        },
    )
    return _blocked_result(
        case_json_text,
        case_id=_parse_case_id(case_json_text),
        issues=issues,
        config=config,
    )


def run_official_engineering_compute(
    request: OfficialComputeRequest,
    *,
    provider: CoolPropProvider | None = None,
) -> OfficialComputeResponse:
    """Single official engineering compute entry for CLI, sync API, and stream API."""
    with official_v09_execution():
        return _execute_official_engineering_compute(request, provider=provider)


def _execute_official_engineering_compute(
    request: OfficialComputeRequest,
    *,
    provider: CoolPropProvider | None = None,
) -> OfficialComputeResponse:
    active = provider or CoolPropProvider()
    cfg = {
        "max_candidates": request.config.max_candidates,
        "schema_version": OFFICIAL_RESULT_SCHEMA,
        "rating_engine": request.config.rating_engine,
    }
    case_id = _parse_case_id(request.case_json_text)
    try:
        case = load_parsed_user_design_case(request.case_json_text)
    except (ValueError, ValidationError) as exc:
        blocked = _synthetic_blocked(request.case_json_text, str(exc), cfg)
        return OfficialComputeResponse(result=blocked, kernel_report=None)
    try:
        pipeline = build_solver_handoff_pipeline(case, provider=active)
    except CaseValidationBlocked as exc:
        blocked = _blocked_result(
            request.case_json_text,
            case_id=case_id,
            issues=exc.issues,
            config=cfg,
        )
        return OfficialComputeResponse(result=blocked, kernel_report=None)
    # Stable SI ingress snapshot (e.g. target_duty_w decimal text) for form/case_json parity.
    canonical_case_text = json.dumps(
        pipeline.normalized_input_snapshot,
        indent=2,
        ensure_ascii=False,
    )
    case = load_parsed_user_design_case(canonical_case_text)
    pipeline = build_solver_handoff_pipeline(case, provider=active)
    handoff_dict = pipeline.handoff_dict
    try:
        report = run_kernel_matrix_for_pipeline(
            pipeline,
            source_label=request.config.source_label,
            provider=active,
            max_candidates=request.config.max_candidates,
            rating_engine=request.config.rating_engine,
        )
    except ValueError as exc:
        matrix_blocker = (
            {
                "code": "OUT_OF_ENVELOPE",
                "field": "candidate_enumeration",
                "message": str(exc),
                "context": {},
            },
        )
        blocked = build_official_result(
            engineering_case_id=case_id,
            normalized_input_hash=handoff_dict.get("normalized_input_hash"),
            candidate_space_hash=None,
            compute_status="COMPUTE_COMPLETE",
            engineering_feasibility_class="NO_FEASIBLE_OFFICIAL_CANDIDATE",
            input_validation_ok=True,
            validation_blockers=matrix_blocker,
            warnings=(f"candidate_enumeration:{type(exc).__name__}",),
            normalized_input_snapshot=handoff_dict,
            compute_config=cfg,
            property_provider_identity=handoff_dict.get("property_provider_identity"),
            structural_candidates=(),
            qualified_official_candidate_ids=(),
            case_aggregates={"successful_e2e_count": 0, "matrix_aborted": True},
            provenance={
                "service_task_id": SERVICE_TASK_ID,
                "service_builder": SERVICE_BUILDER,
                "thermal_authority_id": KERNEL_AUTHORITY_ID,
                "hydraulic_authority_id": HYDRAULIC_AUTHORITY_ID,
                "rating_engine": str(cfg.get("rating_engine", OFFICIAL_RATING_ENGINE_KEY)),
            },
            kernel_report_hash=None,
        )
        return OfficialComputeResponse(result=blocked, kernel_report=None)
    result = _success_result(report, handoff_dict=handoff_dict, config=cfg)
    return OfficialComputeResponse(result=result, kernel_report=report)


def run_official_engineering_compute_from_json(
    case_json_text: str,
    *,
    provider: CoolPropProvider | None = None,
    max_candidates: int = 64,
    source_label: str = "INLINE_CASE_JSON",
    rating_engine: str | None = None,
) -> OfficialComputeResponse:
    from hexagent.engineering_compute.models import OfficialComputeConfig

    return run_official_engineering_compute(
        OfficialComputeRequest(
            case_json_text=case_json_text,
            config=OfficialComputeConfig(
                max_candidates=max_candidates,
                source_label=source_label,
                rating_engine=rating_engine or OFFICIAL_RATING_ENGINE_KEY,
            ),
        ),
        provider=provider,
    )


def official_result_to_legacy_kernel_web_view(
    result: OfficialEngineeringResultV1,
) -> dict[str, Any]:
    """Backward-compatible kernel web fields without prescreen merge."""
    pub = result.to_public_dict()
    ranked = sorted(
        pub.get("structural_candidates") or [],
        key=lambda r: (
            0 if r.get("final_qualification") == "KERNEL_JOINT_E2E_SUCCESS" else 1,
            -(float(r.get("actual_q_w") or 0)),
        ),
    )
    top = [r for r in ranked if str(r.get("final_qualification", "")).startswith("KERNEL_")][:5]
    return {
        "schema": "hxforge.kernel-engineering-report.v1",
        "official_schema": result.schema_version,
        "task_id": SERVICE_TASK_ID,
        "rating_authority_tier": "V08_INDEPENDENT_KERNEL_V1",
        "result_tier": result.result_tier,
        "production_task173_validated": False,
        "case_id": result.engineering_case_id,
        "case_report_hash": result.kernel_report_hash,
        "canonical_result_hash": result.canonical_result_hash,
        "top_kernel_qualified": top,
        "all_candidates": list(pub.get("structural_candidates") or []),
        "engineering_design_status": "OFFICIAL_KERNEL_JOINT",
        "ingestion": {
            "ok": result.input_validation_ok,
            "blockers": [dict(b) for b in result.validation_blockers],
        },
        "official_engineering_result": pub,
    }


def parity_engineering_subset(payload: dict[str, Any]) -> dict[str, Any]:
    """Strip transport-only keys for cross-entry field parity assertions."""
    from hexagent.engineering_compute.canonical_hash import strip_transport_fields

    base = strip_transport_fields(payload)
    inner = base.get("official_engineering_result")
    if isinstance(inner, dict):
        return strip_transport_fields(inner)
    return base


__all__ = [
    "run_official_engineering_compute",
    "run_official_engineering_compute_from_json",
    "official_result_to_legacy_kernel_web_view",
    "parity_engineering_subset",
]
