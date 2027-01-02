"""Deterministic TASK173 countercurrent rating and production-mesh admission."""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Callable
from contextvars import ContextVar, Token
from dataclasses import asdict, dataclass, field, replace
from decimal import Decimal, localcontext
from typing import Any, Literal, cast

from pydantic import ValidationError

from hexagent.canonical_json import canonical_json_bytes, canonical_sha256
from hexagent.exchangers.shell_tube.task172_local_runtime import (
    CandidateLocalSupport,
    CandidateShellFlowAuthority,
    CandidateTask172LocalRequest,
    CandidateThermalBinding,
    CandidateTopologyBinding,
    Task172BlockedResult,
    Task172LocalRequest,
    Task172LocalResult,
    build_local_support,
    recompute_task172_blocked_result_hash,
    recompute_task172_local_roundoff_bounds,
    recompute_task172_request_hash,
    recompute_task172_result_hash,
    recompute_task172_support_id,
)
from hexagent.exchangers.shell_tube.task172_local_runtime import (
    validate_candidate_request as task172_validate_candidate,
)
from hexagent.exchangers.shell_tube.task172_local_runtime import (
    validate_request as task172_validate,
)
from hexagent.exchangers.shell_tube.task172_local_runtime.models import (
    CASE_REVISION_ID,
    DEFINITION_PROJECTION_HASH,
    PHYSICAL_OWNERSHIP_HASH,
    PROFILE_ID,
    SHELL_FLOW_PATH_ID,
    TASK171_RESULT_HASH,
    TOPOLOGY_ID,
    TUBE_FLOW_PATH_ID,
    LocalState,
    TopologyBinding,
    mesh_level_identity,
)
from hexagent.exchangers.shell_tube.task172_local_runtime.service import (
    build_validated_local_result_from_verified_trial_triple,
)
from hexagent.exchangers.shell_tube.task173_integrated_rating.candidate_models import (
    CandidateRatingRequest,
    CandidateRatingSuccessResult,
    candidate_rating_request_hash,
    candidate_rating_result_hash,
)
from hexagent.exchangers.shell_tube.task173_integrated_rating.experimental_thermal_boundary import (
    REVIEWED_MAX_PRESSURE_PA,
    REVIEWED_MIN_PRESSURE_PA,
    active_experimental_thermal_boundary,
    admitted_bulk_temperature_max_k,
    admitted_bulk_temperature_min_k,
    bulk_property_pressure_feedback_active,
    variable_water_temperature_active,
)
from hexagent.exchangers.shell_tube.task173_integrated_rating.models import (
    CELL_ROOT_SOLVER_AUTHORITY_ID,
    ENDPOINT_HOLE_LOW_SIDE_CLASSIFICATION_AUTHORITY_ID,
    H_MAX_J_KG,
    H_MIN_J_KG,
    LOCAL_STATE_RECONSTRUCTION_AUTHORITY_ID,
    MAX_OUTER_BISECTION_ITERATIONS,
    OUTER_BOUNDARY_SOLVER_AUTHORITY_ID,
    PRODUCTION_MESH_PROFILE_AUTHORITY_ID,
    REFERENCE_PRESSURE_PA,
    REVIEWED_MESH_SEQUENCE,
    T_MAX_K,
    T_MIN_K,
    TERMINAL_TOLERANCE_K,
    ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_ID,
    ConvergenceComparison,
    FaceState,
    LocalStateReceipt,
    MeshObservables,
    PropertySnapshot,
    RatedCell,
    Task173BlockedResult,
    Task173Outcome,
    Task173Request,
    Task173SuccessResult,
)
from hexagent.exchangers.shell_tube.task173_integrated_rating.replay import (
    EXPECTED_TASK031_GEOMETRY_HASH,
    EXPECTED_TASK032_RESULT_HASH,
    EXPECTED_TASK166_RESULT_HASH,
    EXPECTED_TASK174_RESULT_HASH,
    SUPERSEDED_EFFECTIVE_IDENTITIES,
    NativeReplayError,
    public_projection,
    replay_shell_flow_authority,
)
from hexagent.exchangers.shell_tube.tube_side.owned_enums import ReferencePlanePair
from hexagent.exchangers.shell_tube.tube_side_thermal import FlowRegime
from hexagent.exchangers.shell_tube.tube_side_thermal.nusselt_selector import (
    check_pr_envelope,
    select_regime,
)
from hexagent.properties.base import (
    FluidIdentifier,
    FluidState,
    PhaseRegion,
    PropertyProvider,
    ReferenceStatePolicy,
)
from hexagent.properties.coolprop_provider import CoolPropProvider


def _candidate_json_fallback(value: Any) -> Any:
    """Serialize the TASK-025 pair only at candidate-provenance boundaries."""
    if type(value) is ReferencePlanePair:
        return {
            "__task173_type__": "ReferencePlanePair",
            "start": value.start.value,
            "end": value.end.value,
        }
    raise TypeError(f"unhandled candidate provenance JSON value: {type(value).__name__}")


TUBE_INLET_T_K = Decimal("300")
SHELL_INLET_T_K = Decimal("298.15")
TUBE_MASS_FLOW_KG_S = Decimal("12")
SHELL_MASS_FLOW_KG_S = Decimal("20")


def effective_tube_inlet_temperature_k() -> Decimal:
    bound = active_experimental_thermal_boundary()
    if bound is None:
        return TUBE_INLET_T_K
    return bound.tube_inlet_temperature_k


def effective_shell_cold_inlet_enthalpy_j_kg() -> Decimal:
    bound = active_experimental_thermal_boundary()
    if bound is None:
        return H_MIN_J_KG
    return bound.shell_inlet_enthalpy_j_kg


def effective_shell_inlet_temperature_k() -> Decimal:
    bound = active_experimental_thermal_boundary()
    if bound is None:
        return SHELL_INLET_T_K
    return bound.shell_inlet_temperature_k


def effective_hot_ceiling_enthalpy_j_kg() -> Decimal:
    """Upper shooting enthalpy for the reviewed hot-end envelope."""
    bound = active_experimental_thermal_boundary()
    if bound is not None and variable_water_temperature_active(bound):
        return bound.tube_inlet_enthalpy_j_kg
    if bound is None or bound.tube_inlet_temperature_k >= T_MAX_K:
        return H_MAX_J_KG
    return bound.tube_inlet_enthalpy_j_kg


def effective_admitted_t_min_k() -> Decimal:
    return admitted_bulk_temperature_min_k(active_experimental_thermal_boundary())


def effective_admitted_t_max_k() -> Decimal:
    return admitted_bulk_temperature_max_k(active_experimental_thermal_boundary())


def effective_admitted_h_max_j_kg(provider: PropertyProvider) -> Decimal:
    bound = active_experimental_thermal_boundary()
    if bound is None or not variable_water_temperature_active(bound):
        return H_MAX_J_KG
    t_max = admitted_bulk_temperature_max_k(bound)
    state = provider.state_tp(
        FluidIdentifier(name="Water"),
        temperature_k=float(t_max),
        pressure_pa=float(bound.tube_property_evaluation_pressure_pa),
    )
    return Decimal(str(state.enthalpy_j_kg))


def effective_outer_shooting_high_enthalpy_j_kg(provider: PropertyProvider) -> Decimal:
    """Shell-side shooting upper bound (pressure-aware under R22 bulk feedback)."""
    bound = active_experimental_thermal_boundary()
    if bound is None or not bulk_property_pressure_feedback_active(bound):
        if bound is not None and variable_water_temperature_active(bound):
            state = provider.state_tp(
                FluidIdentifier(name="Water"),
                temperature_k=float(bound.tube_inlet_temperature_k),
                pressure_pa=float(bound.shell_property_evaluation_pressure_pa),
            )
            return Decimal(str(state.enthalpy_j_kg))
        return effective_hot_ceiling_enthalpy_j_kg()
    state = provider.state_tp(
        FluidIdentifier(name="Water"),
        temperature_k=float(effective_tube_inlet_temperature_k()),
        pressure_pa=float(bound.shell_property_evaluation_pressure_pa),
    )
    return Decimal(str(state.enthalpy_j_kg))


def effective_tube_mass_flow_kg_s() -> Decimal:
    bound = active_experimental_thermal_boundary()
    if bound is None:
        return TUBE_MASS_FLOW_KG_S
    return bound.tube_mass_flow_kg_s


def effective_shell_mass_flow_kg_s() -> Decimal:
    bound = active_experimental_thermal_boundary()
    if bound is None:
        return SHELL_MASS_FLOW_KG_S
    return bound.shell_mass_flow_kg_s


def effective_tube_property_evaluation_pressure_pa() -> Decimal:
    bound = active_experimental_thermal_boundary()
    if bound is None:
        return REFERENCE_PRESSURE_PA
    return bound.tube_property_evaluation_pressure_pa


def effective_shell_property_evaluation_pressure_pa() -> Decimal:
    bound = active_experimental_thermal_boundary()
    if bound is None:
        return REFERENCE_PRESSURE_PA
    return bound.shell_property_evaluation_pressure_pa


def _reviewed_pressure_domain_active() -> bool:
    bound = active_experimental_thermal_boundary()
    return bulk_property_pressure_feedback_active(bound)


def _allowed_local_pressure_pa(pressure: Decimal) -> bool:
    if _reviewed_pressure_domain_active():
        return REVIEWED_MIN_PRESSURE_PA <= pressure <= REVIEWED_MAX_PRESSURE_PA
    return pressure == REFERENCE_PRESSURE_PA


def _effective_h_min_j_kg() -> Decimal:
    """Lower enthalpy bound for PH reconstruction (pressure-aware under R22 bulk feedback)."""
    bound = active_experimental_thermal_boundary()
    if bound is not None and (
        bulk_property_pressure_feedback_active(bound) or variable_water_temperature_active(bound)
    ):
        return effective_shell_cold_inlet_enthalpy_j_kg()
    return H_MIN_J_KG


_TASK172_PRESSURE_OBSERVATIONS: ContextVar[list[dict[str, str]] | None] = ContextVar(
    "task173_task172_pressure_observations",
    default=None,
)


def bind_task172_pressure_observations() -> Token[list[dict[str, str]] | None]:
    """Enable capture of Task172 bulk pressures passed from Task173 (R22A diagnostics)."""
    return _TASK172_PRESSURE_OBSERVATIONS.set([])


def reset_task172_pressure_observations(
    token: Token[list[dict[str, str]] | None],
) -> None:
    _TASK172_PRESSURE_OBSERVATIONS.reset(token)


def drain_task172_pressure_observations() -> list[dict[str, str]]:
    bucket = _TASK172_PRESSURE_OBSERVATIONS.get()
    if bucket is None:
        return []
    return list(bucket)


def _face_and_receipt_pressure_pa(thermo: _ThermoState) -> Decimal:
    if bulk_property_pressure_feedback_active(active_experimental_thermal_boundary()):
        return _d(thermo.native.pressure_pa)
    return REFERENCE_PRESSURE_PA


def _task172_local_bulk_pressure_pa(
    thermo: _ThermoState,
    *,
    side: Literal["TUBE", "SHELL"],
) -> Decimal:
    if not bulk_property_pressure_feedback_active(active_experimental_thermal_boundary()):
        return REFERENCE_PRESSURE_PA
    pressure = _d(thermo.native.pressure_pa)
    expected_raw = (
        effective_shell_property_evaluation_pressure_pa()
        if side == "SHELL"
        else effective_tube_property_evaluation_pressure_pa()
    )
    expected = _task172_canonical_binding_pressure_pa(expected_raw)
    if pressure != expected:
        raise _Stage3Failure(
            "BLOCKED_TASK172_BULK_PRESSURE_BINDING",
            side,
            f"thermo_p={pressure}",
            f"expected_p={expected}",
        )
    if not _allowed_local_pressure_pa(pressure):
        raise _Stage3Failure(
            "BLOCKED_TASK172_PRESSURE_APPLICABILITY",
            side,
            str(pressure),
        )
    return pressure


def _record_task172_pressure_observation(
    *,
    tube_state: _ThermoState,
    shell_state: _ThermoState,
    tube_request_pa: Decimal,
    shell_request_pa: Decimal,
) -> None:
    bucket = _TASK172_PRESSURE_OBSERVATIONS.get()
    if bucket is None:
        return
    bucket.append(
        {
            "task173_tube_thermo_pressure_pa": str(_d(tube_state.native.pressure_pa)),
            "task173_shell_thermo_pressure_pa": str(_d(shell_state.native.pressure_pa)),
            "task172_tube_local_pressure_pa": str(tube_request_pa),
            "task172_shell_local_pressure_pa": str(shell_request_pa),
            "task173_tube_property_evaluation_pressure_pa": str(
                _task172_canonical_binding_pressure_pa(
                    effective_tube_property_evaluation_pressure_pa()
                )
            ),
            "task173_shell_property_evaluation_pressure_pa": str(
                _task172_canonical_binding_pressure_pa(
                    effective_shell_property_evaluation_pressure_pa()
                )
            ),
        }
    )


def _cold_ph_rematerialization_allowed(
    *,
    shooting_enthalpy_j_kg: Decimal,
    ph_temperature_k: Decimal,
    ph_enthalpy_j_kg: Decimal,
    cold_h: Decimal,
    cold_t: Decimal,
) -> bool:
    """Gate TP re-materialization after PH undershoot at the cold-end isotherm."""
    if cold_t != T_MIN_K:
        return False
    if shooting_enthalpy_j_kg < H_MIN_J_KG or shooting_enthalpy_j_kg > cold_h:
        return False
    if not ph_temperature_k.is_finite() or not ph_enthalpy_j_kg.is_finite():
        return False
    deficit_k = T_MIN_K - ph_temperature_k
    if deficit_k <= 0:
        return False
    if deficit_k > TERMINAL_TOLERANCE_K:
        return False
    isotherm_width = cold_h - H_MIN_J_KG
    h_ulp = Decimal(str(math.ulp(float(H_MIN_J_KG))))
    ph_h_delta = abs(ph_enthalpy_j_kg - shooting_enthalpy_j_kg)
    return ph_h_delta <= isotherm_width + h_ulp


ENERGY_ACCEPTANCE_FLOOR_W = Decimal("1e-6")
MESH_DUTY_RELATIVE_THRESHOLD = Decimal("0.01")
MESH_DUTY_ABSOLUTE_THRESHOLD_W = Decimal("0.01")
MESH_WALL_EXTREMA_THRESHOLD_K = Decimal("0.01")
REQUIRED_CONSECUTIVE_PASSING_PAIRS = 2
REQUIRED_LATER_HEADROOM_LEVELS = 1
MAX_SUBDIVISIONS_PER_INTERVAL = 64
LATEST_ACCEPTABLE_CANDIDATE_SUBDIVISIONS = 32
MAX_HOLE_DYADIC_LEVELS_PER_BRACKET = 12
MAX_COARSE_HOLE_RECOVERY_STEPS = 32
MAX_HOLE_RECOVERY_BRACKETS_PER_CELL = 15
MAX_HOLE_RECOVERY_PROBES_PER_CELL = (
    MAX_HOLE_RECOVERY_BRACKETS_PER_CELL * 2 * MAX_HOLE_DYADIC_LEVELS_PER_BRACKET
)
MAX_CELL_ROOT_BISECTION_ITERATIONS = 128
MAX_CELL_TASK172_EVALUATIONS = 512
CELL_ROOT_ENDPOINT_EVALUATIONS = 2
CELL_ROOT_FINAL_VERIFICATION_RESERVE = 1

ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY = {
    "schema_version": "task173.zero-q-state-identity-portability-authority.v1",
    "authority_id": ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_ID,
    "trigger": "EXACT_DECIMAL_ZERO_ONLY",
    "thermodynamic_propagation": "REUSE_AUTHORITY_VALID_UPSTREAM_STATES",
    "ph_reconstruction_for_unchanged_state": False,
    "enthalpy_output_compared_to_ph_input_bounds": False,
    "small_positive_q_in_scope": False,
}
ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_HASH = canonical_sha256(
    ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY
)
LOCAL_STATE_RECONSTRUCTION_AUTHORITY = {
    "schema_version": "task173.local-state-reconstruction-authority.v1",
    "authority_id": LOCAL_STATE_RECONSTRUCTION_AUTHORITY_ID,
    "producer_class": "RECONSTRUCTED_LOCAL_STATE_PRODUCER",
    "operator": "ENTHALPY_MIDPOINT_AT_FIXED_REFERENCE_PRESSURE",
    "evaluation_pressure_pa": str(REFERENCE_PRESSURE_PA),
    "property_profile_id": PROFILE_ID,
    "property_source": "CoolProp HEOS::Water 8.0.0 DEF",
    "phase": "SINGLE_PHASE_LIQUID",
    "temperature_domain_k": [str(T_MIN_K), str(T_MAX_K)],
    "extrapolation_allowed": False,
    "clipping_allowed": False,
    "property_averaging_allowed": False,
    "backend_fallback_allowed": False,
    "task171_cell_mean_interpretation_claimed": False,
    "exact_zero_q_identity_authority_id": ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_ID,
    "exact_zero_q_identity_authority_hash": ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_HASH,
    "exact_zero_q_reuses_authority_valid_upstream_states": True,
}
LOCAL_STATE_RECONSTRUCTION_AUTHORITY_HASH = canonical_sha256(LOCAL_STATE_RECONSTRUCTION_AUTHORITY)
ENDPOINT_HOLE_LOW_SIDE_CLASSIFICATION_AUTHORITY = {
    "schema_version": "task173.endpoint-hole-low-side-classification-authority.v1",
    "authority_id": ENDPOINT_HOLE_LOW_SIDE_CLASSIFICATION_AUTHORITY_ID,
    "scope": CASE_REVISION_ID,
    "classification": "LOW_SIDE_DOMAIN_INFEASIBLE",
    "trigger_conditions": {
        "endpoint_side_is_upper": True,
        "shell_capacity_le_tube_capacity": True,
        "upper_endpoint_is_production_capacity_cap_after_existing_nextafter_adjustment": True,
        "upper_endpoint_task172_result_is_replay_valid_blocked_result": True,
        "failure_code": "BLOCKED_RESIDUAL_ACCEPTANCE",
        "request_hash_replay_passed": True,
        "blocked_result_hash_replay_passed": True,
        "existing_endpoint_hole_recovery_used": True,
        "recovery_ended_only_after_all_twelve_levels": True,
        "at_least_one_valid_recovery_sample": True,
        "every_valid_recovery_sample_has_f_q_less_than_zero": True,
        "no_valid_adjacent_sign_pair": True,
        "no_valid_eligible_root": True,
        "no_non_residual_task172_hard_blocker": True,
        "no_low_side_probe_before_classification": True,
        "no_invalid_identity_or_hash_result": True,
    },
    "non_applicability_conditions": {
        "lower_endpoint_hole": True,
        "tube_capacity_binding": True,
        "zero_valid_recovery_samples": True,
        "mixed_sign_or_sign_pair": True,
        "eligible_valid_root": True,
        "non_residual_task172_blocker": True,
        "invalid_identity_or_hash": True,
        "low_side_probe_during_recovery": True,
    },
    "blocked_result_contributes_residual_or_sign": False,
    "blocked_result_accepted_as_physical": False,
    "diagnostic_last_iterate_used": False,
    "extrapolated_limit_used_for_production_decision": False,
    "task172_acceptance_policy_changed": False,
    "r98_changed": False,
    "r98_c_round": "1.0",
    "search_method_or_limits_changed": False,
}
ENDPOINT_HOLE_LOW_SIDE_CLASSIFICATION_AUTHORITY_HASH = canonical_sha256(
    ENDPOINT_HOLE_LOW_SIDE_CLASSIFICATION_AUTHORITY
)
OUTER_BOUNDARY_SOLVER_AUTHORITY = {
    "schema_version": "task173.outer-boundary-solver-authority.v1",
    "authority_id": OUTER_BOUNDARY_SOLVER_AUTHORITY_ID,
    "scope": CASE_REVISION_ID,
    "solver": "ONE_SIDED_FEASIBILITY_BOUNDARY_BISECTION",
    "shooting_variable": "SHELL_OUTLET_SPECIFIC_ENTHALPY_AT_X0",
    "lower_bound_j_kg": str(H_MIN_J_KG),
    "upper_bound_j_kg": str(H_MAX_J_KG),
    "target_enthalpy_j_kg": str(H_MIN_J_KG),
    "low_endpoint_class": "LOW_SIDE_DOMAIN_INFEASIBLE",
    "high_endpoint_class": "VALID_TRAJECTORY",
    "invalid_endpoint_is_physical_result": False,
    "terminal_temperature_tolerance_k": str(TERMINAL_TOLERANCE_K),
    "maximum_iterations": MAX_OUTER_BISECTION_ITERATIONS,
    "valid_negative_residual_endpoint_required": False,
    "scope_guard": "TARGET_STATE_EQUALS_HARD_PROPERTY_DOMAIN_BOUNDARY",
}
OUTER_BOUNDARY_SOLVER_AUTHORITY_HASH = canonical_sha256(OUTER_BOUNDARY_SOLVER_AUTHORITY)
CELL_ROOT_SOLVER_AUTHORITY = {
    "schema_version": "task173.valid-point-cell-root-authority.v3",
    "authority_id": CELL_ROOT_SOLVER_AUTHORITY_ID,
    "scope": CASE_REVISION_ID,
    "equation": "F(q)=q-q_TASK172(q)",
    "method": "VALID_POINT_ONLY_LOCAL_DYADIC_BRACKET_REFINEMENT",
    "valid_endpoint_signs": "F(q_low)<=0<=F(q_high)",
    "blocked_residual_acceptance_class": "TASK172_NUMERICAL_HOLE",
    "blocked_diagnostics_used_for_sign": False,
    "blocked_result_accepted_as_physical": False,
    "diagnostic_last_iterate_used": False,
    "hole_probe_order": "LOCAL_MIDPOINTS_FROM_VALID_ANCHORS_TOWARD_HOLE_IN_INCREASING_Q",
    "maximum_hole_dyadic_levels_per_bracket": MAX_HOLE_DYADIC_LEVELS_PER_BRACKET,
    "maximum_hole_probes_per_level": 2,
    "maximum_hole_recovery_brackets_per_cell": MAX_HOLE_RECOVERY_BRACKETS_PER_CELL,
    "maximum_hole_recovery_probes_per_cell": MAX_HOLE_RECOVERY_PROBES_PER_CELL,
    "maximum_cell_root_bisection_iterations": MAX_CELL_ROOT_BISECTION_ITERATIONS,
    "maximum_task172_evaluations_per_cell": MAX_CELL_TASK172_EVALUATIONS,
    "endpoint_hole_low_side_classification_authority_id": (
        ENDPOINT_HOLE_LOW_SIDE_CLASSIFICATION_AUTHORITY_ID
    ),
    "endpoint_hole_low_side_classification_authority_hash": (
        ENDPOINT_HOLE_LOW_SIDE_CLASSIFICATION_AUTHORITY_HASH
    ),
    "worst_case_authorized_task172_evaluations": (
        CELL_ROOT_ENDPOINT_EVALUATIONS
        + MAX_CELL_ROOT_BISECTION_ITERATIONS
        + MAX_HOLE_RECOVERY_PROBES_PER_CELL
        + CELL_ROOT_FINAL_VERIFICATION_RESERVE
    ),
    "cell_residual_acceptance_w": "1e-6",
    "task172_acceptance_policy_changed": False,
}
CELL_ROOT_SOLVER_AUTHORITY_HASH = canonical_sha256(CELL_ROOT_SOLVER_AUTHORITY)


def cell_root_worst_case_task172_evaluations() -> int:
    """Conservative evaluation budget including endpoints and final verification."""
    return (
        CELL_ROOT_ENDPOINT_EVALUATIONS
        + MAX_CELL_ROOT_BISECTION_ITERATIONS
        + MAX_HOLE_RECOVERY_PROBES_PER_CELL
        + CELL_ROOT_FINAL_VERIFICATION_RESERVE
    )


class _Stage3Failure(Exception):
    def __init__(self, code: str, *diagnostics: str) -> None:
        super().__init__(code)
        self.code = code
        self.diagnostics = tuple(diagnostics)


class _LowSideDomainInfeasible(Exception):
    """Search-only classification for an insufficient shell outlet enthalpy."""


class _EndpointHoleRecoveryExhausted(_Stage3Failure):
    """Structured, depth-exhausted endpoint recovery with valid-only samples."""

    def __init__(
        self,
        *,
        endpoint_side: Literal["LOWER_ENDPOINT", "UPPER_ENDPOINT"],
        recovery_levels_executed: int,
        valid_recovery_samples: tuple[_CellTrial, ...],
        sign_pair_found: bool,
        eligible_root_found: bool,
    ) -> None:
        super().__init__(
            "BLOCKED_CELL_VALID_EVALUATION_BRACKET_UNRESOLVED",
            f"endpoint_side={endpoint_side}",
            f"recovery_levels_executed={recovery_levels_executed}",
            f"valid_recovery_sample_count={len(valid_recovery_samples)}",
            f"sign_pair_found={str(sign_pair_found).lower()}",
            f"eligible_root_found={str(eligible_root_found).lower()}",
            f"maximum_hole_dyadic_levels={MAX_HOLE_DYADIC_LEVELS_PER_BRACKET}",
        )
        self.endpoint_side = endpoint_side
        self.recovery_levels_executed = recovery_levels_executed
        self.valid_recovery_samples = valid_recovery_samples
        self.valid_sample_count = len(valid_recovery_samples)
        self.all_valid_residuals_negative = bool(valid_recovery_samples) and all(
            sample.classification == "VALID_CELL_EVALUATION"
            and sample.evaluation is not None
            and type(sample.evaluation.task172_result) is Task172LocalResult
            and sample.residual is not None
            and sample.residual < 0
            for sample in valid_recovery_samples
        )
        self.all_valid_residuals_positive = bool(valid_recovery_samples) and all(
            sample.classification == "VALID_CELL_EVALUATION"
            and sample.evaluation is not None
            and type(sample.evaluation.task172_result) is Task172LocalResult
            and sample.residual is not None
            and sample.residual > 0
            for sample in valid_recovery_samples
        )
        self.sign_pair_found = sign_pair_found
        self.eligible_root_found = eligible_root_found


class _Task172NumericalHole(Exception):
    """A preflight-valid trial rejected only by native residual acceptance."""

    def __init__(
        self,
        request_hash: str | None = None,
        blocked_result_hash: str | None = None,
        *,
        request_hash_replay_passed: bool = False,
        blocked_result_hash_replay_passed: bool = False,
        exact_blocked_result_type: bool = False,
        task172_request: Task172LocalRequest | CandidateTask172LocalRequest | None = None,
        task172_blocked_result: Task172BlockedResult | None = None,
        last_task172_solver_trace: tuple[dict[str, Any], ...] = (),
    ):
        super().__init__("BLOCKED_RESIDUAL_ACCEPTANCE")
        self.request_hash = request_hash
        self.blocked_result_hash = blocked_result_hash
        self.request_hash_replay_passed = request_hash_replay_passed
        self.blocked_result_hash_replay_passed = blocked_result_hash_replay_passed
        self.exact_blocked_result_type = exact_blocked_result_type
        self.task172_request = task172_request
        self.task172_blocked_result = task172_blocked_result
        self.last_task172_solver_trace = last_task172_solver_trace


@dataclass(frozen=True)
class _CellRootTrialReceipt:
    mesh_subdivisions: int | None
    physical_support_id: str
    tube_cell_id: str
    shell_cell_id: str
    wall_interface_id: str
    outer_iteration: int | None
    shooting_enthalpy_j_kg: str | None
    trial_sequence_index: int
    search_phase: str
    search_level: int
    q_trial_w: str
    classification: Literal[
        "VALID_CELL_EVALUATION",
        "TASK172_NUMERICAL_HOLE",
        "LOW_SIDE_DOMAIN_INFEASIBLE",
        "HARD_BLOCKER",
    ]
    task172_request_hash: str | None = None
    task172_result_id: str | None = None
    task172_result_hash: str | None = None
    task172_signed_q_hot_to_cold_w: str | None = None
    f_q_w: str | None = None
    tube_local_temperature_k: str | None = None
    shell_local_temperature_k: str | None = None
    failure_code: str | None = None
    blocked_result_hash: str | None = None
    blocked_request_hash_replay_passed: bool | None = None
    blocked_result_hash_replay_passed: bool | None = None
    exact_blocked_result_type: bool | None = None
    physical_result_id: str | None = None
    physical_result_hash: str | None = None
    residual_sign: Literal["NEGATIVE", "ZERO", "POSITIVE"] | None = None
    diagnostic_last_iterate_used: Literal[False] = False
    task172_request_model_dump: dict[str, Any] | None = None
    task172_blocked_diagnostic_last_iterate: tuple[str, ...] | None = None
    task172_solver_trace: tuple[dict[str, Any], ...] | None = None


