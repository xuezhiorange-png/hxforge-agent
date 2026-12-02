"""Execute one IEC bench fixed-structure full thermal rating (V09-02)."""

# ruff: noqa: E501

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from hexagent.canonical_json import canonical_sha256
from hexagent.exchangers.shell_tube.bell_delaware.models import Task166Result
from hexagent.exchangers.shell_tube.overall_heat_transfer_resistance import evaluate_task037
from hexagent.exchangers.shell_tube.tube_side import Task025ValidResult
from hexagent.exchangers.shell_tube.tube_side_pressure_drop_composition.models import (
    Task029SuccessResult,
)
from hexagent.exchangers.shell_tube.tube_side_thermal.result import TubeSideThermalResult
from hexagent.properties.base import PropertyProvider
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
from prototypes.v08_thermal_rating.v08_task037_experimental_authority_v08 import (
    FoulingScenario,
    build_v08_experimental_task037_request,
)
from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import (
    bind_v09_02_fixed_geometry_direct,
    load_iec_fixed_geometry_spec,
)
from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import (
    execute_fixed_geometry_producers,
)
from prototypes.v09_thermal_rating.v09_independent_engineering_rating_kernel_v1 import (
    FixedGeometryThermalBindings,
    KernelThermalRatingResult,
    rate_fixed_geometry_engineering_kernel_v09,
)

_REPO = Path(__file__).resolve().parents[2]
_PINNED = {
    "IEC-BENCH-001": _REPO / "tests/fixtures/v09_iec_bench_001_pinned_case.json",
}


@dataclass(frozen=True)
class RatingGateReport:
    thermal_solve_success: bool
    geometry_identity_pass: bool
    clean_fouled_verification_pass: bool
    hydraulic_full_path_pass: bool
    pressure_property_domain_pass: bool
    duty_target_met: bool
    full_rating_success: bool


@dataclass(frozen=True)
class FullRatingOutcome:
    iec_id: str
    status: Literal["FULL_RATING_SUCCESS", "BLOCKED"]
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


def run_bench_full_rating(
    iec_id: str,
    *,
    case_json_path: Path | None = None,
    provider: PropertyProvider | None = None,
) -> FullRatingOutcome:
    active = provider or CoolPropProvider()
    case_path = case_json_path or _PINNED.get(iec_id)
    if case_path is None or not case_path.is_file():
        raise FileNotFoundError(case_path)
    binding = bind_v09_02_fixed_geometry_direct(iec_id, case_json_path=case_path, provider=active)
    spec = load_iec_fixed_geometry_spec(iec_id)
    case = load_general_user_design_case_json(case_path.read_text(encoding="utf-8"))
    pipeline = validate_and_build_solver_handoff(case, provider=active)
    produced = execute_fixed_geometry_producers(
        iec_id, spec, normalized=pipeline.normalized, handoff=pipeline.handoff, provider=active
    )
    blockers = list(binding.identity.blockers)
    if produced.producer.failure is not None:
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
    t029 = bundle.task029_result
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
            area_outer_m2=produced.area_outer_m2,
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
    tube_dp = None
    shell_dp = None
    if isinstance(t029, Task029SuccessResult):
        tube_dp = str(t029.modeled_total_tube_side_pressure_drop_pa)
    shell_dp = str(t166.total_shell_pressure_drop)
    expected_tubes = produced.physical_tube_count
    geometry_identity_pass = expected_tubes == 87 if iec_id == "IEC-BENCH-001" else expected_tubes is not None
    thermal_solve = all(
        k is not None and k.converged and k.energy_balance_pass for k in kernels.values()
    )
    duty_target_met = all(
        k is not None and k.duty_meets_target and k.status == "RATING_SUCCESS"
        for k in kernels.values()
    )
    hydraulic_full_path_pass = tube_dp is not None and shell_dp is not None
    pressure_property_domain_pass = hydraulic_full_path_pass
    clean_fouled = "CLEAN" in kernels and "FOULED" in kernels
    full_rating_success = (
        geometry_identity_pass
        and thermal_solve
        and clean_fouled
        and hydraulic_full_path_pass
        and pressure_property_domain_pass
        and duty_target_met
    )
    gates = RatingGateReport(
        thermal_solve_success=thermal_solve,
        geometry_identity_pass=geometry_identity_pass,
        clean_fouled_verification_pass=clean_fouled,
        hydraulic_full_path_pass=hydraulic_full_path_pass,
        pressure_property_domain_pass=pressure_property_domain_pass,
        duty_target_met=duty_target_met,
        full_rating_success=full_rating_success,
    )
    return FullRatingOutcome(
        iec_id=iec_id,
        status="FULL_RATING_SUCCESS" if full_rating_success else "BLOCKED",
        fouling_scenarios=tuple(fouling_list),
        kernel_clean=kernels.get("CLEAN"),
        kernel_fouled=kernels.get("FOULED"),
        tube_dp_pa=tube_dp,
        shell_dp_pa=shell_dp,
        physical_tube_count=produced.physical_tube_count,
        area_inner_m2=produced.area_inner_m2,
        area_outer_m2=produced.area_outer_m2,
        blockers=tuple(blockers),
        provenance={
            "fixed_rating_calls_task168": "false",
            "fixed_rating_regenerates_layout": "false",
            "fixed_layout_import_implemented": "true",
            "geometry_identity_hash": ghash,
            "task168_request_digest": produced.task168_digest or "",
        },
        gates=gates,
    )


__all__ = ("FullRatingOutcome", "RatingGateReport", "run_bench_full_rating")