# ruff: noqa: E501, E402, I001, F401
#!/usr/bin/env python3
"""Run official V09 engineering path on pinned IEC benches; emit A3/A4 comparison matrices."""

from __future__ import annotations

import dataclasses
import json
import math
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from hexagent.engineering_compute.constants import OFFICIAL_RATING_ENGINE_KEY
from hexagent.exchangers.shell_tube.overall_heat_transfer_resistance.engineering import (
    compute_outer_to_inner_area_ratio,
)
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_geometry_candidate_generation.discrete_space import (
    DEFAULT_V08_DISCRETE_SPACE_PATH,
)
from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
from prototypes.v08_thermal_rating.axial_rating_engine_v1 import (
    build_candidate_rating_bindings,
)
from prototypes.v08_thermal_rating.v08_geometry_enumeration_bridge import (
    enumerate_structural_bundles_for_space,
)
from prototypes.v08_thermal_rating.v08_independent_engineering_rating_kernel_v1 import (
    rate_candidate_engineering_kernel_v1,
)
from prototypes.v08_thermal_rating.v08_kernel_hydraulic_integration_v1 import (
    candidate_geometry_snapshot,
    evaluate_kernel_joint_hydraulics,
)
from prototypes.v08_thermal_rating.v08_task037_evaluate_binding_v08 import evaluate_binding_task037
from prototypes.v09_thermal_rating.v09_independent_engineering_rating_kernel_v1 import (
    rate_candidate_engineering_kernel_v09,
)

ROOT = Path(__file__).resolve().parents[4]
IEC = ROOT / "docs/tasks/evidence/iec"
EVIDENCE = ROOT / "docs/tasks/evidence"

BENCH_CASE = {
    "IEC-BENCH-001": ROOT / "tests/fixtures/v09_iec_bench_001_pinned_case.json",
    "IEC-BENCH-002": ROOT / "tests/fixtures/v09_iec_bench_002_pinned_case.json",
    "IEC-BENCH-003": ROOT / "tests/fixtures/v09_iec_bench_003_pinned_case.json",
}

V08_THERMAL_BINDING_TUBE_K = Decimal("319.15")
HYDRAULIC_PROXY_TUBE_FLOW_KG_S = Decimal("12")
HYDRAULIC_PROXY_SHELL_FLOW_KG_S = Decimal("20")

V08_SHELL_MAP = {
    0.438: "0.45",
    0.787: "0.58",
    0.52: "0.52",
}


def _iec_hot_side(iec: dict[str, Any]) -> str:
    op = iec.get("operating", {})
    if op.get("hot_side"):
        return str(op["hot_side"])
    if "t_shell_hot_in_k" in op and "t_tube_cold_in_k" in op:
        return "shell"
    return "tube"


def _select_bundle(
    bundles: tuple[Any, ...],
    *,
    iec_geo: dict[str, Any],
    shell_envelope_m: Decimal | None,
) -> Any | None:
    if not bundles:
        return None
    target_pass = int(iec_geo.get("tube_passes") or 1)
    target_len = float(iec_geo.get("tube_length_m") or 0)
    best = bundles[0]
    best_score = float("inf")
    for bundle in bundles:
        cand = bundle.candidate
        score = 0.0
        shell_d = float(cand.shell_inside_diameter_m)
        if shell_envelope_m is not None:
            score += abs(shell_d - float(shell_envelope_m)) * 10.0
        score += abs(int(cand.tube_pass_count) - target_pass) * 1000.0
        score += abs(float(cand.tube_length_m) - target_len)
        if score < best_score:
            best_score = score
            best = bundle
    return best


RowStatus = Literal[
    "PASS",
    "FAIL",
    "BLOCKED",
    "NOT_COMPARED",
    "GEOMETRY_MAPPING_DELTA",
    "THRESHOLD_NOT_FROZEN",
]


def _rel_err(ref: float, act: float) -> float | None:
    if ref == 0:
        return None
    return abs(act - ref) / abs(ref)


