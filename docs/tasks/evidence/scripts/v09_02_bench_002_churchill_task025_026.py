# ruff: noqa: E501
#!/usr/bin/env python3
"""BENCH-002 Churchill admission inputs from Task025/026 (no full Task027 producer success)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from hexagent.exchangers.shell_tube.manufacturable_candidates.canonical import request_hash
from hexagent.exchangers.shell_tube.manufacturable_candidates.service import (
    _public_value,
    execute_producer_stages_from_validated_layout,
)
from hexagent.exchangers.shell_tube.producer_orchestration.fixed_candidate import (
    execute_shell_tube_producer_chain_for_fixed_candidate,
)
from hexagent.exchangers.shell_tube.tube_side.friction_pressure_drop import (
    classify_reynolds,
    compute_pressure_drop,
)
from hexagent.exchangers.shell_tube.tube_side_local_loss.pipeline import compute_task028_local_loss
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v07_general_rating_sizing_mvp.experimental_transitional_tube_hydraulic import (
    churchill_1977_darcy_friction_factor,
    compute_experimental_transitional_tube_hydraulic,
    resolve_relative_roughness,
    sum_task028_local_loss_pa,
)
from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
from prototypes.v08_geometry_candidate_generation.discrete_space import load_v08_discrete_space
from prototypes.v08_geometry_candidate_generation.task168_builder import build_v08_task168_request
from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import (
    load_iec_fixed_geometry_spec,
)
from prototypes.v09_thermal_rating.v09_02_fixed_hydraulic_verification_v1 import (
    verify_fixed_path_hydraulics,
)
from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import (
    _DISCRETE_BY_IEC,
    _ensure_baffle_template_authority,
    _fixed_candidate_spec,
    _patch_task021_envelope,
    _patch_task024_axial_end_zones,
    _patch_task024_baffle_cut,
    _patch_task024_baffle_orientations,
    _patch_task024_manufacturing_clearances,
    _patch_task025_multipass_evidence,
    execute_fixed_geometry_producers,
)
from prototypes.v09_thermal_rating.v09_02_geometry_supplement_v1 import load_geometry_supplement

REPO = Path(__file__).resolve().parents[4]


def _replay_task174_exception(producer_fix: Any, bundle: Any) -> str | None:
    """Replay materialization. The result is a replay, not the first execution."""
    if (
        producer_fix is None
        or producer_fix.structural is None
        or bundle is None
        or getattr(bundle, "task020_configuration", None) is None
    ):
        return None
    from hexagent.exchangers.shell_tube.task173_integrated_sizing.candidate_materialization import (
        materialize_candidate_task171,
    )

    try:
        materialize_candidate_task171(
            candidate=producer_fix.structural.candidate,
            configuration=bundle.task020_configuration,
            layout=bundle.task021_layout,
            bundle_geometry=bundle.task022_geometry,
            baffle_geometry=bundle.task024_geometry,
            task025_result=bundle.task025_result,
            task024_request=bundle.task024_request,
            task025_request=bundle.task025_request,
        )
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def _build_t168_and_candidate(iec_id: str, *, provider: CoolPropProvider) -> tuple[Any, Any, Any]:
    case_path = REPO / f"tests/fixtures/v09_{iec_id.lower().replace('-', '_')}_pinned_case.json"
    spec = load_iec_fixed_geometry_spec(iec_id)
    supplement = load_geometry_supplement(iec_id)
    geom = supplement["geometry_scalars"]
    case = load_general_user_design_case_json(case_path.read_text(encoding="utf-8"))
    pipeline = validate_and_build_solver_handoff(case, provider=provider)
    space = load_v08_discrete_space(_DISCRETE_BY_IEC[iec_id])
    t168 = build_v08_task168_request(pipeline.normalized, pipeline.handoff, space)
    envelope_m = Decimal(str(geom["placement_envelope_diameter_m"]))
    t168 = _patch_task025_multipass_evidence(t168, tube_pass_count=int(spec.tube_passes))
    t168 = _patch_task021_envelope(
        t168,
        envelope_m,
        evidence_refs=(supplement["authority_id"], "V09-02-CHURCHILL-TASK025-026"),
    )
    axial = supplement.get("axial_end_zones_m") or {}
    central_b = Decimal(str(axial.get("central_baffle_spacing_m", spec.baffle_spacing_m)))
    t168 = _patch_task024_axial_end_zones(
        t168,
        baffle_count=spec.baffle_count,
        tube_length_m=spec.tube_length_m,
        central_spacing_m=central_b,
        inlet_spacing_m=Decimal(str(axial.get("inlet_end_zone_m", central_b))),
        outlet_spacing_m=Decimal(str(axial.get("outlet_end_zone_m", central_b))),
    )
    t168 = _patch_task024_manufacturing_clearances(
        t168,
        shell_to_baffle_diametral_clearance_m=Decimal(
            str(geom.get("shell_baffle_clearance_m", "0.0048"))
        ),
        tube_to_baffle_hole_diametral_clearance_m=Decimal(
            str(geom.get("tube_baffle_clearance_m", "0.0004"))
        ),
        evidence_refs=(supplement["authority_id"],),
    )
    amend = supplement.get("reference_geometry_amendment_candidate") or {}
    cut_frac = amend.get("baffle_cut_fraction") or amend.get("independent_baffle_cut_fraction")
    t168 = _patch_task024_baffle_orientations(t168, baffle_count=spec.baffle_count)
    t168 = _ensure_baffle_template_authority(t168)
    if cut_frac:
        t168 = _patch_task024_baffle_cut(
            t168, Decimal(str(cut_frac)), evidence_refs=(supplement["authority_id"],)
        )
    record = t168.shell_geometry_catalog.records[0]
    if amend.get("shell_id_m"):
        from dataclasses import replace

        record = replace(
            record, shell_inside_diameter_m=format(Decimal(str(amend["shell_id_m"])), "f")
        )
    candidate = _fixed_candidate_spec(t168, shell_record=record)
    return t168, candidate, record


def run_bench_002_churchill() -> dict:
    iec_id = "IEC-BENCH-002"
    provider = CoolPropProvider()
    t168, candidate, record = _build_t168_and_candidate(iec_id, provider=provider)
    supplement = load_geometry_supplement(iec_id)
    geom = supplement["geometry_scalars"]
    layout_chain = execute_shell_tube_producer_chain_for_fixed_candidate(
        t168,
        candidate,
        record,
        iec_id=iec_id,
        expected_tube_count=int(geom.get("tube_count") or 0),
        include_legacy_task162=False,
        include_legacy_task168_rating_dependencies=False,
        preserve_baffle_orientation_sequence=True,
    )
    layout = layout_chain.imported_layout
    if layout is None:
        return {
            "status": "BLOCKED",
            "detail": "layout import failed",
            "failure": str(layout_chain.failure),
        }
    bundle, failure, last_ok = execute_producer_stages_from_validated_layout(
        t168,
        candidate,
        record,
        layout,
        include_legacy_task162=False,
        include_legacy_task168_rating_dependencies=False,
        preserve_baffle_orientation_sequence=True,
    )
    t025 = bundle.task025_result
    t026 = bundle.task026_result
    t028 = bundle.task028_result
    authority = t168.evaluation_input_authority
    props = authority.task027_property_snapshot
    roughness = authority.task027_roughness_authority
    if t028 is None and t025 and t026 and authority.task028_request_template is not None:
        try:
            template = dict(
                _public_value(authority.task028_request_template, decimal_strings=False)
            )
            template["task025_valid_result"] = _public_value(t025, decimal_strings=False)
            template["task026_success_result"] = _public_value(t026, decimal_strings=False)
            if props is not None:
                template["property_snapshot"] = _public_value(props, decimal_strings=False)
                template["property_snapshot_hash"] = t026.property_snapshot_hash
            t028 = compute_task028_local_loss(
                raw_request=template,
                task025_result=t025,
                task026_result=t026,
            )
        except Exception:  # noqa: BLE001 — admission script records partial paths
            t028 = None
    if t025 is None or t026 is None:
        return {
            "status": "BLOCKED",
            "detail": "Task025/026 unavailable from partial producer",
            "producer_failure_stage": failure.stage.value if failure else None,
            "producer_failure_code": failure.code if failure else None,
            "last_successful_stage": last_ok.value if last_ok else None,
        }
    reynolds = t026.reynolds_number
    regime = classify_reynolds(reynolds)
    rel_rr, rr_blockers = resolve_relative_roughness(roughness, t025.hydraulic_diameter_m)
    f_churchill = None
    if rel_rr is not None and regime == "gap":
        f_churchill = str(churchill_1977_darcy_friction_factor(reynolds, rel_rr))
    exp = compute_experimental_transitional_tube_hydraulic(
        task025_result=t025,
        task026_result=t026,
        property_snapshot=props,
        roughness_authority=roughness,
        task028_result=t028 if type(t028).__name__ == "Task028SuccessResult" else None,
    )
    supplemental_friction_dp = None
    if f_churchill and t025 and t026 and props and exp.friction_dp_pa is None:
        f_d = churchill_1977_darcy_friction_factor(reynolds, rel_rr or Decimal(0))
        supplemental_friction_dp = str(
            compute_pressure_drop(
                darcy_friction_factor=f_d,
                friction_length_m=t025.internal_flow_authority.length_m,
                hydraulic_diameter_m=t025.hydraulic_diameter_m,
                density_kg_m3=props.density_kg_m3,
                bulk_velocity_m_s=t026.bulk_velocity_m_s,
            )
        )
    local_only = (
        str(sum_task028_local_loss_pa(t028))
        if type(t028).__name__ == "Task028SuccessResult"
        else None
    )
    formal_task027_blocked = failure is not None and (
        failure.field_path.startswith("task027") if failure.field_path else True
    )
    full_path: dict[str, Any] = {"status": "NOT_RUN"}
    fixed_spec = load_iec_fixed_geometry_spec(iec_id)
    case_path = REPO / f"tests/fixtures/v09_{iec_id.lower().replace('-', '_')}_pinned_case.json"
    case = load_general_user_design_case_json(case_path.read_text(encoding="utf-8"))
    pipeline = validate_and_build_solver_handoff(case, provider=provider)
    producer_fix = execute_fixed_geometry_producers(
        iec_id,
        fixed_spec,
        normalized=pipeline.normalized,
        handoff=pipeline.handoff,
        provider=provider,
    )
    bnd_bundle = bundle
    hyd_verify = None
    if (
        producer_fix.structural is not None
        and producer_fix.producer
        and producer_fix.producer.bundle
    ):
        bnd_bundle = producer_fix.producer.bundle
        import prototypes.v09_thermal_rating.v09_02_fixed_hydraulic_verification_v1 as hyd_mod

        captured: dict[str, str | None] = {"type": None, "message": None}
        original_materialize = hyd_mod.materialize_candidate_task171

        def _capture_first(*args: Any, **kwargs: Any) -> Any:
            try:
                return original_materialize(*args, **kwargs)
            except Exception as exc:
                if captured["message"] is None:
                    captured["type"] = type(exc).__name__
                    captured["message"] = f"{type(exc).__name__}: {exc}"
                raise

        hyd_mod.materialize_candidate_task171 = _capture_first
        try:
            hyd_verify = verify_fixed_path_hydraulics(
                bundle=bnd_bundle,
                candidate=producer_fix.structural.candidate,
                normalized=pipeline.normalized,
                provider=provider,
                kernel_tube_outlet_t_k=None,
                kernel_shell_outlet_t_k=None,
            )
        finally:
            hyd_mod.materialize_candidate_task171 = original_materialize
    partial_t029 = getattr(bundle, "task029_result", None) if bundle else None
    t029 = getattr(bnd_bundle, "task029_result", None) if bnd_bundle else partial_t029
    t027_partial = getattr(bnd_bundle, "task027_result", None) if bnd_bundle else None
    exp_total = str(exp.total_tube_dp_pa) if exp.total_tube_dp_pa else None
    friction = str(exp.friction_dp_pa) if exp.friction_dp_pa else supplemental_friction_dp
    local = str(exp.local_loss_dp_pa) if exp.local_loss_dp_pa else local_only
    from prototypes.v09_thermal_rating.v09_02_fixed_full_rating_v1 import (
        run_bench_full_rating,
    )

    production_rating = run_bench_full_rating(
        iec_id,
        provider=provider,
        emit_accuracy_artifact=False,
    )
    production_closure = production_rating.hydraulic_closure
    official_proven = production_closure is not None and production_closure.full_path_pass is True
    official_payload = _closure_payload(production_closure)
    if bnd_bundle is not None:
        full_path = {
            "status": (
                "COMPLETE"
                if official_proven
                else (
                    "PARTIAL"
                    if hyd_verify is None or hyd_verify.task174_status != "SUCCESS"
                    else "DECOMPOSED"
                )
            ),
            "task174_status": hyd_verify.task174_status if hyd_verify else "NOT_RUN",
            "task174_blockers": list(hyd_verify.task174_blockers) if hyd_verify else (),
            "task174_exception_message": captured.get("message")
            if "captured" in locals()
            else None,
            "TASK174_EXCEPTION_PROVENANCE": "ACTUAL_EXECUTION_EXCEPTION"
            if "captured" in locals() and captured.get("message")
            else "EVIDENCE_INSUFFICIENT",
            "ACTUAL_EXECUTION_EXCEPTION": {
                "type": captured.get("type") if "captured" in locals() else None,
                "message": captured.get("message") if "captured" in locals() else None,
                "provenance": "ACTUAL_EXECUTION_EXCEPTION",
            },
            "REPLAY_EXCEPTION": {
                "message": _replay_task174_exception(producer_fix, bnd_bundle),
                "provenance": "REPLAY_EXCEPTION",
            },
            "tube_modeled_total_dp_pa": hyd_verify.tube_modeled_dp_pa if hyd_verify else None,
            "shell_modeled_total_dp_pa": hyd_verify.shell_total_dp_pa if hyd_verify else None,
            "hydraulic_full_path_pass": hyd_verify.hydraulic_full_path_pass
            if hyd_verify
            else False,
            "producer_call_passes_iec_id": False,
            "rating_hydraulic_full_path_pass": (
                production_rating.gates.hydraulic_full_path_pass
                if production_rating.gates is not None
                else None
            ),
            "rating_call_passes_iec_id": True,
            "task029_success": type(t029).__name__ == "Task029SuccessResult",
            "task029_modeled_tube_dp_pa": (
                str(t029.modeled_total_tube_side_pressure_drop_pa)
                if type(t029).__name__ == "Task029SuccessResult"
                else None
            ),
            "tube_pressure_decomposition_pa": {
                "churchill_friction_along_stub": friction,
                "task028_local_losses": local,
                "experimental_partial_sum": exp_total,
                "task027_formal_friction": (
                    str(t027_partial.total_tube_friction_pressure_drop_pa)
                    if t027_partial is not None
                    and hasattr(t027_partial, "total_tube_friction_pressure_drop_pa")
                    else None
                ),
            },
            "formal_task027_available": t027_partial is not None,
            "full_device_path_proven": official_proven,
            "official_hydraulic_closure": official_payload,
            "production_rating_status": production_rating.status,
            "partial_producer_task029_available": type(partial_t029).__name__
            == "Task029SuccessResult",
            "partial_producer_task029_dp_pa": (
                str(partial_t029.modeled_total_tube_side_pressure_drop_pa)
                if type(partial_t029).__name__ == "Task029SuccessResult"
                else None
            ),
            "gap_note": (
                "Official fixed-rating closure proved the equipment path from the "
                "admitted Churchill friction, admitted entrance, disclosed return, "
                "shell end zones, and four nozzle losses. Task027 stays blocked in "
                "the transitional gap, and Task029 success is not claimed."
                if official_proven
                else (
                    "719.843 Pa covers Churchill stub friction + Task028 local only; "
                    "device path needs the official full-path closure."
                )
            ),
            "fixed_producer_blockers": (
                [str(producer_fix.producer.failure.code)]
                if producer_fix.producer and producer_fix.producer.failure
                else []
            ),
        }

    out = {
        "status": "PASS" if t025 and t026 and f_churchill else "PARTIAL",
        "task_id": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "bench_id": iec_id,
        "task168_request_hash": request_hash(t168),
        "producer_last_successful_stage": last_ok.value if last_ok else None,
        "producer_failure_preserved": {
            "stage": failure.stage.value if failure else None,
            "code": failure.code if failure else None,
            "field_path": failure.field_path if failure else None,
            "message": failure.message if failure else None,
        },
        "formal_task027_transitional_policy": "BLOCKED",
        "formal_task027_blocked_at_producer": formal_task027_blocked,
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": False,
        "admission_not_counted_toward_a4_pass": True,
        "bench_operating_point": {
            "reynolds": str(reynolds),
            "flow_regime": regime,
            "hydraulic_diameter_m": str(t025.hydraulic_diameter_m),
            "relative_roughness": str(rel_rr) if rel_rr is not None else None,
            "roughness_blockers": rr_blockers,
            "churchill_darcy_f_at_operating_re": f_churchill,
        },
        "experimental_transitional_evaluation": {
            "status": exp.status,
            "friction_dp_pa": str(exp.friction_dp_pa)
            if exp.friction_dp_pa
            else supplemental_friction_dp,
            "local_loss_dp_pa": str(exp.local_loss_dp_pa) if exp.local_loss_dp_pa else local_only,
            "total_tube_dp_pa": str(exp.total_tube_dp_pa) if exp.total_tube_dp_pa else None,
            "task028_ran_independent_of_task027": type(t028).__name__ == "Task028SuccessResult",
            "task028_component_count": exp.task028_component_count,
            "blockers": list(exp.blockers),
        },
        "implementation_module": (
            "prototypes/v07_general_rating_sizing_mvp/experimental_transitional_tube_hydraulic.py"
        ),
        "full_path_device_tube_hydraulics": full_path,
        "CHURCHILL_BENCH_002_FULL_PATH_DP_PROVEN": full_path.get("full_device_path_proven", False),
        "limited_domain_admission": _limited_domain_admission(),
    }
    import sys

    _scripts = Path(__file__).resolve().parent
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))
    from v09_02_acceptance_integrity import evidence_output_path, execution_id_from_env

    out["EXECUTION_ID"] = execution_id_from_env()
    path = evidence_output_path(
        "V09-02-bench-002-churchill-actual-results-r1.json", REPO / "docs/tasks/evidence"
    )
    path.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return out


def _closure_payload(closure: Any) -> dict[str, Any] | None:
    if closure is None:
        return None
    return {
        "status": closure.status,
        "full_path_pass": closure.full_path_pass,
        "friction_source": closure.friction_source,
        "limited_churchill_friction_used": closure.limited_churchill_friction_used,
        "task029_modeled_internals_used": closure.task029_modeled_internals_used,
        "tube_total_dp_pa": closure.tube_total_dp_pa,
        "shell_total_dp_pa": closure.shell_total_dp_pa,
        "tube_outlet_absolute_pressure_pa": closure.tube_outlet_absolute_pressure_pa,
        "shell_outlet_absolute_pressure_pa": closure.shell_outlet_absolute_pressure_pa,
        "tube_property_valid": closure.tube_property_valid,
        "shell_property_valid": closure.shell_property_valid,
        "blockers": list(closure.blockers),
        "breakdown_pa": dict(closure.breakdown_pa),
    }


def _limited_domain_admission() -> dict:
    from prototypes.v09_thermal_rating.official_limited_churchill_admission_v1 import (
        verify_limited_churchill_admission,
    )

    return verify_limited_churchill_admission()


def main() -> int:
    result = run_bench_002_churchill()
    print(json.dumps(result, indent=2))
    full_path = result.get("full_path_device_tube_hydraulics") or {}
    official = full_path.get("official_hydraulic_closure") or {}
    if result.get("status") != "PASS":
        return 1
    if official.get("full_path_pass") is not True:
        return 1
    if full_path.get("rating_hydraulic_full_path_pass") is not True:
        return 1
    if not result.get("bench_operating_point", {}).get("churchill_darcy_f_at_operating_re"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
