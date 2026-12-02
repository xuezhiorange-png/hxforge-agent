"""BENCH-001 bundle envelope audit: trace production vs coordinate-import geometry."""

# ruff: noqa: E501

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
_ARTIFACT = _REPO / "docs/tasks/evidence/V09-02-iec-bench-001-matched-geometry-reference-r1.json"


def _load_layout_positions(iec_id: str) -> list[dict[str, Any]]:
    path = _REPO / "docs/tasks/evidence/iec" / f"{iec_id}-layout-evidence-r1.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    return [row for row in doc.get("positions", []) if row.get("active", True)]


def _envelope_from_positions(
    positions: list[dict[str, Any]],
    *,
    tube_od_m: float,
    peripheral_allowance_m: float = 0.0,
) -> dict[str, str]:
    half_od = tube_od_m / 2.0
    max_center_r = 0.0
    for row in positions:
        r = math.hypot(float(row["x_m"]), float(row["y_m"]))
        max_center_r = max(max_center_r, r)
    bare_d = 2.0 * (max_center_r + half_od)
    outer_d = 2.0 * (max_center_r + half_od + peripheral_allowance_m)
    return {
        "tube_center_outer_envelope_diameter_m": format(2.0 * max_center_r, ".12g"),
        "bare_tube_bundle_diameter_m": format(bare_d, ".12g"),
        "bundle_outer_envelope_diameter_m": format(outer_d, ".12g"),
        "bundle_peripheral_allowance_m": format(peripheral_allowance_m, ".12g"),
        "max_centerline_radius_m": format(max_center_r, ".12g"),
    }


def build_bench_001_geometry_audit(
    *,
    shell_id_m: float,
    task022_geometry: Any,
    tube_od_m: float,
    supplement_bundle_od_m: str | None,
) -> dict[str, Any]:
    """Quantify the +10 mm production bundle OD vs coordinate bare envelope."""
    positions = _load_layout_positions("IEC-BENCH-001")
    coord = _envelope_from_positions(positions, tube_od_m=tube_od_m, peripheral_allowance_m=0.0)
    with_allowance = _envelope_from_positions(
        positions, tube_od_m=tube_od_m, peripheral_allowance_m=0.005
    )
    ref = json.loads(
        (_REPO / "docs/tasks/evidence/iec/IEC-BENCH-001-reference.json").read_text(encoding="utf-8")
    )
    ref_geo = ref["geometry"]
    g = task022_geometry
    prod_bare = float(getattr(g, "bare_tube_bundle_diameter_m", 0))
    prod_outer = float(getattr(g, "bundle_outer_envelope_diameter_m", 0))
    prod_allow = float(getattr(g, "bundle_peripheral_allowance_m", 0))
    radial = float(getattr(g, "shell_to_bundle_radial_clearance_m", 0))
    diametral = float(getattr(g, "shell_to_bundle_diametral_clearance_m", 0))

    tema_estimate = (
        float(supplement_bundle_od_m)
        if supplement_bundle_od_m
        else float(ref_geo.get("bundle_od_m", 0))
    )

    # Task166 derive_geometry: D_otl/D_ctl subtract shell_to_bundle_diametral_clearance_m once (Bell
    # Gonçalves eq. notation). D_otl equals bundle_outer_envelope diameter in production closure.
    dotl = shell_id_m - diametral
    dctl = shell_id_m - diametral - tube_od_m

    return {
        "iec_id": "IEC-BENCH-001",
        "approval_status": "UNAPPROVED_ENGINEERING_SUPPLEMENT_PENDING_REVIEW",
        "bundle_od_estimates_m": {
            "iec_tema_triangular_estimate": format(tema_estimate, ".12g"),
            "coordinate_bare_tube_envelope": coord["bare_tube_bundle_diameter_m"],
            "coordinate_with_default_allowance_5mm_radius": with_allowance[
                "bundle_outer_envelope_diameter_m"
            ],
            "task022_bare_tube_bundle_diameter_m": format(prod_bare, ".12g"),
            "task022_bundle_outer_envelope_diameter_m": format(prod_outer, ".12g"),
        },
        "ten_mm_extra_mm_diameter_trace": {
            "delta_coordinate_bare_to_task022_outer_m": format(
                prod_outer - float(coord["bare_tube_bundle_diameter_m"]), ".12g"
            ),
            "task022_bundle_peripheral_allowance_m": format(prod_allow, ".12g"),
            "physical_meaning": (
                "Production Task022 adds bundle_peripheral_allowance_m (5 mm radius) to the "
                "coordinate bare envelope before Bell--Delaware bundle_outer_diameter_m."
            ),
            "verified_identity": abs(prod_outer - (prod_bare + 2.0 * prod_allow)) < 1e-9,
        },
        "envelope_definitions": {
            "tube_center_outer_envelope": coord["tube_center_outer_envelope_diameter_m"],
            "bare_tube_od_envelope": coord["bare_tube_bundle_diameter_m"],
            "structural_outer_envelope_with_allowance": with_allowance[
                "bundle_outer_envelope_diameter_m"
            ],
        },
        "bell_delaware_geometry_contract": {
            "shell_id_m": format(shell_id_m, ".12g"),
            "task166_bundle_outer_diameter_m_semantics": "Task022 bundle_outer_envelope_diameter_m",
            "dotl_m": format(dotl, ".12g"),
            "dctl_m": format(dctl, ".12g"),
            "shell_to_bundle_radial_clearance_m": format(radial, ".12g"),
            "shell_to_bundle_diametral_clearance_m": format(diametral, ".12g"),
            "clearance_field_notes": (
                "Task022 exposes both radial gap (m) and diametral gap (m); Task166 request "
                "uses diametral clearance in shell_to_bundle_diametral_clearance_m."
            ),
        },
        "task166_consumed_fields": [
            "bundle_outer_envelope_diameter_m",
            "bare_tube_bundle_diameter_m",
            "bundle_peripheral_allowance_m",
            "shell_to_bundle_radial_clearance_m",
            "shell_to_bundle_diametral_clearance_m",
        ],
        "iec_frozen_reference_preserved": "docs/tasks/evidence/iec/IEC-BENCH-001-reference.json",
        "retains_frozen_reference_bundle_od_m": format(
            float(ref_geo.get("bundle_od_m", tema_estimate)), ".12g"
        ),
    }


def write_geometry_audit_artifact(doc: dict[str, Any]) -> str:
    _ARTIFACT.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return str(_ARTIFACT)


__all__ = ("build_bench_001_geometry_audit", "write_geometry_audit_artifact")