@dataclass(frozen=True)
class _EndpointHoleLevelEvent:
    level: int
    probe_q_w: float
    trial: _CellTrial
    hole_edge_before_q_w: float
    anchor_before: _CellTrial
    hole_edge_after_q_w: float
    anchor_after: _CellTrial
    sign_pair_found: bool
    eligible_root_found: bool


@dataclass(frozen=True)
class _EndpointHoleLevelReceipt:
    mesh_subdivisions: int | None
    physical_support_id: str
    tube_cell_id: str
    shell_cell_id: str
    wall_interface_id: str
    outer_iteration: int | None
    shooting_enthalpy_j_kg: str | None
    hole_endpoint_side: Literal["LOWER_ENDPOINT", "UPPER_ENDPOINT"]
    level: int
    probe_q_w: str
    probe_classification: str
    probe_task172_result_hash: str | None
    probe_task172_q_w: str | None
    probe_f_q_w: str | None
    hole_edge_before_q_w: str
    valid_anchor_before_q_w: str | None
    valid_anchor_before_f_q_w: str | None
    valid_anchor_before_task172_result_hash: str | None
    hole_edge_after_q_w: str
    valid_anchor_after_q_w: str | None
    valid_anchor_after_f_q_w: str | None
    valid_anchor_after_task172_result_hash: str | None
    sign_pair_found: bool
    eligible_root_found: bool


@dataclass(frozen=True)
class _EndpointHoleSummary:
    mesh_subdivisions: int | None
    physical_support_id: str
    tube_cell_id: str
    shell_cell_id: str
    wall_interface_id: str
    outer_iteration: int | None
    shooting_enthalpy_j_kg: str | None
    physical_lower_q_w: str
    physical_upper_q_w: str
    hole_endpoint_q_w: str
    hole_endpoint_side: Literal["LOWER_ENDPOINT", "UPPER_ENDPOINT"]
    initial_valid_anchor_q_w: str
    initial_valid_anchor_f_q_w: str
    initial_valid_anchor_task172_result_hash: str


@dataclass
class _CellSearchStats:
    task172_local_evaluation_count: int = 0
    task172_evaluation_wall_seconds: float = 0.0
    outer_trial_count: int = 0
    task172_numerical_hole_count: int = 0
    task172_numerical_hole_counts_by_code: dict[str, int] = field(default_factory=dict)
    task172_numerical_hole_trials: list[dict[str, str]] = field(default_factory=list)
    trial_receipts: list[_CellRootTrialReceipt] = field(default_factory=list)
    endpoint_hole_summaries: list[_EndpointHoleSummary] = field(default_factory=list)
    endpoint_hole_level_receipts: list[_EndpointHoleLevelReceipt] = field(default_factory=list)
    maximum_hole_recovery_depth_observed: int = 0

    def record_evaluation(self, wall_seconds: float = 0.0) -> None:
        self.task172_local_evaluation_count += 1
        self.task172_evaluation_wall_seconds += wall_seconds

    def record_outer_trial(self) -> None:
        self.outer_trial_count += 1

    def record_hole(self, q_w: float, support_id: str) -> None:
        code = "BLOCKED_RESIDUAL_ACCEPTANCE"
        self.task172_numerical_hole_count += 1
        self.task172_numerical_hole_counts_by_code[code] = (
            self.task172_numerical_hole_counts_by_code.get(code, 0) + 1
        )
        self.task172_numerical_hole_trials.append(
            {"q_trial_w": repr(q_w), "failure_code": code, "physical_support_id": support_id}
        )


