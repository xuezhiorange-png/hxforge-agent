"""Execute one IEC bench fixed-structure full thermal rating (V09-02)."""

# ruff: noqa: E501

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from math import pi
from pathlib import Path
from typing import Any, Literal

from hexagent.canonical_json import canonical_sha256
from hexagent.exchangers.shell_tube.bell_delaware.models import Task166Result
from hexagent.exchangers.shell_tube.overall_heat_transfer_resistance import evaluate_task037
from hexagent.exchangers.shell_tube.tube_side import Task025ValidResult
from hexagent.exchangers.shell_tube.tube_side_thermal.result import TubeSideThermalResult
from hexagent.properties.base import PropertyProvider
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
from prototypes.v08_thermal_rating.v08_task037_experimental_authority_v08 import (
    FoulingScenario,
    build_v08_experimental_task037_request,
)
from prototypes.v09_thermal_rating.v09_02_bench_001_geometry_audit_v1 import (
    build_bench_001_geometry_audit,
    write_geometry_audit_artifact,
)
from prototypes.v09_thermal_rating.v09_02_bench_001_shell_htc_decomposition_v1 import (
    build_bench_001_shell_htc_decomposition,
    write_shell_htc_decomposition_artifact,
)
from prototypes.v09_thermal_rating.v09_02_bench_accuracy_root_cause_v1 import (
    build_bench_001_accuracy_comparison,
    write_bench_accuracy_artifact,
)
from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import (
    bind_v09_02_fixed_geometry_direct,
    load_iec_fixed_geometry_spec,
)
from prototypes.v09_thermal_rating.v09_02_fixed_hydraulic_verification_v1 import (
    verify_fixed_path_hydraulics,
)
from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import (
    execute_fixed_geometry_producers,
)
from prototypes.v09_thermal_rating.v09_02_geometry_supplement_v1 import load_geometry_supplement
from prototypes.v09_thermal_rating.v09_independent_engineering_rating_kernel_v1 import (
    FixedGeometryThermalBindings,
    KernelThermalRatingResult,
    rate_fixed_geometry_engineering_kernel_v09,
)

_REPO = Path(__file__).resolve().parents[2]
_PINNED = {
    "IEC-BENCH-001": _REPO / "tests/fixtures/v09_iec_bench_001_pinned_case.json",
    "IEC-BENCH-002": _REPO / "tests/fixtures/v09_iec_bench_002_pinned_case.json",
    "IEC-BENCH-003": _REPO / "tests/fixtures/v09_iec_bench_003_pinned_case.json",
}


@dataclass(frozen=True)
class RatingGateReport:
    rating_computation_valid: bool
    geometry_identity_pass: bool
    thermal_solve_success: bool
    hydraulic_full_path_pass: bool
    pressure_property_domain_pass: bool
    clean_fouled_verification_pass: bool
    duty_target_met: bool
    design_constraints_pass: bool
    full_rating_success: bool


@dataclass(frozen=True)
class FullRatingOutcome:
    iec_id: str
    status: Literal["RATING_COMPUTATION_VALID", "BLOCKED"]
    fouling_scenarios: tuple[str, ...]
    kernel_clean: KernelThermalRatingResult | None
    kernel_fouled: KernelThermalRatingResult | None
    tube_dp_pa: str | None
    shell_dp_pa: str | None
    physical_tube_count: int | None
    area_inner_m2: str | None
    area_outer_m2: str | None
    blockers: tuple[str, ...]
    provenance: dict[str, str]
    gates: RatingGateReport | None = None
    accuracy_artifact_path: str | None = None
    hydraulic_closure: Any | None = None


def _geometry_identity_pass(
    *,
    iec_id: str,
    spec_tube_count: int,
    layout_count: int | None,
    spec_outer_area_m2: Decimal,
    kernel_area_outer: str | None,
    tube_passes: int,
    spec_tube_passes: int,
) -> bool:
    if layout_count is None or layout_count != spec_tube_count:
        return False
    if tube_passes != spec_tube_passes:
        return False
    if kernel_area_outer is None:
        return False
    try:
        area_tol = abs(float(kernel_area_outer) - float(spec_outer_area_m2)) / float(
            spec_outer_area_m2
        )
    except (TypeError, ValueError, ZeroDivisionError):
        return False
    return area_tol <= 1e-6


