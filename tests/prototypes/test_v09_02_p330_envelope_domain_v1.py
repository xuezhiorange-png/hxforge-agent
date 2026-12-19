"""Guards for the official P330 envelope-domain calculation record."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

_EVIDENCE = (
    Path(__file__).resolve().parents[2] / "docs/tasks/evidence/V09-02-p330-envelope-domain-r1.json"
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


def test_approved_p330_pairs_stay_intact() -> None:
    from hexagent.execution_identity import frozen_r0_v08_execution
    from prototypes.v08_geometry_candidate_generation.official_p330_paired_candidates_v1 import (
        APPROVED_P330_PAIRS,
        admitted_pair_ids,
        pair_catalog_is_not_a_product,
        verified_p330_basis,
    )

    assert pair_catalog_is_not_a_product() is True
    assert len(APPROVED_P330_PAIRS) == 4
    assert admitted_pair_ids().count("SHELL_1.00") == 2
    assert (Decimal("0.94"), Decimal("5.5")) not in {
        (pair.shell_inside_diameter_m, pair.tube_length_m) for pair in APPROVED_P330_PAIRS
    }

    class _Tube:
        mass_flow_kg_s = Decimal("12")

    class _Shell:
        mass_flow_kg_s = Decimal("20")

    class _Case:
        engineering_case_id = "HXFORGE_330KW_STRICT_DP"
        target_duty_w = Decimal("330000")
        tube_side = _Tube()
        shell_side = _Shell()
        max_tube_side_pressure_drop_pa = Decimal("1150")
        max_shell_side_pressure_drop_pa = Decimal("1180")

    with frozen_r0_v08_execution():
        assert verified_p330_basis(_Case()) is False  # type: ignore[arg-type]
