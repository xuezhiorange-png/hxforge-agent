"""Full-path hydraulic verification for V09-02 fixed geometry (Task174 candidate path)."""

# ruff: noqa: E501

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from hexagent.exchangers.shell_tube.bell_delaware.models import Task166Result
from hexagent.exchangers.shell_tube.manufacturable_candidates.models import CandidateSpec
from hexagent.exchangers.shell_tube.task173_integrated_sizing.candidate_materialization import (
    materialize_candidate_task171,
)
from hexagent.exchangers.shell_tube.task173_integrated_sizing.service import (
    _candidate_request_for_task174,
)
from hexagent.exchangers.shell_tube.task174_hydraulic_orchestration import (
    Task174NativeOutputs,
    Task174SuccessResult,
)
from hexagent.exchangers.shell_tube.task174_hydraulic_orchestration.service import (
    validate_candidate_request as validate_task174_candidate,
)
from hexagent.exchangers.shell_tube.tube_side_pressure_drop_composition.enums import (
    CompletenessStatus,
)
from hexagent.exchangers.shell_tube.tube_side_pressure_drop_composition.models import (
    Task029SuccessResult,
)
from hexagent.properties.base import FluidIdentifier, PropertyProvider, ReferenceStatePolicy
from prototypes.v08_general_user_case.user_design_case import NormalizedUserDesignCase
from prototypes.v09_thermal_rating.official_full_path_hydraulic_closure_v1 import (
    OfficialHydraulicClosure,
    compute_official_full_path_hydraulics,
)

PressureDomainStatus = Literal["PASS", "BLOCKED", "NOT_RUN"]


@dataclass(frozen=True)
class FixedHydraulicVerification:
    task174_status: Literal["SUCCESS", "BLOCKED", "NOT_RUN"]
    task174_blockers: tuple[str, ...]
    task174_experimental_pass: bool
    tube_modeled_dp_pa: str | None
    shell_total_dp_pa: str | None
    tube_inlet_pressure_pa: str
    tube_outlet_pressure_pa: str | None
    shell_inlet_pressure_pa: str
    shell_outlet_pressure_pa: str | None
    tube_single_phase: bool
    shell_single_phase: bool
    formal_engineering_pressure_domain_pass: bool
    engineering_hydraulic_closure_pass: bool
    pressure_property_domain_pass: bool
    hydraulic_full_path_pass: bool
    official_closure: OfficialHydraulicClosure | None = None


def _reference_state(provider: PropertyProvider) -> ReferenceStatePolicy:
    ref = getattr(provider, "reference_state_policy", ReferenceStatePolicy.DEF)
    if isinstance(ref, ReferenceStatePolicy):
        return ref
    return ReferenceStatePolicy.DEF


def _is_liquid_water(provider: PropertyProvider, t_k: float, p_pa: float) -> bool:
    try:
        state = provider.state_tp(FluidIdentifier(name="Water"), t_k, p_pa)
        phase = getattr(state, "phase", "")
        phase_s = str(phase).lower()
        return phase_s in {"liquid", "liquidphase", "liquid_phase"} or "liquid" in phase_s
    except Exception:
        return False