def run_bench_full_rating(
    iec_id: str,
    *,
    case_json_path: Path | None = None,
    provider: PropertyProvider | None = None,
    emit_accuracy_artifact: bool = True,
) -> FullRatingOutcome:
    active = provider or CoolPropProvider()
    provider_name = type(active).__name__
    case_path = case_json_path or _PINNED.get(iec_id)
    if case_path is None or not case_path.is_file():
        raise FileNotFoundError(case_path)
    binding = bind_v09_02_fixed_geometry_direct(iec_id, case_json_path=case_path, provider=active)
    spec = load_iec_fixed_geometry_spec(iec_id)
    supplement = load_geometry_supplement(iec_id)
    case = load_general_user_design_case_json(case_path.read_text(encoding="utf-8"))
    pipeline = validate_and_build_solver_handoff(case, provider=active)
    produced = execute_fixed_geometry_producers(
        iec_id, spec, normalized=pipeline.normalized, handoff=pipeline.handoff, provider=active
    )
    blockers = list(binding.identity.blockers)
    experimental_gap = (
        produced.producer.failure is not None
        and produced.structural is not None
        and produced.producer.failure.field_path == "task027.result"
    )
    if produced.producer.failure is not None and not experimental_gap:
        fail = produced.producer.failure
        blockers.append(f"PRODUCER:{fail.code}")
        return FullRatingOutcome(
            iec_id=iec_id,
            status="BLOCKED",
            fouling_scenarios=(),
            kernel_clean=None,
            kernel_fouled=None,
            tube_dp_pa=None,
            shell_dp_pa=None,
            physical_tube_count=None,
            area_inner_m2=None,
            area_outer_m2=None,
            blockers=tuple(blockers),
            provenance={},
        )
    bundle = produced.producer.bundle
    assert bundle is not None
    struct = produced.structural
    assert struct is not None
    layout = bundle.task021_layout
    t025 = bundle.task025_result
    t026 = bundle.task026_result
    t166 = bundle.task166_result
    if not isinstance(t025, Task025ValidResult) or not isinstance(t026, TubeSideThermalResult):
        blockers.append("TASK025_OR_TASK026_BLOCKED")
        return FullRatingOutcome(
            iec_id=iec_id,
            status="BLOCKED",
            fouling_scenarios=(),
            kernel_clean=None,
            kernel_fouled=None,
            tube_dp_pa=None,
            shell_dp_pa=None,
            physical_tube_count=produced.physical_tube_count,
            area_inner_m2=produced.area_inner_m2,
            area_outer_m2=produced.area_outer_m2,
            blockers=tuple(blockers),
            provenance={},
        )
    if not isinstance(t166, Task166Result):
        blockers.append("TASK166_BLOCKED")
        return FullRatingOutcome(
            iec_id=iec_id,
            status="BLOCKED",
            fouling_scenarios=(),
            kernel_clean=None,
            kernel_fouled=None,
            tube_dp_pa=None,
            shell_dp_pa=None,
            physical_tube_count=produced.physical_tube_count,
            area_inner_m2=produced.area_inner_m2,
            area_outer_m2=None,
            blockers=tuple(blockers),
            provenance={},
        )
    ghash = canonical_sha256(
        {
            "iec_id": iec_id,
            "physical_tube_count": produced.physical_tube_count,
            "envelope_m": produced.placement_envelope_m,
        }
    )
    kernels: dict[str, KernelThermalRatingResult] = {}
    fouling_list: list[str] = []
    for scenario in ("CLEAN", "FOULED"):
        fouling: FoulingScenario = "CLEAN" if scenario == "CLEAN" else "FOULED"
        t037_req = build_v08_experimental_task037_request(fouling)
        t037_out = evaluate_task037(t037_req, layout, t025)
        if t037_out.status != "VALID" or t037_out.success_result is None:
            blockers.append(f"TASK037_{scenario}_BLOCKED")
            continue
        thermal_bindings = FixedGeometryThermalBindings(
            layout=layout,
            task025=t025,
            task026=t026,
            task166=t166,
            task037=t037_out.success_result,
            tube_outer_diameter_m=struct.candidate.tube_outer_diameter_m,
            tube_pass_count=struct.candidate.tube_pass_count,
            geometry_identity=ghash,
        )
        kernels[scenario] = rate_fixed_geometry_engineering_kernel_v09(
            thermal_bindings,
            pipeline.normalized,
            provider=active,
            fouling_scenario=fouling,
        )
        fouling_list.append(scenario)

    kernel_clean = kernels.get("CLEAN")
    kernel_fouled = kernels.get("FOULED")
    admitted = None
    if experimental_gap:
        admitted = _admitted_transitional_tube_dp(
            normalized=pipeline.normalized,
            t025=t025,
            t026=t026,
            relative_roughness=produced.relative_roughness,
            property_density_kg_m3=produced.property_density_kg_m3,
        )
        if admitted is None:
            blockers.append("TUBE_DP_EXPERIMENTAL_CHURCHILL_NOT_TASK027")
    hyd = verify_fixed_path_hydraulics(
        bundle=bundle,
        candidate=struct.candidate,
        normalized=pipeline.normalized,
        provider=active,
        kernel_tube_outlet_t_k=kernel_clean.tube_outlet_t_k if kernel_clean else None,
        kernel_shell_outlet_t_k=kernel_clean.shell_outlet_t_k if kernel_clean else None,
        iec_id=iec_id,
        admitted_transitional=admitted,
    )
    tube_dp_pa = hyd.tube_modeled_dp_pa
    if admitted is not None:
        tube_dp_pa = str(admitted["dp_internals_pa"])

    area_outer = (
        kernel_clean.resistance.area_outer_m2 if kernel_clean and kernel_clean.resistance else None
    )
    geometry_pass = _geometry_identity_pass(
        iec_id=iec_id,
        spec_tube_count=spec.tube_count,
        layout_count=produced.physical_tube_count,
        spec_outer_area_m2=spec.area_outer_m2,
        kernel_area_outer=area_outer,
        tube_passes=struct.candidate.tube_pass_count,
        spec_tube_passes=spec.tube_passes,
    )

    def _computation_valid(k: KernelThermalRatingResult | None) -> bool:
        return (
            k is not None
            and k.converged
            and k.energy_balance_pass
            and k.provenance.get("rating_computation_valid") == "true"
        )

    thermal_solve = _computation_valid(kernel_clean) and _computation_valid(kernel_fouled)
    clean_fouled = "CLEAN" in kernels and "FOULED" in kernels and thermal_solve
    duty_target_met = bool(kernel_clean and kernel_clean.duty_meets_target)
    design_constraints_pass = duty_target_met
    rating_computation_valid = clean_fouled and geometry_pass and thermal_solve

    gates = RatingGateReport(
        rating_computation_valid=rating_computation_valid,
        geometry_identity_pass=geometry_pass,
        thermal_solve_success=thermal_solve,
        hydraulic_full_path_pass=hyd.hydraulic_full_path_pass,
        pressure_property_domain_pass=hyd.pressure_property_domain_pass,
        clean_fouled_verification_pass=clean_fouled,
        duty_target_met=duty_target_met,
        design_constraints_pass=design_constraints_pass,
        full_rating_success=(
            rating_computation_valid
            and hyd.hydraulic_full_path_pass
            and hyd.pressure_property_domain_pass
            and design_constraints_pass
        ),
    )

    artifact_path: str | None = None
    geometry_audit_path: str | None = None
    shell_decomp_path: str | None = None
    if emit_accuracy_artifact and kernel_clean and iec_id == "IEC-BENCH-001":
        geo_doc = build_bench_001_geometry_audit(
            shell_id_m=float(spec.shell_id_m),
            task022_geometry=bundle.task022_geometry,
            tube_od_m=float(spec.tube_od_m),
            supplement_bundle_od_m=str(supplement.get("geometry_scalars", {}).get("bundle_od_m")),
        )
        geometry_audit_path = write_geometry_audit_artifact(geo_doc)
        bare_od = float(geo_doc["bundle_od_estimates_m"]["coordinate_bare_tube_envelope"])
        outer_od = float(
            geo_doc["bundle_od_estimates_m"]["coordinate_with_default_allowance_5mm_radius"]
        )
        sm = float(bell.central_crossflow_flow_area_m2) if (bell := t166.bell_geometry) else 0.0
        g_s = float(pipeline.normalized.shell_side.mass_flow_kg_s) / sm if sm > 0 else None
        from CoolProp.CoolProp import PropsSI

        t_shell = float(pipeline.normalized.shell_side.inlet_temperature_k)
        p_shell = float(pipeline.normalized.shell_side.inlet_pressure_pa)
        mu_s = PropsSI("V", "T", t_shell, "P", p_shell, "Water")
        cp_s = PropsSI("C", "T", t_shell, "P", p_shell, "Water")
        k_s = PropsSI("L", "T", t_shell, "P", p_shell, "Water")
        pr_prod = cp_s * mu_s / k_s if k_s else None
        re_prod = (g_s * float(spec.tube_od_m) / mu_s) if g_s and mu_s else None
        shell_props = {
            "re_shell": re_prod,
            "pr_shell": pr_prod,
            "g_s": g_s,
            "cp_j_kg_k": 4180.0,
            "t_eval_k": float(pipeline.normalized.shell_side.inlet_temperature_k),
            "p_eval_pa": float(pipeline.normalized.shell_side.inlet_pressure_pa),
        }
        decomp = build_bench_001_shell_htc_decomposition(
            t166=t166,
            t026_shell_props=shell_props,
            bare_bundle_od_m=bare_od,
            coordinate_outer_bundle_od_m=outer_od,
        )
        shell_decomp_path = write_shell_htc_decomposition_artifact(decomp)
        doc = build_bench_001_accuracy_comparison(
            iec_id=iec_id,
            normalized_mass_flow_tube=pipeline.normalized.tube_side.mass_flow_kg_s,
            normalized_mass_flow_shell=pipeline.normalized.shell_side.mass_flow_kg_s,
            layout_tube_count=int(layout.physical_tube_count),
            t025=t025,
            t026=t026,
            t166=t166,
            kernel_clean=kernel_clean,
            provider_name=provider_name,
            supplement_bundle_od_m=str(supplement.get("geometry_scalars", {}).get("bundle_od_m")),
        )
        artifact_path = str(write_bench_accuracy_artifact(iec_id, doc))

    return FullRatingOutcome(
        iec_id=iec_id,
        status="RATING_COMPUTATION_VALID" if rating_computation_valid else "BLOCKED",
        fouling_scenarios=tuple(fouling_list),
        kernel_clean=kernel_clean,
        kernel_fouled=kernel_fouled,
        tube_dp_pa=tube_dp_pa,
        shell_dp_pa=hyd.shell_total_dp_pa,
        physical_tube_count=produced.physical_tube_count,
        area_inner_m2=produced.area_inner_m2,
        area_outer_m2=area_outer,
        blockers=tuple(blockers),
        provenance={
            "fixed_rating_calls_task168": "false",
            "fixed_rating_regenerates_layout": "false",
            "fixed_layout_import_implemented": "true",
            "synthetic_candidate_bindings_used": "false",
            "shared_thermal_core_implemented": "true",
            "geometry_identity_hash": ghash,
            "task168_request_digest": produced.task168_digest or "",
            "task174_status": hyd.task174_status,
            "task174_experimental_pass": str(hyd.task174_experimental_pass).lower(),
            "formal_engineering_pressure_domain_pass": str(
                hyd.formal_engineering_pressure_domain_pass
            ).lower(),
            "engineering_hydraulic_closure_pass": str(
                hyd.engineering_hydraulic_closure_pass
            ).lower(),
            "official_full_path_hydraulic_pass": str(
                hyd.official_closure.full_path_pass if hyd.official_closure else False
            ).lower(),
            "official_friction_source": (
                hyd.official_closure.friction_source if hyd.official_closure else ""
            ),
            **(
                {
                    "matched_geometry_reference_artifact": geometry_audit_path,
                    "shell_htc_decomposition_artifact": shell_decomp_path,
                }
                if geometry_audit_path
                else {}
            ),
            "property_provider": provider_name,
            "expected_outer_area_m2": str(spec.area_outer_m2),
            "pi_closure_area_m2": str(
                pi * float(spec.tube_od_m) * float(spec.tube_length_m) * spec.tube_count
            ),
        },
        gates=gates,
        accuracy_artifact_path=artifact_path,
        hydraulic_closure=hyd.official_closure,
    )


def _admitted_transitional_tube_dp(
    *,
    normalized: Any,
    t025: Task025ValidResult,
    t026: TubeSideThermalResult,
    relative_roughness: str | None,
    property_density_kg_m3: str | None,
) -> dict[str, Any] | None:
    if relative_roughness is None or property_density_kg_m3 is None:
        return None
    from prototypes.v09_thermal_rating.official_limited_churchill_admission_v1 import (
        transitional_tube_internals_pa,
    )

    diameter = t025.hydraulic_diameter_m
    return transitional_tube_internals_pa(
        fluid=str(normalized.tube_side.fluid),
        reynolds=t026.reynolds_number,
        relative_roughness=Decimal(relative_roughness),
        hydraulic_diameter_m=diameter,
        tube_inside_diameter_m=diameter,
        friction_length_m=t025.internal_flow_authority.length_m,
        density_kg_m3=Decimal(property_density_kg_m3),
        bulk_velocity_m_s=t026.bulk_velocity_m_s,
        mass_flow_kg_s=t026.mass_flow_rate_kg_s,
    )


__all__ = ("FullRatingOutcome", "RatingGateReport", "run_bench_full_rating")
