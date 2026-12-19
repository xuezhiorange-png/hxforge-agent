"""V09 engineering thermal rating kernel — Fakheri LMTD-F (not Task172/173)."""

# ruff: noqa: E501

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from hexagent.exchangers.shell_tube.bell_delaware.models import (
    ApplicabilityStatus,
    Task166BlockedResult,
    Task166Result,
)
from hexagent.exchangers.shell_tube.lmtd_correction.fakheri_v09 import (
    FAKHERI_V09_FORMULA_VERSION,
    fakheri_v09_correction_factor,
    p_max_even_multipass,
    pr_from_outlet_temperatures,
)
from hexagent.exchangers.shell_tube.lmtd_correction.v09_thermal_outlet_feasibility import (
    v09_bisection_outlet_infeasible,
)
from hexagent.exchangers.shell_tube.overall_heat_transfer_resistance.engineering import (
    compute_outer_to_inner_area_ratio,
)
from hexagent.exchangers.shell_tube.overall_heat_transfer_resistance.models import (
    Task037SuccessResult,
)
from hexagent.exchangers.shell_tube.tube_layout.models import TubeLayout
from hexagent.exchangers.shell_tube.tube_side import Task025ValidResult
from hexagent.exchangers.shell_tube.tube_side_thermal.result import (
    TubeSideBlockedResult,
    TubeSideThermalResult,
)
from hexagent.properties.base import FluidIdentifier, PropertyProvider, ReferenceStatePolicy
from prototypes.v08_general_user_case.user_design_case import NormalizedUserDesignCase
from prototypes.v08_thermal_rating.axial_rating_engine_v1 import CandidateRatingBindings
from prototypes.v08_thermal_rating.v08_kernel_rating_acceptance_v1 import (
    CONTRACT_ID,
    MAX_ITERATIONS_BUDGET,
    convergence_pass,
    kernel_contract_pass,
)
from prototypes.v08_thermal_rating.v08_task037_evaluate_binding_v08 import (
    evaluate_binding_task037,
)
from prototypes.v08_thermal_rating.v08_task037_experimental_authority_v08 import FoulingScenario

KERNEL_AUTHORITY_ID = "V09-INDEPENDENT-ENGINEERING-RATING-KERNEL-FAKHERI-V1"
FLOW_ARRANGEMENT = "SINGLE_SHELL_PASS_FAKHERI_LMTD_F_V09"

KernelStatus = Literal["RATING_SUCCESS", "RATING_BLOCKED", "NOT_APPLICABLE"]


@dataclass(frozen=True)
class ThermalResistanceBreakdown:
    r_tube_convection_m2_k_w: str
    r_shell_convection_m2_k_w: str
    r_wall_m2_k_w: str
    r_fouling_inside_m2_k_w: str
    r_fouling_outside_m2_k_w: str
    u_clean_outer_w_m2_k: str
    u_fouled_outer_w_m2_k: str
    ua_clean_w_per_k: str
    ua_fouled_w_per_k: str
    fouling_scenario: str
    fouling_authority: str
    area_outer_m2: str
    area_inner_m2: str


@dataclass(frozen=True)
class KernelThermalRatingResult:
    authority_id: str
    contract_id: str
    status: KernelStatus
    blocked_code: str | None
    converged: bool
    iterations: int
    wall_time_s: float
    q_w: str | None
    q_target_w: str
    duty_meets_target: bool
    ntu: str | None
    effectiveness: str | None
    lmtd_k: str | None
    f_correction_factor: str | None
    approach_temperature_k: str | None
    resistance: ThermalResistanceBreakdown | None
    tube_htc_w_m2_k: str | None
    shell_htc_w_m2_k: str | None
    ua_w_per_k: str | None
    tube_inlet_t_k: str
    tube_outlet_t_k: str | None
    shell_inlet_t_k: str
    shell_outlet_t_k: str | None
    tube_inlet_h_j_kg: str
    tube_outlet_h_j_kg: str | None
    shell_inlet_h_j_kg: str
    shell_outlet_h_j_kg: str | None
    energy_balance_q_tube_w: str | None
    energy_balance_q_shell_w: str | None
    energy_balance_residual_w: str | None
    energy_balance_pass: bool
    property_iteration_residual_w: str | None
    correlation_applicability: str
    model_notes: tuple[str, ...]
    provenance: dict[str, str]


