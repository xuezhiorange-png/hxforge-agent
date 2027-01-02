# ruff: noqa: E501
#!/usr/bin/env python3
"""P330 structural design: baffle-spacing focus, full diagnostics, rejection ledger."""

from __future__ import annotations

import json
from dataclasses import asdict
from decimal import Decimal
from pathlib import Path
from typing import Any

from hexagent.canonical_json import canonical_sha256
from hexagent.engineering_compute.constants import OFFICIAL_RATING_ENGINE_KEY
from hexagent.engineering_compute.prototype_adapter import rate_candidate_for_official_engine
from hexagent.exchangers.shell_tube.manufacturable_candidates.canonical import (
    request_hash as task168_request_hash_digest,
)
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_geometry_candidate_generation.discrete_space import (
    DEFAULT_V08_DISCRETE_SPACE_PATH,
    TubeBaffleLadderStep,
    V08DiscreteSpaceAuthority,
    load_v08_discrete_space,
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
FIXTURE = FIXTURE_330
TUBE_DP_MAX = Decimal("1150")
SHELL_DP_MAX = Decimal("1180")
TARGET_Q_W = Decimal("330000")


def _base_tube_geometry() -> dict:
    return json.loads(
        (REPO / "docs/tasks/evidence/V08-02-general-geometry-discrete-space-r1.json").read_text()
    )["tube_geometry"]


def _build_spacing_space(
    *,
    variant_id: str,
    shell_ids: tuple[str, ...],
    baffle_counts: tuple[int, ...],
    tube_length_m: Decimal,
    baffle_cut: Decimal,
    tube_pass_counts: tuple[int, ...],
) -> V08DiscreteSpaceAuthority:
    tg = _base_tube_geometry()
    ladder = tuple(
        TubeBaffleLadderStep(
            tube_length_m=tube_length_m,
            baffle_spacing_m=(tube_length_m / Decimal(baffle_count + 1)).quantize(
                Decimal("0.000001")
            ),
            baffle_count=baffle_count,
        )
        for baffle_count in baffle_counts
    )
    payload = {
        "authority_id": f"V09-02-P330-BAFFLE-SPACING-TRIAL-{variant_id}",
        "authority_version": "engineering-trial-not-production",
        "source_class": "OWNER_PROPOSAL_UNAUTHORIZED",
        "approval_status": "PENDING",
        "tube_geometry": tg,
        "shell_inside_diameters_m": list(shell_ids),
        "tube_baffle_ladder": [
            {
                "tube_length_m": str(step.tube_length_m),
                "baffle_spacing_m": str(step.baffle_spacing_m),
                "baffle_count": step.baffle_count,
            }
            for step in ladder
        ],
        "baffle_type": "SINGLE_SEGMENTAL",
        "baffle_cut": str(baffle_cut),
        "construction_family": "FIXED_TUBESHEET",
        "tube_pass_counts": list(tube_pass_counts),
    }
    content_hash = canonical_sha256(payload)
    return V08DiscreteSpaceAuthority(
        authority_id=str(payload["authority_id"]),
        authority_version=str(payload["authority_version"]),
        source_class=str(payload["source_class"]),
        approval_status=str(payload["approval_status"]),
        evidence_refs=("V09-02-p330-unauthorized-discrete-supplement-proposal-r1.json",),
        tube_outer_diameter_m=Decimal(str(tg["tube_outer_diameter_m"])),
        tube_wall_thickness_m=Decimal(str(tg["tube_wall_thickness_m"])),
        tube_pitch_m=Decimal(str(tg["tube_pitch_m"])),
        tube_layout=str(tg["tube_layout"]),
        tube_pass_counts=tuple(int(v) for v in tube_pass_counts),
        shell_inside_diameters_m=tuple(Decimal(v) for v in shell_ids),
        tube_baffle_ladder=ladder,
        baffle_type="SINGLE_SEGMENTAL",
        baffle_cut=baffle_cut,
        construction_family="FIXED_TUBESHEET",
        content_hash=content_hash,
    )


def _serialize_rejection(record: Any) -> dict:
    ev = dict(record.evidence) if record.evidence else {}
    return {
        "candidate_id": record.candidate_id,
        "failure_stage": record.failure_stage,
        "reason_codes": list(record.reason_codes),
        "evidence": ev,
        "classification": (
            "AUTHORIZATION_OR_BINDING"
            if record.failure_stage.startswith("BLOCKED_") or "BINDING" in record.failure_stage
            else "PHYSICAL_GEOMETRY"
        ),
    }


def _thermal_breakdown(thermal: Any) -> dict | None:
    if thermal.resistance is None:
        return None
    br = thermal.resistance
    return {
        "hi_w_m2_k": thermal.tube_htc_w_m2_k,
        "ho_w_m2_k": thermal.shell_htc_w_m2_k,
        "area_inner_m2": br.area_inner_m2,
        "area_outer_m2": br.area_outer_m2,
        "r_tube_convection_m2_k_w": br.r_tube_convection_m2_k_w,
        "r_shell_convection_m2_k_w": br.r_shell_convection_m2_k_w,
        "r_wall_m2_k_w": br.r_wall_m2_k_w,
        "r_fouling_inside_m2_k_w": br.r_fouling_inside_m2_k_w,
        "r_fouling_outside_m2_k_w": br.r_fouling_outside_m2_k_w,
        "u_clean_outer_w_m2_k": br.u_clean_outer_w_m2_k,
        "ua_clean_w_per_k": br.ua_clean_w_per_k,
        "f_correction_factor": thermal.f_correction_factor,
        "lmtd_k": thermal.lmtd_k,
        "q_w": thermal.q_w,
        "ua_w_per_k": thermal.ua_w_per_k,
    }


def _rate_bundle(
    *,
    bundle: Any,
    space_hash: str,
    t168_digest: str,
    geom_hash: str,
    normalized: Any,
    handoff: Any,
    provider: CoolPropProvider,
) -> dict:
    cid = bundle.candidate.candidate_id
    bindings = build_candidate_rating_bindings(
        bundle,
        space_hash=space_hash,
        t168_digest=t168_digest,
        normalized=normalized,
        handoff=handoff,
        provider=provider,
        geometry_projection_hash=geom_hash,
    )
    if bindings is None:
        return {"candidate_id": cid, "status": "BINDING_BLOCKED", "joint_qualified": False}
    thermal = rate_candidate_for_official_engine(
        bindings, normalized, provider=provider, rating_engine=OFFICIAL_RATING_ENGINE_KEY
    )
    hyd = evaluate_kernel_joint_hydraulics(bindings, thermal, provider=provider)
    t174 = hyd.hydraulic_report.task174_partial if hyd.hydraulic_report else None
    tube_dp = Decimal(str(t174.tube_dp_pa)) if t174 else None
    shell_dp = Decimal(str(t174.shell_dp_pa)) if t174 else None
    q_w = Decimal(str(thermal.q_w or 0))
    duty_ok = thermal.status == "RATING_SUCCESS" and q_w >= TARGET_Q_W
    tube_ok = tube_dp is not None and tube_dp <= TUBE_DP_MAX
    shell_ok = shell_dp is not None and shell_dp <= SHELL_DP_MAX
    joint = duty_ok and tube_ok and shell_ok and hyd.joint_class == "FULL_E2E_SUCCESS"
    return {
        "candidate_id": cid,
        "geometry_projection_hash": geom_hash,
        "shell_inside_diameter_m": str(bundle.shell_record.shell_inside_diameter_m),
        "thermal_status": thermal.status,
        "thermal_breakdown": _thermal_breakdown(thermal),
        "hydraulic_joint_class": hyd.joint_class,
        "tube_dp_pa": str(tube_dp) if tube_dp is not None else None,
        "shell_dp_pa": str(shell_dp) if shell_dp is not None else None,
        "tube_dp_limit_violation": tube_dp is not None and tube_dp > TUBE_DP_MAX,
        "shell_dp_limit_violation": shell_dp is not None and shell_dp > SHELL_DP_MAX,
        "target_q_kw": float(TARGET_Q_W / Decimal(1000)),
        "actual_q_kw": float(q_w / Decimal(1000)),
        "duty_meets_target": duty_ok,
        "joint_qualified": joint,
        "hydraulic_blockers": list(hyd.blockers),
    }


def _enumerate_variant(space: V08DiscreteSpaceAuthority, *, variant_id: str) -> dict:
    provider = CoolPropProvider()
    normalized, handoff, _ = load_case_bindings(FIXTURE, provider=provider)
    filtered, env_msgs = filter_discrete_space_by_envelope(space, normalized.design_envelope)
    rejections_out: list[dict] = []
    try:
        t168 = build_v08_task168_request(normalized, handoff, filtered)
    except Exception as exc:  # noqa: BLE001
        return {
            "variant_id": variant_id,
            "status": "AUTHORIZATION_OR_BINDING_BLOCKED",
            "detail": str(exc),
            "rejections": rejections_out,
            "trials": [],
            "joint_qualified": [],
        }
    t168_digest = task168_request_hash_digest(t168)
    enum = enumerate_structural_geometry(t168, filtered, env_msgs, max_valid_candidates=48)
    rejections_out.extend(_serialize_rejection(r) for r in enum.rejections)
    geom_by_id = {row.candidate_id: row.geometry_projection_hash for row in enum.candidate_records}
    trials = [
        _rate_bundle(
            bundle=bundle,
            space_hash=enum.space_hash,
            t168_digest=t168_digest,
            geom_hash=geom_by_id.get(bundle.candidate.candidate_id, ""),
            normalized=normalized,
            handoff=handoff,
            provider=provider,
        )
        for bundle in enum.valid_structural
    ]
    joint_ids = [t["candidate_id"] for t in trials if t.get("joint_qualified")]
    return {
        "variant_id": variant_id,
        "discrete_authority_id": space.authority_id,
        "baffle_cut": str(space.baffle_cut),
        "tube_pass_counts": list(space.tube_pass_counts),
        "ladder_steps": [asdict(step) for step in space.tube_baffle_ladder],
        "shell_inside_diameters_m": [str(d) for d in space.shell_inside_diameters_m],
        "envelope_filter_messages": list(env_msgs),
        "valid_structural_count": len(enum.valid_structural),
        "rejection_count": len(enum.rejections),
        "rejections": rejections_out,
        "trials": trials,
        "joint_qualified": joint_ids,
        "max_actual_q_kw": max((t.get("actual_q_kw") or 0) for t in trials) if trials else None,
    }


def run_p330_structural_design() -> dict:
    provider = CoolPropProvider()
    normalized, handoff, _ = load_case_bindings(FIXTURE, provider=provider)
    r1 = load_v08_discrete_space(DEFAULT_V08_DISCRETE_SPACE_PATH)
    baseline = _enumerate_variant(r1, variant_id="R1_AUTHORIZED_BASELINE")
    baseline["note"] = (
        "R1 production search domain only; documents known 580 mm ladder with tube-side Δp limit breach at max Q."
    )
    spacing_variants: list[dict] = []
    for cut in (Decimal("0.30"), Decimal("0.35")):
        for passes in ((1,), (1, 2)):
            space = _build_spacing_space(
                variant_id=f"CUT{str(cut).replace('.', '')}_P{'-'.join(map(str, passes))}",
                shell_ids=("0.58",),
                baffle_counts=(5, 6, 7, 8, 9, 10),
                tube_length_m=Decimal("5.5"),
                baffle_cut=cut,
                tube_pass_counts=passes,
            )
            spacing_variants.append(_enumerate_variant(space, variant_id=space.authority_id))
    all_joint = baseline.get("joint_qualified", []) + [
        jid for v in spacing_variants for jid in v.get("joint_qualified", [])
    ]
    infeasible = not all_joint
    return {
        "engineering_case_id": normalized.engineering_case_id,
        "constraints": {
            "target_duty_w": str(TARGET_Q_W),
            "max_tube_side_pressure_drop_pa": str(TUBE_DP_MAX),
            "max_shell_side_pressure_drop_pa": str(SHELL_DP_MAX),
            "user_envelope_max_shell_m": "1.2",
            "user_envelope_max_tube_length_m": "6.0",
        },
        "design_strategy": "Reduce baffle spacing / increase baffle count at fixed 580 mm shell (not shell-length sweep).",
        "baseline_r1_enumeration": baseline,
        "baffle_spacing_engineering_trials": spacing_variants,
        "P330_ACTUAL_JOINT_QUALIFIED_COUNT": len(all_joint),
        "P330_JOINT_QUALIFIED_IDS": all_joint,
        "engineering_infeasibility_under_current_trials": infeasible,
        "infeasibility_summary": (
            "No joint-qualified candidate in R1 + baffle-spacing trials; "
            "thermal duty and tube Δp trade off on 580 mm shell at 330 kW / 1150 Pa."
            if infeasible
            else None
        ),
        "production_search_domain_write_authorized": False,
    }


def main() -> int:
    payload = run_p330_structural_design()

    # JSON-safe ladder decimals
    def _json_default(obj: object) -> object:
        if isinstance(obj, Decimal):
            return str(obj)
        raise TypeError(type(obj))

    out = REPO / "docs/tasks/evidence/V09-02-p330-structural-design-r1.json"
    out.write_text(
        json.dumps(payload, indent=2, sort_keys=True, default=_json_default) + "\n",
        encoding="utf-8",
    )
    trials_out = REPO / "docs/tasks/evidence/V09-02-p330-feasibility-trials-r1.json"
    trials_out.write_text(out.read_text(encoding="utf-8"), encoding="utf-8")
    print(
        json.dumps(
            {"written": str(out), "joint_count": payload["P330_ACTUAL_JOINT_QUALIFIED_COUNT"]}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
