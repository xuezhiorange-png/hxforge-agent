"""Physical bundle envelope from independent geometry supplement coordinates."""

from __future__ import annotations

import math
from typing import Any


def bundle_envelope_from_positions(
    positions: list[dict[str, Any]],
    tube_od_m: float,
) -> tuple[float, float]:
    """Return (bundle_od_m, placement_envelope_diameter_m) from active tube centers."""
    active = [p for p in positions if p.get("active", True)]
    if not active:
        raise ValueError("no active tube positions")
    max_r = 0.0
    for p in active:
        x = float(p["x_m"])
        y = float(p["y_m"])
        max_r = max(max_r, math.hypot(x, y))
    bundle_od = 2.0 * (max_r + tube_od_m / 2.0)
    return bundle_od, bundle_od


def geometry_validity_from_supplement(supp: dict[str, Any]) -> dict[str, Any]:
    g = supp["geometry_scalars"]
    tube_od = float(g["tube_od_m"])
    shell_id = float(g["shell_id_m"])
    positions = supp.get("positions") or []
    measured_bundle, measured_envelope = bundle_envelope_from_positions(positions, tube_od)
    book_bundle = float(g["bundle_od_m"]) if g.get("bundle_od_m") else measured_bundle
    # Bell comparison uses the coordinate bundle (same geometry as Task166), not the book OTL.
    bundle_od = measured_bundle
    radial_clear = max((shell_id - bundle_od) / 2.0, 0.0)
    pitch_m = float(g["pitch_m"])
    tube_count = int(g["tube_count"])
    tube_passes = int(g["tube_passes"])
    tubes_per_pass = tube_count // tube_passes
    fits = bundle_od + 2.0 * radial_clear <= shell_id + 1e-9
    return {
        "tube_count": tube_count,
        "tube_passes": tube_passes,
        "tubes_per_pass": tubes_per_pass,
        "partition_basis": f"{tubes_per_pass} tubes/pass × {tube_passes} passes = {tube_count}",
        "bundle_od_m": bundle_od,
        "bundle_od_book_scalar_m": book_bundle,
        "bundle_od_measured_from_positions_m": measured_bundle,
        "placement_envelope_diameter_m": float(
            g.get("placement_envelope_diameter_m") or measured_envelope
        ),
        "shell_bundle_clearance_radial_m": radial_clear,
        "bundle_outer_envelope_diameter_m": bundle_od,
        "bell_delaware_uses_measured_clearance": True,
        "bundle_plus_clearance_fits_shell_id": fits,
        "pitch_exceeds_od": pitch_m > tube_od,
        "layout_triangular": True,
        "geometry_valid": fits and pitch_m > tube_od and tube_count % tube_passes == 0,
        "coordinate_lattice_complete": bool(supp.get("position_lattice_complete")),
    }


__all__ = ("bundle_envelope_from_positions", "geometry_validity_from_supplement")