def _reference_state(provider: PropertyProvider) -> ReferenceStatePolicy:
    ref = getattr(provider, "reference_state_policy", ReferenceStatePolicy.DEF)
    if isinstance(ref, ReferenceStatePolicy):
        return ref
    return ReferenceStatePolicy.DEF


def _state_h(provider: PropertyProvider, h: float, p_pa: float) -> Any:
    return provider.state_ph(
        FluidIdentifier(name="Water"),
        p_pa,
        h,
        reference_state=_reference_state(provider),
    )


def _state_t(provider: PropertyProvider, t_k: float, p_pa: float) -> Any:
    return provider.state_tp(FluidIdentifier(name="Water"), t_k, p_pa)


def _lmtd_k(t_hi: Decimal, t_ho: Decimal, t_ci: Decimal, t_co: Decimal) -> Decimal | None:
    d1 = t_hi - t_co
    d2 = t_ho - t_ci
    if d1 <= 0 or d2 <= 0:
        return None
    if abs(d1 - d2) < Decimal("1e-12"):
        return d1
    return (d1 - d2) / Decimal(str(math.log(float(d1 / d2))))


def _compute_resistance_network(
    *,
    t025: Task025ValidResult,
    tube_outer_diameter_m: Decimal,
    t037: Task037SuccessResult,
    t166: Task166Result,
    t026: TubeSideThermalResult,
    fouling_scenario: FoulingScenario,
) -> tuple[Decimal, Decimal, Decimal, ThermalResistanceBreakdown]:
    h_o = t166.corrected_shell_side_heat_transfer_coefficient
    h_i = t026.tube_side_heat_transfer_coefficient_w_m2_k
    a_i = Decimal(t025.internal_heat_transfer_surface_area_m2)
    ratio = compute_outer_to_inner_area_ratio(
        Decimal(t025.hydraulic_diameter_m),
        tube_outer_diameter_m,
    )
    a_o = a_i * ratio
    r_wall_o = t037.wall_resistance_outer_surface_m2_k_w
    r_fi = t037.inside_fouling_authority.fouling_resistance_m2_k_w * ratio
    r_fo = t037.outside_fouling_authority.fouling_resistance_m2_k_w
    r_i = ratio / h_i
    r_o = Decimal(1) / h_o
    r_clean = r_i + r_wall_o + r_o
    r_fouled = r_clean + r_fi + r_fo
    u_clean = Decimal(0) if r_clean <= 0 else Decimal(1) / r_clean
    u_fouled = Decimal(0) if r_fouled <= 0 else Decimal(1) / r_fouled
    u_actual = u_clean if fouling_scenario == "CLEAN" else u_fouled
    ua_clean = u_clean * a_o
    ua_fouled = u_fouled * a_o
    br = ThermalResistanceBreakdown(
        r_tube_convection_m2_k_w=format(r_i, "f"),
        r_shell_convection_m2_k_w=format(r_o, "f"),
        r_wall_m2_k_w=format(r_wall_o, "f"),
        r_fouling_inside_m2_k_w=format(r_fi, "f"),
        r_fouling_outside_m2_k_w=format(r_fo, "f"),
        u_clean_outer_w_m2_k=format(u_clean, "f"),
        u_fouled_outer_w_m2_k=format(u_fouled, "f"),
        ua_clean_w_per_k=format(ua_clean, "f"),
        ua_fouled_w_per_k=format(ua_fouled, "f"),
        fouling_scenario=fouling_scenario,
        fouling_authority=t037.result_hash,
        area_outer_m2=format(a_o, "f"),
        area_inner_m2=format(a_i, "f"),
    )
    return u_actual, a_o, u_actual * a_o, br


