#!/usr/bin/env python3
"""Independent IEC bench geometry supplement (V09-02) — not vendor survey data."""

# ruff: noqa: E501, E402, I001, F401

from __future__ import annotations

import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from iec_bell_delaware_v1 import derive_bell_geometry, derive_bundle_od_triangular

ROOT = Path(__file__).resolve().parents[4]
IEC = ROOT / "docs/tasks/evidence/iec"
SUPPLEMENT_SUFFIX = "-independent-geometry-supplement-r1.json"
LAYOUT_SUFFIX = "-layout-evidence-r1.json"

SHELL_BAFFLE_CLEARANCE_M = 0.0048
TUBE_BAFFLE_CLEARANCE_M = 0.0004
AUTHORITY = "V09-02-IEC-INDEPENDENT-GEOMETRY-DESIGN-R1"
APPROVAL = "UNAPPROVED_ENGINEERING_SUPPLEMENT_PENDING_REVIEW"


@dataclass(frozen=True)
class BenchScalars:
    iec_id: str
    shell_id_m: float
    tube_od_m: float
    tube_id_m: float
    tube_length_m: float
    pitch_m: float
    tube_count: int
    tube_passes: int
    baffle_count: int
    baffle_spacing_m: float
    baffle_cut: float = 0.25
    layout: str = "triangular"


def _load_reference(iec_id: str) -> BenchScalars:
    raw = json.loads((IEC / f"{iec_id}-reference.json").read_text(encoding="utf-8"))
    g = raw["geometry"]
    return BenchScalars(
        iec_id=iec_id,
        shell_id_m=float(g["shell_id_m"]),
        tube_od_m=float(g["tube_od_m"]),
        tube_id_m=float(g["tube_id_m"]),
        tube_length_m=float(g["tube_length_m"]),
        pitch_m=float(g.get("pitch_m", float(g.get("pitch_ratio", 1.25)) * float(g["tube_od_m"]))),
        tube_count=int(g["tube_count"]),
        tube_passes=int(g["tube_passes"]),
        baffle_count=int(g["baffle_count"]),
        baffle_spacing_m=float(g["baffle_spacing_m"]),
    )


def _triangular_positions(
    *,
    tube_count: int,
    tube_passes: int,
    pitch_m: float,
    tube_od_m: float,
    envelope_diameter_m: float,
) -> list[dict[str, Any]]:
    """Center-out triangular lattice until tube_count tubes fit inside envelope radius."""
    r_max = envelope_diameter_m / 2.0
    positions: list[tuple[float, float]] = []
    row = 0
    y = 0.0
    cols_odd = max(1, int((2 * r_max) / pitch_m))
    while len(positions) < tube_count and y <= r_max + pitch_m:
        offset = (pitch_m / 2.0) if row % 2 else 0.0
        x = -r_max + tube_od_m / 2.0 + offset
        while x <= r_max - tube_od_m / 2.0 and len(positions) < tube_count:
            if math.hypot(x, y) <= r_max - tube_od_m / 2.0:
                positions.append((x, y))
            x += pitch_m
        row += 1
        y = row * (math.sqrt(3) / 2.0) * pitch_m
    out: list[dict[str, Any]] = []
    for i, (x, y) in enumerate(positions):
        out.append(
            {
                "position_id": f"tube-{i+1:04d}",
                "x_m": round(x, 6),
                "y_m": round(y, 6),
                "active": True,
                "pass_index": i % max(1, tube_passes),
            }
        )
    return out


def _axial_closure_analysis(s: BenchScalars) -> dict[str, Any]:
    task168_span = s.baffle_spacing_m * (s.baffle_count + 1)
    closes = abs(task168_span - s.tube_length_m) < 1e-6
    return {
        "iec_physical_baffle_count": s.baffle_count,
        "iec_tube_length_m": s.tube_length_m,
        "iec_baffle_spacing_m": s.baffle_spacing_m,
        "task168_uniform_axial_span_m": task168_span,
        "task168_axial_closure_satisfied": closes,
        "disclosure": (
            "TASK-024 requires tube_length_m == baffle_spacing_m * (baffle_count + 1). "
            "IEC reference reports physical baffles with effective heat-transfer length; "
            "full Task168 chain may require an approved amendment before formal geometry match."
        ),
    }


