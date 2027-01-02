# ruff: noqa: E501
#!/usr/bin/env python3
"""P330 engineering candidates A/B/C — paired ladder geometry (isolated trial)."""

from __future__ import annotations

import itertools
import json
from decimal import Decimal
from pathlib import Path

from hexagent.engineering_compute.constants import OFFICIAL_RATING_ENGINE_KEY
from hexagent.engineering_compute.prototype_adapter import rate_candidate_for_official_engine
from hexagent.exchangers.shell_tube.manufacturable_candidates import service as mc
from hexagent.exchangers.shell_tube.manufacturable_candidates.canonical import (
    request_hash as task168_request_hash_digest,
)
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_geometry_candidate_generation.discrete_space import (
    TubeBaffleLadderStep,
    V08DiscreteSpaceAuthority,
)
from prototypes.v08_geometry_candidate_generation.p330_fixed_layout_producer_v08 import (
    P330_PHYSICAL_TUBE_COUNT,
    geometry_projection_hash_for,
    patch_candidate_from_spec,
    resolve_bell_task024_cut,
    run_fixed_layout_producer,
    space_hash,
    structural_bundle_for_rating,
)
from prototypes.v08_geometry_candidate_generation.task168_builder import (
    build_v08_task168_request,
    filter_discrete_space_by_envelope,
)
from prototypes.v08_thermal_rating.axial_rating_engine_v1 import (
    build_candidate_rating_bindings,
    load_case_bindings,
)
from prototypes.v08_thermal_rating.case_identity_v08 import FIXTURE_330
from prototypes.v08_thermal_rating.v08_kernel_hydraulic_integration_v1 import (
    evaluate_kernel_joint_hydraulics,
)

REPO = Path(__file__).resolve().parents[4]
TUBE_DP_MAX = Decimal("1150")
SHELL_DP_MAX = Decimal("1180")
TARGET_Q_W = Decimal("330000")

_PLACEHOLDER_CUT = Decimal("0.25")

CANDIDATES = (
    {
        "candidate_id": "P330-CANDIDATE-A",
        "shell_m": "0.58",
        "tube_length_m": "5.0",
        "baffle_count": 7,
        "baffle_spacing_m": "0.625",
    },
    {
        "candidate_id": "P330-CANDIDATE-B",
        "shell_m": "0.58",
        "tube_length_m": "5.0",
        "baffle_count": 9,
        "baffle_spacing_m": "0.500",
    },
    {
        "candidate_id": "P330-CANDIDATE-C",
        "shell_m": "0.58",
        "tube_length_m": "4.5",
        "baffle_count": 9,
        "baffle_spacing_m": "0.450",
    },
)


def _trial_space(spec: dict, cut: Decimal) -> V08DiscreteSpaceAuthority:
    base = json.loads(
        (REPO / "docs/tasks/evidence/V08-02-general-geometry-discrete-space-r1.json").read_text()
    )
    tg = base["tube_geometry"]
    step = TubeBaffleLadderStep(
        tube_length_m=Decimal(spec["tube_length_m"]),
        baffle_spacing_m=Decimal(spec["baffle_spacing_m"]),
        baffle_count=int(spec["baffle_count"]),
    )
    return V08DiscreteSpaceAuthority(
        authority_id=f"V09-02-P330-TRIAL-{spec['candidate_id']}",
        authority_version="isolated-trial-not-production",
        source_class="OWNER_PROPOSAL_UNAUTHORIZED",
        approval_status="PENDING",
        evidence_refs=("V09-02-p330-unauthorized-discrete-supplement-proposal-r1.json",),
        tube_outer_diameter_m=Decimal(str(tg["tube_outer_diameter_m"])),
        tube_wall_thickness_m=Decimal(str(tg["tube_wall_thickness_m"])),
        tube_pitch_m=Decimal(str(tg["tube_pitch_m"])),
        tube_layout=str(tg["tube_layout"]),
        tube_pass_counts=(1,),
        shell_inside_diameters_m=(Decimal(spec["shell_m"]),),
        tube_baffle_ladder=(step,),
        baffle_type="SINGLE_SEGMENTAL",
        baffle_cut=cut,
        construction_family="FIXED_TUBESHEET",
        content_hash=spec["candidate_id"],
    )


