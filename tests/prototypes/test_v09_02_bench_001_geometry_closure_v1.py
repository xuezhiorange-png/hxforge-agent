"""BENCH-001 geometry audit closure (10 mm allowance trace)."""

from __future__ import annotations

import json
from pathlib import Path

from prototypes.v09_thermal_rating.v09_02_fixed_full_rating_v1 import run_bench_full_rating


def test_bench_001_ten_mm_bundle_od_trace() -> None:
    root = Path(__file__).resolve().parents[2]
    path = root / "docs/tasks/evidence/V09-02-iec-bench-001-matched-geometry-reference-r1.json"
    out = run_bench_full_rating("IEC-BENCH-001")
    assert out.provenance.get("matched_geometry_reference_artifact")
    doc = json.loads(path.read_text(encoding="utf-8"))
    trace = doc["ten_mm_extra_mm_diameter_trace"]
    assert trace["verified_identity"] is True
    assert float(trace["task022_bundle_peripheral_allowance_m"]) == 0.005
    assert "bundle_peripheral_allowance_m" in trace["physical_meaning"]