def _outer_area_audit(
    *,
    d_o: Decimal,
    d_i: Decimal,
    h_i: Decimal,
    h_o: Decimal,
    k_wall: Decimal,
    r_fi_inner: Decimal,
    r_fo: Decimal,
    a_i: Decimal,
) -> dict[str, str]:
    ratio = compute_outer_to_inner_area_ratio(d_i, d_o)
    a_o = a_i * ratio
    r_io = d_o / (d_i * h_i)
    r_wall_o = d_o * (d_o / d_i).ln() / (2 * k_wall) if d_i > 0 and d_o > d_i else Decimal(0)
    r_fi_o = r_fi_inner * ratio
    r_o = Decimal(1) / h_o if h_o > 0 else Decimal(0)
    r_clean = r_io + r_wall_o + r_o
    r_fouled = r_clean + r_fi_o + r_fo
    u_clean = Decimal(0) if r_clean <= 0 else Decimal(1) / r_clean
    u_fouled = Decimal(0) if r_fouled <= 0 else Decimal(1) / r_fouled
    return {
        "R_clean_outer_m2_k_w": format(r_clean, "f"),
        "R_fouled_outer_m2_k_w": format(r_fouled, "f"),
        "U_clean_outer_w_m2_k": format(u_clean, "f"),
        "U_fouled_outer_w_m2_k": format(u_fouled, "f"),
        "UA_clean_w_per_k": format(u_clean * a_o, "f"),
        "UA_fouled_w_per_k": format(u_fouled * a_o, "f"),
        "area_outer_m2": format(a_o, "f"),
    }


def _compare_row(
    *,
    bench_id: str,
    quantity: str,
    unit: str,
    ref: float | None,
    source: str,
    actual: float | None,
    tol: str,
    tol_source: str,
    applicability: str,
    root_cause: str,
) -> dict[str, Any]:
    status: RowStatus = "THRESHOLD_NOT_FROZEN"
    abs_err = None
    rel_err = None
    if ref is not None and actual is not None:
        abs_err = actual - ref
        rel_err = _rel_err(ref, actual)
        status = "NOT_COMPARED"
    elif actual is None:
        status = "BLOCKED"
    return {
        "BENCH_ID": bench_id,
        "QUANTITY": quantity,
        "UNIT": unit,
        "REFERENCE_VALUE": ref,
        "REFERENCE_SOURCE": source,
        "ACTUAL_VALUE": actual,
        "ABS_ERROR": abs_err,
        "REL_ERROR": rel_err,
        "TOLERANCE": tol,
        "TOLERANCE_SOURCE": tol_source,
        "APPLICABILITY": applicability,
        "STATUS": status,
        "ROOT_CAUSE": root_cause,
    }


