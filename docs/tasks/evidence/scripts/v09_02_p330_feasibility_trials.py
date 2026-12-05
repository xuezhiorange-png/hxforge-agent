# ruff: noqa: E501
#!/usr/bin/env python3
"""P330 feasibility trials: R1 discrete vs unauthorized supplement proposals (not production)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from hexagent.canonical_json import canonical_sha256
from hexagent.engineering_compute.constants import OFFICIAL_RATING_ENGINE_KEY
from hexagent.engineering_compute.prototype_adapter import rate_candidate_for_official_engine
from hexagent.engineering_compute.service import parity_engineering_subset
from hexagent.exchangers.shell_tube.manufacturable_candidates.canonical import (
    request_hash as task168_request_hash_digest,
)
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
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
from prototypes.v08_thermal_rating.web.server import app

REPO = Path(__file__).resolve().parents[4]
FIXTURE = FIXTURE_330


def _load_discrete_space(path: Path) -> V08DiscreteSpaceAuthority:
    if "SUPPLEMENT" not in path.name and "supplement" not in path.as_posix():
        return load_v08_discrete_space(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    tube = payload["tube_geometry"]
    ladder = tuple(
        TubeBaffleLadderStep(
            tube_length_m=Decimal(str(row["tube_length_m"])),
            baffle_spacing_m=Decimal(str(row["baffle_spacing_m"])),
            baffle_count=int(row["baffle_count"]),
        )
        for row in payload["tube_baffle_ladder"]
    )
    return V08DiscreteSpaceAuthority(
        authority_id=str(payload["authority_id"]),
        authority_version=str(payload["authority_version"]),
        source_class=str(payload["source_class"]),
        approval_status=str(payload["approval_status"]),
        evidence_refs=tuple(str(item) for item in payload.get("evidence_refs", ())),
        tube_outer_diameter_m=Decimal(str(tube["tube_outer_diameter_m"])),
        tube_wall_thickness_m=Decimal(str(tube["tube_wall_thickness_m"])),
        tube_pitch_m=Decimal(str(tube["tube_pitch_m"])),
        tube_layout=str(tube["tube_layout"]),
        tube_pass_counts=tuple(int(v) for v in tube["tube_pass_counts"]),
        shell_inside_diameters_m=tuple(
            Decimal(str(v)) for v in payload["shell_inside_diameters_m"]
        ),
        tube_baffle_ladder=ladder,
        baffle_type=str(payload["baffle_type"]),
        baffle_cut=Decimal(str(payload["baffle_cut"])),
        construction_family=str(payload["construction_family"]),
        content_hash=canonical_sha256(payload),
    )


def _official_api_rows() -> dict:
    text = FIXTURE.read_text(encoding="utf-8")
    form = {
        "case_json": text,
        "max_candidates": 64,
        "rating_engine": OFFICIAL_RATING_ENGINE_KEY,
    }
    client = TestClient(app)
    res = client.post("/api/design/run", json=form)
    eng = parity_engineering_subset(res.json())
    rows = list(eng.get("structural_candidates") or [])
    return {
        "path": "official_api_R1_discrete",
        "compute_status": eng.get("compute_status"),
        "qualified_official_candidate_ids": list(eng.get("qualified_official_candidate_ids") or []),
        "thermal_duty_pass_count": (eng.get("case_aggregates") or {}).get(
            "thermal_duty_pass_count"
        ),
        "candidates": [
            {
                "candidate_id": r.get("candidate_id"),
                "actual_q_kw": float(Decimal(str(r.get("actual_q_w", 0))) / Decimal(1000)),
                "target_q_kw": float(Decimal(str(r.get("target_q_w", 0))) / Decimal(1000)),
                "final_qualification": r.get("final_qualification"),
                "tube_dp_pa": r.get("tube_side_pressure_drop_pa"),
                "shell_dp_pa": r.get("shell_side_pressure_drop_pa"),
                "thermal_duty_pass": r.get("thermal_duty_pass"),
            }
            for r in rows
        ],
    }


def _enumerate_and_rate(discrete_path: Path, *, variant_id: str) -> dict:
    provider = CoolPropProvider()
    normalized, handoff, _ = load_case_bindings(FIXTURE, provider=provider)
    space = _load_discrete_space(discrete_path)
    filtered, env_msgs = filter_discrete_space_by_envelope(space, normalized.design_envelope)
    trials: list[dict] = []
    try:
        t168 = build_v08_task168_request(normalized, handoff, filtered)
    except Exception as exc:  # noqa: BLE001 — evidence script captures blockers
        return {
            "variant_id": variant_id,
            "discrete_path": str(discrete_path.relative_to(REPO)),
            "geometry_status": "BLOCKED",
            "detail": str(exc),
            "envelope_filter_messages": list(env_msgs),
            "joint_qualified": [],
            "trials": trials,
        }
    t168_digest = task168_request_hash_digest(t168)
    enum = enumerate_structural_geometry(t168, filtered, env_msgs, max_valid_candidates=32)
    if not enum.valid_structural:
        return {
            "variant_id": variant_id,
            "discrete_path": str(discrete_path.relative_to(REPO)),
            "geometry_status": "NO_STRUCTURAL_CANDIDATE",
            "envelope_filter_messages": list(env_msgs),
            "joint_qualified": [],
            "trials": trials,
        }
    geom_by_id = {row.candidate_id: row.geometry_projection_hash for row in enum.candidate_records}
    for bundle in enum.valid_structural[:24]:
        cid = bundle.candidate.candidate_id
        gh = geom_by_id.get(cid, "")
        bindings = build_candidate_rating_bindings(
            bundle,
            space_hash=enum.space_hash,
            t168_digest=t168_digest,
            normalized=normalized,
            handoff=handoff,
            provider=provider,
            geometry_projection_hash=gh,
        )
        if bindings is None:
            continue
        thermal = rate_candidate_for_official_engine(
            bindings, normalized, provider=provider, rating_engine=OFFICIAL_RATING_ENGINE_KEY
        )
        hyd = evaluate_kernel_joint_hydraulics(bindings, thermal, provider=provider)
        actual_q = Decimal(str(thermal.q_w or 0)) if thermal.q_w else Decimal(0)
        duty_ok = thermal.status == "RATING_SUCCESS" and actual_q >= normalized.target_duty_w
        joint = duty_ok and hyd.joint_class == "FULL_E2E_SUCCESS"
        t174 = hyd.hydraulic_report.task174_partial if hyd.hydraulic_report else None
        trials.append(
            {
                "candidate_id": cid,
                "geometry_projection_hash": gh,
                "shell_inside_diameter_m": str(bundle.shell_record.shell_inside_diameter_m),
                "actual_q_kw": float(actual_q / Decimal(1000)),
                "target_q_kw": float(normalized.target_duty_w / Decimal(1000)),
                "tube_dp_pa": str(t174.tube_dp_pa) if t174 else None,
                "shell_dp_pa": str(t174.shell_dp_pa) if t174 else None,
                "thermal_status": thermal.status,
                "hydraulic_joint_class": hyd.joint_class,
                "joint_qualified": joint,
            }
        )
    joint_ids = [t["candidate_id"] for t in trials if t.get("joint_qualified")]
    return {
        "variant_id": variant_id,
        "discrete_path": str(discrete_path.relative_to(REPO)),
        "geometry_status": "OK",
        "envelope_filter_messages": list(env_msgs),
        "valid_structural_count": len(enum.valid_structural),
        "joint_qualified": joint_ids,
        "trials": trials,
    }


def run_p330_trials() -> dict:
    official = _official_api_rows()
    baseline = _enumerate_and_rate(DEFAULT_V08_DISCRETE_SPACE_PATH, variant_id="R1_AUTHORIZED")
    supp_a = _enumerate_and_rate(
        REPO / "docs/tasks/evidence/V09-02-p330-supplement-discrete-space-cut030-r1.json",
        variant_id="P330-SUPP-A",
    )
    supp_b = _enumerate_and_rate(
        REPO / "docs/tasks/evidence/V09-02-p330-supplement-discrete-space-cut035-r1.json",
        variant_id="P330-SUPP-B",
    )
    all_joint = (
        official.get("qualified_official_candidate_ids", [])
        + baseline.get("joint_qualified", [])
        + supp_a.get("joint_qualified", [])
        + supp_b.get("joint_qualified", [])
    )
    return {
        "engineering_case_id": load_general_user_design_case_json(
            FIXTURE.read_text()
        ).engineering_case_id,
        "user_envelope_m": {"max_shell": "1.2", "max_tube_length": "6.0"},
        "official_production_discrete": official,
        "authorized_r1_enumeration": baseline,
        "unauthorized_supplement_trials": [supp_a, supp_b],
        "P330_ACTUAL_JOINT_QUALIFIED_COUNT": len(all_joint),
        "P330_JOINT_QUALIFIED_IDS": all_joint,
        "proposal_path": "docs/tasks/evidence/V09-02-p330-unauthorized-discrete-supplement-proposal-r1.json",
    }


def main() -> int:
    payload = run_p330_trials()
    out = REPO / "docs/tasks/evidence/V09-02-p330-feasibility-trials-r1.json"
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {"written": str(out), "joint_count": payload["P330_ACTUAL_JOINT_QUALIFIED_COUNT"]}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