def design_bench(iec_id: str) -> dict[str, Any]:
    s = _load_reference(iec_id)
    bundle_od = derive_bundle_od_triangular(s.shell_id_m, s.pitch_m, s.tube_od_m, s.tube_count)
    radial_clear = (s.shell_id_m - bundle_od) / 2.0
    bell = derive_bell_geometry(
        s.shell_id_m,
        s.tube_od_m,
        s.pitch_m,
        s.tube_count,
        s.baffle_count,
        s.baffle_spacing_m,
        s.baffle_cut,
        shell_bundle_clearance_m=radial_clear,
        shell_baffle_clearance_m=SHELL_BAFFLE_CLEARANCE_M,
        tube_baffle_clearance_m=TUBE_BAFFLE_CLEARANCE_M,
    )
    envelope_d = min(s.shell_id_m - 2.0 * max(radial_clear, s.tube_od_m * 0.05), bundle_od + s.tube_od_m)
    positions = _triangular_positions(
        tube_count=s.tube_count,
        tube_passes=s.tube_passes,
        pitch_m=s.pitch_m,
        tube_od_m=s.tube_od_m,
        envelope_diameter_m=envelope_d,
    )
    area_outer = math.pi * s.tube_od_m * s.tube_length_m * s.tube_count
    area_inner = math.pi * s.tube_id_m * s.tube_length_m * s.tube_count
    return {
        "schema_version": "hxforge.v09-iec-independent-geometry-supplement.v1",
        "authority_id": AUTHORITY,
        "approval_status": APPROVAL,
        "iec_id": iec_id,
        "retains_frozen_reference": f"docs/tasks/evidence/iec/{iec_id}-reference.json",
        "design_basis": (
            "Independent engineering supplement derived from IEC calculation-book scalars; "
            "triangular bundle OD estimate; IEC shell-side Bell geometry cross-check."
        ),
        "geometry_scalars": {
            "shell_id_m": s.shell_id_m,
            "tube_od_m": s.tube_od_m,
            "tube_id_m": s.tube_id_m,
            "tube_length_m": s.tube_length_m,
            "pitch_m": s.pitch_m,
            "tube_count": s.tube_count,
            "tube_passes": s.tube_passes,
            "tubes_per_pass": s.tube_count // s.tube_passes,
            "baffle_count_physical": s.baffle_count,
            "baffle_spacing_m": s.baffle_spacing_m,
            "bundle_od_m": bundle_od,
            "shell_bundle_clearance_radial_m": radial_clear,
            "shell_to_bundle_diametral_clearance_m": 2.0 * radial_clear,
            "task166_clearance_field_semantics": (
                "RADIAL_GAP_STORED_IN_DIAMETRAL_NAMED_FIELD_PER_LEGACY_PRODUCER_CONTRACT"
            ),
            "shell_baffle_clearance_m": SHELL_BAFFLE_CLEARANCE_M,
            "tube_baffle_clearance_m": TUBE_BAFFLE_CLEARANCE_M,
            "placement_envelope_diameter_m": envelope_d,
            "area_outer_m2": area_outer,
            "area_inner_m2": area_inner,
            "crossflow_area_m2": bell.central_crossflow_flow_area_m2,
            "bypass_area_ratio": bell.bypass_area_ratio,
        },
        "axial_semantics": _axial_closure_analysis(s),
        "task021_placement_hint": {
            "tube_center_envelope_diameter_m": envelope_d,
            "evidence_refs": [AUTHORITY],
        },
        "tube_positions_preview_count": len(positions),
        "tube_positions_target_count": s.tube_count,
        "position_lattice_complete": len(positions) == s.tube_count,
    }


def write_outputs(iec_id: str) -> None:
    supplement = design_bench(iec_id)
    s = _load_reference(iec_id)
    envelope_d = float(supplement["geometry_scalars"]["placement_envelope_diameter_m"])
    positions = _triangular_positions(
        tube_count=s.tube_count,
        tube_passes=s.tube_passes,
        pitch_m=s.pitch_m,
        tube_od_m=s.tube_od_m,
        envelope_diameter_m=envelope_d,
    )
    layout = {
        "schema_version": "hxforge.v09-iec-layout-evidence.v1",
        "authority_id": AUTHORITY,
        "approval_status": APPROVAL,
        "iec_id": iec_id,
        "layout_angle": "LAYOUT_30_DEG",
        "physical_tube_count": s.tube_count,
        "tube_passes": s.tube_passes,
        "positions": positions,
        "position_lattice_complete": len(positions) == s.tube_count,
        "task021_runtime_envelope_m": supplement["geometry_scalars"]["placement_envelope_diameter_m"],
        "provenance": supplement["design_basis"],
    }
    (IEC / f"{iec_id}{SUPPLEMENT_SUFFIX}").write_text(
        json.dumps(supplement, indent=2), encoding="utf-8"
    )
    (IEC / f"{iec_id}{LAYOUT_SUFFIX}").write_text(json.dumps(layout, indent=2), encoding="utf-8")


def main() -> int:
    for bid in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"):
        write_outputs(bid)
        print("wrote", bid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())