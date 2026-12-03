"""TASK-169 V09-02 current-geometry legitimacy (track C; Golden path unchanged on track A)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hexagent.exchangers.shell_tube.manufacturable_candidates import (
    validate_request as validate_task168_request,
)
from hexagent.exchangers.shell_tube.manufacturable_candidates.models import CandidateStage
from tests.exchangers.shell_tube.test_task173_integrated_sizing import (
    _attempt_3_geometry_and_c3_preflight,
    _attempt_3_sizing_request,
)


@pytest.mark.coolprop
def test_v09_02_g02_literal_pairing_current_geometry_task024_admits_0_30_cut() -> None:
    """G-02 engineering input with Task024 Stage-14 audit: 0.30 cut VALID, 0.25 BLOCKED."""
    request = _attempt_3_sizing_request()
    outcomes = _attempt_3_geometry_and_c3_preflight(request)
    assert [item["selected_baffle_cut_fraction"] for item in outcomes] == ["0.25", "0.30"]
    assert [item["task024_status"] for item in outcomes] == ["BLOCKED", "VALID"]
    assert all(item["physical_tube_count"] == 253 for item in outcomes)


@pytest.mark.coolprop
def test_v09_02_task168_request_on_current_geometry_is_sizing_executable() -> None:
    sizing = _attempt_3_sizing_request()
    preflight = _attempt_3_geometry_and_c3_preflight(sizing)
    assert any(row["task024_status"] == "VALID" for row in preflight)
    assert any(row["selected_baffle_cut_fraction"] == "0.30" for row in preflight)
    outcome = validate_task168_request(sizing.task168_candidate_request)
    assert outcome.valid is not None
    records = outcome.valid.candidate_records
    assert len(records) == 2
    baffle_blocked = [r for r in records if r.stage is CandidateStage.BAFFLE_GEOMETRY]
    assert len(baffle_blocked) >= 1
    authority_map = {
        a.dimension_role.value: a
        for a in sizing.task168_candidate_request.discrete_candidate_set_authorities
    }
    assert authority_map["BAFFLE_CUT"].values == (Decimal("0.25"), Decimal("0.30"))