def _resistance_network(
    bindings: CandidateRatingBindings,
    t037: Task037SuccessResult,
    t166: Task166Result,
    t026: TubeSideThermalResult,
    *,
    fouling_scenario: FoulingScenario,
) -> tuple[Decimal, Decimal, Decimal, ThermalResistanceBreakdown]:
    return _compute_resistance_network(
        t025=bindings.bundle.bundle.task025_result,
        tube_outer_diameter_m=Decimal(bindings.bundle.candidate.tube_outer_diameter_m),
        t037=t037,
        t166=t166,
        t026=t026,
        fouling_scenario=fouling_scenario,
    )


@dataclass(frozen=True)
class EngineeringThermalRatingInputs:
    """Shared V09 thermal kernel inputs (fixed layout or candidate bundle)."""

    normalized: NormalizedUserDesignCase
    t025: Task025ValidResult
    t026: TubeSideThermalResult
    t166: Task166Result
    t037: Task037SuccessResult
    tube_outer_diameter_m: Decimal
    tube_pass_count: int
    shell_pass_count: int
    geometry_identity: str
    fouling_scenario: FoulingScenario


@dataclass(frozen=True)
class FixedGeometryThermalBindings:
    """Minimal producer outputs for V09 fixed-geometry rating (no Task174 bundle)."""

    layout: TubeLayout
    task025: Task025ValidResult
    task026: TubeSideThermalResult
    task166: Task166Result
    task037: Task037SuccessResult
    tube_outer_diameter_m: Decimal
    tube_pass_count: int
    geometry_identity: str


def rate_fixed_geometry_engineering_kernel_v09(
    bindings: FixedGeometryThermalBindings,
    normalized: NormalizedUserDesignCase,
    *,
    provider: PropertyProvider,
    fouling_scenario: FoulingScenario = "CLEAN",
) -> KernelThermalRatingResult:
    """V09 kernel on fixed producer outputs using the shared thermal core."""
    shell_pass = int(
        getattr(normalized, "shell_pass_count", 1) or 1  # type: ignore[attr-defined]
    )
    inputs = EngineeringThermalRatingInputs(
        normalized=normalized,
        t025=bindings.task025,
        t026=bindings.task026,
        t166=bindings.task166,
        t037=bindings.task037,
        tube_outer_diameter_m=bindings.tube_outer_diameter_m,
        tube_pass_count=bindings.tube_pass_count,
        shell_pass_count=shell_pass,
        geometry_identity=bindings.geometry_identity,
        fouling_scenario=fouling_scenario,
    )
    result = _rate_engineering_thermal_core(inputs, provider=provider)
    prov = dict(result.provenance)
    prov["fixed_geometry_identity"] = bindings.geometry_identity
    prov["rating_binding_mode"] = "ENGINEERING_THERMAL_RATING_INPUTS"
    return KernelThermalRatingResult(**{**result.__dict__, "provenance": prov})


