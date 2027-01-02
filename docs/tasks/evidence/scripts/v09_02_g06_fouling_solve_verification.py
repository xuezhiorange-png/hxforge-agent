# ruff: noqa: E501
#!/usr/bin/env python3
"""G06: actual CLEAN/FOULED thermal solve on fixed bench geometry (v09 full rating path)."""

from __future__ import annotations

import json
import sys
from decimal import Decimal
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from hexagent.properties.coolprop_provider import CoolPropProvider  # noqa: E402
from prototypes.v09_thermal_rating.v09_02_fixed_full_rating_v1 import (  # noqa: E402
    _PINNED,
    run_bench_full_rating,
)
from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import (  # noqa: E402
    load_iec_fixed_geometry_spec,
)

REPO = Path(__file__).resolve().parents[4]
EVIDENCE = REPO / "docs/tasks/evidence"
BENCHES = ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003")


def _geometry_from_produced(produced: object, spec: object) -> dict:
    """Read geometry from the producer object used by this rating call."""
    bundle = getattr(getattr(produced, "producer", None), "bundle", None) if produced else None
    task022 = getattr(bundle, "task022_geometry", None) if bundle else None
    task024 = getattr(bundle, "task024_geometry", None) if bundle else None
    return {
        "shell_id_m": None
        if task022 is None
        else str(getattr(task022, "shell_inside_diameter_m", None)),
        "tube_od_m": str(spec.tube_od_m),
        "tube_id_m": str(spec.tube_id_m),
        "tube_length_m": str(spec.tube_length_m),
        "physical_tube_count": None if produced is None else produced.physical_tube_count,
        "tube_pass_count": spec.tube_passes,
        "baffle_count": spec.baffle_count,
        "baffle_spacing_m": str(spec.baffle_spacing_m),
        "baffle_cut_fraction": None
        if task024 is None
        else str(getattr(getattr(task024, "design_authority", None), "baffle_cut_fraction", None)),
        "baffle_cut_height_m": None
        if task024 is None
        else str(getattr(task024, "cut_height_m", None)),
        "layout": spec.layout,
        "source": "same_execution_task022_geometry",
    }


def _effective_production_geometry(iec_id: str, spec: object, provider: object) -> dict:
    """Read the shell diameter from the producer objects used by the rating path."""
    from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
    from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
    from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import (
        execute_fixed_geometry_producers,
    )

    case_path = _PINNED[iec_id]
    case = load_general_user_design_case_json(case_path.read_text(encoding="utf-8"))
    pipeline = validate_and_build_solver_handoff(case, provider=provider)
    produced = execute_fixed_geometry_producers(
        iec_id,
        spec,
        normalized=pipeline.normalized,
        handoff=pipeline.handoff,
        provider=provider,
    )
    bundle = produced.producer.bundle if produced.producer else None
    task022 = getattr(bundle, "task022_geometry", None) if bundle else None
    task024 = getattr(bundle, "task024_geometry", None) if bundle else None
    return {
        "shell_id_m": None
        if task022 is None
        else str(getattr(task022, "shell_inside_diameter_m", None)),
        "tube_od_m": str(spec.tube_od_m),
        "tube_id_m": str(spec.tube_id_m),
        "tube_length_m": str(spec.tube_length_m),
        "physical_tube_count": produced.physical_tube_count,
        "tube_pass_count": spec.tube_passes,
        "baffle_count": spec.baffle_count,
        "baffle_spacing_m": str(spec.baffle_spacing_m),
        "baffle_cut_fraction": None
        if task024 is None
        else str(getattr(getattr(task024, "design_authority", None), "baffle_cut_fraction", None)),
        "baffle_cut_height_m": None
        if task024 is None
        else str(getattr(task024, "cut_height_m", None)),
        "layout": spec.layout,
        "source": "task022_geometry.shell_inside_diameter_m",
    }


def _q_decimal(v) -> Decimal | None:
    if v is None:
        return None
    return Decimal(str(v))


