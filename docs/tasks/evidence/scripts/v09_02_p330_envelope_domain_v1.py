# ruff: noqa: E501
#!/usr/bin/env python3
"""P330 design-domain screen inside the user envelope.

The stopped path is the 580 mm / 211-tube length and baffle-density study.
This screen generates a fresh bundle for each shell inside the user size
bound, reads the modeled tube and shell pressure drops, and runs the joint
thermal-hydraulic solve only when both internals are inside the budget.
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path
from typing import Any

from hexagent.engineering_compute.constants import OFFICIAL_RATING_ENGINE_KEY
from hexagent.engineering_compute.prototype_adapter import rate_candidate_for_official_engine
from hexagent.exchangers.shell_tube.bell_delaware.models import Task166Result
from hexagent.exchangers.shell_tube.manufacturable_candidates import service as mc
from hexagent.exchangers.shell_tube.manufacturable_candidates.canonical import (
    request_hash as task168_request_hash_digest,
)
from hexagent.exchangers.shell_tube.tube_side_pressure_drop_composition.models import (
    Task029SuccessResult,
)
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_geometry_candidate_generation.discrete_space import (
    TubeBaffleLadderStep,
    V08DiscreteSpaceAuthority,
    format_engineering_decimal,
)
from prototypes.v08_geometry_candidate_generation.generator import _geometry_projection_hash
from prototypes.v08_geometry_candidate_generation.p330_task024_cut_from_coordinates_v08 import (
    first_combo,
    layout_for_candidate,
    resolve_baffle_cut_from_coordinates,
)
from prototypes.v08_geometry_candidate_generation.structural_bundles import (
    V08StructuralGeometryBundle,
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
MAX_SHELL_M = Decimal("1.2")
MAX_LENGTH_M = Decimal("6.0")


def _space(
    *,
    shell_m: str,
    length_m: str,
    baffle_count: int,
    baffle_cut: str,
) -> V08DiscreteSpaceAuthority:
    base = json.loads(
        (REPO / "docs/tasks/evidence/V08-02-general-geometry-discrete-space-r1.json").read_text()
    )
    tg = base["tube_geometry"]
    length = Decimal(length_m)
    spacing = (length / Decimal(baffle_count + 1)).quantize(Decimal("0.000001"))
    step = TubeBaffleLadderStep(
        tube_length_m=length,
        baffle_spacing_m=spacing,
        baffle_count=baffle_count,
    )
    payload = {
        "shell_m": shell_m,
        "tube_length_m": length_m,
        "baffle_count": baffle_count,
        "baffle_spacing_m": str(spacing),
        "baffle_cut": baffle_cut,
    }
    return V08DiscreteSpaceAuthority(
        authority_id="V09-02-P330-ENVELOPE-DOMAIN-SCREEN",
        authority_version="envelope-screen-not-production-authority",
        source_class="OWNER_PROPOSAL_UNAUTHORIZED",
        approval_status="PENDING",
        evidence_refs=("V08-02-general-geometry-discrete-space-r1.json",),
        tube_outer_diameter_m=Decimal(str(tg["tube_outer_diameter_m"])),
        tube_wall_thickness_m=Decimal(str(tg["tube_wall_thickness_m"])),
        tube_pitch_m=Decimal(str(tg["tube_pitch_m"])),
        tube_layout=str(tg["tube_layout"]),
        tube_pass_counts=(1,),
        shell_inside_diameters_m=(Decimal(shell_m),),
        tube_baffle_ladder=(step,),
        baffle_type="SINGLE_SEGMENTAL",
        baffle_cut=Decimal(baffle_cut),
        construction_family="FIXED_TUBESHEET",
        content_hash=json.dumps(payload, sort_keys=True),
    )


def _tube_count(bundle: Any) -> int | None:
    layout = getattr(bundle, "task021_layout", None)
    count = getattr(layout, "physical_tube_count", None)
    return int(count) if count is not None else None


def _clearance(bundle: Any) -> str | None:
    geometry = getattr(bundle, "task022_geometry", None)
    value = getattr(geometry, "shell_to_bundle_diametral_clearance_m", None)
    return None if value is None else str(value)


def _internals(bundle: Any) -> tuple[Decimal | None, Decimal | None]:
    tube = shell = None
    t029 = getattr(bundle, "task029_result", None)
    t166 = getattr(bundle, "task166_result", None)
    if isinstance(t029, Task029SuccessResult):
        tube = Decimal(str(t029.modeled_total_tube_side_pressure_drop_pa))
    if isinstance(t166, Task166Result):
        shell = Decimal(str(t166.total_shell_pressure_drop))
    return tube, shell


def screen_one(*, shell_m: str, length_m: str, baffle_count: int, baffle_cut: str) -> dict:
    if Decimal(shell_m) > MAX_SHELL_M or Decimal(length_m) > MAX_LENGTH_M:
        return {"status": "OUTSIDE_USER_ENVELOPE", "shell_m": shell_m, "length_m": length_m}
    provider = CoolPropProvider()
    normalized, handoff, _ = load_case_bindings(FIXTURE_330, provider=provider)
    space = _space(
        shell_m=shell_m, length_m=length_m, baffle_count=baffle_count, baffle_cut=baffle_cut
    )
    filtered, env_msgs = filter_discrete_space_by_envelope(space, normalized.design_envelope)
    t168 = build_v08_task168_request(normalized, handoff, filtered)
    digest = task168_request_hash_digest(t168)
    record, candidate = first_combo(t168)
    layout, tube_geometry = layout_for_candidate(t168, candidate, record)
    resolved = resolve_baffle_cut_from_coordinates(
        t168,
        candidate,
        record,
        layout=layout,
        tube_geometry=tube_geometry,
    )
    base = {
        "shell_m": shell_m,
        "length_m": length_m,
        "baffle_count": baffle_count,
        "requested_baffle_cut": baffle_cut,
        "ladder": [asdict(step) for step in space.tube_baffle_ladder],
        "envelope_filter_messages": list(env_msgs),
        "physical_tube_count": int(layout.physical_tube_count),
        "resolved_baffle_cut": None if resolved is None else str(resolved),
    }
    if resolved is None:
        return {**base, "status": "NO_LEGAL_BAFFLE_CUT", "joint_qualified": False}
    patched = replace(candidate, baffle_cut_fraction=resolved)
    producer, failure, _last = mc._execute_candidate_chain(
        t168,
        patched,
        record,
        include_legacy_task162=False,
        include_legacy_task168_rating_dependencies=False,
        preserve_baffle_orientation_sequence=False,
    )
    if failure is not None or producer is None:
        return {
            **base,
            "status": "PRODUCER_BLOCKED",
            "failure_stage": None if failure is None else str(failure.stage.value),
            "failure_code": None if failure is None else str(failure.code),
            "failure_message": None if failure is None else failure.message,
            "joint_qualified": False,
        }
    tube_dp, shell_dp = _internals(producer)
    row: dict[str, Any] = {
        **base,
        "shell_to_bundle_diametral_clearance_m": _clearance(producer),
        "tube_dp_pa": None if tube_dp is None else str(tube_dp),
        "shell_dp_pa": None if shell_dp is None else str(shell_dp),
        "internals_within_budget": (
            tube_dp is not None
            and shell_dp is not None
            and tube_dp <= TUBE_DP_MAX
            and shell_dp <= SHELL_DP_MAX
        ),
    }
    if not row["internals_within_budget"]:
        row["status"] = "PRESSURE_BUDGET_SCREEN_REJECTED"
        row["joint_qualified"] = False
        return row
    geom_hash = _geometry_projection_hash(
        shell_inside_diameter_m=str(record.shell_inside_diameter_m),
        tube_length_m=format_engineering_decimal(patched.tube_length_m),
        baffle_spacing_m=format_engineering_decimal(patched.baffle_spacing_m),
        tube_pass_count=int(patched.tube_pass_count),
        physical_tube_count=int(layout.physical_tube_count),
    )
    structural = V08StructuralGeometryBundle(
        candidate=patched,
        shell_record=record,
        bundle=producer,
        task168_request_hash_digest=digest,
    )
    bindings = build_candidate_rating_bindings(
        structural,
        space_hash=digest,
        t168_digest=digest,
        normalized=normalized,
        handoff=handoff,
        provider=provider,
        geometry_projection_hash=geom_hash,
    )
    if bindings is None:
        row["status"] = "RATING_BINDING_BLOCKED"
        row["joint_qualified"] = False
        return row
    thermal = rate_candidate_for_official_engine(
        bindings, normalized, provider=provider, rating_engine=OFFICIAL_RATING_ENGINE_KEY
    )
    hyd = evaluate_kernel_joint_hydraulics(bindings, thermal, provider=provider)
    q_w = Decimal(str(thermal.q_w or 0))
    full_path_ok = bool(
        hyd.hydraulic_report and any(s.full_path_feasible for s in hyd.hydraulic_report.scenarios)
    )
    scenarios = []
    if hyd.hydraulic_report is not None:
        for scenario in hyd.hydraulic_report.scenarios:
            scenarios.append(
                {
                    "scenario_key": scenario.scenario_key,
                    "tube_full_path_dp_pa": scenario.tube_full_path_dp_pa,
                    "shell_full_path_dp_pa": scenario.shell_full_path_dp_pa,
                    "tube_margin_pa": scenario.tube_margin_pa,
                    "shell_margin_pa": scenario.shell_margin_pa,
                    "full_path_feasible": scenario.full_path_feasible,
                }
            )
    row["q_w"] = str(q_w)
    row["thermal_status"] = thermal.status
    row["hydraulic_joint_class"] = hyd.joint_class
    row["hydraulic_blockers"] = list(hyd.blockers)
    row["full_path_scenarios"] = scenarios
    row["full_path_feasible"] = full_path_ok
    row["nozzle_tube_inside_diameter_m"] = str(hyd.nozzle.tube_inside_diameter_m)
    row["nozzle_shell_inside_diameter_m"] = str(hyd.nozzle.shell_inside_diameter_m)
    row["nozzle_strict_velocity"] = hyd.nozzle.strict_velocity
    row["joint_qualified"] = (
        thermal.status == "RATING_SUCCESS"
        and q_w >= TARGET_Q_W
        and full_path_ok
        and hyd.joint_class == "FULL_E2E_SUCCESS"
    )
    row["status"] = "JOINT_RATED"
    return row


def main(argv: list[str]) -> int:
    shell_m, length_m, baffle_count, baffle_cut = argv
    payload = screen_one(
        shell_m=shell_m,
        length_m=length_m,
        baffle_count=int(baffle_count),
        baffle_cut=baffle_cut,
    )
    print(json.dumps(payload, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
