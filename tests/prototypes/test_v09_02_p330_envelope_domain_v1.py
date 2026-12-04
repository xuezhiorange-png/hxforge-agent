"""Guards for the official P330 envelope-domain calculation record."""

from __future__ import annotations

import json
from pathlib import Path

_EVIDENCE = (
    Path(__file__).resolve().parents[2]
    / "docs/tasks/evidence/V09-02-p330-envelope-domain-r1.json"
)


def test_envelope_domain_records_official_joint_candidates() -> None:
    payload = json.loads(_EVIDENCE.read_text(encoding="utf-8"))
    assert payload["execution_identity"] == "OFFICIAL_V09"
    rows = payload["rows"]
    qualified = [row for row in rows if row["joint_qualified"] is True]
    assert len(qualified) == payload["P330_ACTUAL_JOINT_QUALIFIED_COUNT"] == 4
    assert {row["shell_m"] for row in qualified} == {"0.94", "1.00", "1.20"}
    short = next(row for row in rows if row["shell_m"] == "0.90")
    assert short["joint_qualified"] is False
    assert short["hydraulic_joint_class"] == "ROBUST_THREE_K_PASS"
    assert payload["return_loss"]["admitted_return_coefficient"] is None
    assert payload["FORMAL_APPROVAL"] is False