def _rate_engineering_thermal_core(
    inputs: EngineeringThermalRatingInputs,
    *,
    provider: PropertyProvider,
) -> KernelThermalRatingResult:
    """Scalar-Q LMTD–F loop shared by fixed-geometry and candidate bindings."""
    t0 = time.perf_counter()
    normalized = inputs.normalized
    target = normalized.target_duty_w
    t166 = inputs.t166
    t026 = inputs.t026
    t037 = inputs.t037
    notes: tuple[str, ...] = (FLOW_ARRANGEMENT, "NOT_TASK173_RATING")

    if t166.applicability is None or t166.applicability.status != ApplicabilityStatus.APPLICABLE:
        return _blocked(
            "CORRELATION_NOT_APPLICABLE",
            target,
            normalized,
            notes=(f"task166:{t166.applicability}",),
            elapsed=time.perf_counter() - t0,
        )
    if isinstance(t026, TubeSideBlockedResult):
        return _blocked(
            "CORRELATION_NOT_APPLICABLE",
            target,
            normalized,
            notes=("task026_blocked",),
            elapsed=time.perf_counter() - t0,
        )

    _, _, ua0, resistance = _compute_resistance_network(
        t025=inputs.t025,
        tube_outer_diameter_m=inputs.tube_outer_diameter_m,
        t037=t037,
        t166=t166,
        t026=t026,
        fouling_scenario=inputs.fouling_scenario,
    )
    if ua0 <= 0:
        return _blocked(
            "UA_NON_POSITIVE",
            target,
            normalized,
            notes=notes,
            elapsed=time.perf_counter() - t0,
        )

    p_t = float(normalized.tube_side.inlet_pressure_pa)
    p_s = float(normalized.shell_side.inlet_pressure_pa)
    mdot_t = float(normalized.tube_side.mass_flow_kg_s)
    mdot_s = float(normalized.shell_side.mass_flow_kg_s)

    st_in = _state_t(provider, float(normalized.tube_side.inlet_temperature_k), p_t)
    ss_in = _state_t(provider, float(normalized.shell_side.inlet_temperature_k), p_s)
    h_ti = float(st_in.enthalpy_j_kg)
    h_si = float(ss_in.enthalpy_j_kg)
    t_ti = float(st_in.temperature_k)
    t_si = float(ss_in.temperature_k)
    if t_ti == t_si:
        return _blocked(
            "NO_THERMODYNAMIC_DRIVING_FORCE",
            target,
            normalized,
            notes=notes + ("equal_inlet_temperatures",),
            elapsed=time.perf_counter() - t0,
        )
    tube_is_hot = t_ti > t_si

    n_pass = inputs.tube_pass_count
    shell_pass = inputs.shell_pass_count
    if shell_pass != 1:
        return _blocked(
            "MODEL_BLOCKED_MULTI_SHELL",
            target,
            normalized,
            notes=notes + (f"shell_pass={shell_pass}",),
            elapsed=time.perf_counter() - t0,
        )
    if n_pass > 1 and n_pass % 2 != 0:
        return _blocked(
            "MODEL_BLOCKED_ODD_TUBE_PASSES",
            target,
            normalized,
            notes=notes + (f"tube_pass={n_pass}",),
            elapsed=time.perf_counter() - t0,
        )

    notes = notes + (FAKHERI_V09_FORMULA_VERSION,)
    if tube_is_hot:
        t_hi, t_ci = t_ti, t_si
        mdot_hot, mdot_cold = mdot_t, mdot_s
        p_hot, p_cold = p_t, p_s
    else:
        t_hi, t_ci = t_si, t_ti
        mdot_hot, mdot_cold = mdot_s, mdot_t
        p_hot, p_cold = p_s, p_t
    cp_hi = float(_state_t(provider, t_hi, p_hot).cp_j_kg_k)
    cp_ci = float(_state_t(provider, t_ci, p_cold).cp_j_kg_k)
    q_lo = 0.0
    q_hi = min(mdot_hot * cp_hi * (t_hi - t_ci), mdot_cold * cp_ci * (t_hi - t_ci)) * 0.999
    q = (q_lo + q_hi) / 2.0
    q_model = q
    t_to = t_ti
    t_so = t_si
    h_to = h_ti
    h_so = h_si
    converged = False
    iterations = 0
    eff = Decimal(0)
    ntu = Decimal(0)
    lmtd: Decimal | None = None
    f_fac = Decimal(1)
    f_status = "UNITY_COUNTERFLOW_1S1P"
    p_iter: float | None = None
    r_iter: float | None = None
    pmax_iter: float | None = None

    for _iterations in range(1, MAX_ITERATIONS_BUDGET + 1):
        iterations = _iterations
        q = (q_lo + q_hi) / 2.0
        if tube_is_hot:
            h_to = h_ti - q / mdot_t
            h_so = h_si + q / mdot_s
        else:
            h_to = h_ti + q / mdot_t
            h_so = h_si - q / mdot_s
        try:
            st_o = _state_h(provider, h_to, p_t)
            ss_o = _state_h(provider, h_so, p_s)
        except Exception as exc:
            q_hi = q
            if _iterations == MAX_ITERATIONS_BUDGET:
                return _blocked(
                    "PROPERTY_STATE_OUT_OF_RANGE",
                    target,
                    normalized,
                    notes=tuple(notes) + (type(exc).__name__,),
                    elapsed=time.perf_counter() - t0,
                )
            continue
        t_to = float(st_o.temperature_k)
        t_so = float(ss_o.temperature_k)
        t_hi_out, t_co_out = (t_to, t_so) if tube_is_hot else (t_so, t_to)
        t_hi_in, t_ci_in = (t_ti, t_si) if tube_is_hot else (t_si, t_ti)
        feas = v09_bisection_outlet_infeasible(
            t_hot_in_k=t_hi_in,
            t_hot_out_k=t_hi_out,
            t_cold_in_k=t_ci_in,
            t_cold_out_k=t_co_out,
            tube_pass_count=n_pass,
            shell_pass_count=shell_pass,
        )
        if feas.blocked:
            q_hi = q
            if _iterations >= MAX_ITERATIONS_BUDGET - 1:
                return _blocked(
                    feas.status,
                    target,
                    normalized,
                    notes=notes + (f"f_block:{feas.f_status or ''}",),
                    elapsed=time.perf_counter() - t0,
                    partial_q=q,
                    t_to=t_to,
                    t_so=t_so,
                    h_to=h_to,
                    h_so=h_so,
                )
            continue
        p_iter, r_iter = pr_from_outlet_temperatures(t_hi_in, t_hi_out, t_ci_in, t_co_out)
        pmax_iter = p_max_even_multipass(r_iter) if r_iter is not None else None
        f_res = fakheri_v09_correction_factor(
            t_hot_in_k=t_hi_in,
            t_hot_out_k=t_hi_out,
            t_cold_in_k=t_ci_in,
            t_cold_out_k=t_co_out,
            shell_pass_count=shell_pass,
            tube_pass_count=n_pass,
        )
        f_status = f_res.status
        if f_res.f_factor is None:
            q_hi = q
            continue
        f_fac = Decimal(str(f_res.f_factor))
        lmtd = _lmtd_k(
            Decimal(str(t_hi_in)),
            Decimal(str(t_hi_out)),
            Decimal(str(t_ci_in)),
            Decimal(str(t_co_out)),
        )
        if lmtd is None or lmtd <= 0:
            q_hi = q
            continue
        q_model = float(ua0 * f_fac * lmtd)
        c_hot = mdot_hot * float(_state_t(provider, (t_hi_in + t_hi_out) / 2, p_hot).cp_j_kg_k)
        c_cold = mdot_cold * float(_state_t(provider, (t_ci_in + t_co_out) / 2, p_cold).cp_j_kg_k)
        c_min = min(c_hot, c_cold)
        c_min_d = Decimal(str(c_min))
        ntu = ua0 / c_min_d if c_min_d > 0 else Decimal(0)
        q_max = float(c_min_d) * (t_hi - t_ci)
        eff = Decimal(str(q / q_max)) if q_max > 0 else Decimal(0)
        res_q = Decimal(str(abs(q_model - q)))
        e_res_iter = abs(mdot_t * (h_ti - h_to) - mdot_s * (h_so - h_si))
        if res_q <= Decimal("0.01") and convergence_pass(
            q_residual_w=res_q,
            q_mag_w=Decimal(str(max(q, 1.0))),
            energy_residual_w=Decimal(str(e_res_iter)),
            energy_mag_w=Decimal(str(max(q, 1.0))),
        ):
            converged = True
            break
        if q_model > q:
            q_lo = q
        else:
            q_hi = q

    q_tube = mdot_t * (h_ti - h_to)
    q_shell = mdot_s * (h_so - h_si)
    e_res = abs(q_tube - q_shell)
    e_pass = e_res <= max(10.0, 1e-4 * max(q, 1.0))
    approach = min(t_to - t_so, t_ti - t_si) if tube_is_hot else min(t_so - t_to, t_si - t_ti)
    duty_ok = Decimal(str(q)) >= target
    contract = kernel_contract_pass(
        converged=converged,
        energy_balance_pass=e_pass,
        temperature_cross=False,
        iterations=iterations,
    )
    thermal_residual = abs(q_model - q) if converged else None
    computation_valid = contract == "PASS"
    status: KernelStatus = "RATING_SUCCESS" if computation_valid else "RATING_BLOCKED"
    blocked: str | None
    if not computation_valid:
        blocked = "ITERATION_OR_ENERGY"
    elif not duty_ok:
        blocked = "DUTY_BELOW_TARGET"
    else:
        blocked = None
    elapsed = time.perf_counter() - t0
    return KernelThermalRatingResult(
        authority_id=KERNEL_AUTHORITY_ID,
        contract_id=CONTRACT_ID,
        status=status,
        blocked_code=blocked,
        converged=converged,
        iterations=iterations,
        wall_time_s=round(elapsed, 4),
        q_w=format(Decimal(str(q)), "f"),
        q_target_w=str(target),
        duty_meets_target=duty_ok,
        ntu=format(ntu, "f"),
        effectiveness=format(eff, "f"),
        lmtd_k=format(lmtd, "f") if lmtd else None,
        f_correction_factor=format(f_fac, "f"),
        approach_temperature_k=format(Decimal(str(approach)), "f"),
        resistance=resistance,
        tube_htc_w_m2_k=str(t026.tube_side_heat_transfer_coefficient_w_m2_k),
        shell_htc_w_m2_k=str(t166.corrected_shell_side_heat_transfer_coefficient),
        ua_w_per_k=format(ua0, "f"),
        tube_inlet_t_k=str(t_ti),
        tube_outlet_t_k=str(t_to),
        shell_inlet_t_k=str(t_si),
        shell_outlet_t_k=str(t_so),
        tube_inlet_h_j_kg=str(h_ti),
        tube_outlet_h_j_kg=str(h_to),
        shell_inlet_h_j_kg=str(h_si),
        shell_outlet_h_j_kg=str(h_so),
        energy_balance_q_tube_w=format(Decimal(str(q_tube)), "f"),
        energy_balance_q_shell_w=format(Decimal(str(q_shell)), "f"),
        energy_balance_residual_w=format(Decimal(str(e_res)), "f"),
        energy_balance_pass=e_pass,
        property_iteration_residual_w=format(Decimal(str(abs(q - q_model))), "f"),
        correlation_applicability="APPLICABLE",
        model_notes=tuple(notes) + (f"f_status:{f_status}",),
        provenance={
            "task166_hash": t166.result_hash,
            "task026_hash": t026.result_hash,
            "task037_hash": t037.result_hash,
            "candidate_id": inputs.geometry_identity,
            "geometry_projection_hash": inputs.geometry_identity,
            "fouling_scenario": inputs.fouling_scenario,
            "hot_fluid_channel": "tube" if tube_is_hot else "shell",
            "f_model_version": FAKHERI_V09_FORMULA_VERSION,
            "f_status": f_status,
            "p": "" if p_iter is None else str(p_iter),
            "r": "" if r_iter is None else str(r_iter),
            "p_max": "" if pmax_iter is None else str(pmax_iter),
            "q_model_w": format(Decimal(str(q_model)), "f"),
            "thermal_coupling_residual_w": (
                "" if thermal_residual is None else format(Decimal(str(thermal_residual)), "f")
            ),
            "rating_computation_valid": "true" if computation_valid else "false",
        },
    )


