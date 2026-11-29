"""Versioned official engineering compute request/result models."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from hexagent.engineering_compute.canonical_hash import canonical_engineering_result_hash
from hexagent.engineering_compute.constants import (
    OFFICIAL_CALCULATION_AUTHORITY_ID,
    OFFICIAL_RATING_ENGINE_KEY,
    OFFICIAL_RESULT_SCHEMA,
)
from hexagent.engineering_compute.input_protocol import DEFAULT_MAX_CANDIDATES
from prototypes.v08_thermal_rating.v08_kernel_engineering_report_v1 import (
    KernelCaseEngineeringReport,
)

OfficialComputeStatus = Literal[
    "INPUT_BLOCKED",
    "COMPUTE_COMPLETE",
]
OfficialResultTier = Literal["OFFICIAL", "EXPERIMENTAL_PRESCREEN"]


@dataclass(frozen=True)
class OfficialComputeConfig:
    max_candidates: int = DEFAULT_MAX_CANDIDATES
    source_label: str = "UNSPECIFIED"


@dataclass(frozen=True)
class OfficialComputeRequest:
    case_json_text: str
    config: OfficialComputeConfig = field(default_factory=OfficialComputeConfig)


@dataclass(frozen=True)
class OfficialEngineeringResultV1:
    schema_version: str
    engineering_case_id: str
    normalized_input_hash: str | None
    calculation_authority_id: str
    candidate_space_hash: str | None
    canonical_result_hash: str
    result_tier: OfficialResultTier
    rating_engine: str
    compute_status: OfficialComputeStatus
    engineering_feasibility_class: str
    input_validation_ok: bool
    validation_blockers: tuple[dict[str, Any], ...]
    warnings: tuple[str, ...]
    normalized_input_snapshot: dict[str, Any] | None
    compute_config: dict[str, Any]
    property_provider_identity: dict[str, Any] | None
    structural_candidates: tuple[dict[str, Any], ...]
    qualified_official_candidate_ids: tuple[str, ...]
    case_aggregates: dict[str, Any]
    provenance: dict[str, str]
    kernel_report_hash: str | None

    def engineering_body_dict(self) -> dict[str, Any]:
        """Payload participating in ``canonical_result_hash`` (no transport metadata)."""
        return {
            "schema_version": self.schema_version,
            "engineering_case_id": self.engineering_case_id,
            "normalized_input_hash": self.normalized_input_hash,
            "calculation_authority_id": self.calculation_authority_id,
            "candidate_space_hash": self.candidate_space_hash,
            "result_tier": self.result_tier,
            "compute_status": self.compute_status,
            "engineering_feasibility_class": self.engineering_feasibility_class,
            "input_validation_ok": self.input_validation_ok,
            "validation_blockers": [dict(b) for b in self.validation_blockers],
            "warnings": list(self.warnings),
            "normalized_input_snapshot": self.normalized_input_snapshot,
            "compute_config": dict(self.compute_config),
            "property_provider_identity": self.property_provider_identity,
            "structural_candidates": list(self.structural_candidates),
            "qualified_official_candidate_ids": list(self.qualified_official_candidate_ids),
            "case_aggregates": dict(self.case_aggregates),
            "provenance": dict(self.provenance),
            "kernel_report_hash": self.kernel_report_hash,
        }

    def to_public_dict(self) -> dict[str, Any]:
        body = self.engineering_body_dict()
        return {
            **body,
            "canonical_result_hash": canonical_engineering_result_hash(body),
        }


def build_official_result(
    *,
    engineering_case_id: str,
    normalized_input_hash: str | None,
    candidate_space_hash: str | None,
    compute_status: OfficialComputeStatus,
    engineering_feasibility_class: str,
    input_validation_ok: bool,
    validation_blockers: tuple[dict[str, Any], ...],
    warnings: tuple[str, ...],
    normalized_input_snapshot: dict[str, Any] | None,
    compute_config: dict[str, Any],
    property_provider_identity: dict[str, Any] | None,
    structural_candidates: tuple[dict[str, Any], ...],
    qualified_official_candidate_ids: tuple[str, ...],
    case_aggregates: dict[str, Any],
    provenance: dict[str, str],
    kernel_report_hash: str | None,
) -> OfficialEngineeringResultV1:
    body_for_hash = {
        "schema_version": OFFICIAL_RESULT_SCHEMA,
        "engineering_case_id": engineering_case_id,
        "normalized_input_hash": normalized_input_hash,
        "calculation_authority_id": OFFICIAL_CALCULATION_AUTHORITY_ID,
        "candidate_space_hash": candidate_space_hash,
        "result_tier": "OFFICIAL",
        "compute_status": compute_status,
        "engineering_feasibility_class": engineering_feasibility_class,
        "input_validation_ok": input_validation_ok,
        "validation_blockers": [dict(b) for b in validation_blockers],
        "warnings": list(warnings),
        "normalized_input_snapshot": normalized_input_snapshot,
        "compute_config": dict(compute_config),
        "property_provider_identity": property_provider_identity,
        "structural_candidates": list(structural_candidates),
        "qualified_official_candidate_ids": list(qualified_official_candidate_ids),
        "case_aggregates": dict(case_aggregates),
        "provenance": dict(provenance),
        "kernel_report_hash": kernel_report_hash,
    }
    result_hash = canonical_engineering_result_hash(body_for_hash)
    return OfficialEngineeringResultV1(
        schema_version=OFFICIAL_RESULT_SCHEMA,
        engineering_case_id=engineering_case_id,
        normalized_input_hash=normalized_input_hash,
        calculation_authority_id=OFFICIAL_CALCULATION_AUTHORITY_ID,
        candidate_space_hash=candidate_space_hash,
        canonical_result_hash=result_hash,
        result_tier="OFFICIAL",
        rating_engine=OFFICIAL_RATING_ENGINE_KEY,
        compute_status=compute_status,
        engineering_feasibility_class=engineering_feasibility_class,
        input_validation_ok=input_validation_ok,
        validation_blockers=validation_blockers,
        warnings=warnings,
        normalized_input_snapshot=normalized_input_snapshot,
        compute_config=compute_config,
        property_provider_identity=property_provider_identity,
        structural_candidates=structural_candidates,
        qualified_official_candidate_ids=qualified_official_candidate_ids,
        case_aggregates=case_aggregates,
        provenance=provenance,
        kernel_report_hash=kernel_report_hash,
    )


def kernel_rows_to_candidate_dicts(rows: tuple[Any, ...]) -> tuple[dict[str, Any], ...]:
    return tuple(asdict(r) for r in rows)


@dataclass(frozen=True)
class OfficialComputeResponse:
    result: OfficialEngineeringResultV1
    kernel_report: KernelCaseEngineeringReport | None


__all__ = [
    "OfficialComputeConfig",
    "OfficialComputeRequest",
    "OfficialComputeResponse",
    "OfficialEngineeringResultV1",
    "build_official_result",
    "kernel_rows_to_candidate_dicts",
]