def main() -> int:
    provider = CoolPropProvider()
    rows: list[dict] = []
    all_verified = True
    for iec_id in BENCHES:
        import prototypes.v09_thermal_rating.v09_02_fixed_full_rating_v1 as rating_mod

        captured: dict = {}
        original_producer = rating_mod.execute_fixed_geometry_producers

        def _capture_producer(*args, _original=original_producer, _captured=captured, **kwargs):
            produced = _original(*args, **kwargs)
            _captured["produced"] = produced
            return produced

        rating_mod.execute_fixed_geometry_producers = _capture_producer
        try:
            outcome = run_bench_full_rating(iec_id, provider=provider, emit_accuracy_artifact=False)
        finally:
            rating_mod.execute_fixed_geometry_producers = original_producer
        effective_geometry = _geometry_from_produced(
            captured.get("produced"), load_iec_fixed_geometry_spec(iec_id)
        )
        clean = outcome.kernel_clean
        foul = outcome.kernel_fouled
        u_clean = (
            Decimal(str(clean.resistance.u_clean_outer_w_m2_k))
            if clean and clean.resistance
            else None
        )
        u_foul = (
            Decimal(str(foul.resistance.u_fouled_outer_w_m2_k))
            if foul and foul.resistance and foul.resistance.u_fouled_outer_w_m2_k not in (None, "")
            else None
        )
        q_clean = _q_decimal(clean.q_w if clean else None)
        q_foul = _q_decimal(foul.q_w if foul else None)

        def _finite_positive(value: Decimal | None) -> bool:
            return value is not None and value.is_finite() and value > 0

        clean_resistance = clean.resistance if clean else None
        foul_resistance = foul.resistance if foul else None
        r_fi = (
            Decimal(str(foul_resistance.r_fouling_inside_m2_k_w))
            if foul_resistance is not None
            else None
        )
        r_fo = (
            Decimal(str(foul_resistance.r_fouling_outside_m2_k_w))
            if foul_resistance is not None
            else None
        )
        positive_fouling = r_fi is not None and r_fo is not None and (r_fi > 0 or r_fo > 0)
        zero_fouling = r_fi is not None and r_fo is not None and r_fi == 0 and r_fo == 0
        area_basis = False
        if (
            u_clean is not None
            and u_foul is not None
            and u_clean > 0
            and u_foul > 0
            and r_fi is not None
            and r_fo is not None
        ):
            # Outer-area identity already stored on the kernel breakdown.
            gap = (Decimal(1) / u_foul) - (Decimal(1) / u_clean)
            area_basis = abs(gap - (r_fi + r_fo)) <= Decimal("1e-9")
        scenarios = tuple(outcome.fouling_scenarios)
        from v09_02_acceptance_integrity import g06_identity_snapshot, same_geometry_and_boundary

        spec = load_iec_fixed_geometry_spec(iec_id)
        case_path = _PINNED[iec_id]
        case = json.loads(case_path.read_text(encoding="utf-8"))
        amended_identity = json.loads(
            (EVIDENCE / "iec-amended-r3" / f"{iec_id}-reference.json").read_text(encoding="utf-8")
        )
        geometry_identity = (outcome.provenance or {}).get("geometry_identity_hash")
        effective_geometry = {
            **effective_geometry,
            "provenance": "SAME_EXECUTION_PRODUCER_OBJECT",
        }
        provider_name = (outcome.provenance or {}).get("property_provider") or type(
            provider
        ).__name__

        def _solved_identity(
            scenario: str,
            kernel: object,
            *,
            outcome=outcome,
            geometry_identity=geometry_identity,
            spec=spec,
            case=case,
            amended_identity=amended_identity,
            provider_name=provider_name,
            effective_geometry=effective_geometry,
        ) -> dict:
            resistance = getattr(kernel, "resistance", None) if kernel is not None else None
            area = (
                getattr(resistance, "area_outer_m2", None)
                if resistance is not None
                else outcome.area_outer_m2
            )
            snapshot = g06_identity_snapshot(
                scenario=scenario,
                geometry_identity=geometry_identity,
                area_outer_m2=area,
                physical_tube_count=outcome.physical_tube_count,
                spec=spec,
                case=case,
                arrangement=amended_identity.get("arrangement"),
                property_provider=provider_name,
                effective_geometry=effective_geometry,
            )
            if kernel is not None:
                snapshot["tube_inlet_temperature_k"] = kernel.tube_inlet_t_k
                snapshot["shell_inlet_temperature_k"] = kernel.shell_inlet_t_k
            snapshot["SOLVE_STATUS"] = outcome.status
            snapshot["KERNEL_STATUS"] = None if kernel is None else str(kernel.status)
            return snapshot

        clean_identity = _solved_identity("CLEAN", clean)
        fouled_identity = _solved_identity("FOULED", foul)
        checks = {
            "clean_solve_success": clean is not None
            and outcome.status == "RATING_COMPUTATION_VALID",
            "fouled_solve_success": foul is not None and "FOULED" in scenarios,
            "clean_energy_balance_pass": bool(clean and clean.energy_balance_pass),
            "fouled_energy_balance_pass": bool(foul and foul.energy_balance_pass),
            "clean_converged": bool(clean and clean.converged),
            "fouled_converged": bool(foul and foul.converged),
            "same_geometry_and_boundary": same_geometry_and_boundary(
                clean_identity, fouled_identity
            ),
            "scenario_identity_correct": (
                clean_resistance is not None
                and foul_resistance is not None
                and getattr(clean_resistance, "fouling_scenario", None) == "CLEAN"
                and getattr(foul_resistance, "fouling_scenario", None) == "FOULED"
            ),
            "u_positive_finite": _finite_positive(u_clean) and _finite_positive(u_foul),
            "zero_fouling_u_equal_or_not_applicable": (
                (not zero_fouling)
                or (u_clean is not None and u_foul is not None and u_clean == u_foul)
            ),
            "positive_fouling_u_decreases": (
                (not positive_fouling)
                or (u_clean is not None and u_foul is not None and u_foul < u_clean)
            ),
            "fouled_q_le_clean_q": q_clean is not None and q_foul is not None and q_foul <= q_clean,
            "fouling_area_basis_consistent": area_basis,
            "clean_fouled_verification_pass": (
                outcome.gates.clean_fouled_verification_pass if outcome.gates else False
            ),
            "clean_kernel_converged": bool(clean and clean.converged and clean.energy_balance_pass),
            "fouled_kernel_converged": bool(foul and foul.converged and foul.energy_balance_pass),
        }
        from v09_02_acceptance_integrity import g06_row_passes

        row_ok = g06_row_passes(checks)
        all_verified = all_verified and row_ok
        amended = json.loads(
            (EVIDENCE / "iec-amended-r3" / f"{iec_id}-reference.json").read_text(encoding="utf-8")
        )
        disclosed = (amended.get("thermal_results") or {}).get(
            "disclosed_frozen_fouling_m2_k_w"
        ) or {}
        scenario_rows = []
        for scenario, kernel in (("CLEAN", clean), ("FOULED", foul)):
            resistance = kernel.resistance if kernel is not None else None
            r_total = None
            if resistance is not None:
                r_total = (
                    Decimal(str(resistance.r_tube_convection_m2_k_w))
                    + Decimal(str(resistance.r_shell_convection_m2_k_w))
                    + Decimal(str(resistance.r_wall_m2_k_w))
                    + Decimal(str(resistance.r_fouling_inside_m2_k_w))
                    + Decimal(str(resistance.r_fouling_outside_m2_k_w))
                )
            scenario_rows.append(
                {
                    "BENCH_ID": iec_id,
                    "FOULING_SCENARIO": scenario,
                    "R_FOULING_INSIDE": None
                    if resistance is None
                    else resistance.r_fouling_inside_m2_k_w,
                    "R_FOULING_OUTSIDE": None
                    if resistance is None
                    else resistance.r_fouling_outside_m2_k_w,
                    "R_WALL": None if resistance is None else resistance.r_wall_m2_k_w,
                    "R_TOTAL_OUTER_BASIS": None if r_total is None else format(r_total, "f"),
                    "U_CLEAN": None if resistance is None else resistance.u_clean_outer_w_m2_k,
                    "U_FOULED": None if resistance is None else resistance.u_fouled_outer_w_m2_k,
                    "UA_CLEAN": None if resistance is None else resistance.ua_clean_w_per_k,
                    "UA_FOULED": None if resistance is None else resistance.ua_fouled_w_per_k,
                    "Q_CLEAN": None if clean is None else clean.q_w,
                    "Q_FOULED": None if foul is None else foul.q_w,
                    "T_TUBE_OUT": None if kernel is None else kernel.tube_outlet_t_k,
                    "T_SHELL_OUT": None if kernel is None else kernel.shell_outlet_t_k,
                    "ENERGY_RESIDUAL": None if kernel is None else kernel.energy_balance_residual_w,
                    "CONVERGENCE_STATUS": None if kernel is None else kernel.converged,
                    "SOLVE_STATUS": outcome.status,
                    "ENERGY_BALANCE_PASS": None if kernel is None else kernel.energy_balance_pass,
                    "KERNEL_Q_W": None if kernel is None else kernel.q_w,
                    "Q_TUBE_W": None if kernel is None else kernel.energy_balance_q_tube_w,
                    "Q_SHELL_W": None if kernel is None else kernel.energy_balance_q_shell_w,
                    "ORIGINAL_BENCH_FOULING_M2_K_W": disclosed,
                    "G06_SENSITIVITY_FOULING_M2_K_W": (
                        {"inside": "0", "outside": "0", "source": "TASK037_CLEAN"}
                        if scenario == "CLEAN"
                        else {
                            "inside": "0.0001",
                            "outside": "0.0002",
                            "source": "TASK037_FOULED_T039_DEMO",
                        }
                    ),
                    "FOULING_PARAMETER_ROLE": (
                        "ORIGINAL_BENCH_REFERENCE_CONDITION"
                        if scenario == "CLEAN"
                        else "G06_SENSITIVITY_SUPPLEMENT"
                    ),
                    "identity": clean_identity if scenario == "CLEAN" else fouled_identity,
                }
            )
        rows.append(
            {
                "iec_id": iec_id,
                "status": outcome.status,
                "fouling_scenarios_solved": list(outcome.fouling_scenarios),
                "u_clean_outer_w_m2_k": str(u_clean) if u_clean is not None else None,
                "u_fouled_outer_w_m2_k": str(u_foul) if u_foul is not None else None,
                "q_clean_w": str(q_clean) if q_clean is not None else None,
                "q_fouled_w": str(q_foul) if q_foul is not None else None,
                "checks": checks,
                "g06_row_verified": row_ok,
                "blockers": list(outcome.blockers),
                "scenario_records": scenario_rows,
                "clean_identity": clean_identity,
                "fouled_identity": fouled_identity,
                "EFFECTIVE_SOLVE_GEOMETRY": {
                    **effective_geometry,
                    "area_outer_m2": clean_identity.get("area_outer_m2"),
                    "physical_tube_count": outcome.physical_tube_count,
                },
                "EFFECTIVE_CLEAN_SOLVE_GEOMETRY": {
                    **effective_geometry,
                    "area_outer_m2": clean_identity.get("area_outer_m2"),
                    "physical_tube_count": outcome.physical_tube_count,
                    "scenario": "CLEAN",
                },
                "EFFECTIVE_FOULED_SOLVE_GEOMETRY": {
                    **effective_geometry,
                    "area_outer_m2": fouled_identity.get("area_outer_m2"),
                    "physical_tube_count": outcome.physical_tube_count,
                    "scenario": "FOULED",
                },
                "original_bench_fouling_m2_k_w": disclosed,
                "g06_sensitivity_fouling_is_not_the_original_bench_condition": True,
            }
        )
        from v09_02_acceptance_integrity import effective_geometry_digest

        rows[-1]["EFFECTIVE_GEOMETRY_DIGEST"] = effective_geometry_digest(
            rows[-1]["EFFECTIVE_CLEAN_SOLVE_GEOMETRY"],
            rows[-1]["EFFECTIVE_FOULED_SOLVE_GEOMETRY"],
        )
    from v09_02_acceptance_integrity import (
        evidence_output_path,
        execution_id_from_env,
        g06_bundle_status,
    )

    status_payload = g06_bundle_status({row["iec_id"]: row["checks"] for row in rows})
    status = status_payload["G06_STATUS"] if all_verified else "BLOCKED"
    payload = {
        "audit_id": "V09-02-G06-FOULING-ACTUAL-SOLVE-R1",
        "EXECUTION_ID": execution_id_from_env(),
        "G06_STATUS": status,
        "G06_THERMAL_VERIFICATION_PASS": status_payload["G06_THERMAL_VERIFICATION_PASS"]
        and all_verified,
        "G06_ACTUAL_SOLVE_VERIFICATION": all_verified and status == "CLOSED",
        "FORMAL_HYDRAULIC_PRODUCER_PASS": False,
        "OFFICIAL_HYDRAULIC_CLOSURE_PASS": None,
        "kernel_path": "run_bench_full_rating CLEAN+FOULED bisection",
        "GEOMETRY_SOURCE": "LIVE_PRODUCER",
        "bench_rows": rows,
        "HISTORICAL_FILE_UNCHANGED": "docs/tasks/evidence/V09-02-g06-fouling-semantic-audit-r1.json",
    }
    out = evidence_output_path("V09-02-g06-fouling-actual-solve.json", EVIDENCE / "executions")
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"G06_STATUS": status, "verified": all_verified}))
    return 0 if status == "CLOSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