def _serialize_rejection(record) -> dict:
    return {
        "candidate_id": record.candidate_id,
        "failure_stage": record.failure_stage,
        "reason_codes": list(record.reason_codes),
        "evidence": dict(record.evidence) if record.evidence else {},
    }


def _task174_block_record(candidate, bundle) -> dict:
    from hexagent.exchangers.shell_tube.task173_integrated_sizing.candidate_materialization import (
        materialize_candidate_task171,
    )
    from hexagent.exchangers.shell_tube.task173_integrated_sizing.service import (
        _candidate_request_for_task174,
    )
    from hexagent.exchangers.shell_tube.task174_hydraulic_orchestration import (
        Task174NativeOutputs,
    )
    from hexagent.exchangers.shell_tube.task174_hydraulic_orchestration import (
        validate_candidate_request as validate_task174_candidate,
    )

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
    except ValueError as exc:
        return {"task171_error": str(exc)}
    t174 = validate_task174_candidate(
        _candidate_request_for_task174(candidate, bundle, topology),
        Task174NativeOutputs(
            task029=bundle.task029_result,
            task034=None,
            task166=bundle.task166_result,
        ),
    )
    return {
        "task174_status": getattr(t174, "status", None),
        "task174_blockers": [
            {"code": item.code, "scope": item.scope, "consumer": item.consumer}
            for item in getattr(t174, "blockers", ())
        ],
    }


