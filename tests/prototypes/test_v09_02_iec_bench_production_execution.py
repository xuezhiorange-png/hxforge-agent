"""Smoke: V09-02 IEC bench production harness artifacts and honest execution status."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/tasks/evidence"


def test_v09_02_production_matrices_materialized() -> None:
    a3 = json.loads((EVIDENCE / "V09-02-a3-production-comparison-matrix-r1.json").read_text())
    assert a3["threshold_frozen"] is False
    benches = {b["iec_id"]: b for b in a3["bench_summaries"]}
    for iec_id in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"):
        assert iec_id in benches
        assert "fixed_geometry_identity" in benches[iec_id] or benches[iec_id].get("binding_detail")
    assert benches["IEC-BENCH-002"]["blocker"] != "V09_OFFICIAL_PATH_TUBE_HOT_SHELL_COLD_ONLY"
    assert benches["IEC-BENCH-003"]["blocker"] != "V09_OFFICIAL_PATH_TUBE_HOT_SHELL_COLD_ONLY"


def test_v09_02_g06_audit_present() -> None:
    g06 = json.loads((EVIDENCE / "V09-02-g06-fouling-semantic-audit-r1.json").read_text())
    assert g06["G06_STATUS"] == "PARTIAL"
    assert "bench_results" in g06