def verify_fixed_path_hydraulics(
    *,
    bundle: Any,
    candidate: CandidateSpec,
    normalized: NormalizedUserDesignCase,
    provider: PropertyProvider,
    kernel_tube_outlet_t_k: str | None,
    kernel_shell_outlet_t_k: str | None,
    iec_id: str | None = None,
    admitted_transitional: dict[str, Any] | None = None,
) -> FixedHydraulicVerification:
    """Run Task174 on candidate-native outputs when topology can be materialized."""
    t029 = bundle.task029_result
    t166 = bundle.task166_result
    tube_dp = None
    shell_dp = None
    if isinstance(t029, Task029SuccessResult):
        tube_dp = str(t029.modeled_total_tube_side_pressure_drop_pa)
    if isinstance(t166, Task166Result):
        shell_dp = str(t166.total_shell_pressure_drop)

    p_t_in = float(normalized.tube_side.inlet_pressure_pa)
    p_s_in = float(normalized.shell_side.inlet_pressure_pa)
    p_t_out = p_s_out = None
    if tube_dp is not None:
        p_t_out = p_t_in - float(tube_dp)
    if shell_dp is not None:
        p_s_out = p_s_in - float(shell_dp)

    t_tube_out = float(kernel_tube_outlet_t_k) if kernel_tube_outlet_t_k else None
    t_shell_out = float(kernel_shell_outlet_t_k) if kernel_shell_outlet_t_k else None
    tube_liq = (
        _is_liquid_water(provider, t_tube_out, p_t_out)
        if t_tube_out is not None and p_t_out is not None
        else False
    )
    shell_liq = (
        _is_liquid_water(provider, t_shell_out, p_s_out)
        if t_shell_out is not None and p_s_out is not None
        else False
    )

    task174_status: Literal["SUCCESS", "BLOCKED", "NOT_RUN"] = "NOT_RUN"
    blockers: tuple[str, ...] = ()
    try:
        topology = materialize_candidate_task171(
            candidate=candidate,
            configuration=bundle.task020_configuration,
            layout=bundle.task021_layout,
            bundle_geometry=bundle.task022_geometry,
            baffle_geometry=bundle.task024_geometry,
            task025_result=bundle.task025_result,
            task024_request=bundle.task024_request,
            task025_request=bundle.task025_request,
        )
        req = _candidate_request_for_task174(candidate, bundle, topology)
        outcome = validate_task174_candidate(
            req,
            Task174NativeOutputs(task029=t029, task034=None, task166=t166),
        )
        if isinstance(outcome, Task174SuccessResult):
            task174_status = "SUCCESS"
        else:
            task174_status = "BLOCKED"
            blockers = tuple(getattr(b, "code", str(b)) for b in getattr(outcome, "blockers", ()))
    except Exception as exc:
        task174_status = "BLOCKED"
        blockers = (f"TASK174_MATERIALIZATION:{type(exc).__name__}",)

    task174_experimental = task174_status == "SUCCESS"

    def _tube_hydraulic_modeled(t029_in: Any) -> bool:
        if not isinstance(t029_in, Task029SuccessResult):
            return False
        ledger = t029_in.completeness_ledger
        return (
            ledger.completeness_status
            == CompletenessStatus.COMPLETE_WITHIN_EXPLICIT_MODELED_BOUNDARY
            and bool(t029_in.task028_result_hash)
            and len(ledger.ordered_member_evidence) >= ledger.expected_member_count
        )

    def _shell_hydraulic_decomposed(t166_in: Any) -> bool:
        if not isinstance(t166_in, Task166Result):
            return False
        try:
            parts = (
                float(t166_in.central_crossflow_contribution),
                float(t166_in.window_contribution),
                float(t166_in.entrance_zone_contribution),
                float(t166_in.exit_zone_contribution),
                float(t166_in.total_shell_pressure_drop),
            )
        except (TypeError, ValueError):
            return False
        return all(p > 0 for p in parts)

    engineering_hydraulic_closure = _tube_hydraulic_modeled(t029) and _shell_hydraulic_decomposed(
        t166
    )
    official_closure = _official_closure(
        iec_id=iec_id,
        bundle=bundle,
        candidate=candidate,
        normalized=normalized,
        provider=provider,
        tube_dp=tube_dp,
        shell_dp=shell_dp,
        t166=t166,
        admitted_transitional=admitted_transitional,
        kernel_tube_outlet_t_k=kernel_tube_outlet_t_k,
        kernel_shell_outlet_t_k=kernel_shell_outlet_t_k,
    )
    closure_pass = official_closure is not None and official_closure.full_path_pass
    formal_pressure = (
        engineering_hydraulic_closure
        and p_t_out is not None
        and p_s_out is not None
        and p_t_out > 0.0
        and p_s_out > 0.0
        and tube_liq
        and shell_liq
    )

    return FixedHydraulicVerification(
        task174_status=task174_status,
        task174_blockers=blockers,
        task174_experimental_pass=task174_experimental,
        tube_modeled_dp_pa=tube_dp,
        shell_total_dp_pa=shell_dp,
        tube_inlet_pressure_pa=format(Decimal(str(p_t_in)), "f"),
        tube_outlet_pressure_pa=format(Decimal(str(p_t_out)), "f") if p_t_out is not None else None,
        shell_inlet_pressure_pa=format(Decimal(str(p_s_in)), "f"),
        shell_outlet_pressure_pa=format(Decimal(str(p_s_out)), "f")
        if p_s_out is not None
        else None,
        tube_single_phase=tube_liq,
        shell_single_phase=shell_liq,
        formal_engineering_pressure_domain_pass=formal_pressure,
        engineering_hydraulic_closure_pass=engineering_hydraulic_closure,
        pressure_property_domain_pass=formal_pressure or closure_pass,
        hydraulic_full_path_pass=engineering_hydraulic_closure or closure_pass,
        official_closure=official_closure,
    )