def rate_candidate_engineering_kernel_v09(
    bindings: CandidateRatingBindings,
    normalized: NormalizedUserDesignCase,
    *,
    provider: PropertyProvider,
    fouling_scenario: FoulingScenario = "CLEAN",
) -> KernelThermalRatingResult:
    """Scalar-Q LMTD–F loop with independent enthalpy energy audit."""
    t0 = time.perf_counter()
    raw = bindings.bundle.bundle
    target = normalized.target_duty_w

    t166 = raw.task166_result
    t026 = raw.task026_result
    if isinstance(t166, Task166BlockedResult) or not isinstance(t166, Task166Result):
        return _blocked(
            "CORRELATION_NOT_APPLICABLE",
            target,
            normalized,
            notes=("task166_blocked",),
            elapsed=time.perf_counter() - t0,
        )
    if t166.applicability is None or t166.applicability.status != ApplicabilityStatus.APPLICABLE:
        return _blocked(
            "CORRELATION_NOT_APPLICABLE",
            target,
            normalized,
            notes=(f"task166:{t166.applicability}",),
            elapsed=time.perf_counter() - t0,
        )
    if isinstance(t026, TubeSideBlockedResult) or not isinstance(t026, TubeSideThermalResult):
        return _blocked(
            "CORRELATION_NOT_APPLICABLE",
            target,
            normalized,
            notes=("task026_blocked",),
            elapsed=time.perf_counter() - t0,
        )
    t037_eval = evaluate_binding_task037(bindings, fouling_scenario=fouling_scenario)
    if t037_eval.status != "SUCCESS" or t037_eval.raw is None:
        return _blocked(
            "CORRELATION_NOT_APPLICABLE",
            target,
            normalized,
            notes=("task037_blocked",),
            elapsed=time.perf_counter() - t0,
        )
    t037 = t037_eval.raw
    t025 = raw.task025_result
    if not isinstance(t025, Task025ValidResult):
        return _blocked(
            "CORRELATION_NOT_APPLICABLE",
            target,
            normalized,
            notes=("task025_blocked",),
            elapsed=time.perf_counter() - t0,
        )
    shell_pass = int(getattr(bindings.bundle.candidate, "shell_pass_count", 1) or 1)
    inputs = EngineeringThermalRatingInputs(
        normalized=normalized,
        t025=t025,
        t026=t026,
        t166=t166,
        t037=t037,
        tube_outer_diameter_m=Decimal(bindings.bundle.candidate.tube_outer_diameter_m),
        tube_pass_count=int(bindings.bundle.candidate.tube_pass_count),
        shell_pass_count=shell_pass,
        geometry_identity=bindings.geometry_projection_hash,
        fouling_scenario=fouling_scenario,
    )
    core = _rate_engineering_thermal_core(inputs, provider=provider)
    prov = dict(core.provenance)
    prov["rating_binding_mode"] = "CANDIDATE_RATING_BINDINGS"
    prov["candidate_id"] = bindings.rating_request.candidate_id
    prov["geometry_projection_hash"] = bindings.geometry_projection_hash
    return KernelThermalRatingResult(**{**core.__dict__, "provenance": prov})