def run_bench(iec_id: str, provider: CoolPropProvider) -> dict[str, Any]:
    iec_path = IEC / f"{iec_id}-reference.json"
    iec = json.loads(iec_path.read_text(encoding="utf-8"))
    iec_geo = iec["geometry"]
    if _iec_hot_side(iec) != "tube":
        return {
            "iec_id": iec_id,
            "production_executed": False,
            "blocker": "V09_OFFICIAL_PATH_TUBE_HOT_SHELL_COLD_ONLY",
            "binding_detail": (
                "GeneralUserDesignCaseV1 and rate_candidate_engineering_kernel_v09 require "
                "tube_side inlet hotter than shell_side; IEC bench preserves shell-hot boundary."
            ),
            "a3_rows": [
                _compare_row(
                    bench_id=iec_id,
                    quantity="Q",
                    unit="W",
                    ref=iec.get("thermal_results", {}).get("q_w"),
                    source=f"{iec_id}-reference.json",
                    actual=None,
                    tol="PROPOSED — not frozen",
                    tol_source="V09-02-accuracy-threshold-register-r2.json",
                    applicability="DEVICE",
                    root_cause="INPUT_ARRANGEMENT_NOT_SUPPORTED_BY_V09_RATING_LOOP",
                )
            ],
            "a4_rows": [
                _compare_row(
                    bench_id=iec_id,
                    quantity="tube_internals_dp",
                    unit="Pa",
                    ref=iec.get("hydraulic_results", {})
                    .get("tube_internals", {})
                    .get("dp_internals_pa"),
                    source=f"{iec_id}-reference.json",
                    actual=None,
                    tol="PROPOSED — not frozen",
                    tol_source="Charter R2 §4.4",
                    applicability="DEVICE",
                    root_cause="INPUT_ARRANGEMENT_NOT_SUPPORTED_BY_V09_RATING_LOOP",
                )
            ],
            "g06_audit": {"skipped": True, "reason": "NO_PRODUCTION_BINDINGS"},
        }

    case_path = BENCH_CASE[iec_id]
    try:
        case = load_general_user_design_case_json(case_path.read_text(encoding="utf-8"))
        pipeline = validate_and_build_solver_handoff(case, provider=provider)
        normalized = pipeline.normalized
        handoff = pipeline.handoff
    except (ValueError, RuntimeError) as exc:
        return {
            "iec_id": iec_id,
            "production_executed": False,
            "blocker": "CASE_LOAD_FAILED",
            "binding_detail": str(exc),
        }
    thermal_binding_outside_envelope = handoff.thermal_binding is None
    handoff_warnings = tuple(handoff.warnings) if thermal_binding_outside_envelope else ()
    shell_ref = float(iec_geo.get("shell_id_m", 0))
    shell_map = Decimal(V08_SHELL_MAP.get(shell_ref, V08_SHELL_MAP[0.438]))
    space_hash, t168_digest, bundles, geom_hashes = enumerate_structural_bundles_for_space(
        normalized,
        handoff,
        discrete_space_path=DEFAULT_V08_DISCRETE_SPACE_PATH,
        max_valid=32,
    )
    if not bundles:
        return {
            "iec_id": iec_id,
            "production_executed": False,
            "blocker": "NO_STRUCTURAL_CANDIDATE",
        }
    bundle = _select_bundle(bundles, iec_geo=iec_geo, shell_envelope_m=shell_map)
    assert bundle is not None
    ghash = geom_hashes.get(bundle.candidate.candidate_id, "")
    bindings = build_candidate_rating_bindings(
        bundle,
        space_hash=space_hash,
        t168_digest=t168_digest,
        normalized=normalized,
        handoff=handoff,
        provider=provider,
        geometry_projection_hash=ghash,
    )
    iec_native_normalized = normalized
    production_mode = "IEC_NATIVE_OPERATING"
    if bindings is None:
        tube_t = case.tube_side.inlet_temperature_k
        assert tube_t is not None
        tube_for_handoff = (
            tube_t if tube_t <= V08_THERMAL_BINDING_TUBE_K else V08_THERMAL_BINDING_TUBE_K
        )
        case_proxy = case.model_copy(
            deep=True,
            update={
                "tube_side": case.tube_side.model_copy(
                    update={
                        "inlet_temperature_k": tube_for_handoff,
                        "mass_flow_kg_s": HYDRAULIC_PROXY_TUBE_FLOW_KG_S,
                    }
                ),
                "shell_side": case.shell_side.model_copy(
                    update={"mass_flow_kg_s": HYDRAULIC_PROXY_SHELL_FLOW_KG_S}
                ),
                "target_duty_w": Decimal("330000"),
            },
        )
        pipe_proxy = validate_and_build_solver_handoff(case_proxy, provider=provider)
        sh2, dh2, bundles2, gh2 = enumerate_structural_bundles_for_space(
            pipe_proxy.normalized,
            pipe_proxy.handoff,
            discrete_space_path=DEFAULT_V08_DISCRETE_SPACE_PATH,
            max_valid=64,
        )
        bundle = _select_bundle(bundles2, iec_geo=iec_geo, shell_envelope_m=shell_map)
        if bundle is None:
            return {
                "iec_id": iec_id,
                "production_executed": False,
                "blocker": "BINDINGS_BLOCKED",
            }
        bindings_proxy = build_candidate_rating_bindings(
            bundle,
            space_hash=sh2,
            t168_digest=dh2,
            normalized=pipe_proxy.normalized,
            handoff=pipe_proxy.handoff,
            provider=provider,
            geometry_projection_hash=gh2.get(bundle.candidate.candidate_id, ""),
        )
        if bindings_proxy is None:
            return {
                "iec_id": iec_id,
                "production_executed": False,
                "blocker": "BINDINGS_BLOCKED",
            }
        bindings = dataclasses.replace(
            bindings_proxy,
            normalized=iec_native_normalized,
            target_duty_w=iec_native_normalized.target_duty_w,
            engineering_case_id=iec_native_normalized.engineering_case_id,
        )
        normalized = iec_native_normalized
        production_mode = "HYDRAULIC_BINDING_PROXY_IEC_NATIVE_THERMAL"
    geom_snap = candidate_geometry_snapshot(bindings)
    thermal_v09 = rate_candidate_engineering_kernel_v09(bindings, normalized, provider=provider)
    thermal_v08 = rate_candidate_engineering_kernel_v1(bindings, normalized, provider=provider)
    joint = None
    joint_hydraulic_blocker: str | None = None
    try:
        joint = evaluate_kernel_joint_hydraulics(bindings, thermal_v09, provider=provider)
    except (ValueError, TypeError) as exc:
        joint_hydraulic_blocker = str(exc)
    t037_clean = evaluate_binding_task037(bindings, fouling_scenario="CLEAN")
    t037_foul = evaluate_binding_task037(bindings, fouling_scenario="T039_DEMO_FOULING")

    ref_thermal = iec.get("thermal_results", {})
    ref_hyd = iec.get("hydraulic_results", {})
    iec_geo = iec["geometry"]
    ref_tube_count = iec_geo.get("tube_count")
    act_tube_count = int(geom_snap.get("physical_tube_count", "0"))

    g06: dict[str, Any] = {
        "kernel_fouling_scenario_fixed": "CLEAN",
        "task037_clean_status": t037_clean.status,
        "task037_foul_status": t037_foul.status,
        "resistance_field_u_clean_outer_semantic": "INCLUDES_FOULING_TERMS_FROM_SELECTED_TASK037_SCENARIO",
        "production_u_reported": (
            float(thermal_v09.resistance.u_clean_outer_w_m2_k) if thermal_v09.resistance else None
        ),
    }
    if (
        thermal_v09.resistance
        and t037_clean.raw
        and thermal_v09.tube_htc_w_m2_k
        and thermal_v09.shell_htc_w_m2_k
    ):
        t025 = bindings.bundle.bundle.task025_result
        a_i = Decimal(str(t025.internal_heat_transfer_surface_area_m2))
        d_o = Decimal(str(bindings.bundle.candidate.tube_outer_diameter_m))
        d_i = Decimal(str(bindings.bundle.bundle.task025_result.hydraulic_diameter_m))
        audit = _outer_area_audit(
            d_o=d_o,
            d_i=d_i,
            h_i=Decimal(str(thermal_v09.tube_htc_w_m2_k)),
            h_o=Decimal(str(thermal_v09.shell_htc_w_m2_k)),
            k_wall=Decimal(t037_clean.wall_conductivity_w_m_k or "16"),
            r_fi_inner=Decimal(t037_clean.inside_fouling_resistance_m2_k_w or "0"),
            r_fo=Decimal(t037_clean.outside_fouling_resistance_m2_k_w or "0"),
            a_i=a_i,
        )
        g06["outer_area_baseline_audit_clean"] = audit
        if t037_foul.raw:
            audit_f = _outer_area_audit(
                d_o=d_o,
                d_i=d_i,
                h_i=Decimal(str(thermal_v09.tube_htc_w_m2_k)),
                h_o=Decimal(str(thermal_v09.shell_htc_w_m2_k)),
                k_wall=Decimal(t037_foul.wall_conductivity_w_m_k or "16"),
                r_fi_inner=Decimal(t037_foul.inside_fouling_resistance_m2_k_w or "0"),
                r_fo=Decimal(t037_foul.outside_fouling_resistance_m2_k_w or "0"),
                a_i=a_i,
            )
            g06["outer_area_baseline_audit_demo_fouling"] = audit_f
            g06["u_fouled_lt_u_clean"] = float(audit_f["U_fouled_outer_w_m2_k"]) < float(
                audit["U_clean_outer_w_m2_k"]
            )

    a3_rows: list[dict[str, Any]] = []
    q_act = float(thermal_v09.q_w) if thermal_v09.q_w else None
    a3_rows.append(
        _compare_row(
            bench_id=iec_id,
            quantity="Q",
            unit="W",
            ref=ref_thermal.get("q_w"),
            source=f"{iec_id}-reference.json",
            actual=q_act,
            tol="PROPOSED: max(1 W, 1% ref) — EPS_BENCH_THERMAL",
            tol_source="V09-02-accuracy-threshold-register-r2.json",
            applicability="DEVICE",
            root_cause=(
                "GEOMETRY_MAPPING_DELTA"
                if ref_tube_count and act_tube_count != ref_tube_count
                else "CORRELATION_OR_ARRANGEMENT_DELTA"
            ),
        )
    )
    u_ref = ref_thermal.get("u_clean_outer_w_m2_k") or ref_thermal.get("u_fouled_outer_w_m2_k")
    u_act = float(thermal_v09.resistance.u_clean_outer_w_m2_k) if thermal_v09.resistance else None
    a3_rows.append(
        _compare_row(
            bench_id=iec_id,
            quantity="U_outer",
            unit="W/m2/K",
            ref=u_ref,
            source=f"{iec_id}-reference.json",
            actual=u_act,
            tol="PROPOSED: 2% rel EPS_MODEL_THERMAL",
            tol_source="Charter R2 §4.3",
            applicability="DEVICE",
            root_cause="DTO_SEMANTIC_DEFECT"
            if g06["resistance_field_u_clean_outer_semantic"].startswith("INCLUDES")
            else "CORRELATION_DIFFERENCE",
        )
    )
    hi_ref = ref_thermal.get("hi_w_m2_k")
    hi_act = float(thermal_v09.tube_htc_w_m2_k) if thermal_v09.tube_htc_w_m2_k else None
    a3_rows.append(
        _compare_row(
            bench_id=iec_id,
            quantity="h_tube",
            unit="W/m2/K",
            ref=hi_ref,
            source="independent IEC reference",
            actual=hi_act,
            tol="PROPOSED: per-source band",
            tol_source="threshold register",
            applicability="DEVICE",
            root_cause="CORRELATION_DIFFERENCE",
        )
    )
    ho_ref = ref_thermal.get("ho_w_m2_k")
    ho_act = float(thermal_v09.shell_htc_w_m2_k) if thermal_v09.shell_htc_w_m2_k else None
    a3_rows.append(
        _compare_row(
            bench_id=iec_id,
            quantity="h_shell",
            unit="W/m2/K",
            ref=ho_ref,
            source="independent IEC reference",
            actual=ho_act,
            tol="PROPOSED: per-source band",
            tol_source="threshold register",
            applicability="DEVICE",
            root_cause="BELL_DELAWARE_APPLICABILITY",
        )
    )

    a4_rows: list[dict[str, Any]] = []
    tube_dp_ref = ref_hyd.get("tube_internals", {}).get("dp_internals_pa")
    tube_dp_act = None
    if joint is not None and joint.task174_partial:
        tube_dp_act = float(joint.task174_partial.tube_dp_pa)
    a4_rows.append(
        _compare_row(
            bench_id=iec_id,
            quantity="tube_internals_dp",
            unit="Pa",
            ref=tube_dp_ref,
            source=f"{iec_id}-reference.json",
            actual=tube_dp_act,
            tol="PROPOSED: max(50 Pa, 5% ref)",
            tol_source="Charter R2 §4.4",
            applicability="DEVICE",
            root_cause="PATH_DEFINITION_DELTA",
        )
    )
    shell_dp_ref = ref_hyd.get("shell_bell_delaware_dp_pa", {}).get("dp_total_internals_pa")
    shell_dp_act = (
        float(joint.task174_partial.shell_dp_pa)
        if joint is not None and joint.task174_partial
        else None
    )
    a4_rows.append(
        _compare_row(
            bench_id=iec_id,
            quantity="shell_internals_dp",
            unit="Pa",
            ref=shell_dp_ref,
            source=f"{iec_id}-reference.json",
            actual=shell_dp_act,
            tol="PROPOSED: max(50 Pa, 5% ref)",
            tol_source="Charter R2 §4.4",
            applicability="DEVICE",
            root_cause="BELL_DELAWARE_APPLICABILITY",
        )
    )

    return {
        "iec_id": iec_id,
        "production_executed": True,
        "production_mode": production_mode,
        "iec_native_inlet_temperature_k": {
            "tube": str(case.tube_side.inlet_temperature_k),
            "shell": str(case.shell_side.inlet_temperature_k),
        },
        "thermal_binding_outside_v08_envelope": thermal_binding_outside_envelope,
        "handoff_warnings": handoff_warnings,
        "rating_engine": OFFICIAL_RATING_ENGINE_KEY,
        "thermal_authority": thermal_v09.authority_id,
        "thermal_status": thermal_v09.status,
        "geometry_snapshot": geom_snap,
        "iec_reference_tube_count": ref_tube_count,
        "tube_count_match": ref_tube_count == act_tube_count if ref_tube_count else None,
        "g06_audit": g06,
        "a3_rows": a3_rows,
        "a4_rows": a4_rows,
        "joint_hydraulic_blocker": joint_hydraulic_blocker,
        "v08_v09_q_delta_w": (
            float(thermal_v09.q_w) - float(thermal_v08.q_w)
            if thermal_v09.q_w and thermal_v08.q_w
            else None
        ),
    }