def _task173_capture_cell_root_diagnostics_enabled() -> bool:
    return os.environ.get("HXFORGE_TASK173_CAPTURE_CELL_ROOT_DIAGNOSTICS", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def _serialize_cell_search_stats(stats: _CellSearchStats) -> dict[str, Any]:
    """JSON-serializable snapshot for V08-03 blocked-rating exports (diagnostics only)."""

    def receipt_as_json(receipt: _CellRootTrialReceipt) -> dict[str, Any]:
        payload = asdict(receipt)
        dump = payload.get("task172_request_model_dump")
        if dump is not None:
            payload["task172_request_model_dump"] = dump
        return payload

    return {
        "schema_version": "task173.cell-search-stats-export.v1",
        "task172_local_evaluation_count": stats.task172_local_evaluation_count,
        "task172_evaluation_wall_seconds": stats.task172_evaluation_wall_seconds,
        "outer_trial_count": stats.outer_trial_count,
        "task172_numerical_hole_count": stats.task172_numerical_hole_count,
        "task172_numerical_hole_counts_by_code": dict(stats.task172_numerical_hole_counts_by_code),
        "task172_numerical_hole_trials": list(stats.task172_numerical_hole_trials),
        "maximum_hole_recovery_depth_observed": stats.maximum_hole_recovery_depth_observed,
        "trial_receipts": [receipt_as_json(item) for item in stats.trial_receipts],
        "endpoint_hole_summaries": [asdict(item) for item in stats.endpoint_hole_summaries],
        "endpoint_hole_level_receipts": [
            asdict(item) for item in stats.endpoint_hole_level_receipts
        ],
    }


def _task173_cell_search_stats_diagnostics(stats: _CellSearchStats) -> tuple[str, ...]:
    return (
        "task173_cell_search_stats_json="
        + json.dumps(_serialize_cell_search_stats(stats), sort_keys=True, separators=(",", ":")),
    )


@dataclass(frozen=True)
class _ThermoState:
    native: FluidState
    snapshot: PropertySnapshot
    snapshot_hash: str


@dataclass(frozen=True)
class _CellEvaluation:
    q_w: Decimal
    tube_downstream: _ThermoState
    shell_next_physical: _ThermoState
    tube_local: _ThermoState
    shell_local: _ThermoState
    task172_request: Task172LocalRequest | CandidateTask172LocalRequest
    task172_result: Task172LocalResult


@dataclass(frozen=True)
class _CellTrial:
    q_w: float
    classification: Literal[
        "VALID_CELL_EVALUATION",
        "TASK172_NUMERICAL_HOLE",
        "LOW_SIDE_DOMAIN_INFEASIBLE",
        "HARD_BLOCKER",
    ]
    evaluation: _CellEvaluation | None = None
    residual: Decimal | None = None
    failure_code: str | None = None
    task172_request_hash: str | None = None
    blocked_result_hash: str | None = None
    blocked_request_hash_replay_passed: bool = False
    blocked_result_hash_replay_passed: bool = False
    exact_blocked_result_type: bool = False
    task172_request: Task172LocalRequest | CandidateTask172LocalRequest | None = None
    task172_blocked_result: Task172BlockedResult | None = None
    last_task172_solver_trace: tuple[dict[str, Any], ...] = ()


def _eligible_trial(trial: _CellTrial) -> bool:
    if (
        trial.classification != "VALID_CELL_EVALUATION"
        or trial.evaluation is None
        or trial.residual is None
    ):
        return False
    q_scale = max(abs(Decimal(str(trial.q_w))), Decimal("1"))
    tolerance = Decimal("1e-6")
    if variable_water_temperature_active(active_experimental_thermal_boundary()):
        tolerance = max(tolerance, q_scale * Decimal("2e-8"))
    return abs(trial.residual) <= tolerance


def _cell_q_bisection_collapsed(left: _CellTrial, right: _CellTrial) -> bool:
    midpoint = left.q_w + (right.q_w - left.q_w) / 2.0
    return midpoint in (left.q_w, right.q_w) or float(midpoint) in (
        float(left.q_w),
        float(right.q_w),
    )


def _cell_residual_acceptance_tolerance_w(evaluation: _CellEvaluation) -> Decimal:
    q_scale = max(abs(evaluation.q_w), Decimal("1"))
    # Trial q is binary64 while Task172 closure is Decimal-heavy; at ~40 kW duty the
    # residual plateaus near 1e-4 W when float q bisection collapses (R24 wide-ΔT).
    provider_coordinate_floor = q_scale * Decimal("2e-8")
    return max(Decimal("1e-6"), provider_coordinate_floor)


def _accept_cell_root_at_float_precision_floor(
    left: _CellTrial,
    right: _CellTrial,
    *,
    require_collapsed: bool = True,
) -> _CellEvaluation | None:
    """Accept a cell root when float q bisection collapses but residuals bracket zero (R24)."""
    bound = active_experimental_thermal_boundary()
    if not variable_water_temperature_active(bound):
        return None
    if (
        left.classification != "VALID_CELL_EVALUATION"
        or right.classification != "VALID_CELL_EVALUATION"
    ):
        return None
    if (
        left.evaluation is None
        or right.evaluation is None
        or left.residual is None
        or right.residual is None
    ):
        return None
    if require_collapsed and not _cell_q_bisection_collapsed(left, right):
        return None
    if not require_collapsed:
        q_scale = max(abs(left.q_w), abs(right.q_w), 1.0)
        if abs(right.q_w - left.q_w) > q_scale * 1e-9:
            return None
    if left.residual > 0 or right.residual < 0:
        return None
    candidates = (left, right) if abs(left.residual) <= abs(right.residual) else (right, left)
    for trial in candidates:
        assert trial.evaluation is not None and trial.residual is not None
        tolerance = _cell_residual_acceptance_tolerance_w(trial.evaluation)
        if abs(trial.residual) <= tolerance:
            return trial.evaluation
    return None


def _coarse_both_endpoint_hole_scan(
    lower: float,
    upper: float,
    *,
    evaluate: Callable[[float], _CellTrial],
    on_level: Callable[[int], None] | None = None,
) -> tuple[_CellTrial, _CellTrial] | None:
    """When both physical endpoints are holes, scan interior q for a valid sign bracket."""
    span = upper - lower
    if span <= 0:
        return None
    valid: list[_CellTrial] = []
    for index in range(1, MAX_COARSE_HOLE_RECOVERY_STEPS + 1):
        if on_level is not None:
            on_level(MAX_HOLE_DYADIC_LEVELS_PER_BRACKET + index)
        probe = lower + (index / (MAX_COARSE_HOLE_RECOVERY_STEPS + 1)) * span
        if probe <= lower or probe >= upper:
            continue
        trial = evaluate(probe)
        if trial.classification == "HARD_BLOCKER":
            raise _Stage3Failure(trial.failure_code or "BLOCKED_CELL_TASK172_HARD_BLOCKER")
        if trial.classification == "LOW_SIDE_DOMAIN_INFEASIBLE":
            raise _Stage3Failure(
                "BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED",
                "both-endpoint-hole coarse probe exited property domain",
            )
        if trial.classification == "VALID_CELL_EVALUATION" and trial.residual is not None:
            valid.append(trial)
    pairs = _valid_sign_pairs(valid)
    return pairs[0] if pairs else None


def _valid_sign_pairs(trials: list[_CellTrial]) -> list[tuple[_CellTrial, _CellTrial]]:
    valid = sorted(
        (
            trial
            for trial in trials
            if trial.classification == "VALID_CELL_EVALUATION"
            and trial.evaluation is not None
            and trial.residual is not None
        ),
        key=lambda trial: trial.q_w,
    )
    pairs = [
        (left, right)
        for left, right in zip(valid, valid[1:], strict=False)
        if left.residual is not None
        and right.residual is not None
        and left.residual <= 0
        and right.residual >= 0
    ]
    return sorted(pairs, key=lambda pair: (pair[1].q_w - pair[0].q_w, pair[0].q_w))


def _dyadic_refine_valid_bracket(
    left: _CellTrial,
    right: _CellTrial,
    hole: _CellTrial,
    *,
    evaluate: Callable[[float], _CellTrial],
    all_trials: Callable[[], list[_CellTrial]],
    record_hole_neighbors: Callable[[list[_CellTrial]], None],
    on_level: Callable[[int], None] | None = None,
) -> tuple[_CellTrial, _CellTrial, _CellTrial | None]:
    """Refine locally around one hole with at most two probes per level."""
    if (
        left.classification != "VALID_CELL_EVALUATION"
        or right.classification != "VALID_CELL_EVALUATION"
        or hole.classification != "TASK172_NUMERICAL_HOLE"
        or not left.q_w < hole.q_w < right.q_w
        or left.residual is None
        or right.residual is None
        or left.residual > 0
        or right.residual < 0
    ):
        raise _Stage3Failure("BLOCKED_CELL_VALID_POINT_BRACKET_SIGN_INVALID")
    left_anchor, right_anchor = left, right
    left_hole_edge = right_hole_edge = hole.q_w
    for level in range(1, MAX_HOLE_DYADIC_LEVELS_PER_BRACKET + 1):
        if on_level is not None:
            on_level(level)
        evaluated_q = {trial.q_w for trial in all_trials()}
        probes = sorted(
            {
                (left_anchor.q_w + left_hole_edge) / 2.0,
                (right_hole_edge + right_anchor.q_w) / 2.0,
            }
        )
        level_trials: list[_CellTrial] = []
        for probe in probes:
            if probe in evaluated_q or not left.q_w < probe < right.q_w:
                continue
            trial = evaluate(probe)
            level_trials.append(trial)
            if trial.classification == "HARD_BLOCKER":
                raise _Stage3Failure(trial.failure_code or "BLOCKED_CELL_TASK172_HARD_BLOCKER")
            if trial.classification == "LOW_SIDE_DOMAIN_INFEASIBLE":
                raise _Stage3Failure(
                    "BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED",
                    "local hole probe exited property domain",
                )
            if probe < hole.q_w:
                if trial.classification == "TASK172_NUMERICAL_HOLE":
                    left_hole_edge = probe
                elif (
                    trial.classification == "VALID_CELL_EVALUATION"
                    and trial.residual is not None
                    and trial.residual <= 0
                ):
                    left_anchor = trial
            elif trial.classification == "TASK172_NUMERICAL_HOLE":
                right_hole_edge = probe
            elif (
                trial.classification == "VALID_CELL_EVALUATION"
                and trial.residual is not None
                and trial.residual >= 0
            ):
                right_anchor = trial
        samples = [trial for trial in all_trials() if left.q_w <= trial.q_w <= right.q_w]
        eligible = [trial for trial in level_trials if _eligible_trial(trial)]
        if eligible:
            record_hole_neighbors(all_trials())
            selected = min(
                eligible,
                key=lambda trial: (abs(trial.residual or Decimal(0)), trial.q_w),
            )
            return left, right, selected
        sign_pairs = _valid_sign_pairs(samples)
        if sign_pairs:
            next_left, next_right = sign_pairs[0]
            if next_right.q_w - next_left.q_w < right.q_w - left.q_w:
                record_hole_neighbors(all_trials())
                return next_left, next_right, None
    raise _Stage3Failure(
        "BLOCKED_CELL_VALID_EVALUATION_BRACKET_UNRESOLVED",
        f"maximum_hole_dyadic_levels={MAX_HOLE_DYADIC_LEVELS_PER_BRACKET}",
        "maximum_hole_probes_per_level=2",
        f"valid_bracket=[{left.q_w!r},{right.q_w!r}]",
    )


def _discover_valid_sign_bracket_from_endpoint_holes(
    lower_bound_q: float,
    upper_bound_q: float,
    endpoint_trials: tuple[_CellTrial, _CellTrial],
    *,
    evaluate: Callable[[float], _CellTrial],
    all_trials: Callable[[], list[_CellTrial]],
    record_hole_neighbors: Callable[[list[_CellTrial]], None],
    on_level: Callable[[int], None] | None = None,
    on_recovery_level: Callable[[_EndpointHoleLevelEvent], None] | None = None,
) -> tuple[_CellTrial, _CellTrial, _CellTrial | None]:
    """Resolve one endpoint hole by bounded bisection toward its valid anchor."""
    if upper_bound_q <= lower_bound_q or any(
        trial.classification not in ("VALID_CELL_EVALUATION", "TASK172_NUMERICAL_HOLE")
        for trial in endpoint_trials
    ):
        raise _Stage3Failure("BLOCKED_CELL_VALID_POINT_BRACKET_SIGN_INVALID")
    lower_trial, upper_trial = endpoint_trials
    if (
        lower_trial.classification == "TASK172_NUMERICAL_HOLE"
        and upper_trial.classification == "TASK172_NUMERICAL_HOLE"
    ):
        raise _Stage3Failure(
            "BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED",
            "both physical endpoints are numerical holes; no valid sign anchor exists",
        )
    lower_hole = lower_trial.classification == "TASK172_NUMERICAL_HOLE"
    hole_edge = lower_bound_q if lower_hole else upper_bound_q
    anchor = upper_trial if lower_hole else lower_trial
    if anchor.residual is None or anchor.evaluation is None:
        raise _Stage3Failure("BLOCKED_CELL_VALID_POINT_BRACKET_SIGN_INVALID")
    endpoint_side: Literal["LOWER_ENDPOINT", "UPPER_ENDPOINT"] = (
        "LOWER_ENDPOINT" if lower_hole else "UPPER_ENDPOINT"
    )
    valid_recovery_samples: list[_CellTrial] = []
    dyadic_levels_completed = 0

    def _ingest_endpoint_hole_probe(
        *,
        level: int,
        probe: float,
        hole_edge_before: float,
        anchor_before: _CellTrial,
    ) -> tuple[_CellTrial, _CellTrial, _CellTrial | None] | Literal["CONTINUE", "BREAK"]:
        nonlocal hole_edge, anchor
        trial = evaluate(probe)
        if trial.classification == "HARD_BLOCKER":
            raise _Stage3Failure(trial.failure_code or "BLOCKED_CELL_TASK172_HARD_BLOCKER")
        if trial.classification == "LOW_SIDE_DOMAIN_INFEASIBLE":
            raise _Stage3Failure(
                "BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED",
                "endpoint-hole probe exited property domain",
            )
        if trial.classification == "TASK172_NUMERICAL_HOLE":
            hole_edge = probe
            if on_recovery_level is not None:
                on_recovery_level(
                    _EndpointHoleLevelEvent(
                        level=level,
                        probe_q_w=probe,
                        trial=trial,
                        hole_edge_before_q_w=hole_edge_before,
                        anchor_before=anchor_before,
                        hole_edge_after_q_w=hole_edge,
                        anchor_after=anchor,
                        sign_pair_found=False,
                        eligible_root_found=False,
                    )
                )
            return "CONTINUE"
        if trial.classification != "VALID_CELL_EVALUATION" or trial.residual is None:
            raise _Stage3Failure("BLOCKED_CELL_VALID_POINT_BRACKET_SIGN_INVALID")
        valid_recovery_samples.append(trial)
        if _eligible_trial(trial):
            if on_recovery_level is not None:
                on_recovery_level(
                    _EndpointHoleLevelEvent(
                        level=level,
                        probe_q_w=probe,
                        trial=trial,
                        hole_edge_before_q_w=hole_edge_before,
                        anchor_before=anchor_before,
                        hole_edge_after_q_w=hole_edge,
                        anchor_after=trial,
                        sign_pair_found=False,
                        eligible_root_found=True,
                    )
                )
            record_hole_neighbors(all_trials())
            return trial, trial, trial
        samples = [
            candidate
            for candidate in all_trials()
            if lower_bound_q <= candidate.q_w <= upper_bound_q
        ]
        sign_pairs = _valid_sign_pairs(samples)
        if on_recovery_level is not None:
            on_recovery_level(
                _EndpointHoleLevelEvent(
                    level=level,
                    probe_q_w=probe,
                    trial=trial,
                    hole_edge_before_q_w=hole_edge_before,
                    anchor_before=anchor_before,
                    hole_edge_after_q_w=hole_edge,
                    anchor_after=trial,
                    sign_pair_found=bool(sign_pairs),
                    eligible_root_found=False,
                )
            )
        if sign_pairs:
            record_hole_neighbors(all_trials())
            return sign_pairs[0][0], sign_pairs[0][1], None
        anchor = trial
        return "CONTINUE"

    for level in range(1, MAX_HOLE_DYADIC_LEVELS_PER_BRACKET + 1):
        dyadic_levels_completed = level
        if on_level is not None:
            on_level(level)
        hole_edge_before = hole_edge
        anchor_before = anchor
        probe = (hole_edge + anchor.q_w) / 2.0
        if probe == hole_edge or probe == anchor.q_w:
            break
        outcome = _ingest_endpoint_hole_probe(
            level=level,
            probe=probe,
            hole_edge_before=hole_edge_before,
            anchor_before=anchor_before,
        )
        if isinstance(outcome, str):
            if outcome in ("CONTINUE", "BREAK"):
                pass
            else:
                raise ValueError(f"unexpected hole recovery marker: {outcome!r}")
            continue
        return outcome
    else:
        dyadic_levels_completed = MAX_HOLE_DYADIC_LEVELS_PER_BRACKET

    span = anchor.q_w - hole_edge
    run_coarse_recovery = (
        span > 0
        and lower_hole
        and anchor.residual is not None
        and anchor.residual > 0
        and (
            not valid_recovery_samples
            or any(
                sample.residual is not None and sample.residual < 0
                for sample in valid_recovery_samples
            )
        )
    )
    if run_coarse_recovery:
        for index in range(1, MAX_COARSE_HOLE_RECOVERY_STEPS + 1):
            level = MAX_HOLE_DYADIC_LEVELS_PER_BRACKET + index
            if on_level is not None:
                on_level(level)
            probe = hole_edge + (index / (MAX_COARSE_HOLE_RECOVERY_STEPS + 1)) * span
            if probe <= hole_edge or probe >= anchor.q_w:
                continue
            outcome = _ingest_endpoint_hole_probe(
                level=level,
                probe=probe,
                hole_edge_before=hole_edge,
                anchor_before=anchor,
            )
            if isinstance(outcome, str):
                if outcome in ("CONTINUE", "BREAK"):
                    pass
                else:
                    raise ValueError(f"unexpected hole recovery marker: {outcome!r}")
                continue
            return outcome

    if dyadic_levels_completed == MAX_HOLE_DYADIC_LEVELS_PER_BRACKET:
        raise _EndpointHoleRecoveryExhausted(
            endpoint_side=endpoint_side,
            recovery_levels_executed=MAX_HOLE_DYADIC_LEVELS_PER_BRACKET,
            valid_recovery_samples=tuple(valid_recovery_samples),
            sign_pair_found=False,
            eligible_root_found=False,
        )

    raise _Stage3Failure(
        "BLOCKED_CELL_VALID_EVALUATION_BRACKET_UNRESOLVED",
        "endpoint-hole recovery stopped before exhausting all authorized levels",
        f"endpoint_side={endpoint_side}",
        f"physical_interval=[{lower_bound_q!r},{upper_bound_q!r}]",
    )


@dataclass(frozen=True)
class _CellRecord:
    support: Any
    solution: _CellEvaluation
    tube_upstream_face: FaceState
    tube_downstream_face: FaceState
    shell_physical_left_face: FaceState
    shell_physical_right_face: FaceState
    tube_receipt: LocalStateReceipt
    shell_receipt: LocalStateReceipt
    rated_cell: RatedCell
    tube_approach_k: Decimal
    shell_approach_k: Decimal


@dataclass(frozen=True)
class _MeshRun:
    subdivisions: int
    faces_tube: tuple[FaceState, ...]
    faces_shell: tuple[FaceState, ...]
    cells: tuple[_CellRecord, ...]
    observables: MeshObservables
    mesh_result_hash: str
    shooting_enthalpy: Decimal
    bisection_iterations: int
    task172_numerical_hole_neighborhoods: tuple[dict[str, str], ...] = ()
    transient_provider_enclosure_event_hashes: tuple[str, ...] = ()
    outer_decision_certificate_hashes: tuple[str, ...] = ()
    outer_decision_certificate_projections: tuple[str, ...] = ()
    outer_decision_action_sequence: tuple[str, ...] = ()


@dataclass(frozen=True)
class _OuterTrial:
    classification: str
    enthalpy_j_kg: Decimal
    mesh_run: _MeshRun | None = None
    diagnostics: tuple[str, ...] = ()


@dataclass
class _CandidateTransientControl:
    mode: Literal["DETECT", "LEFT_BRANCH", "RIGHT_BRANCH", "DISABLED"]
    mesh_subdivisions: int
    outer_iteration: int
    shooting_enthalpy: Decimal
    events: list[dict[str, Any]] = field(default_factory=list)
    triggered: bool = False


class _ProviderQuantizationTrigger(Exception):
    """Eligible candidate-only provider-state exhaustion in a transient trial."""

    def __init__(self, event: dict[str, Any]) -> None:
        super().__init__("PROVIDER_QUANTIZATION_ENCLOSURE_TRIGGER")
        self.event = event


@dataclass(frozen=True)
class _CandidateRatingContext:
    request: CandidateRatingRequest
    shell_authority: CandidateShellFlowAuthority
    topology_id: str
    task171_result_hash: str
    mesh_identity: str
    physical_ownership_hash: str
    tube_flow_path_id: str
    shell_flow_path_id: str
    interval_count: int


_CANDIDATE_RATING_CONTEXT: ContextVar[_CandidateRatingContext | None] = ContextVar(
    "task173_candidate_rating_context", default=None
)
_CANDIDATE_TRANSIENT_CONTROL: ContextVar[_CandidateTransientControl | None] = ContextVar(
    "task173_candidate_transient_control", default=None
)


def _d(value: float | Decimal) -> Decimal:
    if type(value) is Decimal:
        result = value
    elif type(value) is float and math.isfinite(value):
        result = Decimal(str(value))
    else:
        raise TypeError("TASK173 canonical numeric values must be finite float or Decimal")
    if not result.is_finite():
        raise ValueError("non-finite TASK173 value")
    return result


def _candidate_context(request: CandidateRatingRequest) -> _CandidateRatingContext:
    topology = request.task171_result
    definition = topology.topology_definition
    if (
        topology.status != "VALIDATED"
        or topology.topology_id is None
        or topology.result_hash is None
        or topology.mesh_identity is None
        or topology.physical_ownership_hash is None
        or definition is None
        or not definition.intervals
    ):
        raise _Stage3Failure("BLOCKED_CANDIDATE_TASK171_BINDING")
    tube_paths = [path.flow_path_id for path in definition.paths if path.side.value == "TUBE"]
    shell_paths = [path.flow_path_id for path in definition.paths if path.side.value == "SHELL"]
    if len(tube_paths) != 1 or len(shell_paths) != 1:
        raise _Stage3Failure("BLOCKED_CANDIDATE_FLOW_PATH_IDENTITY")
    shell_authority = CandidateShellFlowAuthority(
        task031_geometry=request.task031_geometry,
        task166_result=request.task166_result,
    )
    return _CandidateRatingContext(
        request=request,
        shell_authority=shell_authority,
        topology_id=topology.topology_id,
        task171_result_hash=topology.result_hash,
        mesh_identity=topology.mesh_identity,
        physical_ownership_hash=topology.physical_ownership_hash,
        tube_flow_path_id=tube_paths[0],
        shell_flow_path_id=shell_paths[0],
        interval_count=len(definition.intervals),
    )


def _binary64_adjacent(left: float, right: float) -> bool:
    if left == right:
        return True
    low, high = sorted((left, right))
    return math.nextafter(low, high) == high


def _provider_input_enthalpy(state: _ThermoState) -> str | None:
    if state.snapshot.query_type != "PH":
        return None
    return state.snapshot.inputs.get("enthalpy_j_kg")


def _candidate_provider_q13_identity_bound(
    *,
    context: _CandidateRatingContext,
    control: _CandidateTransientControl,
    support: CandidateLocalSupport,
    left_request: CandidateTask172LocalRequest,
    right_request: CandidateTask172LocalRequest,
    left_result: Task172LocalResult,
    right_result: Task172LocalResult,
) -> bool:
    """Bind Q13 support hashes and physical-segment URIs in their native domains."""
    left_support_hash = recompute_task172_support_id(left_request)
    right_support_hash = recompute_task172_support_id(right_request)
    return (
        left_result.case_id == right_result.case_id == context.request.candidate_id
        and left_result.case_revision_id == right_result.case_revision_id
        and left_result.task171_result_hash
        == right_result.task171_result_hash
        == context.task171_result_hash
        and left_request.case_id == right_request.case_id == context.request.candidate_id
        and left_request.case_revision_id
        == right_request.case_revision_id
        == context.request.candidate_id
        and left_request.topology.task171_result_hash
        == right_request.topology.task171_result_hash
        == context.task171_result_hash
        and left_request.topology.topology_id
        == right_request.topology.topology_id
        == context.topology_id
        and left_request.topology.mesh_identity
        == right_request.topology.mesh_identity
        == context.mesh_identity
        and left_request.topology.physical_ownership_hash
        == right_request.topology.physical_ownership_hash
        == context.physical_ownership_hash
        and left_result.topology_id == right_result.topology_id == context.topology_id
        and left_result.physical_support_id == left_support_hash
        and right_result.physical_support_id == right_support_hash
        and left_support_hash == right_support_hash
        and left_result.physical_segment_id
        == right_result.physical_segment_id
        == left_request.support.physical_segment_id
        == right_request.support.physical_segment_id
        == support.physical_segment_id
        and left_request.support.mesh_level_identity
        == right_request.support.mesh_level_identity
        == support.mesh_level_identity
        == _candidate_mesh_identity(context, control.mesh_subdivisions)
        and left_result.tube_cell_id == right_result.tube_cell_id == support.tube_cell_id
        and left_result.shell_cell_id == right_result.shell_cell_id == support.shell_cell_id
        and left_result.wall_interface_id
        == right_result.wall_interface_id
        == support.wall_interface_id
        and left_request.support.wall_interface_id
        == right_request.support.wall_interface_id
        == support.wall_interface_id
    )


def _candidate_provider_enclosure_event(
    *,
    context: _CandidateRatingContext,
    control: _CandidateTransientControl,
    support: Any,
    left: _CellTrial,
    right: _CellTrial,
    trials: dict[float, _CellTrial],
) -> dict[str, Any] | None:
    """Build a production R2A event only when every frozen Q1-Q15 predicate holds."""
    if (
        left.classification != "VALID_CELL_EVALUATION"
        or right.classification != "VALID_CELL_EVALUATION"
        or left.evaluation is None
        or right.evaluation is None
        or left.residual is None
        or right.residual is None
    ):
        return None
    left_eval, right_eval = left.evaluation, right.evaluation
    left_result, right_result = left_eval.task172_result, right_eval.task172_result
    if type(left_result) is not Task172LocalResult or type(right_result) is not Task172LocalResult:
        return None
    left_request, right_request = left_eval.task172_request, right_eval.task172_request
    if (
        type(left_request) is not CandidateTask172LocalRequest
        or type(right_request) is not CandidateTask172LocalRequest
    ):
        return None

    state_pairs = (
        ("tube_downstream_h", left_eval.tube_downstream, right_eval.tube_downstream),
        ("shell_next_face_h", left_eval.shell_next_physical, right_eval.shell_next_physical),
        ("tube_midpoint_h", left_eval.tube_local, right_eval.tube_local),
        ("shell_midpoint_h", left_eval.shell_local, right_eval.shell_local),
    )
    coordinates: list[dict[str, Any]] = []
    coordinate_checks: list[bool] = []
    for name, left_state, right_state in state_pairs:
        left_input = _provider_input_enthalpy(left_state)
        right_input = _provider_input_enthalpy(right_state)
        if left_input is None or right_input is None:
            return None
        left_float, right_float = float(left_input), float(right_input)
        adjacent = _binary64_adjacent(left_float, right_float)
        low, high = sorted((left_float, right_float))
        no_interior = low == high or math.nextafter(low, high) == high
        coordinates.append(
            {
                "name": name,
                "left_decimal": left_input,
                "right_decimal": right_input,
                "left_hex": left_float.hex(),
                "right_hex": right_float.hex(),
                "identical": left_float == right_float,
                "adjacent_or_identical": adjacent,
                "no_representable_coordinate_between": no_interior,
            }
        )
        coordinate_checks.append(adjacent and no_interior)

    def property_identity(state: _ThermoState) -> bool:
        snapshot = state.snapshot
        return (
            effective_admitted_t_min_k()
            <= _d(state.native.temperature_k)
            <= effective_admitted_t_max_k()
            and _allowed_local_pressure_pa(_d(state.native.pressure_pa))
            and state.native.phase is PhaseRegion.LIQUID
            and state.native.provenance.fluid_identifier == "HEOS::Water"
            and snapshot.phase == "liquid"
            and snapshot.backend == "HEOS::Water"
            and snapshot.provider == "CoolProp"
            and snapshot.provider_version == "8.0.0"
            and snapshot.provider_git_revision == "ae81610e7d23efc57f9d051c8e70a4d66e87537f"
            and snapshot.reference_state == "DEF"
            and snapshot.query_type == "PH"
        )

    left_tube_re = left_result.tube_reynolds_number
    left_tube_pr = left_result.tube_prandtl_number_bulk
    right_tube_re = right_result.tube_reynolds_number
    right_tube_pr = right_result.tube_prandtl_number_bulk
    left_regime, left_corr, left_corr_version = select_regime(left_tube_re, left_tube_pr)
    right_regime, right_corr, right_corr_version = select_regime(right_tube_re, right_tube_pr)
    left_candidate = left_request.candidate_binding
    right_candidate = right_request.candidate_binding
    q_checks = {
        "Q1": left_result.status == right_result.status == "VALIDATED"
        and not left_result.blockers
        and not right_result.blockers,
        "Q2": left.residual < 0 < right.residual,
        "Q3": abs(left.residual) > Decimal("1e-6") and abs(right.residual) > Decimal("1e-6"),
        "Q4": not any(item.classification == "TASK172_NUMERICAL_HOLE" for item in trials.values()),
        "Q5": not any(item.classification == "HARD_BLOCKER" for item in trials.values()),
        "Q6": all(
            property_identity(state)
            for _, left_state, right_state in state_pairs
            for state in (left_state, right_state)
        ),
        "Q7": left.q_w < right.q_w and math.nextafter(left.q_w, right.q_w) == right.q_w,
        "Q8": all(coordinate_checks),
        "Q9": all(item["no_representable_coordinate_between"] for item in coordinates),
        "Q10": left_result.property_profile_id
        == right_result.property_profile_id
        == left_request.property_profile_id
        == right_request.property_profile_id
        and left_result.property_profile_canonical_hash
        == right_result.property_profile_canonical_hash
        and all(
            left_state.snapshot.configuration_fingerprint
            == right_state.snapshot.configuration_fingerprint
            for _, left_state, right_state in state_pairs
        ),
        "Q11": left_result.tube_correlation_id == right_result.tube_correlation_id
        and left_result.tube_correlation_version == right_result.tube_correlation_version
        and left_result.shell_correlation_id
        == right_result.shell_correlation_id
        == "TASK166_BELL_DELAWARE_WITH_REVIEWED_LOCAL_JMU"
        and left_result.shell_jmu_model_authority_canonical_hash
        == right_result.shell_jmu_model_authority_canonical_hash,
        "Q12": left_tube_re > Decimal("3000")
        and left_tube_re < Decimal("5000000")
        and right_tube_re > Decimal("3000")
        and right_tube_re < Decimal("5000000")
        and left_regime is right_regime is FlowRegime.TURBULENT
        and check_pr_envelope(left_regime, left_tube_pr)
        and check_pr_envelope(right_regime, right_tube_pr)
        and left_corr == right_corr == left_result.tube_correlation_id
        and left_corr_version == right_corr_version == left_result.tube_correlation_version,
        "Q13": _candidate_provider_q13_identity_bound(
            context=context,
            control=control,
            support=support,
            left_request=left_request,
            right_request=right_request,
            left_result=left_result,
            right_result=right_result,
        ),
        "Q14": left_result.numerical_profile_id == right_result.numerical_profile_id
        and left_result.r94_model_profile_canonical_hash
        == right_result.r94_model_profile_canonical_hash
        and left_result.r98_overlay_canonical_hash == right_result.r98_overlay_canonical_hash
        and left_result.selected_thermal_role_variant == right_result.selected_thermal_role_variant
        and left_result.property_profile_canonical_hash
        == right_result.property_profile_canonical_hash,
        "Q15": recompute_task172_request_hash(left_request) == left_result.request_hash
        and recompute_task172_request_hash(right_request) == right_result.request_hash
        and recompute_task172_result_hash(left_result) == left_result.result_hash
        and recompute_task172_result_hash(right_result) == right_result.result_hash
        and left_eval.q_w == Decimal(str(left.q_w))
        and right_eval.q_w == Decimal(str(right.q_w))
        and left_candidate.candidate_id == right_candidate.candidate_id
        and left_candidate.candidate_id == context.request.candidate_id
        and left_candidate.candidate_hash == right_candidate.candidate_hash
        and left_candidate.candidate_hash == context.request.candidate_hash
        and left_candidate.authority_package_id == right_candidate.authority_package_id
        and left_candidate.authority_package_id == context.request.authority_package_id
        and left_candidate.authority_package_hash == right_candidate.authority_package_hash
        and left_candidate.authority_package_hash == context.request.authority_package_hash
        and left_candidate.task166_result.result_hash
        == right_candidate.task166_result.result_hash
        == context.request.task166_result.result_hash
        and left_candidate.task171_result.result_hash
        == right_candidate.task171_result.result_hash
        == context.task171_result_hash,
    }
    if not all(q_checks.values()):
        return None

    with localcontext() as decimal_context:
        decimal_context.prec = 80
        provider_q_span = abs(
            right_result.signed_q_hot_to_cold_w - left_result.signed_q_hot_to_cold_w
        )
        provider_twi_span = abs(
            right_result.wall_temperature_inner_k - left_result.wall_temperature_inner_k
        )
        provider_two_span = abs(
            right_result.wall_temperature_outer_k - left_result.wall_temperature_outer_k
        )

    projection: dict[str, Any] = {
        "schema_version": "task173.r2a.transient-provider-enclosure-event.v1",
        "authority_id": "V07-T173-CELL-ROOT-PROVIDER-QUANTIZATION-ENCLOSURE-R2A",
        "authority_hash": "25bb3c27ca0610e217f29581d28d86cbae560a868b35bd031276355603b4733e",
        "candidate_id": context.request.candidate_id,
        "candidate_hash": context.request.candidate_hash,
        "mesh_identity": _candidate_mesh_identity(context, control.mesh_subdivisions),
        "mesh_subdivisions": control.mesh_subdivisions,
        "shooting_enthalpy_j_kg": str(control.shooting_enthalpy),
        "outer_iteration": control.outer_iteration,
        "branch": control.mode,
        "physical_support_id": support.physical_segment_id,
        "tube_cell_id": support.tube_cell_id,
        "shell_cell_id": support.shell_cell_id,
        "wall_interface_id": support.wall_interface_id,
        "left_q_w": repr(left.q_w),
        "right_q_w": repr(right.q_w),
        "left_q_hex": left.q_w.hex(),
        "right_q_hex": right.q_w.hex(),
        "left_f_w": str(left.residual),
        "right_f_w": str(right.residual),
        "left_endpoint_request_hash": left_result.request_hash,
        "right_endpoint_request_hash": right_result.request_hash,
        "left_endpoint_result_hash": left_result.result_hash,
        "right_endpoint_result_hash": right_result.result_hash,
        "left_endpoint_result_id": left_result.result_id,
        "right_endpoint_result_id": right_result.result_id,
        "provider_coordinates": coordinates,
        "endpoint_request_projection_left": left_request.model_dump(
            mode="json", fallback=_candidate_json_fallback
        ),
        "endpoint_request_projection_right": right_request.model_dump(
            mode="json", fallback=_candidate_json_fallback
        ),
        "endpoint_result_projection_left": left_result.model_dump(mode="json"),
        "endpoint_result_projection_right": right_result.model_dump(mode="json"),
        "Q1_Q15": q_checks,
        "representative_endpoint": "LEFT"
        if (abs(left.residual), left.q_w) <= (abs(right.residual), right.q_w)
        else "RIGHT",
        "exact_point_root_found": False,
        "provider_q_span_w": str(provider_q_span),
        "provider_twi_span_k": str(provider_twi_span),
        "provider_two_span_k": str(provider_two_span),
        "used_in_final_physical_acceptance": False,
    }
    projection["event_hash"] = canonical_sha256(projection)
    return projection


def _candidate_provider_floor_evaluation(
    *,
    context: _CandidateRatingContext,
    control: _CandidateTransientControl,
    support: Any,
    left: _CellTrial,
    right: _CellTrial,
    trials: dict[float, _CellTrial],
) -> _CellEvaluation | None:
    if control.mode == "DISABLED":
        raise _Stage3Failure(
            "BLOCKED_ACCEPTED_TRAJECTORY_PROVIDER_QUANTIZATION_UNRESOLVED",
            f"physical_support_id={support.physical_segment_id}",
            f"left_q_w={left.q_w}",
            f"right_q_w={right.q_w}",
        )
    if control.triggered:
        raise _Stage3Failure(
            "BLOCKED_NESTED_PROVIDER_QUANTIZATION_ENCLOSURE_UNSUPPORTED",
            f"candidate={context.request.candidate_id}",
            f"branch={control.mode}",
            f"outer_iteration={control.outer_iteration}",
            f"support={support.physical_segment_id}",
        )
    event = _candidate_provider_enclosure_event(
        context=context,
        control=control,
        support=support,
        left=left,
        right=right,
        trials=trials,
    )
    if event is None:
        return None
    if control.mode == "DETECT":
        raise _ProviderQuantizationTrigger(event)
    if control.mode not in {"LEFT_BRANCH", "RIGHT_BRANCH"}:
        raise _Stage3Failure("BLOCKED_CANDIDATE_TRANSIENT_CONTROL_MODE_INVALID", control.mode)
    control.triggered = True
    control.events.append(event)
    selected = left if control.mode == "LEFT_BRANCH" else right
    if selected.evaluation is None:
        raise _Stage3Failure("BLOCKED_ENDPOINT_IDENTITY_REPLAY_MISMATCH")
    return selected.evaluation


def _candidate_mesh_identity(context: _CandidateRatingContext, subdivisions: int) -> str:
    return canonical_sha256(
        {
            "profile_authority_id": PRODUCTION_MESH_PROFILE_AUTHORITY_ID,
            "candidate_id": context.request.candidate_id,
            "candidate_hash": context.request.candidate_hash,
            "task171_mesh_identity": context.mesh_identity,
            "subdivisions_per_physical_interval_per_side": subdivisions,
        }
    )


def _build_candidate_local_support(
    context: _CandidateRatingContext,
    physical_interval_index: int,
    subdivisions: int,
    subdivision_index: int,
) -> CandidateLocalSupport:
    definition = context.request.task171_result.topology_definition
    if definition is None or not 0 <= physical_interval_index < len(definition.intervals):
        raise _Stage3Failure("BLOCKED_CANDIDATE_PHYSICAL_INTERVAL_BINDING")
    interval = definition.intervals[physical_interval_index]
    start = Decimal(interval.start_m)
    end = Decimal(interval.end_m)
    with localcontext() as decimal_context:
        decimal_context.prec = 80
        child_length = (end - start) / Decimal(subdivisions)
        support_start = start + child_length * subdivision_index
        support_end = support_start + child_length
        inside_area = Decimal(interval.inside_area_m2) / Decimal(subdivisions)
        outside_area = Decimal(interval.outside_area_m2) / Decimal(subdivisions)
    mesh_id = _candidate_mesh_identity(context, subdivisions)
    identity = {
        "candidate_hash": context.request.candidate_hash,
        "task171_result_hash": context.task171_result_hash,
        "mesh_identity": mesh_id,
        "physical_segment_id": interval.physical_segment_id,
        "subdivision_index": subdivision_index,
    }
    tube_id = canonical_sha256({"role": "TUBE_CELL", **identity})
    shell_id = canonical_sha256({"role": "SHELL_CELL", **identity})
    wall_id = canonical_sha256({"role": "WALL_INTERFACE", **identity})
    return CandidateLocalSupport(
        candidate_id=context.request.candidate_id,
        candidate_hash=context.request.candidate_hash,
        physical_segment_id=interval.physical_segment_id,
        physical_segment_start_m=start,
        physical_segment_end_m=end,
        support_start_m=support_start,
        support_end_m=support_end,
        subdivisions_per_physical_interval_per_side=subdivisions,
        subdivision_index=subdivision_index,
        mesh_level_identity=mesh_id,
        tube_cell_id=f"urn:hxforge:task173:candidate-cell:tube:{tube_id}",
        shell_cell_id=f"urn:hxforge:task173:candidate-cell:shell:{shell_id}",
        wall_interface_id=f"urn:hxforge:task173:candidate-wall-interface:{wall_id}",
        inside_area_m2=inside_area,
        outside_area_m2=outside_area,
    )


def recompute_task173_request_hash(request: Task173Request) -> str:
    """Replay the immutable full-input identity of one TASK173 execution."""
    if type(request) is not Task173Request:
        raise TypeError("request hash replay requires exact Task173Request")
    return canonical_sha256(request.model_dump(mode="json"))


def recompute_task173_result_hash(result: Task173SuccessResult) -> str:
    """Replay the complete authoritative TASK173 result identity."""
    if type(result) is not Task173SuccessResult:
        raise TypeError("result hash replay requires exact Task173SuccessResult")
    projected = result.model_dump(mode="json")
    projected.pop("result_hash")
    projected.pop("result_id")
    return canonical_sha256(projected)


def _blocked(
    code: str,
    diagnostics: tuple[str, ...],
    request_hash: str | None,
    failed_mesh: int | None = None,
) -> Task173BlockedResult:
    projection = {
        "schema_version": "task173.fixed-geometry-rating-blocked.v1",
        "status": "BLOCKED",
        "failure_code": code,
        "failed_mesh_subdivisions": failed_mesh,
        "request_hash": request_hash,
        "diagnostics": list(diagnostics),
    }
    digest = canonical_sha256(projection)
    return Task173BlockedResult(
        schema_version="task173.fixed-geometry-rating-blocked.v1",
        status="BLOCKED",
        failure_code=code,
        failed_mesh_subdivisions=failed_mesh,
        request_hash=request_hash,
        diagnostics=diagnostics,
        result_hash=digest,
        result_id=f"urn:hxforge:task173:blocked:{digest}",
    )


def _roundtrip_float(value: float) -> str:
    if not math.isfinite(value):
        raise _Stage3Failure("BLOCKED_NONFINITE_PROPERTY_STATE")
    return str(Decimal(str(value)))


def _task172_canonical_binding_pressure_pa(pressure_pa: Decimal) -> Decimal:
    """Match CoolProp/Task173 float round-trip for R22 bulk-pressure binding."""
    return Decimal(_roundtrip_float(float(pressure_pa)))


def _split_bulk_pressure_local_temperature_approach_k() -> Decimal:
    """Allow sub-mK ordering slack when tube/shell bulk pressures differ (R22)."""
    if bulk_property_pressure_feedback_active(active_experimental_thermal_boundary()):
        return Decimal("0.0001")
    return Decimal(0)


def _local_hot_cold_temperature_crossing(local_approach_k: Decimal) -> bool:
    slack = _split_bulk_pressure_local_temperature_approach_k()
    if slack == 0:
        return local_approach_k < 0
    return local_approach_k < -slack


def _property_snapshot(state: FluidState) -> PropertySnapshot:
    provenance = state.provenance
    if (
        provenance.backend_name != "CoolProp"
        or provenance.backend_version != "8.0.0"
        or provenance.backend_git_revision != "ae81610e7d23efc57f9d051c8e70a4d66e87537f"
        or provenance.fluid_identifier != "HEOS::Water"
        or provenance.reference_state_policy is not ReferenceStatePolicy.DEF
        or state.phase is not PhaseRegion.LIQUID
    ):
        raise _Stage3Failure("BLOCKED_PROPERTY_AUTHORITY_OR_PHASE_MISMATCH")
    query_type = cast(Literal["TP", "PH"], provenance.query_type.value)
    if query_type not in {"TP", "PH"}:
        raise _Stage3Failure("BLOCKED_PROPERTY_QUERY_TYPE_MISMATCH", query_type)
    inputs = {key: _roundtrip_float(value) for key, value in provenance.inputs}
    return PropertySnapshot(
        temperature_k=_roundtrip_float(state.temperature_k),
        pressure_pa=_roundtrip_float(state.pressure_pa),
        enthalpy_j_kg=_roundtrip_float(state.enthalpy_j_kg),
        density_kg_m3=_roundtrip_float(state.density_kg_m3),
        cp_j_kg_k=_roundtrip_float(state.cp_j_kg_k),
        viscosity_pa_s=_roundtrip_float(state.viscosity_pa_s),
        conductivity_w_m_k=_roundtrip_float(state.conductivity_w_m_k),
        entropy_j_kg_k=_roundtrip_float(state.entropy_j_kg_k),
        phase="liquid",
        backend="HEOS::Water",
        provider="CoolProp",
        provider_version="8.0.0",
        provider_git_revision="ae81610e7d23efc57f9d051c8e70a4d66e87537f",
        reference_state="DEF",
        query_type=query_type,
        inputs=inputs,
        configuration_fingerprint=provenance.configuration_fingerprint,
    )


def _checked_thermo(
    state: FluidState,
    *,
    query_type: str,
) -> _ThermoState:
    snapshot = _property_snapshot(state)
    temperature = _d(state.temperature_k)
    pressure = _d(state.pressure_pa)
    enthalpy = _d(state.enthalpy_j_kg)
    # The approved property domain is expressed in T/P/phase. For a PH query,
    # the shooting enthalpy is hard-bounded before the provider call below;
    # the returned enthalpy is provider output. For a TP query, enthalpy is
    # likewise output, not a second shooting-coordinate input to clip or bound.
    if (
        not effective_admitted_t_min_k() <= temperature <= effective_admitted_t_max_k()
        or not _allowed_local_pressure_pa(pressure)
        or state.phase is not PhaseRegion.LIQUID
        or snapshot.query_type != query_type
    ):
        raise _Stage3Failure(
            "BLOCKED_LOCAL_STATE_RECONSTRUCTION_DOMAIN_EXIT",
            f"T={temperature}",
            f"P={pressure}",
            f"h={enthalpy}",
            f"query={query_type}",
        )
    identity = canonical_sha256(snapshot.model_dump(mode="json"))
    return _ThermoState(state, snapshot, identity)


def _reuse_authority_valid_thermo_state(state: _ThermoState) -> _ThermoState:
    """Validate an existing state identity without issuing a new property query."""
    if type(state) is not _ThermoState:
        raise _Stage3Failure("BLOCKED_LOCAL_STATE_IDENTITY_REPLAY", "unexpected thermo state type")
    try:
        replayed_snapshot = _property_snapshot(state.native)
    except _Stage3Failure as exc:
        raise _Stage3Failure("BLOCKED_LOCAL_STATE_IDENTITY_REPLAY", *exc.diagnostics) from exc
    if (
        replayed_snapshot != state.snapshot
        or canonical_sha256(state.snapshot.model_dump(mode="json")) != state.snapshot_hash
        or not effective_admitted_t_min_k()
        <= _d(state.native.temperature_k)
        <= effective_admitted_t_max_k()
        or not _allowed_local_pressure_pa(_d(state.native.pressure_pa))
        or state.native.phase is not PhaseRegion.LIQUID
        or state.snapshot.query_type not in {"TP", "PH"}
    ):
        raise _Stage3Failure(
            "BLOCKED_LOCAL_STATE_IDENTITY_REPLAY", "state authority replay mismatch"
        )
    return state


def _state_from_enthalpy(
    provider: PropertyProvider,
    enthalpy_j_kg: Decimal,
    *,
    shell_search_state: bool = False,
    side: Literal["TUBE", "SHELL"] = "TUBE",
) -> _ThermoState:
    h_min = _effective_h_min_j_kg()
    if enthalpy_j_kg < h_min:
        if shell_search_state:
            raise _LowSideDomainInfeasible
        raise _Stage3Failure("BLOCKED_LOCAL_STATE_RECONSTRUCTION_DOMAIN_EXIT", f"h={enthalpy_j_kg}")
    h_max = effective_admitted_h_max_j_kg(provider)
    if enthalpy_j_kg > h_max:
        raise _Stage3Failure("BLOCKED_LOCAL_STATE_RECONSTRUCTION_DOMAIN_EXIT", f"h={enthalpy_j_kg}")
    ceiling_h = effective_hot_ceiling_enthalpy_j_kg()
    r22_bulk_pressure = bulk_property_pressure_feedback_active(
        active_experimental_thermal_boundary()
    )
    if enthalpy_j_kg == H_MAX_J_KG:
        if r22_bulk_pressure and side != "TUBE":
            raise _Stage3Failure(
                "BLOCKED_LOCAL_STATE_RECONSTRUCTION_DOMAIN_EXIT",
                "H_MAX boundary applies to tube hot side only",
                f"side={side}",
            )
        # H_MAX is the reviewed 300 K boundary state. PH inversion can return
        # a temperature just above the closed domain. Use the native TP
        # producer at this exact boundary. Its returned enthalpy is retained
        # as provider output and is not reinterpreted as the shooting input.
        return _state_at_inlet(provider, T_MAX_K, side="TUBE")
    if (
        enthalpy_j_kg == ceiling_h
        and ceiling_h != H_MAX_J_KG
        and (side == "TUBE" or not r22_bulk_pressure)
    ):
        # Frozen reference-pressure mesh retains legacy ceiling enthalpy shortcut.
        return _state_at_inlet(provider, effective_tube_inlet_temperature_k(), side="TUBE")
    cold_h = effective_shell_cold_inlet_enthalpy_j_kg()
    cold_t = effective_shell_inlet_temperature_k()
    if enthalpy_j_kg == cold_h and side == "SHELL":
        return _state_at_inlet(provider, cold_t, side="SHELL")
    provider_enthalpy = Decimal(str(float(enthalpy_j_kg)))
    if provider_enthalpy < h_min:
        if shell_search_state:
            raise _LowSideDomainInfeasible
        raise _Stage3Failure(
            "BLOCKED_LOCAL_STATE_RECONSTRUCTION_DOMAIN_EXIT",
            f"provider_h={provider_enthalpy}",
        )
    if provider_enthalpy > h_max:
        raise _Stage3Failure(
            "BLOCKED_LOCAL_STATE_RECONSTRUCTION_DOMAIN_EXIT",
            f"provider_h={provider_enthalpy}",
        )
    eval_pressure = (
        effective_shell_property_evaluation_pressure_pa()
        if side == "SHELL"
        else effective_tube_property_evaluation_pressure_pa()
    )
    try:
        state = provider.state_ph(
            FluidIdentifier(name="Water"),
            pressure_pa=float(eval_pressure),
            enthalpy_j_kg=float(enthalpy_j_kg),
            reference_state=ReferenceStatePolicy.DEF,
        )
    except Exception as exc:
        raise _Stage3Failure(
            "BLOCKED_PROPERTY_EVALUATION_FAILURE", "state_ph", type(exc).__name__
        ) from exc
    temperature = _d(state.temperature_k)
    ph_enthalpy = _d(state.enthalpy_j_kg)
    if _cold_ph_rematerialization_allowed(
        shooting_enthalpy_j_kg=enthalpy_j_kg,
        ph_temperature_k=temperature,
        ph_enthalpy_j_kg=ph_enthalpy,
        cold_h=cold_h,
        cold_t=cold_t,
    ):
        tp_state = _state_at_inlet(provider, cold_t, side="SHELL")
        tp_h = _d(tp_state.native.enthalpy_j_kg)
        isotherm_width = cold_h - H_MIN_J_KG
        h_ulp = Decimal(str(math.ulp(float(H_MIN_J_KG))))
        if abs(enthalpy_j_kg - tp_h) > isotherm_width + h_ulp:
            raise _Stage3Failure(
                "BLOCKED_LOCAL_STATE_RECONSTRUCTION_DOMAIN_EXIT",
                "cold_ph_tp_enthalpy_mismatch",
                str(enthalpy_j_kg),
                str(tp_h),
            )
        return tp_state
    return _checked_thermo(state, query_type="PH")


def _state_at_inlet(
    provider: PropertyProvider,
    temperature_k: Decimal,
    *,
    side: Literal["TUBE", "SHELL"] = "TUBE",
) -> _ThermoState:
    eval_pressure = (
        effective_shell_property_evaluation_pressure_pa()
        if side == "SHELL"
        else effective_tube_property_evaluation_pressure_pa()
    )
    try:
        state = provider.state_tp(
            FluidIdentifier(name="Water"),
            temperature_k=float(temperature_k),
            pressure_pa=float(eval_pressure),
        )
    except Exception as exc:
        raise _Stage3Failure(
            "BLOCKED_PROPERTY_EVALUATION_FAILURE", "state_tp", type(exc).__name__
        ) from exc
    return _checked_thermo(state, query_type="TP")


def _face_state(
    thermo: _ThermoState,
    *,
    side: Literal["TUBE", "SHELL"],
    face_index: int,
    coordinate_m: Decimal,
    face_count: int,
    producer_authority_id: str,
) -> FaceState:
    candidate_context = _CANDIDATE_RATING_CONTEXT.get()
    case_revision_id = (
        candidate_context.request.candidate_id if candidate_context else CASE_REVISION_ID
    )
    topology_id = candidate_context.topology_id if candidate_context else TOPOLOGY_ID
    path_id = (
        candidate_context.tube_flow_path_id
        if candidate_context is not None and side == "TUBE"
        else candidate_context.shell_flow_path_id
        if candidate_context is not None
        else TUBE_FLOW_PATH_ID
        if side == "TUBE"
        else SHELL_FLOW_PATH_ID
    )
    if face_index == 0:
        role: Literal["INLET", "OUTLET", "INTERIOR"] = "INLET" if side == "TUBE" else "OUTLET"
    elif face_index == face_count:
        role = "OUTLET" if side == "TUBE" else "INLET"
    else:
        role = "INTERIOR"
    provenance: dict[str, str] = {
        "property_source": "CoolProp",
        "backend": "HEOS::Water",
        "version": "8.0.0",
        "reference_state": "DEF",
        "local_state_reconstruction_authority_id": LOCAL_STATE_RECONSTRUCTION_AUTHORITY_ID,
        "reconstruction_authority_hash": LOCAL_STATE_RECONSTRUCTION_AUTHORITY_HASH,
        "zero_q_state_identity_portability_authority_id": (
            ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_ID
        ),
        "zero_q_state_identity_portability_authority_hash": (
            ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_HASH
        ),
    }
    if candidate_context is not None:
        provenance.update(
            {
                "candidate_id": candidate_context.request.candidate_id,
                "candidate_hash": candidate_context.request.candidate_hash,
                "sizing_authority_package_hash": candidate_context.request.authority_package_hash,
            }
        )
    projection = {
        "schema_version": "task173.face-state.v1",
        "case_revision_id": case_revision_id,
        "topology_id": topology_id,
        "flow_path_id": path_id,
        "side": side,
        "face_index": face_index,
        "physical_coordinate_m": str(coordinate_m),
        "travel_role": role,
        "temperature_k": _roundtrip_float(thermo.native.temperature_k),
        "pressure_pa": str(_face_and_receipt_pressure_pa(thermo)),
        "enthalpy_j_kg": _roundtrip_float(thermo.native.enthalpy_j_kg),
        "property_profile_id": PROFILE_ID,
        "property_snapshot_hash": thermo.snapshot_hash,
        "producer_authority_id": producer_authority_id,
        "provenance": provenance,
    }
    digest = canonical_sha256(projection)
    return FaceState(
        face_id=f"urn:hxforge:task173:face:{digest}",
        face_hash=digest,
        case_revision_id=case_revision_id,
        topology_id=topology_id,
        flow_path_id=path_id,
        side=side,
        face_index=face_index,
        physical_coordinate_m=coordinate_m,
        travel_role=role,
        temperature_k=_d(thermo.native.temperature_k),
        pressure_pa=_face_and_receipt_pressure_pa(thermo),
        enthalpy_j_kg=_d(thermo.native.enthalpy_j_kg),
        property_profile_id=PROFILE_ID,
        property_snapshot_hash=thermo.snapshot_hash,
        property_snapshot=thermo.snapshot,
        producer_authority_id=producer_authority_id,
        provenance=provenance,
    )


def _local_state_receipt(
    *,
    side: Literal["TUBE", "SHELL"],
    support: Any,
    upstream: FaceState,
    downstream: FaceState,
    evaluation_state: _ThermoState,
    cell_id: str,
) -> LocalStateReceipt:
    candidate_context = _CANDIDATE_RATING_CONTEXT.get()
    case_revision_id = (
        candidate_context.request.candidate_id if candidate_context else CASE_REVISION_ID
    )
    topology_id = candidate_context.topology_id if candidate_context else TOPOLOGY_ID
    flow_path_id = (
        candidate_context.tube_flow_path_id
        if candidate_context is not None and side == "TUBE"
        else candidate_context.shell_flow_path_id
        if candidate_context is not None
        else TUBE_FLOW_PATH_ID
        if side == "TUBE"
        else SHELL_FLOW_PATH_ID
    )
    state_projection = {
        "schema_version": "task173.constitutive-evaluation-state.v1",
        "case_revision_id": case_revision_id,
        "topology_id": topology_id,
        "flow_path_id": flow_path_id,
        "side": side,
        "physical_support_id": support.physical_segment_id,
        "physical_segment_id": support.physical_segment_id,
        "numerical_cell_id": cell_id,
        "upstream_face_state_id": upstream.face_id,
        "upstream_face_state_hash": upstream.face_hash,
        "downstream_face_state_id": downstream.face_id,
        "downstream_face_state_hash": downstream.face_hash,
        "evaluation_temperature_k": _roundtrip_float(evaluation_state.native.temperature_k),
        "evaluation_pressure_pa": str(_face_and_receipt_pressure_pa(evaluation_state)),
        "evaluation_enthalpy_j_kg": _roundtrip_float(evaluation_state.native.enthalpy_j_kg),
        "property_profile_id": PROFILE_ID,
        "property_snapshot_hash": evaluation_state.snapshot_hash,
        "reconstruction_authority_id": LOCAL_STATE_RECONSTRUCTION_AUTHORITY_ID,
        "reconstruction_authority_hash": LOCAL_STATE_RECONSTRUCTION_AUTHORITY_HASH,
        "zero_q_state_identity_portability_authority_id": (
            ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_ID
        ),
        "zero_q_state_identity_portability_authority_hash": (
            ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_HASH
        ),
    }
    if candidate_context is not None:
        state_projection.update(
            {
                "candidate_id": candidate_context.request.candidate_id,
                "candidate_hash": candidate_context.request.candidate_hash,
            }
        )
    state_hash = canonical_sha256(state_projection)
    receipt_projection = {
        **state_projection,
        "constitutive_evaluation_state_id": f"urn:hxforge:task173:local-state:{state_hash}",
        "reconstruction_authority_hash": LOCAL_STATE_RECONSTRUCTION_AUTHORITY_HASH,
    }
    receipt_hash = canonical_sha256(receipt_projection)
    return LocalStateReceipt(
        receipt_id=f"urn:hxforge:task173:local-state-receipt:{receipt_hash}",
        receipt_hash=receipt_hash,
        side=side,
        physical_support_id=support.physical_segment_id,
        physical_segment_id=support.physical_segment_id,
        numerical_cell_id=cell_id,
        upstream_face_state_id=upstream.face_id,
        upstream_face_state_hash=upstream.face_hash,
        downstream_face_state_id=downstream.face_id,
        downstream_face_state_hash=downstream.face_hash,
        constitutive_evaluation_state_id=f"urn:hxforge:task173:local-state:{state_hash}",
        constitutive_evaluation_state_hash=state_hash,
        constitutive_evaluation_temperature_k=_d(evaluation_state.native.temperature_k),
        constitutive_evaluation_enthalpy_j_kg=_d(evaluation_state.native.enthalpy_j_kg),
        constitutive_evaluation_property_snapshot_hash=evaluation_state.snapshot_hash,
        constitutive_evaluation_property_snapshot=evaluation_state.snapshot,
        reconstruction_authority_id=LOCAL_STATE_RECONSTRUCTION_AUTHORITY_ID,
        reconstruction_authority_hash=LOCAL_STATE_RECONSTRUCTION_AUTHORITY_HASH,
        property_profile_id=PROFILE_ID,
        topology_id=topology_id,
        flow_path_id=flow_path_id,
    )


def _task172_request(
    support: Any,
    tube_state: _ThermoState,
    shell_state: _ThermoState,
    shell_authority: Any,
) -> Task172LocalRequest | CandidateTask172LocalRequest:
    candidate_context = _CANDIDATE_RATING_CONTEXT.get()
    if candidate_context is not None:
        candidate = candidate_context.request
        support_definition = candidate.task171_result.topology_definition
        if support_definition is None or type(support) is not CandidateLocalSupport:
            raise _Stage3Failure("BLOCKED_CANDIDATE_TASK172_SUPPORT")
        projection_hash = getattr(candidate_context, "_definition_projection_hash", None)
        if projection_hash is None:
            projection_hash = canonical_sha256(support_definition.model_dump(mode="json"))
            object.__setattr__(candidate_context, "_definition_projection_hash", projection_hash)
        candidate_topology = CandidateTopologyBinding(
            topology_id=candidate_context.topology_id,
            task171_result_hash=candidate_context.task171_result_hash,
            mesh_identity=candidate_context.mesh_identity,
            physical_ownership_hash=candidate_context.physical_ownership_hash,
            definition_projection_hash=projection_hash,
            selected_variant="TUBE_HOT_SHELL_COLD",
            tube_flow_path_id=candidate_context.tube_flow_path_id,
            shell_flow_path_id=candidate_context.shell_flow_path_id,
        )
        binding = CandidateThermalBinding(
            candidate_id=candidate.candidate_id,
            candidate_hash=candidate.candidate_hash,
            task171_result=candidate.task171_result,
            task025_result=candidate.task025_result,
            task166_result=candidate.task166_result,
        )
        tube_bulk_pa = _task172_local_bulk_pressure_pa(tube_state, side="TUBE")
        shell_bulk_pa = _task172_local_bulk_pressure_pa(shell_state, side="SHELL")
        _record_task172_pressure_observation(
            tube_state=tube_state,
            shell_state=shell_state,
            tube_request_pa=tube_bulk_pa,
            shell_request_pa=shell_bulk_pa,
        )
        return CandidateTask172LocalRequest(
            case_id=candidate.candidate_id,
            case_revision_id=candidate.candidate_id,
            topology=candidate_topology,
            support=support,
            tube_bulk_state=LocalState(
                temperature_k=_d(tube_state.native.temperature_k),
                pressure_pa=tube_bulk_pa,
            ),
            shell_bulk_state=LocalState(
                temperature_k=_d(shell_state.native.temperature_k),
                pressure_pa=shell_bulk_pa,
            ),
            tube_mass_flow_kg_s=effective_tube_mass_flow_kg_s(),
            shell_mass_flow_kg_s=effective_shell_mass_flow_kg_s(),
            shell_flow_authority=CandidateShellFlowAuthority(
                task031_geometry=candidate.task031_geometry,
                task166_result=candidate.task166_result,
            ),
            candidate_binding=binding,
        )
    reference_topology = TopologyBinding(
        topology_id=TOPOLOGY_ID,
        task171_result_hash=TASK171_RESULT_HASH,
        mesh_identity="ec4a01bbfe81cd6b12ede63c6f4e4aa05372414868cee54a54fb7c98aaffd607",
        physical_ownership_hash=PHYSICAL_OWNERSHIP_HASH,
        definition_projection_hash=DEFINITION_PROJECTION_HASH,
        selected_variant="TUBE_HOT_SHELL_COLD",
        thermal_role_selection_authority_id="V07-T172-R119C-THERMAL-ROLE-SELECTION-R1",
        tube_role="HOT",
        shell_role="COLD",
        tube_flow_path_id=TUBE_FLOW_PATH_ID,
        shell_flow_path_id=SHELL_FLOW_PATH_ID,
    )
    tube_bulk_pa = _task172_local_bulk_pressure_pa(tube_state, side="TUBE")
    shell_bulk_pa = _task172_local_bulk_pressure_pa(shell_state, side="SHELL")
    _record_task172_pressure_observation(
        tube_state=tube_state,
        shell_state=shell_state,
        tube_request_pa=tube_bulk_pa,
        shell_request_pa=shell_bulk_pa,
    )
    return Task172LocalRequest(
        topology=reference_topology,
        support=support,
        tube_bulk_state=LocalState(
            temperature_k=_d(tube_state.native.temperature_k),
            pressure_pa=tube_bulk_pa,
        ),
        shell_bulk_state=LocalState(
            temperature_k=_d(shell_state.native.temperature_k),
            pressure_pa=shell_bulk_pa,
        ),
        tube_mass_flow_kg_s=effective_tube_mass_flow_kg_s(),
        shell_mass_flow_kg_s=effective_shell_mass_flow_kg_s(),
        shell_flow_authority=shell_authority,
    )


def _preflight_task172_trial(
    q_w: float,
    *,
    support: Any,
    tube_local: _ThermoState,
    shell_local: _ThermoState,
    shell_authority: Any,
    request: Task172LocalRequest | CandidateTask172LocalRequest,
) -> None:
    """Prove all caller-known trial guards before native TASK172 evaluation."""
    if not math.isfinite(q_w) or q_w < 0:
        raise _Stage3Failure("BLOCKED_NONFINITE_OR_NEGATIVE_CELL_TRIAL", repr(q_w))
    for side, state in (("tube", tube_local), ("shell", shell_local)):
        native = state.native
        numeric_values = (
            native.temperature_k,
            native.pressure_pa,
            native.enthalpy_j_kg,
            native.density_kg_m3,
            native.cp_j_kg_k,
            native.viscosity_pa_s,
            native.conductivity_w_m_k,
        )
        if not all(math.isfinite(value) for value in numeric_values):
            raise _Stage3Failure("BLOCKED_NONFINITE_LOCAL_PROPERTY_STATE", side)
        if (
            not effective_admitted_t_min_k()
            <= _d(native.temperature_k)
            <= effective_admitted_t_max_k()
            or not _allowed_local_pressure_pa(_d(native.pressure_pa))
            or native.phase is not PhaseRegion.LIQUID
            or state.snapshot.backend != "HEOS::Water"
            or state.snapshot.provider != "CoolProp"
            or state.snapshot.provider_version != "8.0.0"
            or state.snapshot.reference_state != "DEF"
            or state.snapshot.phase != "liquid"
        ):
            raise _Stage3Failure("BLOCKED_LOCAL_PROPERTY_STATE_PREFLIGHT", side)
    local_approach = _d(tube_local.native.temperature_k) - _d(shell_local.native.temperature_k)
    if _local_hot_cold_temperature_crossing(local_approach):
        raise _Stage3Failure("BLOCKED_HOT_COLD_TEMPERATURE_CROSSING", "local-state-preflight")
    if bulk_property_pressure_feedback_active(active_experimental_thermal_boundary()):
        for side, thermo, bulk in (
            ("tube", tube_local, request.tube_bulk_state),
            ("shell", shell_local, request.shell_bulk_state),
        ):
            thermo_p = _task172_canonical_binding_pressure_pa(_d(thermo.native.pressure_pa))
            if thermo_p != bulk.pressure_pa:
                raise _Stage3Failure(
                    "BLOCKED_TASK172_BULK_PRESSURE_BINDING",
                    side,
                    f"thermo_p={thermo.native.pressure_pa}",
                    f"request_p={bulk.pressure_pa}",
                )
    candidate_context = _CANDIDATE_RATING_CONTEXT.get()
    identity_failure = (
        request.case_revision_id != CASE_REVISION_ID
        or request.topology.topology_id != TOPOLOGY_ID
        or request.topology.task171_result_hash != TASK171_RESULT_HASH
        or request.topology.physical_ownership_hash != PHYSICAL_OWNERSHIP_HASH
        or request.topology.tube_role != "HOT"
        or request.topology.shell_role != "COLD"
    )
    if candidate_context is not None and type(request) is CandidateTask172LocalRequest:
        identity_failure = (
            request.case_id != candidate_context.request.candidate_id
            or request.case_revision_id != candidate_context.request.candidate_id
            or request.topology.topology_id != candidate_context.topology_id
            or request.topology.task171_result_hash != candidate_context.task171_result_hash
            or request.topology.physical_ownership_hash != candidate_context.physical_ownership_hash
            or request.topology.tube_role != "HOT"
            or request.topology.shell_role != "COLD"
        )
    if (
        identity_failure
        or request.support != support
        or len(recompute_task172_support_id(request)) != 64
    ):
        raise _Stage3Failure("BLOCKED_TASK172_SUPPORT_OR_ROLE_PREFLIGHT")
    if candidate_context is None and (
        shell_authority.task031_geometry.geometry_hash != EXPECTED_TASK031_GEOMETRY_HASH
        or shell_authority.task166_result.result_hash != EXPECTED_TASK166_RESULT_HASH
    ):
        raise _Stage3Failure("BLOCKED_NATIVE_SHELL_FLOW_AUTHORITY_PREFLIGHT")


def _enthalpy_cell_mean_states_for_q(
    q_w: float,
    *,
    tube_upstream: _ThermoState,
    shell_physical_left: _ThermoState,
    provider: PropertyProvider,
) -> tuple[_ThermoState, _ThermoState]:
    """Task173 enthalpy-midpoint cell-mean states for trial heat duty q (W)."""
    q = _d(q_w)
    with localcontext() as context:
        context.prec = 70
        tube_mdot = effective_tube_mass_flow_kg_s()
        shell_mdot = effective_shell_mass_flow_kg_s()
        tube_upstream_h = _d(tube_upstream.native.enthalpy_j_kg)
        shell_left_h = _d(shell_physical_left.native.enthalpy_j_kg)
        tube_downstream_h = tube_upstream_h - q / tube_mdot
        shell_next_h = shell_left_h - q / shell_mdot
        tube_mid_h = (tube_upstream_h + tube_downstream_h) / Decimal(2)
        shell_mid_h = (shell_left_h + shell_next_h) / Decimal(2)
    h_min = _effective_h_min_j_kg()
    h_max = effective_admitted_h_max_j_kg(provider)
    if tube_downstream_h < h_min or tube_downstream_h > h_max:
        raise _Stage3Failure(
            "BLOCKED_LOCAL_STATE_RECONSTRUCTION_DOMAIN_EXIT",
            "tube downstream face enthalpy outside admitted domain",
            str(tube_downstream_h),
        )
    if shell_next_h < h_min:
        raise _LowSideDomainInfeasible
    if shell_next_h > h_max:
        raise _Stage3Failure(
            "BLOCKED_LOCAL_STATE_RECONSTRUCTION_DOMAIN_EXIT",
            "shell next face enthalpy outside admitted domain",
            str(shell_next_h),
        )
    tube_local = _state_from_enthalpy(provider, tube_mid_h, side="TUBE")
    shell_local = _state_from_enthalpy(provider, shell_mid_h, side="SHELL")
    return tube_local, shell_local


_ENTHALPY_COUPLED_DOMAIN_PENALTY = 1.0e4
_ENTHALPY_COUPLED_MAX_NFEV = 96


def _enthalpy_coupled_wall_temperatures_from_fraction(
    u1: float,
    u2: float,
    *,
    tube_bulk_k: float,
    shell_bulk_k: float,
) -> tuple[float, float] | None:
    span = tube_bulk_k - shell_bulk_k
    if span <= 0.0:
        return None
    u1c = min(max(float(u1), 0.0), 1.0)
    u2c = min(max(float(u2), 0.0), 1.0)
    two = shell_bulk_k + u1c * span
    twi = two + u2c * max(tube_bulk_k - two, 1e-30)
    if not (shell_bulk_k <= two <= twi <= tube_bulk_k):
        return None
    return twi, two


def _attempt_enthalpy_coupled_direct_trf_root(
    *,
    support: Any,
    tube_upstream: _ThermoState,
    shell_physical_left: _ThermoState,
    provider: PropertyProvider,
    shell_authority: Any,
    q_upper: float,
    q_seed: float,
) -> _CellEvaluation | None:
    """Joint (q,u1,u2) closure: enthalpy-linked bulk + signed physical residuals (V08-03)."""
    import numpy as np
    from scipy.optimize import least_squares

    from hexagent.exchangers.shell_tube.task172_local_runtime import service as t172

    penalty = _ENTHALPY_COUPLED_DOMAIN_PENALTY
    if q_upper <= 0.0 or not math.isfinite(q_upper):
        return None
    q0 = min(max(float(q_seed), 0.0), float(q_upper))
    residual_scale = max(abs(q0), 1.0)

    def residual(vec: np.ndarray) -> np.ndarray:
        q_val, u1_val, u2_val = (float(v) for v in vec)
        invalid = np.asarray([penalty, penalty, penalty], dtype=float)
        if q_val < 0.0 or q_val > float(q_upper):
            return invalid
        try:
            tube_local, shell_local = _enthalpy_cell_mean_states_for_q(
                q_val,
                tube_upstream=tube_upstream,
                shell_physical_left=shell_physical_left,
                provider=provider,
            )
        except (_Stage3Failure, _LowSideDomainInfeasible):
            return invalid
        tube_k = float(tube_local.native.temperature_k)
        shell_k = float(shell_local.native.temperature_k)
        wall = _enthalpy_coupled_wall_temperatures_from_fraction(
            u1_val, u2_val, tube_bulk_k=tube_k, shell_bulk_k=shell_k
        )
        if wall is None:
            return invalid
        twi_val, two_val = wall
        request = _task172_request(support, tube_local, shell_local, shell_authority)
        gate = t172.eval_trial_residual_gate(request, provider, q_val, twi_val, two_val)
        if gate is None:
            return invalid
        signed = gate["residuals_w"]
        return np.asarray([float(r) / residual_scale for r in signed], dtype=float)

    try:
        tube_local0, shell_local0 = _enthalpy_cell_mean_states_for_q(
            q0,
            tube_upstream=tube_upstream,
            shell_physical_left=shell_physical_left,
            provider=provider,
        )
    except (_Stage3Failure, _LowSideDomainInfeasible):
        return None
    x0 = np.asarray([q0, 0.35, 0.35], dtype=float)
    lo = np.asarray([0.0, 0.0, 0.0], dtype=float)
    hi = np.asarray([float(q_upper), 1.0, 1.0], dtype=float)
    try:
        opt = least_squares(
            residual,
            x0,
            bounds=(lo, hi),
            method="trf",
            ftol=1e-8,
            xtol=1e-12,
            max_nfev=_ENTHALPY_COUPLED_MAX_NFEV,
        )
    except Exception:
        return None
    q_final = float(opt.x[0])
    u1_final, u2_final = (float(v) for v in opt.x[1:])
    if not math.isfinite(q_final) or q_final < 0.0 or q_final > float(q_upper):
        return None
    try:
        tube_local, shell_local = _enthalpy_cell_mean_states_for_q(
            q_final,
            tube_upstream=tube_upstream,
            shell_physical_left=shell_physical_left,
            provider=provider,
        )
    except (_Stage3Failure, _LowSideDomainInfeasible):
        return None
    tube_k = float(tube_local.native.temperature_k)
    shell_k = float(shell_local.native.temperature_k)
    wall = _enthalpy_coupled_wall_temperatures_from_fraction(
        u1_final, u2_final, tube_bulk_k=tube_k, shell_bulk_k=shell_k
    )
    if wall is None:
        return None
    twi_final, two_final = wall
    task172_request = _task172_request(support, tube_local, shell_local, shell_authority)
    task172_outcome = build_validated_local_result_from_verified_trial_triple(
        task172_request,
        provider,
        q_final,
        twi_final,
        two_final,
        polish_nextafter=True,
    )
    if type(task172_outcome) is not Task172LocalResult:
        return None
    evaluation = _cell_evaluation_from_verified_task172_result(
        q_final,
        support=support,
        tube_upstream=tube_upstream,
        shell_physical_left=shell_physical_left,
        provider=provider,
        task172_request=task172_request,
        task172_result=task172_outcome,
    )
    root_trial = _CellTrial(
        q_final,
        "VALID_CELL_EVALUATION",
        evaluation,
        _d(q_final) - evaluation.task172_result.signed_q_hot_to_cold_w,
        task172_request_hash=evaluation.task172_result.request_hash,
    )
    if not _eligible_trial(root_trial):
        return None
    return evaluation


def _cell_evaluation_from_verified_task172_result(
    q_w: float,
    *,
    support: Any,
    tube_upstream: _ThermoState,
    shell_physical_left: _ThermoState,
    provider: PropertyProvider,
    task172_request: Task172LocalRequest | CandidateTask172LocalRequest,
    task172_result: Task172LocalResult,
) -> _CellEvaluation:
    """Task173 cell receipt using a production-validated Task172 triple (no re-solve)."""
    q = _d(q_w)
    with localcontext() as context:
        context.prec = 70
        tube_mdot = effective_tube_mass_flow_kg_s()
        shell_mdot = effective_shell_mass_flow_kg_s()
        tube_upstream_h = _d(tube_upstream.native.enthalpy_j_kg)
        shell_left_h = _d(shell_physical_left.native.enthalpy_j_kg)
        tube_downstream_h = tube_upstream_h - q / tube_mdot
        shell_next_h = shell_left_h - q / shell_mdot
    if q == Decimal(0):
        tube_downstream = _reuse_authority_valid_thermo_state(tube_upstream)
        shell_next = _reuse_authority_valid_thermo_state(shell_physical_left)
        tube_local = _reuse_authority_valid_thermo_state(tube_upstream)
        shell_local = _reuse_authority_valid_thermo_state(shell_physical_left)
    else:
        tube_downstream = _state_from_enthalpy(provider, tube_downstream_h, side="TUBE")
        shell_next = _state_from_enthalpy(
            provider, shell_next_h, shell_search_state=True, side="SHELL"
        )
        tube_local, shell_local = _enthalpy_cell_mean_states_for_q(
            q_w,
            tube_upstream=tube_upstream,
            shell_physical_left=shell_physical_left,
            provider=provider,
        )
    if (
        recompute_task172_request_hash(task172_request) != task172_result.request_hash
        or recompute_task172_result_hash(task172_result) != task172_result.result_hash
        or task172_result.physical_support_id != recompute_task172_support_id(task172_request)
        or task172_result.request_hash != recompute_task172_request_hash(task172_request)
    ):
        raise _Stage3Failure("BLOCKED_TASK172_LOCAL_IDENTITY_REPLAY")
    if task172_result.signed_q_hot_to_cold_w < 0:
        raise _Stage3Failure(
            "BLOCKED_NEGATIVE_PHYSICAL_HEAT_RATE",
            str(task172_result.signed_q_hot_to_cold_w),
        )
    return _CellEvaluation(
        q_w=q,
        tube_downstream=tube_downstream,
        shell_next_physical=shell_next,
        tube_local=tube_local,
        shell_local=shell_local,
        task172_request=task172_request,
        task172_result=task172_result,
    )


def _cell_evaluation(
    q_w: float,
    *,
    support: Any,
    tube_upstream: _ThermoState,
    shell_physical_left: _ThermoState,
    provider: PropertyProvider,
    shell_authority: Any,
) -> _CellEvaluation:
    q = _d(q_w)
    with localcontext() as context:
        context.prec = 70
        tube_mdot = effective_tube_mass_flow_kg_s()
        shell_mdot = effective_shell_mass_flow_kg_s()
        tube_upstream_h = _d(tube_upstream.native.enthalpy_j_kg)
        shell_left_h = _d(shell_physical_left.native.enthalpy_j_kg)
        tube_downstream_h = tube_upstream_h - q / tube_mdot
        shell_next_h = shell_left_h - q / shell_mdot
    if q == Decimal(0):
        tube_downstream = _reuse_authority_valid_thermo_state(tube_upstream)
        shell_next = _reuse_authority_valid_thermo_state(shell_physical_left)
        tube_local = _reuse_authority_valid_thermo_state(tube_upstream)
        shell_local = _reuse_authority_valid_thermo_state(shell_physical_left)
    else:
        tube_downstream = _state_from_enthalpy(provider, tube_downstream_h, side="TUBE")
        shell_next = _state_from_enthalpy(
            provider, shell_next_h, shell_search_state=True, side="SHELL"
        )
        tube_local, shell_local = _enthalpy_cell_mean_states_for_q(
            q_w,
            tube_upstream=tube_upstream,
            shell_physical_left=shell_physical_left,
            provider=provider,
        )
    task172_request = _task172_request(support, tube_local, shell_local, shell_authority)
    _preflight_task172_trial(
        q_w,
        support=support,
        tube_local=tube_local,
        shell_local=shell_local,
        shell_authority=shell_authority,
        request=task172_request,
    )
    solver_trace: list[dict[str, Any]] = []
    if type(task172_request) is CandidateTask172LocalRequest:
        task172_result = task172_validate_candidate(
            task172_request, provider, solver_trace=solver_trace
        )
    else:
        task172_result = task172_validate(task172_request, provider, solver_trace=solver_trace)
    if type(task172_result) is Task172BlockedResult:
        if task172_result.failure_code == "BLOCKED_RESIDUAL_ACCEPTANCE":
            if task172_result.request_hash != recompute_task172_request_hash(
                task172_request
            ) or task172_result.blocked_result_hash != recompute_task172_blocked_result_hash(
                task172_result
            ):
                raise _Stage3Failure("BLOCKED_TASK172_BLOCKED_RESULT_IDENTITY_REPLAY")
            raise _Task172NumericalHole(
                task172_result.request_hash,
                task172_result.blocked_result_hash,
                request_hash_replay_passed=True,
                blocked_result_hash_replay_passed=True,
                exact_blocked_result_type=True,
                task172_request=task172_request,
                task172_blocked_result=task172_result,
                last_task172_solver_trace=tuple(solver_trace),
            )
        raise _Stage3Failure(
            "BLOCKED_TASK172_LOCAL_CONSTITUTIVE_CLOSURE",
            task172_result.failure_code,
        )
    if type(task172_result) is not Task172LocalResult:
        raise _Stage3Failure("BLOCKED_TASK172_RESULT_CONTRACT_TYPE")
    if (
        recompute_task172_request_hash(task172_request) != task172_result.request_hash
        or recompute_task172_result_hash(task172_result) != task172_result.result_hash
        or task172_result.physical_support_id != recompute_task172_support_id(task172_request)
        or task172_result.physical_segment_id != support.physical_segment_id
        or task172_result.tube_cell_id != support.tube_cell_id
        or task172_result.shell_cell_id != support.shell_cell_id
        or task172_result.wall_interface_id != support.wall_interface_id
    ):
        raise _Stage3Failure("BLOCKED_TASK172_LOCAL_IDENTITY_REPLAY")
    if task172_result.signed_q_hot_to_cold_w < 0:
        raise _Stage3Failure(
            "BLOCKED_NEGATIVE_PHYSICAL_HEAT_RATE",
            str(task172_result.signed_q_hot_to_cold_w),
        )
    return _CellEvaluation(
        q_w=q,
        tube_downstream=tube_downstream,
        shell_next_physical=shell_next,
        tube_local=tube_local,
        shell_local=shell_local,
        task172_request=task172_request,
        task172_result=task172_result,
    )


def _solve_cell(
    *,
    support: Any,
    tube_upstream: _ThermoState,
    shell_physical_left: _ThermoState,
    provider: PropertyProvider,
    shell_authority: Any,
    search_stats: _CellSearchStats | None = None,
    hole_neighborhoods: list[dict[str, str]] | None = None,
    mesh_subdivisions: int | None = None,
    outer_iteration: int | None = None,
    shooting_enthalpy: Decimal | None = None,
    capture_diagnostics: bool = False,
) -> _CellEvaluation:
    effective_capture_diagnostics = (
        capture_diagnostics or _task173_capture_cell_root_diagnostics_enabled()
    )
    h_tube = _d(tube_upstream.native.enthalpy_j_kg)
    h_shell = _d(shell_physical_left.native.enthalpy_j_kg)
    h_min = _effective_h_min_j_kg()
    shell_inlet_enthalpy_j_kg = effective_shell_cold_inlet_enthalpy_j_kg()
    at_outer_low_shooting_enthalpy = (
        shooting_enthalpy is not None and shooting_enthalpy == shell_inlet_enthalpy_j_kg
    )
    with localcontext() as context:
        context.prec = 70
        tube_capacity = effective_tube_mass_flow_kg_s() * (h_tube - h_min)
        shell_capacity = effective_shell_mass_flow_kg_s() * (h_shell - h_min)
    if tube_capacity < 0 or shell_capacity < 0:
        raise _Stage3Failure("BLOCKED_LOCAL_STATE_RECONSTRUCTION_DOMAIN_EXIT")
    cap_thermo_w = min(tube_capacity, shell_capacity)

    stats = search_stats if search_stats is not None else _CellSearchStats()
    neighborhoods = hole_neighborhoods if hole_neighborhoods is not None else []
    trials: dict[float, _CellTrial] = {}
    unrecorded_holes: list[float] = []
    cell_evaluation_count = 0
    cell_valid_evaluation_count = 0
    hole_recovery_probe_count = 0
    hole_recovery_bracket_count = 0
    current_search_level = 0
    active_search_phase = "PHYSICAL_ENDPOINT_EVALUATION"
    cell_trial_sequence_index = 0
    current_left_trial: _CellTrial | None = None
    current_right_trial: _CellTrial | None = None

    def resource_diagnostics() -> tuple[str, ...]:
        left = current_left_trial
        right = current_right_trial
        width = (
            repr(right.q_w - left.q_w) if left is not None and right is not None else "UNAVAILABLE"
        )
        hole_codes = (
            "BLOCKED_RESIDUAL_ACCEPTANCE"
            if any(item.classification == "TASK172_NUMERICAL_HOLE" for item in trials.values())
            else "NONE"
        )
        mesh_value = mesh_subdivisions if mesh_subdivisions is not None else "UNAVAILABLE"
        outer_value = outer_iteration if outer_iteration is not None else "UNAVAILABLE"
        shooting_value = shooting_enthalpy if shooting_enthalpy is not None else "UNAVAILABLE"
        left_q = left.q_w if left is not None else "UNAVAILABLE"
        right_q = right.q_w if right is not None else "UNAVAILABLE"
        left_f = left.residual if left is not None and left.residual is not None else "UNAVAILABLE"
        right_f = (
            right.residual if right is not None and right.residual is not None else "UNAVAILABLE"
        )
        hole_count = sum(
            1 for item in trials.values() if item.classification == "TASK172_NUMERICAL_HOLE"
        )
        return (
            f"mesh_subdivisions={mesh_value}",
            f"physical_support_id={support.physical_segment_id}",
            f"tube_cell_id={support.tube_cell_id}",
            f"shell_cell_id={support.shell_cell_id}",
            f"wall_interface_id={support.wall_interface_id}",
            f"outer_iteration={outer_value}",
            f"shooting_enthalpy_j_kg={shooting_value}",
            f"shell_inlet_enthalpy_j_kg={shell_inlet_enthalpy_j_kg}",
            f"h_min_j_kg={h_min}",
            f"tube_capacity_w={tube_capacity}",
            f"shell_capacity_w={shell_capacity}",
            f"thermodynamic_cap_w={cap_thermo_w}",
            f"left_q_w={left_q}",
            f"right_q_w={right_q}",
            f"left_f_q_w={left_f}",
            f"right_f_q_w={right_f}",
            f"current_search_level={current_search_level}",
            f"cell_evaluation_count={cell_evaluation_count}",
            f"cell_valid_evaluation_count={cell_valid_evaluation_count}",
            f"cell_hole_count={hole_count}",
            f"hole_recovery_bracket_count={hole_recovery_bracket_count}",
            f"hole_codes={hole_codes}",
            f"last_valid_bracket_width_w={width}",
        )

    def set_search_level(level: int) -> None:
        nonlocal current_search_level
        current_search_level = level
        stats.maximum_hole_recovery_depth_observed = max(
            stats.maximum_hole_recovery_depth_observed,
            level,
        )

    def append_trial_receipt(q: float, trial: _CellTrial, search_phase: str) -> None:
        nonlocal cell_trial_sequence_index
        evaluation = trial.evaluation
        result = evaluation.task172_result if evaluation is not None else None
        residual_sign: Literal["NEGATIVE", "ZERO", "POSITIVE"] | None = None
        if trial.classification == "VALID_CELL_EVALUATION" and trial.residual is not None:
            residual_sign = (
                "NEGATIVE" if trial.residual < 0 else "POSITIVE" if trial.residual > 0 else "ZERO"
            )
        tube_local = getattr(evaluation, "tube_local", None)
        shell_local = getattr(evaluation, "shell_local", None)
        tube_native = getattr(tube_local, "native", None)
        shell_native = getattr(shell_local, "native", None)
        result_id = getattr(result, "result_id", None)
        result_hash = getattr(result, "result_hash", None)
        result_q = getattr(result, "signed_q_hot_to_cold_w", None)
        blocked = trial.task172_blocked_result
        request_dump: dict[str, Any] | None = None
        blocked_diag: tuple[str, ...] | None = None
        task172_trace: tuple[dict[str, Any], ...] | None = None
        if trial.classification == "TASK172_NUMERICAL_HOLE" and trial.task172_request is not None:
            try:
                request_dump = trial.task172_request.model_dump(mode="json")
            except Exception:
                request_dump = None
            if blocked is not None:
                blocked_diag = blocked.diagnostic_last_iterate
            task172_trace = trial.last_task172_solver_trace
        receipt = _CellRootTrialReceipt(
            mesh_subdivisions=mesh_subdivisions,
            physical_support_id=support.physical_segment_id,
            tube_cell_id=support.tube_cell_id,
            shell_cell_id=support.shell_cell_id,
            wall_interface_id=support.wall_interface_id,
            outer_iteration=outer_iteration,
            shooting_enthalpy_j_kg=(
                str(shooting_enthalpy) if shooting_enthalpy is not None else None
            ),
            trial_sequence_index=cell_trial_sequence_index,
            search_phase=search_phase,
            search_level=current_search_level,
            q_trial_w=repr(q),
            classification=trial.classification,
            task172_request_hash=(
                getattr(result, "request_hash", None)
                if result is not None
                else trial.task172_request_hash
            ),
            task172_result_id=result_id,
            task172_result_hash=result_hash,
            task172_signed_q_hot_to_cold_w=(str(result_q) if result_q is not None else None),
            f_q_w=str(trial.residual) if trial.residual is not None else None,
            tube_local_temperature_k=(
                str(tube_native.temperature_k) if tube_native is not None else None
            ),
            shell_local_temperature_k=(
                str(shell_native.temperature_k) if shell_native is not None else None
            ),
            failure_code=(
                trial.failure_code
                if trial.failure_code is not None
                else "BLOCKED_RESIDUAL_ACCEPTANCE"
                if trial.classification == "TASK172_NUMERICAL_HOLE"
                else None
            ),
            blocked_result_hash=trial.blocked_result_hash,
            blocked_request_hash_replay_passed=(
                trial.blocked_request_hash_replay_passed
                if trial.classification == "TASK172_NUMERICAL_HOLE"
                else None
            ),
            blocked_result_hash_replay_passed=(
                trial.blocked_result_hash_replay_passed
                if trial.classification == "TASK172_NUMERICAL_HOLE"
                else None
            ),
            exact_blocked_result_type=(
                trial.exact_blocked_result_type
                if trial.classification == "TASK172_NUMERICAL_HOLE"
                else None
            ),
            physical_result_id=result_id,
            physical_result_hash=result_hash,
            residual_sign=residual_sign,
            diagnostic_last_iterate_used=False,
            task172_request_model_dump=request_dump,
            task172_blocked_diagnostic_last_iterate=blocked_diag,
            task172_solver_trace=task172_trace,
        )
        stats.trial_receipts.append(receipt)
        cell_trial_sequence_index += 1

    def record_endpoint_recovery_level(event: _EndpointHoleLevelEvent) -> None:
        def anchor_values(anchor: _CellTrial) -> tuple[str | None, str | None, str | None]:
            result = anchor.evaluation.task172_result if anchor.evaluation is not None else None
            return (
                repr(anchor.q_w),
                str(anchor.residual) if anchor.residual is not None else None,
                result.result_hash if result is not None else None,
            )

        before_q, before_f, before_hash = anchor_values(event.anchor_before)
        after_q, after_f, after_hash = anchor_values(event.anchor_after)
        trial_evaluation = event.trial.evaluation
        trial_result = trial_evaluation.task172_result if trial_evaluation is not None else None
        stats.endpoint_hole_level_receipts.append(
            _EndpointHoleLevelReceipt(
                mesh_subdivisions=mesh_subdivisions,
                physical_support_id=support.physical_segment_id,
                tube_cell_id=support.tube_cell_id,
                shell_cell_id=support.shell_cell_id,
                wall_interface_id=support.wall_interface_id,
                outer_iteration=outer_iteration,
                shooting_enthalpy_j_kg=(
                    str(shooting_enthalpy) if shooting_enthalpy is not None else None
                ),
                hole_endpoint_side=("LOWER_ENDPOINT" if lower_is_hole else "UPPER_ENDPOINT"),
                level=event.level,
                probe_q_w=repr(event.probe_q_w),
                probe_classification=event.trial.classification,
                probe_task172_result_hash=(
                    trial_result.result_hash if trial_result is not None else None
                ),
                probe_task172_q_w=(
                    str(trial_result.signed_q_hot_to_cold_w) if trial_result is not None else None
                ),
                probe_f_q_w=(
                    str(event.trial.residual) if event.trial.residual is not None else None
                ),
                hole_edge_before_q_w=repr(event.hole_edge_before_q_w),
                valid_anchor_before_q_w=before_q,
                valid_anchor_before_f_q_w=before_f,
                valid_anchor_before_task172_result_hash=before_hash,
                hole_edge_after_q_w=repr(event.hole_edge_after_q_w),
                valid_anchor_after_q_w=after_q,
                valid_anchor_after_f_q_w=after_f,
                valid_anchor_after_task172_result_hash=after_hash,
                sign_pair_found=event.sign_pair_found,
                eligible_root_found=event.eligible_root_found,
            )
        )

    def resource_exhaustion(message: str) -> _Stage3Failure:
        return _Stage3Failure(
            "BLOCKED_CELL_ROOT_RESOURCE_EXHAUSTION",
            message,
            f"maximum_task172_evaluations={MAX_CELL_TASK172_EVALUATIONS}",
            f"maximum_hole_recovery_probes_per_cell={MAX_HOLE_RECOVERY_PROBES_PER_CELL}",
            *resource_diagnostics(),
        )

    def evaluate(q: float, *, search_phase: str | None = None) -> _CellTrial:
        nonlocal cell_evaluation_count, cell_valid_evaluation_count
        if q not in trials:
            if cell_evaluation_count >= MAX_CELL_TASK172_EVALUATIONS:
                raise resource_exhaustion("TASK172 evaluation cap reached")
            cell_evaluation_count += 1
            eval_t0 = time.perf_counter()
            try:
                evaluation = _cell_evaluation(
                    q,
                    support=support,
                    tube_upstream=tube_upstream,
                    shell_physical_left=shell_physical_left,
                    provider=provider,
                    shell_authority=shell_authority,
                )
            except _Task172NumericalHole as exc:
                stats.record_evaluation(time.perf_counter() - eval_t0)
                stats.record_hole(q, support.physical_segment_id)
                unrecorded_holes.append(q)
                trials[q] = _CellTrial(
                    q,
                    "TASK172_NUMERICAL_HOLE",
                    failure_code="BLOCKED_RESIDUAL_ACCEPTANCE",
                    task172_request_hash=exc.request_hash,
                    blocked_result_hash=exc.blocked_result_hash,
                    blocked_request_hash_replay_passed=exc.request_hash_replay_passed,
                    blocked_result_hash_replay_passed=exc.blocked_result_hash_replay_passed,
                    exact_blocked_result_type=exc.exact_blocked_result_type,
                    task172_request=exc.task172_request,
                    task172_blocked_result=exc.task172_blocked_result,
                    last_task172_solver_trace=exc.last_task172_solver_trace,
                )
            except _LowSideDomainInfeasible:
                stats.record_evaluation(time.perf_counter() - eval_t0)
                trials[q] = _CellTrial(q, "LOW_SIDE_DOMAIN_INFEASIBLE")
            except _Stage3Failure as exc:
                stats.record_evaluation(time.perf_counter() - eval_t0)
                trials[q] = _CellTrial(q, "HARD_BLOCKER", failure_code=exc.code)
                if effective_capture_diagnostics:
                    append_trial_receipt(q, trials[q], search_phase or active_search_phase)
                raise
            else:
                stats.record_evaluation(time.perf_counter() - eval_t0)
                cell_valid_evaluation_count += 1
                residual = _d(q) - evaluation.task172_result.signed_q_hot_to_cold_w
                trials[q] = _CellTrial(
                    q,
                    "VALID_CELL_EVALUATION",
                    evaluation,
                    residual,
                    task172_request_hash=getattr(
                        evaluation.task172_result,
                        "request_hash",
                        None,
                    ),
                )
            if effective_capture_diagnostics:
                append_trial_receipt(q, trials[q], search_phase or active_search_phase)
        return trials[q]

    def recovery_evaluate(q: float, phase: str) -> _CellTrial:
        nonlocal hole_recovery_probe_count
        if q not in trials:
            if hole_recovery_probe_count >= MAX_HOLE_RECOVERY_PROBES_PER_CELL:
                raise resource_exhaustion("local numerical-hole probe cap reached")
            hole_recovery_probe_count += 1
        return evaluate(q, search_phase=phase)

    def begin_hole_recovery() -> None:
        nonlocal hole_recovery_bracket_count
        if hole_recovery_bracket_count >= MAX_HOLE_RECOVERY_BRACKETS_PER_CELL:
            raise resource_exhaustion("local numerical-hole bracket cap reached")
        hole_recovery_bracket_count += 1

    def require_valid(trial: _CellTrial, endpoint_name: str) -> tuple[_CellEvaluation, Decimal]:
        if trial.classification != "VALID_CELL_EVALUATION" or trial.evaluation is None:
            raise _Stage3Failure(
                "BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED",
                f"{endpoint_name}_classification={trial.classification}",
            )
        if trial.residual is None:
            raise _Stage3Failure("BLOCKED_CELL_ROOT_RESIDUAL_MISSING")
        return trial.evaluation, trial.residual

    def is_eligible(trial: _CellTrial) -> bool:
        return _eligible_trial(trial)

    def record_hole_neighbors(samples: list[_CellTrial]) -> None:
        valid = sorted(
            (
                sample
                for sample in samples
                if sample.classification == "VALID_CELL_EVALUATION"
                and sample.evaluation is not None
                and sample.residual is not None
            ),
            key=lambda sample: sample.q_w,
        )
        for hole_q in unrecorded_holes:
            left = [sample for sample in valid if sample.q_w < hole_q]
            right = [sample for sample in valid if sample.q_w > hole_q]
            if not left or not right:
                continue
            left_trial = left[-1]
            right_trial = right[0]
            assert left_trial.evaluation is not None and left_trial.residual is not None
            assert right_trial.evaluation is not None and right_trial.residual is not None
            neighborhoods.append(
                {
                    "physical_support_id": support.physical_segment_id,
                    "hole_q_trial_w": repr(hole_q),
                    "failure_code": "BLOCKED_RESIDUAL_ACCEPTANCE",
                    "left_valid_q_w": repr(left_trial.q_w),
                    "left_task172_result_hash": left_trial.evaluation.task172_result.result_hash,
                    "left_f_q_w": str(left_trial.residual),
                    "right_valid_q_w": repr(right_trial.q_w),
                    "right_task172_result_hash": right_trial.evaluation.task172_result.result_hash,
                    "right_f_q_w": str(right_trial.residual),
                }
            )
        unrecorded_holes.clear()

    lower = 0.0
    active_search_phase = "PHYSICAL_LOWER_ENDPOINT"
    lower_trial = evaluate(lower)
    lower_is_hole = lower_trial.classification == "TASK172_NUMERICAL_HOLE"
    if not lower_is_hole:
        lower_evaluation, lower_residual = require_valid(lower_trial, "lower_endpoint")
        if lower_residual > 0:
            raise _Stage3Failure(
                "BLOCKED_NEGATIVE_PHYSICAL_HEAT_RATE",
                "native TASK172 requests negative q at the nonnegative cell boundary",
            )
        if is_eligible(lower_trial):
            return lower_evaluation

    cap = min(tube_capacity, shell_capacity)
    if cap <= 0:
        if lower_is_hole:
            # Outer-boundary low shooting: shell face enthalpy equals cold inlet;
            # shell-side thermodynamic capacity to cold floor is exactly zero.
            # Treat q=0 numerical Task172 holes here as search-side infeasibility so
            # the outer bisection can advance (V08-03), not as a hard cell bracket stop.
            if (
                at_outer_low_shooting_enthalpy
                and shell_capacity == 0
                and tube_capacity > 0
                and h_shell == shell_inlet_enthalpy_j_kg
                and h_shell == h_min
            ):
                raise _LowSideDomainInfeasible
            raise _Stage3Failure(
                "BLOCKED_CELL_VALID_EVALUATION_BRACKET_UNRESOLVED",
                "no positive-width valid q interval remains after lower-endpoint hole",
            )
        if shell_capacity <= tube_capacity:
            # At the lower shell boundary, the valid q=0 constitutive evaluation
            # is positive. Any normal positive propagation leaves the domain.
            raise _LowSideDomainInfeasible
        raise _Stage3Failure("BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED")

    upper = float(cap)
    # The provider accepts binary64 enthalpy. Move inward only as needed to
    # ensure the exact propagated Decimal state remains inside the reviewed box.
    for _ in range(8):
        q_decimal = Decimal(str(upper))
        with localcontext() as context:
            context.prec = 70
            tube_h = h_tube - q_decimal / effective_tube_mass_flow_kg_s()
            shell_h = h_shell - q_decimal / effective_shell_mass_flow_kg_s()
        h_min = _effective_h_min_j_kg()
        if tube_h >= h_min and shell_h >= h_min:
            break
        upper = math.nextafter(upper, 0.0)
    else:
        raise _Stage3Failure("BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED")
    if upper <= lower:
        if lower_is_hole:
            raise _Stage3Failure(
                "BLOCKED_CELL_VALID_EVALUATION_BRACKET_UNRESOLVED",
                "no positive-width valid q interval remains after lower-endpoint hole",
            )
        if shell_capacity <= tube_capacity:
            raise _LowSideDomainInfeasible
        raise _Stage3Failure("BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED")

    active_search_phase = "PHYSICAL_UPPER_ENDPOINT"
    upper_trial = evaluate(upper)
    upper_is_hole = upper_trial.classification == "TASK172_NUMERICAL_HOLE"
    if lower_is_hole and upper_is_hole:
        begin_hole_recovery()
        active_search_phase = "BOTH_ENDPOINT_HOLE_COARSE"
        recovered = _coarse_both_endpoint_hole_scan(
            lower,
            upper,
            evaluate=lambda q: recovery_evaluate(q, "BOTH_ENDPOINT_HOLE_COARSE"),
            on_level=set_search_level,
        )
        if recovered is None:
            valid_in_interval = [
                trial
                for trial in trials.values()
                if trial.classification == "VALID_CELL_EVALUATION" and trial.residual is not None
            ]
            if valid_in_interval and all(
                trial.residual is not None and trial.residual > 0 for trial in valid_in_interval
            ):
                raise _Stage3Failure(
                    "BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED",
                    "both endpoints are numerical holes; interior valid probes share one sign",
                )
            if valid_in_interval and all(
                trial.residual is not None and trial.residual < 0 for trial in valid_in_interval
            ):
                coupled_root = _attempt_enthalpy_coupled_direct_trf_root(
                    support=support,
                    tube_upstream=tube_upstream,
                    shell_physical_left=shell_physical_left,
                    provider=provider,
                    shell_authority=shell_authority,
                    q_upper=float(upper),
                    q_seed=float(upper) * 0.92,
                )
                if coupled_root is not None:
                    record_hole_neighbors(list(trials.values()))
                    return coupled_root
                raise _Stage3Failure(
                    "BLOCKED_CELL_VALID_EVALUATION_BRACKET_UNRESOLVED",
                    "both endpoints are numerical holes; interior valid F(q) share one sign",
                    "endpoint_low_side_classification_not_applicable",
                    f"interior_valid_sample_count={len(valid_in_interval)}",
                    "enthalpy_coupled_direct_trf_root=BLOCKED",
                )
            raise _Stage3Failure(
                "BLOCKED_CELL_VALID_EVALUATION_BRACKET_UNRESOLVED",
                "both physical endpoints are numerical holes; no valid sign anchor exists",
            )
        lower_trial, upper_trial = recovered
        record_hole_neighbors(list(trials.values()))
    elif lower_is_hole or upper_is_hole:
        current_left_trial, current_right_trial = lower_trial, upper_trial
        hole_endpoint_side: Literal["LOWER_ENDPOINT", "UPPER_ENDPOINT"] = (
            "LOWER_ENDPOINT" if lower_is_hole else "UPPER_ENDPOINT"
        )
        hole_trial = lower_trial if lower_is_hole else upper_trial
        anchor_trial = upper_trial if lower_is_hole else lower_trial
        if anchor_trial.evaluation is None or anchor_trial.residual is None:
            raise _Stage3Failure("BLOCKED_CELL_VALID_POINT_BRACKET_SIGN_INVALID")
        if effective_capture_diagnostics:
            stats.endpoint_hole_summaries.append(
                _EndpointHoleSummary(
                    mesh_subdivisions=mesh_subdivisions,
                    physical_support_id=support.physical_segment_id,
                    tube_cell_id=support.tube_cell_id,
                    shell_cell_id=support.shell_cell_id,
                    wall_interface_id=support.wall_interface_id,
                    outer_iteration=outer_iteration,
                    shooting_enthalpy_j_kg=(
                        str(shooting_enthalpy) if shooting_enthalpy is not None else None
                    ),
                    physical_lower_q_w=repr(lower),
                    physical_upper_q_w=repr(upper),
                    hole_endpoint_q_w=repr(hole_trial.q_w),
                    hole_endpoint_side=hole_endpoint_side,
                    initial_valid_anchor_q_w=repr(anchor_trial.q_w),
                    initial_valid_anchor_f_q_w=str(anchor_trial.residual),
                    initial_valid_anchor_task172_result_hash=(
                        anchor_trial.evaluation.task172_result.result_hash
                    ),
                )
            )
        begin_hole_recovery()
        try:
            lower_trial, upper_trial, eligible = _discover_valid_sign_bracket_from_endpoint_holes(
                lower,
                upper,
                (lower_trial, upper_trial),
                evaluate=lambda q: recovery_evaluate(q, "ENDPOINT_HOLE_RECOVERY"),
                all_trials=lambda: list(trials.values()),
                record_hole_neighbors=record_hole_neighbors,
                on_level=set_search_level,
                on_recovery_level=(
                    record_endpoint_recovery_level if effective_capture_diagnostics else None
                ),
            )
        except _EndpointHoleRecoveryExhausted as exhausted:
            record_hole_neighbors(list(trials.values()))
            upper_endpoint_is_replayed_residual_hole = (
                upper_is_hole
                and upper_trial.q_w == upper
                and upper_trial.classification == "TASK172_NUMERICAL_HOLE"
                and upper_trial.failure_code == "BLOCKED_RESIDUAL_ACCEPTANCE"
                and upper_trial.exact_blocked_result_type
                and upper_trial.blocked_request_hash_replay_passed
                and upper_trial.blocked_result_hash_replay_passed
                and upper_trial.task172_request_hash is not None
                and upper_trial.blocked_result_hash is not None
                and len(upper_trial.task172_request_hash) == 64
                and len(upper_trial.blocked_result_hash) == 64
            )
            lower_endpoint_is_replayed_residual_hole = (
                lower_is_hole
                and lower_trial.q_w == lower
                and lower_trial.classification == "TASK172_NUMERICAL_HOLE"
                and lower_trial.failure_code == "BLOCKED_RESIDUAL_ACCEPTANCE"
                and lower_trial.exact_blocked_result_type
                and lower_trial.blocked_request_hash_replay_passed
                and lower_trial.blocked_result_hash_replay_passed
                and lower_trial.task172_request_hash is not None
                and lower_trial.blocked_result_hash is not None
                and len(lower_trial.task172_request_hash) == 64
                and len(lower_trial.blocked_result_hash) == 64
            )
            anchor_initial_f_negative = (
                anchor_trial.residual is not None and anchor_trial.residual < 0
            )
            no_prior_low_side_probe = not any(
                trial.classification == "LOW_SIDE_DOMAIN_INFEASIBLE" for trial in trials.values()
            )
            no_hard_blocker = not any(
                trial.classification == "HARD_BLOCKER" for trial in trials.values()
            )
            recovery_exhaustion_common = (
                exhausted.recovery_levels_executed == MAX_HOLE_DYADIC_LEVELS_PER_BRACKET
                and exhausted.valid_sample_count > 0
                and exhausted.all_valid_residuals_negative
                and not exhausted.sign_pair_found
                and not exhausted.eligible_root_found
                and no_prior_low_side_probe
                and no_hard_blocker
                and shell_capacity <= tube_capacity
            )
            if (
                exhausted.endpoint_side == "UPPER_ENDPOINT"
                and hole_endpoint_side == "UPPER_ENDPOINT"
                and upper_endpoint_is_replayed_residual_hole
                and upper_trial.q_w == upper
                and recovery_exhaustion_common
            ):
                raise _LowSideDomainInfeasible from None
            if (
                exhausted.endpoint_side == "LOWER_ENDPOINT"
                and hole_endpoint_side == "LOWER_ENDPOINT"
                and lower_endpoint_is_replayed_residual_hole
                and lower_trial.q_w == lower
                and anchor_initial_f_negative
                and recovery_exhaustion_common
            ):
                raise _LowSideDomainInfeasible from None
            raise
        if eligible is not None:
            assert eligible.evaluation is not None
            return eligible.evaluation
    _, lower_residual = require_valid(lower_trial, "lower_endpoint")
    upper_evaluation, upper_residual = require_valid(upper_trial, "upper_endpoint")
    if lower_residual > 0:
        raise _Stage3Failure(
            "BLOCKED_NEGATIVE_PHYSICAL_HEAT_RATE",
            "valid lower cell bracket endpoint has positive residual",
        )
    if upper_residual < 0:
        if shell_capacity <= tube_capacity:
            # No valid constitutive root exists before the shell reaches its
            # hard lower property boundary: this is a search-side infeasibility.
            raise _LowSideDomainInfeasible
        raise _Stage3Failure(
            "BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED",
            f"q_upper={upper}",
            f"residual_upper={upper_residual}",
        )
    if is_eligible(upper_trial):
        return upper_evaluation
    if lower_residual > 0 or upper_residual < 0:
        raise _Stage3Failure(
            "BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED",
            f"F_lower_w={lower_residual}",
            f"F_upper_w={upper_residual}",
        )

    left = lower_trial
    right = upper_trial
    iterations = 0
    while iterations < MAX_CELL_ROOT_BISECTION_ITERATIONS:
        _, left_f = require_valid(left, "left_bracket")
        _, right_f = require_valid(right, "right_bracket")
        if left_f > 0 or right_f < 0:
            raise _Stage3Failure("BLOCKED_CELL_VALID_POINT_BRACKET_SIGN_INVALID")
        current_left_trial, current_right_trial = left, right
        midpoint = left.q_w + (right.q_w - left.q_w) / 2.0
        if midpoint == left.q_w or midpoint == right.q_w:
            eligible_endpoint = next(
                (sample for sample in (left, right) if is_eligible(sample)), None
            )
            if eligible_endpoint is not None and eligible_endpoint.evaluation is not None:
                return eligible_endpoint.evaluation
            transient_control = _CANDIDATE_TRANSIENT_CONTROL.get()
            candidate_context = _CANDIDATE_RATING_CONTEXT.get()
            if transient_control is not None and candidate_context is not None:
                endpoint_evaluation = _candidate_provider_floor_evaluation(
                    context=candidate_context,
                    control=transient_control,
                    support=support,
                    left=left,
                    right=right,
                    trials=trials,
                )
                if endpoint_evaluation is not None:
                    return endpoint_evaluation
            if (
                left.residual is not None
                and right.residual is not None
                and left.residual <= 0 <= right.residual
                and right.residual != left.residual
            ):
                q_left = Decimal(str(left.q_w))
                q_right = Decimal(str(right.q_w))
                with localcontext() as decimal_context:
                    decimal_context.prec = 60
                    q_star = q_left + (q_right - q_left) * (-left.residual) / (
                        right.residual - left.residual
                    )
                if q_left < q_star < q_right:
                    star_trial = evaluate(
                        float(q_star),
                        search_phase="CELL_ROOT_LINEAR_REFINEMENT",
                    )
                    if is_eligible(star_trial) and star_trial.evaluation is not None:
                        return star_trial.evaluation
            if variable_water_temperature_active(active_experimental_thermal_boundary()):
                floor_accepted = _accept_cell_root_at_float_precision_floor(left, right)
                if floor_accepted is not None:
                    return floor_accepted
            raise _Stage3Failure(
                "PRECISION_FLOOR_UNRESOLVED",
                "CELL_ROOT_PRECISION_FLOOR_REACHED",
                f"left_q_w={left.q_w}",
                f"right_q_w={right.q_w}",
                f"left_f_q_w={left.residual}",
                f"right_f_q_w={right.residual}",
            )
        iterations += 1
        current_search_level = 0
        active_search_phase = "CELL_ROOT_BISECTION_MIDPOINT"
        midpoint_trial = evaluate(midpoint)
        if midpoint_trial.classification == "LOW_SIDE_DOMAIN_INFEASIBLE":
            raise _Stage3Failure(
                "BLOCKED_CELL_CONSTITUTIVE_BRACKET_NOT_ESTABLISHED",
                "interior_trial_became_low_side_domain_infeasible",
            )
        if midpoint_trial.classification == "VALID_CELL_EVALUATION":
            if is_eligible(midpoint_trial):
                record_hole_neighbors(list(trials.values()))
                assert midpoint_trial.evaluation is not None
                return midpoint_trial.evaluation
            assert midpoint_trial.residual is not None
            if midpoint_trial.residual <= 0:
                left = midpoint_trial
            else:
                right = midpoint_trial
            continue

        # The hole has no residual sign. Refine only with valid native points.
        begin_hole_recovery()
        left, right, eligible = _dyadic_refine_valid_bracket(
            left,
            right,
            midpoint_trial,
            evaluate=lambda q: recovery_evaluate(q, "INTERIOR_HOLE_RECOVERY"),
            all_trials=lambda: list(trials.values()),
            record_hole_neighbors=record_hole_neighbors,
            on_level=set_search_level,
        )
        if eligible is not None:
            assert eligible.evaluation is not None
            return eligible.evaluation
    raise _Stage3Failure(
        "BLOCKED_CELL_ROOT_RESOURCE_EXHAUSTION",
        f"maximum_cell_root_bisection_iterations={MAX_CELL_ROOT_BISECTION_ITERATIONS}",
        *resource_diagnostics(),
    )


def _make_rated_cell(
    *,
    support: Any,
    solution: _CellEvaluation,
    tube_left_face: FaceState,
    tube_right_face: FaceState,
    shell_left_face: FaceState,
    shell_right_face: FaceState,
) -> _CellRecord:
    tube_id = support.tube_cell_id
    shell_id = support.shell_cell_id
    tube_receipt = _local_state_receipt(
        side="TUBE",
        support=support,
        upstream=tube_left_face,
        downstream=tube_right_face,
        evaluation_state=solution.tube_local,
        cell_id=tube_id,
    )
    # Shell travel is x=6 -> 0: right face is upstream and left face is downstream.
    shell_receipt = _local_state_receipt(
        side="SHELL",
        support=support,
        upstream=shell_right_face,
        downstream=shell_left_face,
        evaluation_state=solution.shell_local,
        cell_id=shell_id,
    )
    task_result = solution.task172_result
    bounds = recompute_task172_local_roundoff_bounds(solution.task172_request, task_result)
    duty_floor = sum(bounds[:3], Decimal(0))
    local_wall_floor = bounds[3]
    task_projection = task_result.model_dump(mode="json")
    rated = RatedCell(
        physical_support_id=support.physical_segment_id,
        physical_segment_id=support.physical_segment_id,
        support_start_m=support.support_start_m,
        support_end_m=support.support_end_m,
        tube_cell_id=tube_id,
        shell_cell_id=shell_id,
        wall_interface_id=support.wall_interface_id,
        tube_upstream_face_id=tube_left_face.face_id,
        tube_downstream_face_id=tube_right_face.face_id,
        shell_upstream_face_id=shell_right_face.face_id,
        shell_downstream_face_id=shell_left_face.face_id,
        tube_state_receipt=tube_receipt,
        shell_state_receipt=shell_receipt,
        task172_request_hash=task_result.request_hash,
        task172_result_id=task_result.result_id,
        task172_result_hash=task_result.result_hash,
        task172_result_projection=task_projection,
        signed_q_hot_to_cold_w=solution.q_w,
        wall_temperature_inner_k=task_result.wall_temperature_inner_k,
        wall_temperature_outer_k=task_result.wall_temperature_outer_k,
        shell_j_mu=task_result.shell_j_mu,
        local_duty_roundoff_bound_w=duty_floor,
        local_wall_temperature_roundoff_bound_k=local_wall_floor,
    )
    tube_approach = tube_left_face.temperature_k - shell_left_face.temperature_k
    shell_approach = tube_right_face.temperature_k - shell_right_face.temperature_k
    tube_bulk_t = _d(solution.tube_local.native.temperature_k)
    shell_bulk_t = _d(solution.shell_local.native.temperature_k)
    if (
        task_result.wall_temperature_inner_k + local_wall_floor
        < task_result.wall_temperature_outer_k
        or task_result.wall_temperature_inner_k > tube_bulk_t + local_wall_floor
        or task_result.wall_temperature_outer_k + local_wall_floor < shell_bulk_t
    ):
        raise _Stage3Failure(
            "BLOCKED_PHYSICAL_WALL_ORDERING",
            task_result.result_id,
        )
    return _CellRecord(
        support=support,
        solution=solution,
        tube_upstream_face=tube_left_face,
        tube_downstream_face=tube_right_face,
        shell_physical_left_face=shell_left_face,
        shell_physical_right_face=shell_right_face,
        tube_receipt=tube_receipt,
        shell_receipt=shell_receipt,
        rated_cell=rated,
        tube_approach_k=tube_approach,
        shell_approach_k=shell_approach,
    )


def _mesh_rating_projection(
    *,
    subdivisions: int,
    mesh_id: str,
    shell_outlet_enthalpy: Decimal,
    outer_iterations: int,
    tube_faces: list[FaceState],
    shell_faces: list[FaceState],
    cells: list[_CellRecord],
    interval_duties: list[Decimal],
    total_duty: Decimal,
    hot_loss: Decimal,
    cold_gain: Decimal,
    energy_residual: Decimal,
    terminal_residual_t: Decimal,
    terminal_residual_h: Decimal,
    stats: _CellSearchStats,
    hole_neighborhoods: list[dict[str, str]],
) -> dict[str, Any]:
    """Build the unchanged, hash-bound mesh-rating projection."""
    candidate_context = _CANDIDATE_RATING_CONTEXT.get()
    interval_count = candidate_context.interval_count if candidate_context is not None else 5
    tube_count = interval_count * subdivisions
    shell_count = interval_count * subdivisions
    wall_count = interval_count * subdivisions
    if tube_count + shell_count != 2 * interval_count * subdivisions:
        raise _Stage3Failure("BLOCKED_MESH_CELL_COUNT_CONTRACT")
    projection: dict[str, Any] = {
        "schema_version": "task173.mesh-rating-run.v1",
        "case_revision_id": (
            candidate_context.request.candidate_id
            if candidate_context is not None
            else CASE_REVISION_ID
        ),
        "mesh_identity": mesh_id,
        "candidate_id": (
            candidate_context.request.candidate_id if candidate_context is not None else None
        ),
        "candidate_hash": (
            candidate_context.request.candidate_hash if candidate_context is not None else None
        ),
        "candidate_task171_result_hash": (
            candidate_context.task171_result_hash if candidate_context is not None else None
        ),
        "subdivisions_per_physical_interval_per_side": subdivisions,
        "tube_cell_count": tube_count,
        "shell_cell_count": shell_count,
        "total_numerical_cell_count": tube_count + shell_count,
        "wall_interface_count": wall_count,
        "shooting_enthalpy_j_kg": str(shell_outlet_enthalpy),
        "outer_bisection_iterations": outer_iterations,
        "tube_face_hashes": [face.face_hash for face in tube_faces],
        "shell_face_hashes": [face.face_hash for face in shell_faces],
        "cells": [cell.rated_cell.model_dump(mode="json") for cell in cells],
        "interval_duties_w": [str(value) for value in interval_duties],
        "total_duty_w": str(total_duty),
        "hot_energy_loss_w": str(hot_loss),
        "cold_energy_gain_w": str(cold_gain),
        "energy_balance_residual_w": str(energy_residual),
        "terminal_boundary_residual_k": str(terminal_residual_t),
        "terminal_boundary_residual_j_kg": str(terminal_residual_h),
        "task031_geometry_hash": (
            candidate_context.request.task031_geometry.geometry_hash
            if candidate_context is not None
            else EXPECTED_TASK031_GEOMETRY_HASH
        ),
        "task032_result_hash": (
            dict(candidate_context.request.task166_result.shell_side_flow_evidence).get(
                "result_hash", ""
            )
            if candidate_context is not None
            else EXPECTED_TASK032_RESULT_HASH
        ),
        "task166_result_hash": (
            candidate_context.request.task166_result.result_hash
            if candidate_context is not None
            else EXPECTED_TASK166_RESULT_HASH
        ),
        "task174_result_hash": (
            candidate_context.request.task174_result.result_hash
            if candidate_context is not None
            else EXPECTED_TASK174_RESULT_HASH
        ),
        "task172_local_evaluation_count": stats.task172_local_evaluation_count,
        "task172_numerical_hole_count": stats.task172_numerical_hole_count,
        "task172_numerical_hole_counts_by_code": stats.task172_numerical_hole_counts_by_code,
        "task172_numerical_hole_neighborhoods": hole_neighborhoods,
    }
    if candidate_context is None:
        projection.pop("candidate_id")
        projection.pop("candidate_hash")
        projection.pop("candidate_task171_result_hash")
    return projection


def _valid_trajectory(
    subdivisions: int,
    shell_outlet_enthalpy: Decimal,
    provider: PropertyProvider,
    shell_authority: Any,
    outer_iterations: int,
    search_stats: _CellSearchStats | None = None,
    capture_diagnostics: bool = False,
) -> _MeshRun:
    stats = search_stats if search_stats is not None else _CellSearchStats()
    candidate_context = _CANDIDATE_RATING_CONTEXT.get()
    hole_neighborhoods: list[dict[str, str]] = []
    mesh_id = (
        _candidate_mesh_identity(candidate_context, subdivisions)
        if candidate_context is not None
        else mesh_level_identity(subdivisions)
    )
    interval_count = candidate_context.interval_count if candidate_context is not None else 5
    face_count = interval_count * subdivisions
    if candidate_context is not None:
        topology_definition = candidate_context.request.task171_result.topology_definition
        if topology_definition is None:
            raise _Stage3Failure("BLOCKED_CANDIDATE_TASK171_BINDING")
        first_coordinate = Decimal(topology_definition.intervals[0].start_m)
    else:
        first_coordinate = Decimal("0")
    tube_face_thermo = _state_at_inlet(provider, effective_tube_inlet_temperature_k(), side="TUBE")
    shell_face_thermo = _state_from_enthalpy(provider, shell_outlet_enthalpy, side="SHELL")
    tube_faces: list[FaceState] = [
        _face_state(
            tube_face_thermo,
            side="TUBE",
            face_index=0,
            coordinate_m=first_coordinate,
            face_count=face_count,
            producer_authority_id="V07-T173-CASE-BOUNDARY-STATE-PROVIDER-R1",
        )
    ]
    shell_faces: list[FaceState] = [
        _face_state(
            shell_face_thermo,
            side="SHELL",
            face_index=0,
            coordinate_m=first_coordinate,
            face_count=face_count,
            producer_authority_id=OUTER_BOUNDARY_SOLVER_AUTHORITY_ID,
        )
    ]
    cells: list[_CellRecord] = []
    interval_duties: list[Decimal] = []
    for interval_index in range(interval_count):
        interval_duty = Decimal(0)
        for subdivision_index in range(subdivisions):
            support = (
                _build_candidate_local_support(
                    candidate_context, interval_index, subdivisions, subdivision_index
                )
                if candidate_context is not None
                else build_local_support(interval_index, subdivisions, subdivision_index)
            )
            # The paired shell and tube numerical supports are one exact physical support.
            if not (
                support.support_start_m < support.support_end_m
                and support.inside_area_m2 > 0
                and support.outside_area_m2 > 0
            ):
                raise _Stage3Failure("BLOCKED_INVALID_COMMON_PHYSICAL_SUPPORT")
            tube_upstream = tube_face_thermo
            shell_physical_left = shell_face_thermo
            solution = _solve_cell(
                support=support,
                tube_upstream=tube_upstream,
                shell_physical_left=shell_physical_left,
                provider=provider,
                shell_authority=shell_authority,
                search_stats=stats,
                hole_neighborhoods=hole_neighborhoods,
                mesh_subdivisions=subdivisions,
                outer_iteration=outer_iterations,
                shooting_enthalpy=shell_outlet_enthalpy,
                capture_diagnostics=capture_diagnostics,
            )
            coordinate = support.support_end_m
            face_index = len(tube_faces)
            tube_right = _face_state(
                solution.tube_downstream,
                side="TUBE",
                face_index=face_index,
                coordinate_m=coordinate,
                face_count=face_count,
                producer_authority_id="V07-T173-FACE-ENTHALPY-PROPAGATION-R1",
            )
            shell_right = _face_state(
                solution.shell_next_physical,
                side="SHELL",
                face_index=face_index,
                coordinate_m=coordinate,
                face_count=face_count,
                producer_authority_id="V07-T173-FACE-ENTHALPY-PROPAGATION-R1",
            )
            record = _make_rated_cell(
                support=support,
                solution=solution,
                tube_left_face=tube_faces[-1],
                tube_right_face=tube_right,
                shell_left_face=shell_faces[-1],
                shell_right_face=shell_right,
            )
            if _local_hot_cold_temperature_crossing(
                record.tube_approach_k
            ) or _local_hot_cold_temperature_crossing(record.shell_approach_k):
                raise _Stage3Failure(
                    "BLOCKED_HOT_COLD_TEMPERATURE_CROSSING",
                    support.tube_cell_id,
                )
            if solution.q_w < 0:
                raise _Stage3Failure("BLOCKED_NEGATIVE_PHYSICAL_HEAT_RATE")
            cells.append(record)
            interval_duty += solution.q_w
            tube_face_thermo = solution.tube_downstream
            shell_face_thermo = solution.shell_next_physical
            tube_faces.append(tube_right)
            shell_faces.append(shell_right)
        interval_duties.append(interval_duty)

    if (
        len(cells) != interval_count * subdivisions
        or len(tube_faces) != interval_count * subdivisions + 1
    ):
        raise _Stage3Failure("BLOCKED_MESH_SUPPORT_CARDINALITY")
    if len(shell_faces) != len(tube_faces):
        raise _Stage3Failure("BLOCKED_MESH_FACE_CARDINALITY")
    for index, (tube_face, shell_face) in enumerate(zip(tube_faces, shell_faces, strict=True)):
        if (
            tube_face.face_index != shell_face.face_index
            or tube_face.physical_coordinate_m != shell_face.physical_coordinate_m
            or tube_face.topology_id != shell_face.topology_id
            or tube_face.case_revision_id != shell_face.case_revision_id
        ):
            raise _Stage3Failure("BLOCKED_COMMON_FACE_IDENTITY_MISMATCH", str(index))
        face_approach = tube_face.temperature_k - shell_face.temperature_k
        if _local_hot_cold_temperature_crossing(face_approach):
            raise _Stage3Failure("BLOCKED_HOT_COLD_TEMPERATURE_CROSSING", str(index))

    q_wall = sum((cell.solution.q_w for cell in cells), Decimal(0))
    hot_loss = effective_tube_mass_flow_kg_s() * (
        tube_faces[0].enthalpy_j_kg - tube_faces[-1].enthalpy_j_kg
    )
    cold_gain = effective_shell_mass_flow_kg_s() * (
        shell_faces[0].enthalpy_j_kg - shell_faces[-1].enthalpy_j_kg
    )
    energy_residual = max(
        abs(hot_loss - q_wall),
        abs(cold_gain - q_wall),
        abs(hot_loss - cold_gain),
    )
    total_roundoff_floor = sum(
        (cell.rated_cell.local_duty_roundoff_bound_w for cell in cells), Decimal(0)
    )
    energy_tolerance = max(ENERGY_ACCEPTANCE_FLOOR_W, total_roundoff_floor)
    if energy_residual > energy_tolerance:
        raise _Stage3Failure(
            "BLOCKED_WHOLE_EXCHANGER_ENERGY_BALANCE",
            f"residual_w={energy_residual}",
            f"tolerance_w={energy_tolerance}",
        )
    all_walls_inner = tuple(cell.rated_cell.wall_temperature_inner_k for cell in cells)
    all_walls_outer = tuple(cell.rated_cell.wall_temperature_outer_k for cell in cells)
    wall_floor = max(
        (cell.rated_cell.local_wall_temperature_roundoff_bound_k for cell in cells),
        default=Decimal(0),
    )
    duty_floor = total_roundoff_floor
    min_approach = min(
        (face_t.temperature_k - face_s.temperature_k)
        for face_t, face_s in zip(tube_faces, shell_faces, strict=True)
    )
    terminal_residual_h = shell_faces[-1].enthalpy_j_kg - effective_shell_cold_inlet_enthalpy_j_kg()
    terminal_residual_t = shell_faces[-1].temperature_k - effective_shell_inlet_temperature_k()
    if terminal_residual_h < 0 or terminal_residual_t < 0:
        raise _Stage3Failure("BLOCKED_TERMINAL_BOUNDARY_BELOW_PRESCRIBED_STATE")
    if any(
        not value.is_finite()
        for value in (
            q_wall,
            hot_loss,
            cold_gain,
            energy_residual,
            terminal_residual_h,
            terminal_residual_t,
            min_approach,
        )
    ):
        raise _Stage3Failure("BLOCKED_NONFINITE_MESH_OBSERVABLE")

    tube_count = interval_count * subdivisions
    shell_count = interval_count * subdivisions
    wall_count = interval_count * subdivisions
    projection = _mesh_rating_projection(
        subdivisions=subdivisions,
        mesh_id=mesh_id,
        shell_outlet_enthalpy=shell_outlet_enthalpy,
        outer_iterations=outer_iterations,
        tube_faces=tube_faces,
        shell_faces=shell_faces,
        cells=cells,
        interval_duties=interval_duties,
        total_duty=q_wall,
        hot_loss=hot_loss,
        cold_gain=cold_gain,
        energy_residual=energy_residual,
        terminal_residual_t=terminal_residual_t,
        terminal_residual_h=terminal_residual_h,
        stats=stats,
        hole_neighborhoods=hole_neighborhoods,
    )
    rating_hash = canonical_sha256(projection)
    observables = MeshObservables(
        subdivisions_per_interval=subdivisions,
        mesh_level_identity=mesh_id,
        tube_cell_count=tube_count,
        shell_cell_count=shell_count,
        total_numerical_cell_count=tube_count + shell_count,
        wall_interface_count=wall_count,
        total_duty_w=q_wall,
        interval_duty_w=tuple(interval_duties),
        tube_outlet_temperature_k=tube_faces[-1].temperature_k,
        shell_outlet_temperature_k=shell_faces[0].temperature_k,
        wall_inner_min_k=min(all_walls_inner),
        wall_inner_max_k=max(all_walls_inner),
        wall_outer_min_k=min(all_walls_outer),
        wall_outer_max_k=max(all_walls_outer),
        minimum_approach_temperature_k=min_approach,
        hot_energy_loss_w=hot_loss,
        cold_energy_gain_w=cold_gain,
        wall_duty_sum_w=q_wall,
        energy_balance_residual_w=energy_residual,
        terminal_boundary_residual_k=terminal_residual_t,
        terminal_boundary_residual_j_kg=terminal_residual_h,
        duty_roundoff_floor_w=duty_floor,
        wall_temperature_roundoff_floor_k=wall_floor,
        task172_local_evaluation_count=stats.task172_local_evaluation_count,
        task172_numerical_hole_count=stats.task172_numerical_hole_count,
        task172_numerical_hole_counts_by_code=dict(stats.task172_numerical_hole_counts_by_code),
        task172_numerical_hole_neighborhoods=tuple(hole_neighborhoods),
        rating_result_hash=rating_hash,
        local_task172_result_hashes=tuple(cell.rated_cell.task172_result_hash for cell in cells),
    )
    return _MeshRun(
        subdivisions=subdivisions,
        faces_tube=tuple(tube_faces),
        faces_shell=tuple(shell_faces),
        cells=tuple(cells),
        observables=observables,
        mesh_result_hash=rating_hash,
        shooting_enthalpy=shell_outlet_enthalpy,
        bisection_iterations=outer_iterations,
        task172_numerical_hole_neighborhoods=tuple(hole_neighborhoods),
    )


def _outer_trial(
    subdivisions: int,
    enthalpy_j_kg: Decimal,
    provider: PropertyProvider,
    shell_authority: Any,
    iterations: int,
    search_stats: _CellSearchStats | None = None,
    *,
    capture_diagnostics: bool = False,
) -> _OuterTrial:
    if search_stats is not None:
        search_stats.record_outer_trial()
    try:
        run = _valid_trajectory(
            subdivisions,
            enthalpy_j_kg,
            provider,
            shell_authority,
            iterations,
            search_stats,
            capture_diagnostics=capture_diagnostics,
        )
    except _LowSideDomainInfeasible:
        # Search classification only: never return a partial trajectory as a result.
        return _OuterTrial("LOW_SIDE_DOMAIN_INFEASIBLE", enthalpy_j_kg)
    except _Stage3Failure as exc:
        return _OuterTrial("HARD_BLOCKER", enthalpy_j_kg, diagnostics=(exc.code, *exc.diagnostics))
    if (
        run.observables.terminal_boundary_residual_j_kg < 0
        or run.observables.terminal_boundary_residual_k < 0
    ):
        return _OuterTrial(
            "HARD_BLOCKER",
            enthalpy_j_kg,
            diagnostics=("BLOCKED_NEGATIVE_TERMINAL_RESIDUAL",),
        )
    return _OuterTrial("VALID_TRAJECTORY", enthalpy_j_kg, mesh_run=run)


def _terminal_tolerance_pass(run: _MeshRun) -> bool:
    residual_t = run.observables.terminal_boundary_residual_k
    residual_h = run.observables.terminal_boundary_residual_j_kg
    cp = Decimal(run.faces_shell[-1].property_snapshot.cp_j_kg_k)
    cold_h = effective_shell_cold_inlet_enthalpy_j_kg()
    h_floor = Decimal(str(math.ulp(float(cold_h))))
    shell_inlet_t = effective_shell_inlet_temperature_k()
    t_floor = Decimal(str(math.ulp(float(shell_inlet_t + residual_t))))
    allowed_t = TERMINAL_TOLERANCE_K + t_floor
    allowed_h = cp * TERMINAL_TOLERANCE_K + h_floor
    return Decimal(0) <= residual_t <= allowed_t and Decimal(0) <= residual_h <= allowed_h


def _binary64_enthalpy_step_toward(h_high: Decimal, h_low: Decimal) -> Decimal | None:
    """One representable binary64 enthalpy step from h_high toward h_low (V08-03)."""
    f_lo = float(h_low)
    f_hi = float(h_high)
    if not (f_hi > f_lo):
        return None
    f_step = math.nextafter(f_hi, f_lo)
    if f_step <= f_lo or f_step >= f_hi:
        return None
    stepped = Decimal(str(f_step))
    if stepped <= h_low or stepped >= h_high:
        return None
    return stepped


def _outer_shooting_residual_plateau_evidence(
    h_low: Decimal,
    h_high: Decimal,
    trial_at: Callable[[Decimal, int], _OuterTrial],
    iteration: int,
    *,
    max_probes: int = 32,
) -> tuple[str, ...]:
    """Adjacent binary64 enthalpy probes when outer bisection collapses (diagnostics only)."""
    f_lo = float(h_low)
    f_hi = float(h_high)
    residuals: list[str] = []
    enthalpies: list[str] = []
    f_probe = f_hi
    for _ in range(max_probes):
        f_probe = math.nextafter(f_probe, f_lo)
        if f_probe <= f_lo:
            break
        probe_h = Decimal(str(f_probe))
        if probe_h <= h_low or probe_h >= h_high:
            continue
        trial = trial_at(probe_h, iteration)
        if trial.classification != "VALID_TRAJECTORY" or trial.mesh_run is None:
            continue
        enthalpies.append(format(f_probe, ".17g"))
        enthalpies.append(float(f_probe).hex())
        residuals.append(str(trial.mesh_run.observables.terminal_boundary_residual_k))
    unique_residuals = sorted({value for value in residuals})
    return (
        f"float_h_low={f_lo:.17g}",
        f"float_h_high={f_hi:.17g}",
        f"float_h_high_hex={float(f_hi).hex()}",
        f"adjacent_probe_count={len(residuals)}",
        f"plateau_unique_residual_k_count={len(unique_residuals)}",
        f"plateau_residual_k_sample={unique_residuals[:8]}",
        f"plateau_enthalpy_probe_sample={enthalpies[:6]}",
    )


def _apply_valid_outer_trial_update(
    *,
    h_mid: Decimal,
    trial: _OuterTrial,
    seen_low: list[Decimal],
    seen_valid: list[Decimal],
) -> _MeshRun:
    _assert_outer_classification_order(seen_low, seen_valid, h_mid, trial.classification)
    if (
        trial.mesh_run is None
        or trial.mesh_run.observables.terminal_boundary_residual_j_kg < 0
        or trial.mesh_run.observables.terminal_boundary_residual_k < 0
    ):
        raise _Stage3Failure("BLOCKED_VALID_TRAJECTORY_NEGATIVE_RESIDUAL")
    return trial.mesh_run


def _assert_outer_classification_order(
    seen_low: list[Decimal],
    seen_valid: list[Decimal],
    enthalpy_j_kg: Decimal,
    classification: str,
) -> None:
    if classification == "LOW_SIDE_DOMAIN_INFEASIBLE":
        if any(valid_h < enthalpy_j_kg for valid_h in seen_valid):
            raise _Stage3Failure(
                "BLOCKED_OUTER_FEASIBILITY_CLASSIFICATION_NONMONOTONIC",
                f"infeasible_h={enthalpy_j_kg}",
            )
    elif classification == "VALID_TRAJECTORY":
        if any(low_h > enthalpy_j_kg for low_h in seen_low):
            raise _Stage3Failure(
                "BLOCKED_OUTER_FEASIBILITY_CLASSIFICATION_NONMONOTONIC",
                f"valid_h={enthalpy_j_kg}",
            )
    else:
        raise _Stage3Failure("BLOCKED_OUTER_TRIAL_CLASSIFICATION_INVALID", classification)


def _solve_outer_boundary(
    subdivisions: int,
    provider: PropertyProvider,
    shell_authority: Any,
    search_stats: _CellSearchStats | None = None,
) -> _MeshRun:
    capture = _CANDIDATE_RATING_CONTEXT.get() is not None and (
        _task173_capture_cell_root_diagnostics_enabled()
    )

    def trial_at(enthalpy: Decimal, iteration: int) -> _OuterTrial:
        if search_stats is None:
            return _outer_trial(
                subdivisions,
                enthalpy,
                provider,
                shell_authority,
                iteration,
                capture_diagnostics=capture,
            )
        return _outer_trial(
            subdivisions,
            enthalpy,
            provider,
            shell_authority,
            iteration,
            search_stats,
            capture_diagnostics=capture,
        )

    return _solve_outer_boundary_from_trial(trial_at, provider=provider)


def _solve_outer_boundary_from_trial(
    trial_at: Callable[[Decimal, int], _OuterTrial],
    *,
    provider: PropertyProvider | None = None,
) -> _MeshRun:
    """Run the production outer-boundary state machine with an injected trial evaluator."""

    h_low = effective_shell_cold_inlet_enthalpy_j_kg()
    h_high = (
        effective_outer_shooting_high_enthalpy_j_kg(provider)
        if provider is not None
        else effective_hot_ceiling_enthalpy_j_kg()
    )
    low_trial = trial_at(h_low, 0)
    if low_trial.classification != "LOW_SIDE_DOMAIN_INFEASIBLE":
        if low_trial.classification == "HARD_BLOCKER":
            raise _Stage3Failure(*low_trial.diagnostics)
        raise _Stage3Failure("BLOCKED_OUTER_LOW_ENDPOINT_NOT_INFEASIBLE")
    high_trial = trial_at(h_high, 0)
    if high_trial.classification != "VALID_TRAJECTORY" or high_trial.mesh_run is None:
        bound = active_experimental_thermal_boundary()
        if bulk_property_pressure_feedback_active(bound) or variable_water_temperature_active(
            bound
        ):
            bracket_lo = h_low
            bracket_hi = h_high
            recovered: _OuterTrial | None = None
            for _ in range(24):
                probe_h = (bracket_lo + bracket_hi) / Decimal(2)
                if probe_h in (bracket_lo, bracket_hi):
                    break
                probe = trial_at(probe_h, 0)
                if probe.classification == "VALID_TRAJECTORY" and probe.mesh_run is not None:
                    recovered = probe
                    bracket_lo = probe_h
                elif probe.classification == "LOW_SIDE_DOMAIN_INFEASIBLE":
                    bracket_lo = probe_h
                else:
                    bracket_hi = probe_h
            if recovered is not None:
                high_trial = recovered
                h_high = recovered.enthalpy_j_kg
        if high_trial.classification != "VALID_TRAJECTORY" or high_trial.mesh_run is None:
            if high_trial.classification == "HARD_BLOCKER":
                raise _Stage3Failure(*high_trial.diagnostics)
            raise _Stage3Failure("BLOCKED_OUTER_FEASIBLE_UPPER_ENDPOINT_NOT_FOUND")
    high_run = high_trial.mesh_run
    if (
        high_run.observables.terminal_boundary_residual_j_kg < 0
        or high_run.observables.terminal_boundary_residual_k < 0
    ):
        raise _Stage3Failure("BLOCKED_OUTER_HIGH_ENDPOINT_RESIDUAL_NEGATIVE")
    seen_low = [h_low]
    seen_valid = [h_high]
    if _terminal_tolerance_pass(high_run):
        return high_run

    iterations = 0
    while iterations < MAX_OUTER_BISECTION_ITERATIONS:
        with localcontext() as context:
            context.prec = 80
            h_mid = (h_low + h_high) / Decimal(2)
        decimal_collapsed = h_mid in (h_low, h_high)
        float_collapsed = float(h_mid) in (float(h_low), float(h_high))
        if decimal_collapsed or float_collapsed:
            shell_inlet_t = effective_shell_inlet_temperature_k()
            temp_floor = Decimal(
                str(
                    math.ulp(
                        float(high_run.observables.terminal_boundary_residual_k + shell_inlet_t)
                    )
                )
            )
            if _terminal_tolerance_pass(high_run):
                return high_run
            if float_collapsed and not decimal_collapsed:
                stepped = _binary64_enthalpy_step_toward(h_high, h_low)
                if stepped is not None:
                    iterations += 1
                    step_trial = trial_at(stepped, iterations)
                    if step_trial.classification == "HARD_BLOCKER":
                        raise _Stage3Failure(*step_trial.diagnostics)
                    if step_trial.classification == "LOW_SIDE_DOMAIN_INFEASIBLE":
                        _assert_outer_classification_order(
                            seen_low, seen_valid, stepped, step_trial.classification
                        )
                        h_low = stepped
                        seen_low.append(stepped)
                        continue
                    if (
                        step_trial.classification == "VALID_TRAJECTORY"
                        and step_trial.mesh_run is not None
                    ):
                        high_run = _apply_valid_outer_trial_update(
                            h_mid=stepped,
                            trial=step_trial,
                            seen_low=seen_low,
                            seen_valid=seen_valid,
                        )
                        h_high = stepped
                        seen_valid.append(stepped)
                        if _terminal_tolerance_pass(high_run):
                            return high_run
                        continue
            enthalpy_ulp = Decimal(str(math.ulp(float(h_high))))
            plateau = _outer_shooting_residual_plateau_evidence(h_low, h_high, trial_at, iterations)
            if (
                high_run.observables.terminal_boundary_residual_k - temp_floor
                > TERMINAL_TOLERANCE_K
            ):
                raise _Stage3Failure(
                    "BLOCKED_OUTER_BOUNDARY_PRECISION_FLOOR_REACHED",
                    f"terminal_residual_k={high_run.observables.terminal_boundary_residual_k}",
                    f"terminal_residual_j_kg={high_run.observables.terminal_boundary_residual_j_kg}",
                    f"temperature_ulp_floor_k={temp_floor}",
                    f"enthalpy_ulp_floor_j_kg={enthalpy_ulp}",
                    f"h_low={h_low}",
                    f"h_high={h_high}",
                    f"decimal_collapsed={decimal_collapsed}",
                    f"float_collapsed={float_collapsed}",
                    *plateau,
                )
            raise _Stage3Failure(
                "PRECISION_FLOOR_UNRESOLVED",
                "OUTER_BOUNDARY_PRECISION_FLOOR_REACHED",
                f"terminal_residual_k={high_run.observables.terminal_boundary_residual_k}",
                *plateau,
            )
        iterations += 1
        trial = trial_at(h_mid, iterations)
        if trial.classification == "HARD_BLOCKER":
            raise _Stage3Failure(*trial.diagnostics)
        if trial.classification == "LOW_SIDE_DOMAIN_INFEASIBLE":
            _assert_outer_classification_order(seen_low, seen_valid, h_mid, trial.classification)
            h_low = h_mid
            seen_low.append(h_mid)
            continue
        if trial.classification != "VALID_TRAJECTORY" or trial.mesh_run is None:
            raise _Stage3Failure("BLOCKED_OUTER_TRIAL_CLASSIFICATION_INVALID")
        high_run = _apply_valid_outer_trial_update(
            h_mid=h_mid,
            trial=trial,
            seen_low=seen_low,
            seen_valid=seen_valid,
        )
        h_high = h_mid
        seen_valid.append(h_mid)
        if _terminal_tolerance_pass(high_run):
            return high_run
    raise _Stage3Failure(
        "BLOCKED_OUTER_BOUNDARY_RESOURCE_EXHAUSTION",
        f"maximum_iterations={MAX_OUTER_BISECTION_ITERATIONS}",
    )


def _midpoint_collapse_disposition(run: _MeshRun) -> tuple[str, Decimal]:
    shell_inlet_t = effective_shell_inlet_temperature_k()
    temperature_floor = Decimal(
        str(math.ulp(float(run.observables.terminal_boundary_residual_k + shell_inlet_t)))
    )
    if _terminal_tolerance_pass(run):
        return "RETURN_ACCEPTED_RUN", temperature_floor
    if run.observables.terminal_boundary_residual_k - temperature_floor > TERMINAL_TOLERANCE_K:
        return "BLOCKED_OUTER_BOUNDARY_PRECISION_FLOOR_REACHED", temperature_floor
    return "PRECISION_FLOOR_UNRESOLVED_OUTER_BOUNDARY_PRECISION_FLOOR_REACHED", temperature_floor


def _candidate_outer_action(trial: _OuterTrial) -> str:
    if trial.classification == "LOW_SIDE_DOMAIN_INFEASIBLE":
        return "UPDATE_H_LOW"
    if trial.classification != "VALID_TRAJECTORY" or trial.mesh_run is None:
        raise _Stage3Failure("BLOCKED_OUTER_TRIAL_CLASSIFICATION_INVALID", trial.classification)
    return (
        "CANDIDATE_SHOOTING_ENTHALPY_SELECTED"
        if _terminal_tolerance_pass(trial.mesh_run)
        else "UPDATE_H_HIGH_CONTINUE"
    )


def _assert_candidate_branch_invariance(
    left: _OuterTrial, right: _OuterTrial
) -> tuple[bool | None, bool | None, str, str, Decimal | None, Decimal | None, str, str]:
    if left.classification == "HARD_BLOCKER" or right.classification == "HARD_BLOCKER":
        blocker = left if left.classification == "HARD_BLOCKER" else right
        raise _Stage3Failure(*blocker.diagnostics)
    if left.classification != right.classification:
        raise _Stage3Failure(
            "BLOCKED_TRANSIENT_OUTER_DECISION_QUANTIZATION_STRADDLE",
            f"left={left.classification}",
            f"right={right.classification}",
        )
    if left.classification == "LOW_SIDE_DOMAIN_INFEASIBLE":
        left_terminal = right_terminal = None
        left_disposition = right_disposition = "NOT_APPLICABLE"
        left_floor = right_floor = None
    elif left.classification == "VALID_TRAJECTORY":
        if left.mesh_run is None or right.mesh_run is None:
            raise _Stage3Failure("BLOCKED_OUTER_TRIAL_CLASSIFICATION_INVALID")
        left_terminal = _terminal_tolerance_pass(left.mesh_run)
        right_terminal = _terminal_tolerance_pass(right.mesh_run)
        if left_terminal != right_terminal:
            raise _Stage3Failure(
                "BLOCKED_TRANSIENT_OUTER_TERMINAL_DECISION_QUANTIZATION_STRADDLE",
                f"left={left_terminal}",
                f"right={right_terminal}",
            )
        left_disposition, left_floor = _midpoint_collapse_disposition(left.mesh_run)
        right_disposition, right_floor = _midpoint_collapse_disposition(right.mesh_run)
        if left_disposition != right_disposition:
            raise _Stage3Failure(
                "BLOCKED_TRANSIENT_OUTER_PRECISION_FLOOR_DECISION_QUANTIZATION_STRADDLE",
                f"left={left_disposition}",
                f"right={right_disposition}",
            )
    else:
        raise _Stage3Failure("BLOCKED_OUTER_TRIAL_CLASSIFICATION_INVALID", left.classification)
    left_action = _candidate_outer_action(left)
    right_action = _candidate_outer_action(right)
    if left_action != right_action:
        raise _Stage3Failure(
            "BLOCKED_TRANSIENT_OUTER_DECISION_QUANTIZATION_STRADDLE",
            f"left_action={left_action}",
            f"right_action={right_action}",
        )
    return (
        left_terminal,
        right_terminal,
        left_disposition,
        right_disposition,
        left_floor,
        right_floor,
        left_action,
        right_action,
    )


def _candidate_transient_outer_boundary(
    subdivisions: int,
    provider: PropertyProvider,
    shell_authority: Any,
    search_stats: _CellSearchStats | None = None,
) -> _MeshRun:
    """Use R2A endpoint branching, then return a fresh enclosure-free trajectory."""
    context = _CANDIDATE_RATING_CONTEXT.get()
    if context is None:
        raise _Stage3Failure("BLOCKED_CANDIDATE_RATING_CONTEXT_MISSING")
    event_hashes: list[str] = []
    certificate_hashes: list[str] = []
    certificate_projections: list[dict[str, Any]] = []
    outer_actions: list[str] = []
    capture = _task173_capture_cell_root_diagnostics_enabled()

    def branch_trial(
        enthalpy: Decimal, iteration: int, side: Literal["LEFT_BRANCH", "RIGHT_BRANCH"]
    ) -> tuple[_OuterTrial, tuple[dict[str, Any], ...]]:
        control = _CandidateTransientControl(
            mode=side,
            mesh_subdivisions=subdivisions,
            outer_iteration=iteration,
            shooting_enthalpy=enthalpy,
        )
        token = _CANDIDATE_TRANSIENT_CONTROL.set(control)
        try:
            trial = _outer_trial(
                subdivisions,
                enthalpy,
                provider,
                shell_authority,
                iteration,
                search_stats,
                capture_diagnostics=capture,
            )
        finally:
            _CANDIDATE_TRANSIENT_CONTROL.reset(token)
        return trial, tuple(control.events)

    def trial_at(enthalpy: Decimal, iteration: int) -> _OuterTrial:
        detection = _CandidateTransientControl(
            mode="DETECT",
            mesh_subdivisions=subdivisions,
            outer_iteration=iteration,
            shooting_enthalpy=enthalpy,
        )
        token = _CANDIDATE_TRANSIENT_CONTROL.set(detection)
        detected_event: dict[str, Any] | None = None
        try:
            native = _outer_trial(
                subdivisions,
                enthalpy,
                provider,
                shell_authority,
                iteration,
                search_stats,
                capture_diagnostics=capture,
            )
        except _ProviderQuantizationTrigger as trigger:
            native = None
            detected_event = trigger.event
        finally:
            _CANDIDATE_TRANSIENT_CONTROL.reset(token)
        if native is not None:
            if native.classification == "LOW_SIDE_DOMAIN_INFEASIBLE":
                outer_actions.append("UPDATE_H_LOW")
            elif native.classification == "VALID_TRAJECTORY":
                outer_actions.append(_candidate_outer_action(native))
            return native

        left_trial, left_events = branch_trial(enthalpy, iteration, "LEFT_BRANCH")
        right_trial, right_events = branch_trial(enthalpy, iteration, "RIGHT_BRANCH")
        (
            left_terminal,
            right_terminal,
            left_disposition,
            right_disposition,
            left_floor,
            right_floor,
            left_action,
            right_action,
        ) = _assert_candidate_branch_invariance(left_trial, right_trial)
        if len(left_events) != 1 or len(right_events) != 1:
            raise _Stage3Failure(
                "BLOCKED_ENDPOINT_IDENTITY_REPLAY_MISMATCH",
                f"left_event_count={len(left_events)}",
                f"right_event_count={len(right_events)}",
            )
        if not all(all(event["Q1_Q15"].values()) for event in (*left_events, *right_events)):
            raise _Stage3Failure("BLOCKED_PROVIDER_ENCLOSURE_Q_PREDICATE_FAILURE")

        for branch_events in (left_events, right_events):
            event_hashes.extend(event["event_hash"] for event in branch_events)
        left_event, right_event = left_events[0], right_events[0]
        if detected_event is None:
            raise _Stage3Failure("BLOCKED_ENDPOINT_IDENTITY_REPLAY_MISMATCH")
        replay_binding_fields = (
            "candidate_id",
            "candidate_hash",
            "mesh_identity",
            "physical_support_id",
            "left_q_hex",
            "right_q_hex",
            "left_endpoint_request_hash",
            "right_endpoint_request_hash",
            "left_endpoint_result_hash",
            "right_endpoint_result_hash",
            "left_f_w",
            "right_f_w",
            "representative_endpoint",
        )
        if any(
            any(
                branch_event.get(field_name) != detected_event.get(field_name)
                for field_name in replay_binding_fields
            )
            for branch_event in (left_event, right_event)
        ):
            raise _Stage3Failure(
                "BLOCKED_ENDPOINT_IDENTITY_REPLAY_MISMATCH",
                "detection_and_branch_endpoint_bindings_differ",
            )
        representative_endpoint = left_event["representative_endpoint"]
        representative_trial = left_trial if representative_endpoint == "LEFT" else right_trial
        outer_actions.append(left_action)
        left_run = left_trial.mesh_run
        right_run = right_trial.mesh_run
        certificate_projection: dict[str, Any] = {
            "schema_version": "task173.r2a.production-outer-decision-certificate.v1",
            "authority_id": "V07-T173-CELL-ROOT-PROVIDER-QUANTIZATION-ENCLOSURE-R2A",
            "authority_hash": "25bb3c27ca0610e217f29581d28d86cbae560a868b35bd031276355603b4733e",
            "candidate_id": context.request.candidate_id,
            "candidate_hash": context.request.candidate_hash,
            "mesh_identity": _candidate_mesh_identity(context, subdivisions),
            "mesh_subdivisions": subdivisions,
            "shooting_enthalpy_j_kg": str(enthalpy),
            "outer_iteration": iteration,
            "trigger_support_id": left_event["physical_support_id"],
            "left_endpoint_event_hashes": [left_event["event_hash"]],
            "right_endpoint_event_hashes": [right_event["event_hash"]],
            "left_branch_used_endpoint_request_hash": left_event["left_endpoint_request_hash"],
            "left_branch_used_endpoint_result_hash": left_event["left_endpoint_result_hash"],
            "right_branch_used_endpoint_request_hash": right_event["right_endpoint_request_hash"],
            "right_branch_used_endpoint_result_hash": right_event["right_endpoint_result_hash"],
            "left_event_left_endpoint_request_hash": left_event["left_endpoint_request_hash"],
            "left_event_right_endpoint_request_hash": left_event["right_endpoint_request_hash"],
            "right_event_left_endpoint_request_hash": right_event["left_endpoint_request_hash"],
            "right_event_right_endpoint_request_hash": right_event["right_endpoint_request_hash"],
            "left_event_left_endpoint_result_hash": left_event["left_endpoint_result_hash"],
            "left_event_right_endpoint_result_hash": left_event["right_endpoint_result_hash"],
            "right_event_left_endpoint_result_hash": right_event["left_endpoint_result_hash"],
            "right_event_right_endpoint_result_hash": right_event["right_endpoint_result_hash"],
            "left_continuation_hash": canonical_sha256(
                {
                    "classification": left_trial.classification,
                    "mesh_result_hash": left_run.mesh_result_hash if left_run else None,
                    "event_hashes": [event["event_hash"] for event in left_events],
                    "fallback_disabled_after_trigger": True,
                }
            ),
            "right_continuation_hash": canonical_sha256(
                {
                    "classification": right_trial.classification,
                    "mesh_result_hash": right_run.mesh_result_hash if right_run else None,
                    "event_hashes": [event["event_hash"] for event in right_events],
                    "fallback_disabled_after_trigger": True,
                }
            ),
            "left_outer_classification": left_trial.classification,
            "right_outer_classification": right_trial.classification,
            "left_terminal_residual_k": (
                str(left_run.observables.terminal_boundary_residual_k) if left_run else None
            ),
            "right_terminal_residual_k": (
                str(right_run.observables.terminal_boundary_residual_k) if right_run else None
            ),
            "left_terminal_residual_j_kg": (
                str(left_run.observables.terminal_boundary_residual_j_kg) if left_run else None
            ),
            "right_terminal_residual_j_kg": (
                str(right_run.observables.terminal_boundary_residual_j_kg) if right_run else None
            ),
            "left_terminal_tolerance_decision": left_terminal,
            "right_terminal_tolerance_decision": right_terminal,
            "left_outer_action": left_action,
            "right_outer_action": right_action,
            "left_midpoint_collapse_disposition": left_disposition,
            "right_midpoint_collapse_disposition": right_disposition,
            "left_temperature_ulp_floor_k": str(left_floor) if left_floor is not None else None,
            "right_temperature_ulp_floor_k": str(right_floor) if right_floor is not None else None,
            "midpoint_collapse_disposition_invariant": left_disposition == right_disposition,
            "representative_branch_used_to_decide_outer_action": False,
            "representative_endpoint_after_invariance": representative_endpoint,
        }
        certificate_projection["certificate_hash"] = canonical_sha256(certificate_projection)
        certificate_hashes.append(certificate_projection["certificate_hash"])
        certificate_projections.append(certificate_projection)
        return representative_trial

    selected = _solve_outer_boundary_from_trial(trial_at, provider=provider)
    accepted_control = _CandidateTransientControl(
        mode="DISABLED",
        mesh_subdivisions=subdivisions,
        outer_iteration=selected.bisection_iterations,
        shooting_enthalpy=selected.shooting_enthalpy,
    )
    token = _CANDIDATE_TRANSIENT_CONTROL.set(accepted_control)
    try:
        accepted = _valid_trajectory(
            subdivisions,
            selected.shooting_enthalpy,
            provider,
            shell_authority,
            selected.bisection_iterations,
            search_stats,
            capture_diagnostics=capture,
        )
    finally:
        _CANDIDATE_TRANSIENT_CONTROL.reset(token)
    if not _terminal_tolerance_pass(accepted):
        raise _Stage3Failure("BLOCKED_COUNTERCURRENT_TERMINAL_BOUNDARY_TOLERANCE")
    return replace(
        accepted,
        transient_provider_enclosure_event_hashes=tuple(event_hashes),
        outer_decision_certificate_hashes=tuple(certificate_hashes),
        outer_decision_certificate_projections=(
            canonical_json_bytes({"items": certificate_projections}).decode("utf-8"),
        ),
        outer_decision_action_sequence=tuple(outer_actions),
    )


def _candidate_accepted_trajectory_projection(
    run: _MeshRun, context: _CandidateRatingContext
) -> dict[str, Any]:
    cells: list[dict[str, Any]] = []
    for record in run.cells:
        request = record.solution.task172_request
        result = record.solution.task172_result
        if (
            type(request) is not CandidateTask172LocalRequest
            or type(result) is not Task172LocalResult
            or result.status != "VALIDATED"
        ):
            raise _Stage3Failure("BLOCKED_ACCEPTED_TRAJECTORY_TASK172_IDENTITY_REPLAY")
        request_hash = recompute_task172_request_hash(request)
        result_hash = recompute_task172_result_hash(result)
        with localcontext() as decimal_context:
            decimal_context.prec = 80
            residual = record.solution.q_w - result.signed_q_hot_to_cold_w
        replay_tolerance = Decimal("1e-6")
        if variable_water_temperature_active(active_experimental_thermal_boundary()):
            replay_tolerance = _cell_residual_acceptance_tolerance_w(record.solution)
        if (
            result.request_hash != request_hash
            or result.result_hash != result_hash
            or result.case_id != context.request.candidate_id
            or result.case_revision_id != context.request.candidate_id
            or result.task171_result_hash != context.task171_result_hash
            or request.candidate_binding.candidate_id != context.request.candidate_id
            or request.candidate_binding.candidate_hash != context.request.candidate_hash
            or request.candidate_binding.authority_package_hash
            != context.request.authority_package_hash
            or abs(residual) > replay_tolerance
        ):
            raise _Stage3Failure(
                "BLOCKED_ACCEPTED_TRAJECTORY_TASK172_IDENTITY_REPLAY",
                f"support={record.support.physical_segment_id}",
                f"request_hash={request_hash}",
                f"result_hash={result_hash}",
                f"F_q_w={residual}",
            )
        cells.append(
            {
                "physical_support": record.support.model_dump(mode="json"),
                "tube_upstream_face": record.tube_upstream_face.model_dump(mode="json"),
                "tube_downstream_face": record.tube_downstream_face.model_dump(mode="json"),
                "shell_physical_left_face": record.shell_physical_left_face.model_dump(mode="json"),
                "shell_physical_right_face": record.shell_physical_right_face.model_dump(
                    mode="json"
                ),
                "tube_local_state": record.solution.tube_local.snapshot.model_dump(mode="json"),
                "shell_local_state": record.solution.shell_local.snapshot.model_dump(mode="json"),
                "tube_state_receipt": record.tube_receipt.model_dump(mode="json"),
                "shell_state_receipt": record.shell_receipt.model_dump(mode="json"),
                "rated_cell_projection": record.rated_cell.model_dump(mode="json"),
                "task172_request_projection": request.model_dump(
                    mode="json", fallback=_candidate_json_fallback
                ),
                "task172_request_hash": request_hash,
                "task172_result_projection": result.model_dump(mode="json"),
                "task172_result_hash": result_hash,
                "cell_closure_mode": "EXACT_VALID_POINT_ROOT",
                "cell_root_residual_w": str(residual),
                "tube_approach_k": str(record.tube_approach_k),
                "shell_approach_k": str(record.shell_approach_k),
            }
        )
    projection: dict[str, Any] = {
        "schema_version": "task173.candidate-rating-accepted-trajectory.v1",
        "candidate_id": context.request.candidate_id,
        "candidate_hash": context.request.candidate_hash,
        "mesh_subdivisions": run.subdivisions,
        "mesh_identity": run.observables.mesh_level_identity,
        "mesh_result_hash": run.mesh_result_hash,
        "shooting_enthalpy_j_kg": str(run.shooting_enthalpy),
        "outer_iteration_count": run.bisection_iterations,
        "tube_faces": [face.model_dump(mode="json") for face in run.faces_tube],
        "shell_faces": [face.model_dump(mode="json") for face in run.faces_shell],
        "accepted_cells": cells,
        "mesh_observables": run.observables.model_dump(mode="json"),
        "numerical_hole_neighborhoods": list(run.task172_numerical_hole_neighborhoods),
        "provider_enclosure_count_in_accepted_trajectory": 0,
    }
    projection["trajectory_hash"] = canonical_sha256(projection)
    return projection


def _classify_difference(
    difference: Decimal, floor: Decimal, threshold: Decimal
) -> Literal["PASS", "FAIL", "PRECISION_FLOOR_UNRESOLVED"]:
    if difference + floor <= threshold:
        return "PASS"
    if difference - floor > threshold:
        return "FAIL"
    return "PRECISION_FLOOR_UNRESOLVED"


def _compare_meshes(coarse: _MeshRun, fine: _MeshRun) -> ConvergenceComparison:
    coarse_obs = coarse.observables
    fine_obs = fine.observables
    if len(coarse_obs.interval_duty_w) != 5 or len(fine_obs.interval_duty_w) != 5:
        raise _Stage3Failure("BLOCKED_MISSING_OBSERVABLE_AUTHORITY")
    interval_differences = tuple(
        abs(fine_value - coarse_value)
        for coarse_value, fine_value in zip(
            coarse_obs.interval_duty_w, fine_obs.interval_duty_w, strict=True
        )
    )
    # Each mesh is first conservatively reduced onto the same five immutable
    # physical intervals; only then is the extensive total compared.
    duty_difference = abs(fine_obs.total_duty_w - coarse_obs.total_duty_w)
    denominator = max(abs(coarse_obs.total_duty_w), abs(fine_obs.total_duty_w))
    if denominator <= MESH_DUTY_ABSOLUTE_THRESHOLD_W:
        duty_metric = duty_difference
        duty_metric_units: Literal["W", "RELATIVE_FRACTION"] = "W"
        duty_metric_threshold = MESH_DUTY_ABSOLUTE_THRESHOLD_W
        duty_precision_floor_metric = (
            coarse_obs.duty_roundoff_floor_w + fine_obs.duty_roundoff_floor_w
        )
    else:
        duty_metric = duty_difference / denominator
        duty_metric_units = "RELATIVE_FRACTION"
        duty_metric_threshold = MESH_DUTY_RELATIVE_THRESHOLD
        duty_precision_floor_metric = (
            coarse_obs.duty_roundoff_floor_w + fine_obs.duty_roundoff_floor_w
        ) / denominator
    duty_floor = coarse_obs.duty_roundoff_floor_w + fine_obs.duty_roundoff_floor_w
    duty_status = _classify_difference(
        duty_metric,
        duty_precision_floor_metric,
        duty_metric_threshold,
    )

    extrema = {
        "T_wall_inner_min": abs(fine_obs.wall_inner_min_k - coarse_obs.wall_inner_min_k),
        "T_wall_inner_max": abs(fine_obs.wall_inner_max_k - coarse_obs.wall_inner_max_k),
        "T_wall_outer_min": abs(fine_obs.wall_outer_min_k - coarse_obs.wall_outer_min_k),
        "T_wall_outer_max": abs(fine_obs.wall_outer_max_k - coarse_obs.wall_outer_max_k),
    }
    wall_floor = (
        coarse_obs.wall_temperature_roundoff_floor_k + fine_obs.wall_temperature_roundoff_floor_k
    )
    wall_statuses = tuple(
        _classify_difference(value, wall_floor, MESH_WALL_EXTREMA_THRESHOLD_K)
        for value in extrema.values()
    )
    if "FAIL" in wall_statuses:
        wall_status: Literal["PASS", "FAIL", "PRECISION_FLOOR_UNRESOLVED"] = "FAIL"
    elif "PRECISION_FLOOR_UNRESOLVED" in wall_statuses:
        wall_status = "PRECISION_FLOOR_UNRESOLVED"
    else:
        wall_status = "PASS"
    statuses = (duty_status, wall_status)
    if "FAIL" in statuses:
        overall: Literal["PASS", "FAIL", "PRECISION_FLOOR_UNRESOLVED"] = "FAIL"
    elif "PRECISION_FLOOR_UNRESOLVED" in statuses:
        overall = "PRECISION_FLOOR_UNRESOLVED"
    else:
        overall = "PASS"
    return ConvergenceComparison(
        coarse_subdivisions=coarse.subdivisions,
        fine_subdivisions=fine.subdivisions,
        interval_duty_differences_w=interval_differences,
        duty_difference_w=duty_difference,
        duty_metric=duty_metric,
        duty_metric_units=duty_metric_units,
        duty_metric_threshold=duty_metric_threshold,
        duty_precision_floor_metric=duty_precision_floor_metric,
        duty_precision_floor_w=duty_floor,
        duty_status=duty_status,
        wall_extrema_differences_k=extrema,
        wall_precision_floor_k=wall_floor,
        wall_status=wall_status,
        overall_status=overall,
    )


def _validate_reference_input(
    request: Task173Request,
) -> tuple[Any, Any, dict[str, Any]]:
    try:
        shell_authority, task174, replay = replay_shell_flow_authority(
            request.shell_flow_replay_bundle
        )
    except NativeReplayError as exc:
        message = str(exc)
        code = message.split(":", maxsplit=1)[0]
        raise _Stage3Failure(code, message) from exc
    if request.task174_result != public_projection(task174):
        raise _Stage3Failure("BLOCKED_SUPERSEDED_OR_UNBOUND_TASK174_RESULT")
    if task174.task166_result_hash != EXPECTED_TASK166_RESULT_HASH:
        raise _Stage3Failure("BLOCKED_SUPERSEDED_TASK166_EFFECTIVE_BINDING")
    effective_task174_json = json.dumps(
        request.task174_result, sort_keys=True, separators=(",", ":")
    )
    if any(identity in effective_task174_json for identity in SUPERSEDED_EFFECTIVE_IDENTITIES):
        raise _Stage3Failure("BLOCKED_SUPERSEDED_STAGE2_IDENTITY_IN_EFFECTIVE_BINDING")
    return shell_authority, task174, replay


def _run_mesh_sequence(
    provider_factory: Callable[[], PropertyProvider], shell_authority: Any
) -> tuple[list[_MeshRun], list[ConvergenceComparison], int | None, int | None]:
    runs: list[_MeshRun] = []
    comparisons: list[ConvergenceComparison] = []
    candidate_index: int | None = None
    headroom_index: int | None = None
    search_summaries: list[dict[str, Any]] = []
    for subdivisions in REVIEWED_MESH_SEQUENCE:
        search_stats = _CellSearchStats()
        try:
            candidate_context = _CANDIDATE_RATING_CONTEXT.get()
            if candidate_context is None:
                run = _solve_outer_boundary(
                    subdivisions,
                    provider_factory(),
                    shell_authority,
                    search_stats,
                )
            else:
                run = _candidate_transient_outer_boundary(
                    subdivisions,
                    provider_factory(),
                    shell_authority,
                    search_stats,
                )
        except _Stage3Failure as exc:
            search_summaries.append(
                {
                    "subdivisions_per_interval": subdivisions,
                    "task172_local_evaluation_count": search_stats.task172_local_evaluation_count,
                    "task172_numerical_hole_count": search_stats.task172_numerical_hole_count,
                    "task172_numerical_hole_counts_by_code": dict(
                        search_stats.task172_numerical_hole_counts_by_code
                    ),
                }
            )
            extra: tuple[str, ...] = ()
            if _task173_capture_cell_root_diagnostics_enabled() and not any(
                item.startswith("task173_cell_search_stats_json=") for item in exc.diagnostics
            ):
                extra = _task173_cell_search_stats_diagnostics(search_stats)
            raise _Stage3Failure(
                exc.code,
                *exc.diagnostics,
                *extra,
                "task172_numerical_hole_count_by_mesh="
                + json.dumps(search_summaries, sort_keys=True, separators=(",", ":")),
                f"mesh_subdivisions={subdivisions}",
            ) from exc
        search_summaries.append(
            {
                "subdivisions_per_interval": subdivisions,
                "task172_local_evaluation_count": search_stats.task172_local_evaluation_count,
                "task172_numerical_hole_count": search_stats.task172_numerical_hole_count,
                "task172_numerical_hole_counts_by_code": dict(
                    search_stats.task172_numerical_hole_counts_by_code
                ),
            }
        )
        runs.append(run)
        if len(runs) > 1:
            comparison = _compare_meshes(runs[-2], runs[-1])
            comparisons.append(comparison)
        if candidate_index is None and len(comparisons) >= REQUIRED_CONSECUTIVE_PASSING_PAIRS:
            if all(
                item.overall_status == "PASS"
                for item in comparisons[-REQUIRED_CONSECUTIVE_PASSING_PAIRS:]
            ):
                candidate_index = len(runs) - 1
                if candidate_index >= len(REVIEWED_MESH_SEQUENCE) - 1:
                    raise _Stage3Failure("MESH_RESOURCE_EXHAUSTED", "candidate has no headroom")
                continue
        elif (
            candidate_index is not None
            and len(runs) - 1 == candidate_index + REQUIRED_LATER_HEADROOM_LEVELS
        ):
            headroom_comparison = comparisons[-1]
            if headroom_comparison.overall_status == "PASS":
                headroom_index = len(runs) - 1
                return runs, comparisons, candidate_index, headroom_index
            raise _Stage3Failure(
                "MESH_NOT_CONVERGED",
                "earliest two-pair candidate failed its required later headroom comparison",
                f"candidate_n={runs[candidate_index].subdivisions}",
                f"headroom_status={headroom_comparison.overall_status}",
            )
    raise _Stage3Failure(
        "MESH_RESOURCE_EXHAUSTED",
        "MESH_NOT_CONVERGED",
        f"maximum_subdivisions={MAX_SUBDIVISIONS_PER_INTERVAL}",
        f"latest_candidate={LATEST_ACCEPTABLE_CANDIDATE_SUBDIVISIONS}",
    )


def _build_success(
    request: Task173Request,
    request_hash: str,
    shell_authority: Any,
    task174: Any,
    replay: dict[str, Any],
    runs: list[_MeshRun],
    comparisons: list[ConvergenceComparison],
    candidate_index: int,
    headroom_index: int,
) -> Task173SuccessResult:
    accepted = runs[candidate_index]
    headroom = runs[headroom_index]
    replay_stats = _CellSearchStats()
    deterministic_replay = _solve_outer_boundary(
        accepted.subdivisions, CoolPropProvider(), shell_authority, replay_stats
    )
    same_face_ids = tuple(face.face_id for face in accepted.faces_tube) == tuple(
        face.face_id for face in deterministic_replay.faces_tube
    ) and tuple(face.face_id for face in accepted.faces_shell) == tuple(
        face.face_id for face in deterministic_replay.faces_shell
    )
    same_local_ids = (
        accepted.observables.local_task172_result_hashes
        == deterministic_replay.observables.local_task172_result_hashes
    )
    if (
        accepted.mesh_result_hash != deterministic_replay.mesh_result_hash
        or not same_face_ids
        or not same_local_ids
    ):
        raise _Stage3Failure("BLOCKED_TASK173_DETERMINISM_REPLAY_MISMATCH")
    if not _terminal_tolerance_pass(accepted):
        raise _Stage3Failure("BLOCKED_COUNTERCURRENT_TERMINAL_BOUNDARY_TOLERANCE")
    if accepted.observables.energy_balance_residual_w > max(
        ENERGY_ACCEPTANCE_FLOOR_W,
        accepted.observables.duty_roundoff_floor_w,
    ):
        raise _Stage3Failure("BLOCKED_WHOLE_EXCHANGER_ENERGY_BALANCE")
    mesh_identity = accepted.observables.mesh_level_identity
    projection = Task173SuccessResult(
        schema_version="task173.fixed-geometry-rating-result.v1",
        status="VALIDATED",
        case_revision_id=CASE_REVISION_ID,
        case_mode="RATING_FIXED_GEOMETRY",
        task171_topology_id=TOPOLOGY_ID,
        task171_result_hash=TASK171_RESULT_HASH,
        task171_mesh_identity="ec4a01bbfe81cd6b12ede63c6f4e4aa05372414868cee54a54fb7c98aaffd607",
        physical_ownership_hash=PHYSICAL_OWNERSHIP_HASH,
        task031_geometry_id=shell_authority.task031_geometry.geometry_id,
        task031_geometry_hash=shell_authority.task031_geometry.geometry_hash,
        task031_request_hash=shell_authority.task031_geometry.request_hash,
        task032_result_id=replay["task032_result_id"],
        task032_result_hash=replay["task032_result_hash"],
        task032_request_hash=replay["task032_request_hash"],
        task166_result_id=shell_authority.task166_result.result_id,
        task166_result_hash=shell_authority.task166_result.result_hash,
        task166_request_hash=shell_authority.task166_result.request_hash,
        task172_implementation_version=accepted.cells[
            0
        ].solution.task172_result.implementation_version,
        task174_result_id=task174.result_id,
        task174_result_hash=task174.result_hash,
        property_profile_id=PROFILE_ID,
        reconstruction_authority_id=LOCAL_STATE_RECONSTRUCTION_AUTHORITY_ID,
        reconstruction_authority_hash=LOCAL_STATE_RECONSTRUCTION_AUTHORITY_HASH,
        cell_root_solver_authority_id=CELL_ROOT_SOLVER_AUTHORITY_ID,
        cell_root_solver_authority_hash=CELL_ROOT_SOLVER_AUTHORITY_HASH,
        outer_solver_authority_id=OUTER_BOUNDARY_SOLVER_AUTHORITY_ID,
        outer_solver_authority_hash=OUTER_BOUNDARY_SOLVER_AUTHORITY_HASH,
        outer_low_endpoint_class="LOW_SIDE_DOMAIN_INFEASIBLE",
        outer_high_endpoint_class="VALID_TRAJECTORY",
        invalid_low_endpoint_used_as_physical_result=False,
        production_mesh_profile_authority_id=PRODUCTION_MESH_PROFILE_AUTHORITY_ID,
        production_mesh_identity=mesh_identity,
        accepted_subdivisions_per_interval=accepted.subdivisions,
        accepted_tube_cell_count=accepted.observables.tube_cell_count,
        accepted_shell_cell_count=accepted.observables.shell_cell_count,
        accepted_total_numerical_cell_count=accepted.observables.total_numerical_cell_count,
        accepted_wall_interface_count=accepted.observables.wall_interface_count,
        headroom_subdivisions_per_interval=headroom.subdivisions,
        total_duty_w=accepted.observables.total_duty_w,
        tube_outlet_temperature_k=accepted.observables.tube_outlet_temperature_k,
        shell_outlet_temperature_k=accepted.observables.shell_outlet_temperature_k,
        tube_outlet_pressure_pa=task174.tube_outlet_pressure_pa,
        shell_outlet_pressure_pa=task174.shell_outlet_pressure_pa,
        hot_energy_loss_w=accepted.observables.hot_energy_loss_w,
        cold_energy_gain_w=accepted.observables.cold_energy_gain_w,
        wall_duty_sum_w=accepted.observables.wall_duty_sum_w,
        energy_balance_residual_w=accepted.observables.energy_balance_residual_w,
        energy_balance_pass=True,
        terminal_boundary_residual_k=accepted.observables.terminal_boundary_residual_k,
        terminal_boundary_residual_j_kg=accepted.observables.terminal_boundary_residual_j_kg,
        shell_outlet_shooting_enthalpy_j_kg=accepted.shooting_enthalpy,
        outer_bisection_iterations=accepted.bisection_iterations,
        minimum_approach_temperature_k=accepted.observables.minimum_approach_temperature_k,
        wall_inner_min_k=accepted.observables.wall_inner_min_k,
        wall_inner_max_k=accepted.observables.wall_inner_max_k,
        wall_outer_min_k=accepted.observables.wall_outer_min_k,
        wall_outer_max_k=accepted.observables.wall_outer_max_k,
        inlet_and_outlet_face_states=(
            accepted.faces_tube[0],
            accepted.faces_tube[-1],
            accepted.faces_shell[0],
            accepted.faces_shell[-1],
        ),
        accepted_mesh_face_states=accepted.faces_tube + accepted.faces_shell,
        accepted_mesh_cells=tuple(cell.rated_cell for cell in accepted.cells),
        mesh_levels=tuple(run.observables for run in runs),
        convergence_comparisons=tuple(comparisons),
        duty_convergence_pass=True,
        wall_extrema_convergence_pass=True,
        consecutive_pair_rule_pass=True,
        headroom_rule_pass=True,
        precision_floor_status="RESOLVED_PASS",
        real_case_mesh_admissible=True,
        sizing_execution_status="NOT_APPLICABLE_CURRENT_REFERENCE_CASE",
        legacy_task163_diagnostic_status="NOT_APPLICABLE_TO_V07_VARIABLE_LOCAL_CONSTITUTIVE_MODEL",
        request_hash=request_hash,
        result_hash="pending",
        result_id="pending",
        provenance={
            "case_revision_id": CASE_REVISION_ID,
            "native_shell_flow_replay_status": "PASS",
            "native_shell_flow_bundle_hash": replay["bundle_canonical_hash"],
            "task174_result_hash": task174.result_hash,
            "task172_runtime_version": accepted.cells[
                0
            ].solution.task172_result.implementation_version,
            "outer_solver_authority_hash": OUTER_BOUNDARY_SOLVER_AUTHORITY_HASH,
            "local_reconstruction_authority_hash": LOCAL_STATE_RECONSTRUCTION_AUTHORITY_HASH,
            "local_state_reconstruction_authority_id": LOCAL_STATE_RECONSTRUCTION_AUTHORITY_ID,
            "zero_q_state_identity_portability_authority_id": (
                ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_ID
            ),
            "zero_q_state_identity_portability_authority_hash": (
                ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_HASH
            ),
            "cell_root_solver_authority_id": CELL_ROOT_SOLVER_AUTHORITY_ID,
            "cell_root_solver_authority_hash": CELL_ROOT_SOLVER_AUTHORITY_HASH,
            "endpoint_hole_low_side_classification_authority_id": (
                ENDPOINT_HOLE_LOW_SIDE_CLASSIFICATION_AUTHORITY_ID
            ),
            "endpoint_hole_low_side_classification_authority_hash": (
                ENDPOINT_HOLE_LOW_SIDE_CLASSIFICATION_AUTHORITY_HASH
            ),
            "task172_acceptance_policy_changed": "false",
            "task172_numerical_hole_count_by_mesh": json.dumps(
                {
                    str(run.subdivisions): run.observables.task172_numerical_hole_count
                    for run in runs
                },
                sort_keys=True,
                separators=(",", ":"),
            ),
            "same_input_same_result": "true",
            "same_face_state_identities": str(same_face_ids).lower(),
            "same_local_task172_identities": str(same_local_ids).lower(),
            "test_fixture_used_as_authority": "false",
        },
    )
    digest = recompute_task173_result_hash(projection)
    return projection.model_copy(
        update={
            "result_hash": digest,
            "result_id": f"urn:hxforge:task173:{digest}",
        }
    )


def validate_request(
    raw_request: Task173Request | dict[str, Any],
    provider: PropertyProvider | None = None,
) -> Task173Outcome:
    """Validate/replay the effective native inputs and solve the fixed-geometry case."""
    parsed: Task173Request | None = None
    request_hash: str | None = None
    try:
        if type(raw_request) is Task173Request:
            parsed = raw_request
        elif type(raw_request) is dict:
            encoded = json.dumps(raw_request, separators=(",", ":"), ensure_ascii=False)
            parsed = Task173Request.model_validate_json(encoded, strict=True)
        else:
            raise TypeError("expected exact Task173Request or raw dict")
        request_hash = recompute_task173_request_hash(parsed)
        shell_authority, task174, replay = _validate_reference_input(parsed)
        runs, comparisons, candidate_index, headroom_index = _run_mesh_sequence(
            (lambda: provider) if provider is not None else CoolPropProvider,
            shell_authority,
        )
        if candidate_index is None or headroom_index is None:
            raise _Stage3Failure("MESH_NOT_CONVERGED")
        return _build_success(
            parsed,
            request_hash,
            shell_authority,
            task174,
            replay,
            runs,
            comparisons,
            candidate_index,
            headroom_index,
        )
    except ValidationError as exc:
        return _blocked(
            "BLOCKED_TASK173_REQUEST_SCHEMA_INVALID",
            (str(exc),),
            request_hash,
        )
    except NativeReplayError as exc:
        return _blocked(
            "BLOCKED_NATIVE_SHELL_FLOW_REPLAY_MISMATCH",
            (str(exc),),
            request_hash,
        )
    except _Stage3Failure as exc:
        return _blocked(
            exc.code,
            tuple(exc.diagnostics),
            request_hash,
            failed_mesh=(
                next(
                    (
                        int(item.split("=", 1)[1])
                        for item in exc.diagnostics
                        if item.startswith("mesh_subdivisions=")
                    ),
                    None,
                )
            ),
        )
    except Exception as exc:
        return _blocked(
            "BLOCKED_TASK173_UNEXPECTED_RUNTIME_FAILURE",
            (type(exc).__name__, str(exc)),
            request_hash,
        )


def validate_candidate_rating(
    raw_request: CandidateRatingRequest | dict[str, Any],
    provider: PropertyProvider | None = None,
) -> CandidateRatingSuccessResult | Task173BlockedResult:
    """Run the full v0.7 Rating kernel for one R2-authorized native candidate."""
    request: CandidateRatingRequest | None = None
    request_hash: str | None = None
    context: _CandidateRatingContext | None = None
    token = None
    try:
        if type(raw_request) is CandidateRatingRequest:
            request = raw_request
        elif type(raw_request) is dict:
            encoded = json.dumps(raw_request, separators=(",", ":"), ensure_ascii=False)
            request = CandidateRatingRequest.model_validate_json(encoded, strict=True)
        else:
            raise TypeError("expected exact candidate Task173 request or raw dict")
        request_hash = candidate_rating_request_hash(request)
        context = _candidate_context(request)
        token = _CANDIDATE_RATING_CONTEXT.set(context)
        if provider is not None and type(provider) is not CoolPropProvider:
            raise _Stage3Failure("BLOCKED_PROPERTY_PROVIDER_IDENTITY_MISMATCH")
        active_provider = provider if provider is not None else CoolPropProvider()
        runs, comparisons, candidate_index, headroom_index = _run_mesh_sequence(
            lambda: active_provider, context.shell_authority
        )
        if candidate_index is None or headroom_index is None:
            raise _Stage3Failure("MESH_NOT_CONVERGED")
        accepted = runs[candidate_index]
        headroom = runs[headroom_index]
        replay_stats = _CellSearchStats()
        deterministic_replay = _candidate_transient_outer_boundary(
            accepted.subdivisions,
            active_provider,
            context.shell_authority,
            replay_stats,
        )
        same_face_ids = tuple(face.face_id for face in accepted.faces_tube) == tuple(
            face.face_id for face in deterministic_replay.faces_tube
        ) and tuple(face.face_id for face in accepted.faces_shell) == tuple(
            face.face_id for face in deterministic_replay.faces_shell
        )
        same_local_ids = (
            accepted.observables.local_task172_result_hashes
            == deterministic_replay.observables.local_task172_result_hashes
        )
        same_r2a_provenance = (
            accepted.transient_provider_enclosure_event_hashes
            == deterministic_replay.transient_provider_enclosure_event_hashes
            and accepted.outer_decision_certificate_hashes
            == deterministic_replay.outer_decision_certificate_hashes
            and accepted.outer_decision_certificate_projections
            == deterministic_replay.outer_decision_certificate_projections
            and accepted.outer_decision_action_sequence
            == deterministic_replay.outer_decision_action_sequence
        )
        if (
            accepted.mesh_result_hash != deterministic_replay.mesh_result_hash
            or not same_face_ids
            or not same_local_ids
            or not same_r2a_provenance
        ):
            raise _Stage3Failure("BLOCKED_TASK173_DETERMINISM_REPLAY_MISMATCH")
        if not _terminal_tolerance_pass(accepted):
            raise _Stage3Failure("BLOCKED_COUNTERCURRENT_TERMINAL_BOUNDARY_TOLERANCE")
        if accepted.observables.energy_balance_residual_w > max(
            ENERGY_ACCEPTANCE_FLOOR_W, accepted.observables.duty_roundoff_floor_w
        ):
            raise _Stage3Failure("BLOCKED_WHOLE_EXCHANGER_ENERGY_BALANCE")
        transient_event_hashes = tuple(
            event_hash
            for run in runs
            for event_hash in run.transient_provider_enclosure_event_hashes
        )
        outer_certificate_hashes = tuple(
            certificate_hash
            for run in runs
            for certificate_hash in run.outer_decision_certificate_hashes
        )
        outer_certificate_projection_sets = tuple(
            projection_set
            for run in runs
            for projection_set in run.outer_decision_certificate_projections
        )
        accepted_trajectory_projection = _candidate_accepted_trajectory_projection(
            accepted, context
        )
        mesh_ledger_projection: dict[str, Any] = {
            "schema_version": "task173.candidate-rating-mesh-ledger.v1",
            "candidate_id": request.candidate_id,
            "candidate_hash": request.candidate_hash,
            "mesh_levels": [run.observables.model_dump(mode="json") for run in runs],
            "convergence_comparisons": [item.model_dump(mode="json") for item in comparisons],
            "per_mesh_r2a_provenance": [
                {
                    "subdivisions_per_interval": run.subdivisions,
                    "transient_provider_enclosure_event_hashes": list(
                        run.transient_provider_enclosure_event_hashes
                    ),
                    "outer_decision_certificate_hashes": list(
                        run.outer_decision_certificate_hashes
                    ),
                    "outer_decision_action_sequence": list(run.outer_decision_action_sequence),
                    "accepted_trajectory_provider_enclosure_count": 0,
                }
                for run in runs
            ],
        }
        mesh_ledger_projection["mesh_ledger_hash"] = canonical_sha256(mesh_ledger_projection)
        provenance = tuple(
            sorted(
                (
                    ("authority_package_id", request.authority_package_id),
                    ("authority_package_hash", request.authority_package_hash),
                    ("candidate_id", request.candidate_id),
                    ("candidate_hash", request.candidate_hash),
                    ("candidate_space_hash", request.candidate_space_hash),
                    ("task020_configuration_hash", request.task020_configuration_hash),
                    ("task021_layout_hash", request.task021_layout_hash),
                    ("task022_geometry_hash", request.task022_geometry_hash),
                    ("task024_geometry_hash", request.task024_geometry_hash),
                    ("task025_result_hash", request.task025_result.result_hash),
                    ("task031_geometry_hash", request.task031_geometry.geometry_hash),
                    ("task166_result_hash", request.task166_result.result_hash),
                    ("task029_result_hash", request.task029_result.result_hash),
                    ("task171_result_hash", request.task171_result.result_hash or ""),
                    ("task174_result_hash", request.task174_result.result_hash),
                    ("task172_candidate_authority_hash", request.task172_candidate_authority_hash),
                    ("jmu_transfer_authority_hash", request.jmu_transfer_authority_hash),
                    (
                        "task174_project_transfer_authority_hash",
                        request.task174_project_transfer_authority_hash,
                    ),
                    (
                        "task174_bell_event_transfer_authority_hash",
                        request.task174_bell_event_transfer_authority_hash,
                    ),
                    (
                        "task174_pressure_transfer_authority_hash",
                        request.task174_pressure_transfer_authority_hash,
                    ),
                    ("accepted_mesh_result_hash", accepted.mesh_result_hash),
                    (
                        "reviewed_r2a_authority_id",
                        "V07-T173-CELL-ROOT-PROVIDER-QUANTIZATION-ENCLOSURE-R2A",
                    ),
                    (
                        "reviewed_r2a_authority_hash",
                        "25bb3c27ca0610e217f29581d28d86cbae560a868b35bd031276355603b4733e",
                    ),
                    ("transient_provider_enclosure_event_count", str(len(transient_event_hashes))),
                    (
                        "transient_provider_enclosure_event_hashes",
                        json.dumps(transient_event_hashes, separators=(",", ":")),
                    ),
                    (
                        "outer_decision_certificate_hashes",
                        json.dumps(outer_certificate_hashes, separators=(",", ":")),
                    ),
                    (
                        "outer_decision_certificate_projection_sets",
                        canonical_json_bytes(
                            {
                                "items": [
                                    json.loads(item) for item in outer_certificate_projection_sets
                                ]
                            }
                        ).decode("utf-8"),
                    ),
                    (
                        "accepted_trajectory_hash",
                        accepted_trajectory_projection["trajectory_hash"],
                    ),
                    (
                        "accepted_trajectory_projection",
                        canonical_json_bytes(accepted_trajectory_projection).decode("utf-8"),
                    ),
                    ("mesh_ledger_hash", mesh_ledger_projection["mesh_ledger_hash"]),
                    (
                        "mesh_ledger_projection",
                        canonical_json_bytes(mesh_ledger_projection).decode("utf-8"),
                    ),
                    ("face_id_replay", str(same_face_ids).lower()),
                    ("local_task172_hash_replay", str(same_local_ids).lower()),
                )
            )
        )
        result = CandidateRatingSuccessResult(
            status="VALIDATED",
            candidate_id=request.candidate_id,
            candidate_hash=request.candidate_hash,
            authority_package_id=request.authority_package_id,
            authority_package_hash=request.authority_package_hash,
            task171_result_hash=context.task171_result_hash,
            task171_topology_id=context.topology_id,
            task171_mesh_identity=context.mesh_identity,
            physical_ownership_hash=context.physical_ownership_hash,
            task025_result_hash=request.task025_result.result_hash,
            task166_result_hash=request.task166_result.result_hash,
            task029_result_hash=request.task029_result.result_hash,
            task174_result_hash=request.task174_result.result_hash,
            accepted_mesh_result_hash=accepted.mesh_result_hash,
            accepted_subdivisions_per_interval=accepted.subdivisions,
            headroom_subdivisions_per_interval=headroom.subdivisions,
            total_duty_w=accepted.observables.total_duty_w,
            tube_outlet_temperature_k=accepted.observables.tube_outlet_temperature_k,
            shell_outlet_temperature_k=accepted.observables.shell_outlet_temperature_k,
            tube_outlet_pressure_pa=request.task174_result.tube_outlet_pressure_pa,
            shell_outlet_pressure_pa=request.task174_result.shell_outlet_pressure_pa,
            wall_inner_min_k=accepted.observables.wall_inner_min_k,
            wall_inner_max_k=accepted.observables.wall_inner_max_k,
            wall_outer_min_k=accepted.observables.wall_outer_min_k,
            wall_outer_max_k=accepted.observables.wall_outer_max_k,
            minimum_approach_temperature_k=accepted.observables.minimum_approach_temperature_k,
            energy_balance_residual_w=accepted.observables.energy_balance_residual_w,
            terminal_boundary_residual_k=accepted.observables.terminal_boundary_residual_k,
            terminal_boundary_residual_j_kg=accepted.observables.terminal_boundary_residual_j_kg,
            mesh_levels=tuple(run.observables.model_dump(mode="json") for run in runs),
            convergence_comparisons=tuple(item.model_dump(mode="json") for item in comparisons),
            request_hash=request_hash,
            provenance=provenance,
            result_hash="pending",
            result_id="pending",
        )
        digest = candidate_rating_result_hash(result)
        result = result.model_copy(
            update={"result_hash": digest, "result_id": f"urn:hxforge:task173:{digest}"}
        )
        if candidate_rating_result_hash(result) != result.result_hash:
            raise _Stage3Failure("BLOCKED_CANDIDATE_RATING_RESULT_IDENTITY_REPLAY")
        return result
    except ValidationError as exc:
        return _blocked(
            "BLOCKED_TASK173_CANDIDATE_REQUEST_SCHEMA_INVALID", (str(exc),), request_hash
        )
    except _Stage3Failure as exc:
        diag = tuple(exc.diagnostics)
        if _task173_capture_cell_root_diagnostics_enabled():
            diag = tuple(
                item
                for item in diag
                if not item.startswith("task172_numerical_hole_count_by_mesh=")
            )
        return _blocked(
            exc.code,
            diag,
            request_hash,
            failed_mesh=next(
                (
                    int(item.split("=", 1)[1])
                    for item in exc.diagnostics
                    if item.startswith("mesh_subdivisions=")
                ),
                None,
            ),
        )
    except Exception as exc:
        return _blocked(
            "BLOCKED_TASK173_CANDIDATE_UNEXPECTED_RUNTIME_FAILURE",
            (type(exc).__name__, str(exc)),
            request_hash,
        )
    finally:
        if token is not None:
            _CANDIDATE_RATING_CONTEXT.reset(token)


__all__ = [
    "CELL_ROOT_SOLVER_AUTHORITY",
    "CELL_ROOT_SOLVER_AUTHORITY_HASH",
    "ENDPOINT_HOLE_LOW_SIDE_CLASSIFICATION_AUTHORITY",
    "ENDPOINT_HOLE_LOW_SIDE_CLASSIFICATION_AUTHORITY_HASH",
    "LOCAL_STATE_RECONSTRUCTION_AUTHORITY",
    "LOCAL_STATE_RECONSTRUCTION_AUTHORITY_HASH",
    "ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY",
    "ZERO_Q_STATE_IDENTITY_PORTABILITY_AUTHORITY_HASH",
    "OUTER_BOUNDARY_SOLVER_AUTHORITY",
    "OUTER_BOUNDARY_SOLVER_AUTHORITY_HASH",
    "recompute_task173_request_hash",
    "recompute_task173_result_hash",
    "validate_candidate_rating",
    "validate_request",
]