def run_candidate(spec: dict) -> dict:
    provider = CoolPropProvider()
    normalized, handoff, _ = load_case_bindings(FIXTURE_330, provider=provider)
    rejections: list[dict] = []
    filtered, _env_msgs = filter_discrete_space_by_envelope(
        _trial_space(spec, _PLACEHOLDER_CUT), normalized.design_envelope
    )
    try:
        t168 = build_v08_task168_request(normalized, handoff, filtered)
    except Exception as exc:  # noqa: BLE001
        return {
            "spec": spec,
            "status": "BINDING_BLOCKED",
            "detail": str(exc),
            "rejections": rejections,
            "joint_qualified": False,
        }
    auth = mc._authority_map(t168)
    dims = tuple(
        mc._sort_values(auth[r].values) for r in mc.DIMENSION_ORDER if r != "SHELL_GEOMETRY_ID"
    )
    combo = next(
        c
        for c in itertools.product(t168.shell_geometry_catalog.records, *dims)
        if str(c[0].shell_inside_diameter_m) == spec["shell_m"]
    )
    record = combo[0]
    candidate = patch_candidate_from_spec(mc._candidate(t168, auth, record, tuple(combo[1:])), spec)
    resolved_cut, cut_meta = resolve_bell_task024_cut(t168, candidate, record)
    if resolved_cut is None:
        return {
            "spec": {**spec, **cut_meta},
            "status": "NO_TASK024_VALID_CUT_IN_BELL_DOMAIN",
            "physical_tube_count": P330_PHYSICAL_TUBE_COUNT,
            "joint_qualified": False,
        }
    spec = {
        **spec,
        "baffle_cut_from_coordinates": str(resolved_cut),
        "bell_cut_domain": "0<cut<0.5",
        **cut_meta,
    }
    filtered2, _ = filter_discrete_space_by_envelope(
        _trial_space(spec, resolved_cut), normalized.design_envelope
    )
    t168 = build_v08_task168_request(normalized, handoff, filtered2)
    candidate = patch_candidate_from_spec(
        mc._candidate(
            t168,
            mc._authority_map(t168),
            record,
            tuple(c[1:] for c in [combo])[0],
        ),
        spec,
    )
    digest = task168_request_hash_digest(t168)
    producer_out = run_fixed_layout_producer(t168, candidate, record, cut=resolved_cut)
    if producer_out.failure is not None or producer_out.bundle is None:
        fail = producer_out.failure
        return {
            "spec": spec,
            "status": "PRODUCER_BLOCKED",
            "physical_tube_count": P330_PHYSICAL_TUBE_COUNT,
            "producer_failure": (
                {
                    "stage": fail.stage.value,
                    "code": fail.code,
                    "field_path": fail.field_path,
                }
                if fail
                else None
            ),
            "joint_qualified": False,
            "rejections": rejections,
        }
    struct = structural_bundle_for_rating(candidate, record, producer_out.bundle, digest)
    geom_hash = geometry_projection_hash_for(candidate, P330_PHYSICAL_TUBE_COUNT)
    bindings = build_candidate_rating_bindings(
        struct,
        space_hash=space_hash(filtered2),
        t168_digest=digest,
        normalized=normalized,
        handoff=handoff,
        provider=provider,
        geometry_projection_hash=geom_hash,
    )
    if bindings is None:
        blocked = _task174_block_record(candidate, struct.bundle)
        return {
            "spec": spec,
            "status": "RATING_BINDING_BLOCKED",
            **blocked,
            "rejections": rejections,
            "joint_qualified": False,
        }
    thermal = rate_candidate_for_official_engine(
        bindings, normalized, provider=provider, rating_engine=OFFICIAL_RATING_ENGINE_KEY
    )
    hyd = evaluate_kernel_joint_hydraulics(bindings, thermal, provider=provider)
    report = hyd.hydraulic_report
    t174 = report.task174_partial if report else None
    tube_dp = Decimal(str(t174.tube_dp_pa)) if t174 else None
    shell_dp = Decimal(str(t174.shell_dp_pa)) if t174 else None
    full_path = []
    if report is not None:
        for scenario in report.scenarios:
            full_path.append(
                {
                    "scenario_key": scenario.scenario_key,
                    "tube_full_path_dp_pa": scenario.tube_full_path_dp_pa,
                    "shell_full_path_dp_pa": scenario.shell_full_path_dp_pa,
                    "tube_margin_pa": scenario.tube_margin_pa,
                    "shell_margin_pa": scenario.shell_margin_pa,
                    "full_path_feasible": scenario.full_path_feasible,
                    "shell_breakdown": dict(scenario.shell_breakdown),
                    "tube_breakdown": dict(scenario.tube_breakdown),
                }
            )
    nozzle = {
        "tube_inside_diameter_m": str(hyd.nozzle.tube_inside_diameter_m),
        "shell_inside_diameter_m": str(hyd.nozzle.shell_inside_diameter_m),
        "strict_velocity": hyd.nozzle.strict_velocity,
    }
    q_w = Decimal(str(thermal.q_w or 0))
    br = thermal.resistance
    joint = (
        thermal.status == "RATING_SUCCESS"
        and q_w >= TARGET_Q_W
        and tube_dp is not None
        and shell_dp is not None
        and tube_dp <= TUBE_DP_MAX
        and shell_dp <= SHELL_DP_MAX
        and hyd.joint_class == "FULL_E2E_SUCCESS"
    )
    return {
        "spec": spec,
        "status": "RATED",
        "t168_request_hash": digest,
        "geometry_projection_hash": geom_hash,
        "physical_tube_count": P330_PHYSICAL_TUBE_COUNT,
        "thermal_breakdown": {
            "q_w": thermal.q_w,
            "hi_w_m2_k": thermal.tube_htc_w_m2_k,
            "ho_w_m2_k": thermal.shell_htc_w_m2_k,
            "ua_w_per_k": thermal.ua_w_per_k,
            "f_correction_factor": thermal.f_correction_factor,
            "lmtd_k": thermal.lmtd_k,
            "u_clean_outer_w_m2_k": br.u_clean_outer_w_m2_k if br else None,
            "area_outer_m2": br.area_outer_m2 if br else None,
        },
        "tube_dp_pa": str(tube_dp) if tube_dp is not None else None,
        "shell_dp_pa": str(shell_dp) if shell_dp is not None else None,
        "full_path_scenarios": full_path,
        "nozzle": nozzle,
        "hydraulic_joint_class": hyd.joint_class,
        "hydraulic_blockers": list(hyd.blockers),
        "joint_qualified": joint,
        "rejections": rejections,
    }


def main() -> int:
    results = [run_candidate(spec) for spec in CANDIDATES]
    joint = sum(1 for r in results if r.get("joint_qualified"))
    payload = {
        "engineering_case_id": "HXFORGE_330KW_STRICT_DP",
        "P330_ACTUAL_RATED_TRIAL_COUNT": len(results),
        "P330_ACTUAL_JOINT_QUALIFIED_CANDIDATE_COUNT": joint,
        "candidates_abc": results,
        "production_search_domain_write_authorized": False,
    }
    out = REPO / "docs/tasks/evidence/V09-02-p330-candidates-abc-r1.json"
    out.write_text(
        json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8"
    )
    print(json.dumps({"written": str(out), "joint_qualified": joint}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
