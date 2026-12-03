#!/usr/bin/env python3
"""Export legal 580 mm / 211-tube Task021 layout for P330 fixed-import reuse."""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

from hexagent.exchangers.shell_tube.manufacturable_candidates import service as mc
from prototypes.v08_geometry_candidate_generation.discrete_space import (
    DEFAULT_V08_DISCRETE_SPACE_PATH,
    load_v08_discrete_space,
)
from prototypes.v08_geometry_candidate_generation.generator import enumerate_structural_geometry
from prototypes.v08_geometry_candidate_generation.p330_task021_placement_envelope_v08 import (
    apply_task021_placement_envelope_for_shell,
)
from prototypes.v08_geometry_candidate_generation.task168_builder import (
    build_v08_task168_request,
    filter_discrete_space_by_envelope,
)
from prototypes.v08_thermal_rating.axial_rating_engine_v1 import load_case_bindings
from prototypes.v08_thermal_rating.case_identity_v08 import FIXTURE_330
from hexagent.properties.coolprop_provider import CoolPropProvider

REPO = Path(__file__).resolve().parents[4]
OUT = REPO / "docs/tasks/evidence/V09-02-p330-pinned-layout-580mm-211-r1.json"


def main() -> int:
    prov = CoolPropProvider()
    norm, handoff, _ = load_case_bindings(FIXTURE_330, provider=prov)
    space = load_v08_discrete_space(DEFAULT_V08_DISCRETE_SPACE_PATH)
    filtered, msgs = filter_discrete_space_by_envelope(space, norm.design_envelope)
    t168 = build_v08_task168_request(norm, handoff, filtered)
    enum = enumerate_structural_geometry(t168, filtered, msgs, max_valid_candidates=8)
    bundle_row = None
    for row in enum.valid_structural:
        if str(row.candidate.shell_inside_diameter_m) == "0.58":
            layout = row.bundle.task021_layout
            if layout and layout.physical_tube_count == 211:
                bundle_row = row
                break
    if bundle_row is None:
        print(json.dumps({"status": "FAILED", "reason": "no 211-tube valid structural at 0.58m"}))
        return 1
    layout = bundle_row.bundle.task021_layout
    positions = [
        {
            "position_id": f"tube-{index + 1:04d}",
            "x_m": float(pos.x_m),
            "y_m": float(pos.y_m),
            "active": True,
            "pass_index": 0,
        }
        for index, pos in enumerate(layout.positions)
    ]
    doc = {
        "schema_version": "hxforge.v09-p330-pinned-layout.v1",
        "authority_id": "V09-02-P330-PINNED-LAYOUT-580MM-211-R1",
        "approval_status": "ENGINEERING_TRIAL_NOT_PRODUCTION",
        "layout_angle": "LAYOUT_30_DEG",
        "physical_tube_count": 211,
        "tube_passes": 1,
        "tubes_per_pass": 211,
        "shell_inside_diameter_m": "0.58",
        "tube_pitch_m": "0.0254",
        "tube_outer_diameter_m": "0.01905",
        "placement_envelope_diameter_m": "0.522",
        "positions": positions,
    }
    OUT.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"written": str(OUT.relative_to(REPO)), "physical_tube_count": 211}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())