def _blocked(
    code: str,
    target: Decimal,
    normalized: NormalizedUserDesignCase,
    *,
    notes: tuple[str, ...],
    elapsed: float,
    **partial: Any,
) -> KernelThermalRatingResult:
    return KernelThermalRatingResult(
        authority_id=KERNEL_AUTHORITY_ID,
        contract_id=CONTRACT_ID,
        status="RATING_BLOCKED",
        blocked_code=code,
        converged=False,
        iterations=0,
        wall_time_s=round(elapsed, 4),
        q_w=str(partial.get("partial_q")) if partial.get("partial_q") else None,
        q_target_w=str(target),
        duty_meets_target=False,
        ntu=None,
        effectiveness=None,
        lmtd_k=None,
        f_correction_factor=None,
        approach_temperature_k=None,
        resistance=None,
        tube_htc_w_m2_k=None,
        shell_htc_w_m2_k=None,
        ua_w_per_k=None,
        tube_inlet_t_k=str(normalized.tube_side.inlet_temperature_k),
        tube_outlet_t_k=str(partial.get("t_to")) if partial.get("t_to") else None,
        shell_inlet_t_k=str(normalized.shell_side.inlet_temperature_k),
        shell_outlet_t_k=str(partial.get("t_so")) if partial.get("t_so") else None,
        tube_inlet_h_j_kg="",
        tube_outlet_h_j_kg=None,
        shell_inlet_h_j_kg="",
        shell_outlet_h_j_kg=None,
        energy_balance_q_tube_w=None,
        energy_balance_q_shell_w=None,
        energy_balance_residual_w=None,
        energy_balance_pass=False,
        property_iteration_residual_w=None,
        correlation_applicability="BLOCKED",
        model_notes=notes,
        provenance={},
    )


__all__ = [
    "KERNEL_AUTHORITY_ID",
    "EngineeringThermalRatingInputs",
    "FixedGeometryThermalBindings",
    "KernelThermalRatingResult",
    "rate_candidate_engineering_kernel_v09",
    "rate_fixed_geometry_engineering_kernel_v09",
]