def main() -> int:
    provider = CoolPropProvider()
    results = [run_bench(i, provider) for i in BENCH_CASE]
    a3 = {
        "matrix_id": "V09-02-A3-PRODUCTION-COMPARISON-MATRIX-R1",
        "threshold_frozen": False,
        "rows": [r for bench in results for r in bench.get("a3_rows", [])],
        "bench_summaries": results,
    }
    a4 = {
        "matrix_id": "V09-02-A4-PRODUCTION-COMPARISON-MATRIX-R1",
        "threshold_frozen": False,
        "rows": [r for bench in results for r in bench.get("a4_rows", [])],
        "bench_summaries": results,
    }
    g06 = {
        "audit_id": "V09-02-G06-FOULING-SEMANTIC-AUDIT-R1",
        "G06_STATUS": "PARTIAL",
        "root_cause": [
            "rate_candidate_engineering_kernel_v09 always calls evaluate_binding_task037(..., fouling_scenario='CLEAN')",
            "ThermalResistanceBreakdown.u_clean_outer_w_m2_k aggregates r_fi and r_fo from the active Task037 scenario into denominator",
            "No distinct U_fouled / fouling_scenario field on KernelThermalRatingResult DTO",
            "No FOULED rating path wired to bisection Q loop",
        ],
        "actual_computation_path": "Task166 shell HTC + Task026 tube HTC + Task037(CLEAN) + _resistance_network + UA·F·LMTD scalar Q bisection",
        "bench_results": [b.get("g06_audit") for b in results if b.get("production_executed")],
        "dto_proposal_path": "docs/tasks/evidence/V09-02-g06-dto-field-contract-proposal-r1.json",
        "model_corrections_required_before_g06_close": [
            "Expose fouling_scenario on provenance",
            "Split U_clean vs U_fouled naming in ThermalResistanceBreakdown",
            "Optional FOULED scenario rating only after threshold/authority freeze",
        ],
    }
    (EVIDENCE / "V09-02-a3-production-comparison-matrix-r1.json").write_text(
        json.dumps(a3, indent=2), encoding="utf-8"
    )
    (EVIDENCE / "V09-02-a4-production-comparison-matrix-r1.json").write_text(
        json.dumps(a4, indent=2), encoding="utf-8"
    )
    (EVIDENCE / "V09-02-g06-fouling-semantic-audit-r1.json").write_text(
        json.dumps(g06, indent=2), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "written_a3": str(EVIDENCE / "V09-02-a3-production-comparison-matrix-r1.json"),
                "written_a4": str(EVIDENCE / "V09-02-a4-production-comparison-matrix-r1.json"),
                "written_g06": str(EVIDENCE / "V09-02-g06-fouling-semantic-audit-r1.json"),
                "benches_executed": sum(1 for r in results if r.get("production_executed")),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
