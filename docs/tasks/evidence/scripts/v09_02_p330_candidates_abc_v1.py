# ruff: noqa: E501
#!/usr/bin/env python3
"""P330 engineering candidates A/B/C — paired ladder geometry (isolated trial)."""

from __future__ import annotations

import json
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path

from hexagent.engineering_compute.constants import OFFICIAL_RATING_ENGINE_KEY
from hexagent.engineering_compute.prototype_adapter import rate_candidate_for_official_engine
from hexagent.exchangers.shell_tube.manufacturable_candidates.canonical import (
    request_hash as task168_request_hash_digest,
)
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_geometry_candidate_generation.discrete_space import (
    TubeBaffleLadderStep,
    V08DiscreteSpaceAuthority,
)
from prototypes.v08_geometry_candidate_generation.generator import enumerate_structural_geometry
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

# Task024 audit band for tight 580 mm / 7–9 baffle trials (not production discrete cuts).
_TASK024_AUDIT_CUT_SEARCH = (
    Decimal("0.88"),
    Decimal("0.89"),
    Decimal("0.90"),
    Decimal("0.91"),
    Decimal("0.92"),
)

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
        tube_pass_counts=(1, 2),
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


def run_candidate(spec: dict) -> dict:
    provider = CoolPropProvider()
    normalized, handoff, _ = load_case_bindings(FIXTURE_330, provider=provider)
    rejections: list[dict] = []
    cut_attempts: list[str] = []
    enum = None
    filtered = None
    t168 = None
    digest = ""
    rated_bundle = None
    last_tube_side: dict | None = None
    for cut in _TASK024_AUDIT_CUT_SEARCH:
        cut_attempts.append(str(cut))
        filtered, env_msgs = filter_discrete_space_by_envelope(
            _trial_space(spec, cut), normalized.design_envelope
        )
        try:
            t168 = build_v08_task168_request(normalized, handoff, filtered)
        except Exception as exc:  # noqa: BLE001
            return {
                "spec": spec,
                "status": "BINDING_BLOCKED",
                "detail": str(exc),
                "baffle_cut_attempts": cut_attempts,
                "rejections": rejections,
                "joint_qualified": False,
            }
        digest = task168_request_hash_digest(t168)
        enum = enumerate_structural_geometry(t168, filtered, env_msgs, max_valid_candidates=8)
        rejections.extend(_serialize_rejection(r) for r in enum.rejections)
        if enum.valid_structural:
            spec = {**spec, "baffle_cut_task024_resolved": str(cut)}
            rated_bundle = (enum, t168, digest, filtered)
            break
        tube_side = [
            r
            for r in enum.rejections
            if r.failure_stage == "TUBE_SIDE" or "TUBE_SIDE" in str(r.evidence.get("blocker_code"))
        ]
        if tube_side and not any(r.failure_stage == "BAFFLE_GEOMETRY" for r in enum.rejections):
            last_tube_side = {
                "baffle_cut_task024_resolved": str(cut),
                "blocker": _serialize_rejection(tube_side[0]),
            }
    if rated_bundle is None:
        status = "TUBE_SIDE_PRODUCER_BLOCKED" if last_tube_side else "NO_STRUCTURAL_CANDIDATE"
        return {
            "spec": spec,
            "status": status,
            "baffle_cut_attempts": cut_attempts,
            "task025_task026_blocker": last_tube_side,
            "rejections": rejections,
            "joint_qualified": False,
        }
    enum, t168, digest, filtered = rated_bundle
    if enum is None or not enum.valid_structural:
        return {
            "spec": spec,
            "status": "NO_STRUCTURAL_CANDIDATE",
            "baffle_cut_attempts": cut_attempts,
            "rejections": rejections,
            "joint_qualified": False,
        }
    geom = {r.candidate_id: r.geometry_projection_hash for r in enum.candidate_records}
    bundle = enum.valid_structural[0]
    bindings = build_candidate_rating_bindings(
        bundle,
        space_hash=enum.space_hash,
        t168_digest=digest,
        normalized=normalized,
        handoff=handoff,
        provider=provider,
        geometry_projection_hash=geom.get(bundle.candidate.candidate_id, ""),
    )
    if bindings is None:
        return {
            "spec": spec,
            "status": "RATING_BINDING_BLOCKED",
            "rejections": rejections,
            "joint_qualified": False,
        }
    thermal = rate_candidate_for_official_engine(
        bindings, normalized, provider=provider, rating_engine=OFFICIAL_RATING_ENGINE_KEY
    )
    hyd = evaluate_kernel_joint_hydraulics(bindings, thermal, provider=provider)
    t174 = hyd.hydraulic_report.task174_partial if hyd.hydraulic_report else None
    tube_dp = Decimal(str(t174.tube_dp_pa)) if t174 else None
    shell_dp = Decimal(str(t174.shell_dp_pa)) if t174 else None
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
        "geometry_projection_hash": geom.get(bundle.candidate.candidate_id),
        "physical_tube_count": int(bundle.bundle.task021_layout.physical_tube_count)
        if bundle.bundle and bundle.bundle.task021_layout
        else None,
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
    out.write_text(json.dumps(payload, indent=2, sort_keys=True, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"written": str(out), "joint_qualified": joint}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())