def _official_closure(
    *,
    iec_id: str | None,
    bundle: Any,
    candidate: CandidateSpec,
    normalized: NormalizedUserDesignCase,
    provider: PropertyProvider,
    tube_dp: str | None,
    shell_dp: str | None,
    t166: Any,
    admitted_transitional: dict[str, Any] | None,
    kernel_tube_outlet_t_k: str | None,
    kernel_shell_outlet_t_k: str | None,
) -> OfficialHydraulicClosure | None:
    if iec_id is None:
        return None
    t026 = getattr(bundle, "task026_result", None)
    velocity = getattr(t026, "bulk_velocity_m_s", None)
    if velocity is None:
        return None
    friction = entrance = None
    if admitted_transitional is not None:
        friction = Decimal(str(admitted_transitional["dp_friction_pa"]))
        entrance = Decimal(str(admitted_transitional["dp_local_pa"]))
    modeled = Decimal(tube_dp) if tube_dp is not None and friction is None else None
    shell_internals = Decimal(shell_dp) if shell_dp is not None else None
    entrance_zone = exit_zone = None
    if isinstance(t166, Task166Result):
        entrance_zone = t166.entrance_zone_contribution
        exit_zone = t166.exit_zone_contribution
    tube_out_t = Decimal(kernel_tube_outlet_t_k) if kernel_tube_outlet_t_k else None
    shell_out_t = Decimal(kernel_shell_outlet_t_k) if kernel_shell_outlet_t_k else None
    return compute_official_full_path_hydraulics(
        iec_id=iec_id,
        provider=provider,
        tube_inlet_temperature_k=Decimal(str(normalized.tube_side.inlet_temperature_k)),
        tube_inlet_pressure_pa=Decimal(str(normalized.tube_side.inlet_pressure_pa)),
        shell_inlet_temperature_k=Decimal(str(normalized.shell_side.inlet_temperature_k)),
        shell_inlet_pressure_pa=Decimal(str(normalized.shell_side.inlet_pressure_pa)),
        tube_mass_flow_kg_s=Decimal(str(normalized.tube_side.mass_flow_kg_s)),
        shell_mass_flow_kg_s=Decimal(str(normalized.shell_side.mass_flow_kg_s)),
        tube_pass_count=int(candidate.tube_pass_count),
        tube_velocity_m_s=Decimal(str(velocity)),
        tube_friction_dp_pa=friction,
        tube_entrance_dp_pa=entrance,
        tube_modeled_internals_dp_pa=modeled,
        shell_internals_dp_pa=shell_internals,
        shell_entrance_zone_dp_pa=entrance_zone,
        shell_exit_zone_dp_pa=exit_zone,
        tube_outlet_temperature_k=tube_out_t,
        shell_outlet_temperature_k=shell_out_t,
    )


__all__ = ("FixedHydraulicVerification", "verify_fixed_path_hydraulics")
