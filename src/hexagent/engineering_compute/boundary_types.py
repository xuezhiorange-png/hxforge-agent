"""Typed contracts between official V09 service and legacy V08 prototype runtime."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ParsedUserDesignCase = object


class CaseValidationBlocked(Exception):
    """Validation failed before official kernel compute (structured blockers)."""

    def __init__(self, issues: tuple[dict[str, Any], ...]) -> None:
        self.issues = issues
        detail = "; ".join(
            f"{issue.get('code', 'UNKNOWN')}: {issue.get('message', '')}" for issue in issues
        )
        super().__init__(detail)


@dataclass(frozen=True)
class SolverHandoffPipelineView:
    """Validated user case for kernel matrix (opaque kernel bindings held privately)."""

    normalized_input_snapshot: dict[str, Any]
    handoff_dict: dict[str, Any]
    _normalized: object
    _handoff: object


@dataclass(frozen=True)
class KernelMatrixReportView:
    """Official kernel matrix summary — serializable fields only (no prototype row types)."""

    case_id: str
    candidate_space_hash: str
    report_hash: str
    successful_e2e_count: int
    thermal_duty_pass_count: int
    hydraulic_pass_count: int
    nozzle_velocity_pass_count: int
    joint_hard_constraint_pass_count: int
    first_successful_e2e_candidate_id: str | None
    structural_candidate_rows: tuple[dict[str, Any], ...]


__all__ = [
    "CaseValidationBlocked",
    "KernelMatrixReportView",
    "ParsedUserDesignCase",
    "SolverHandoffPipelineView",
]
