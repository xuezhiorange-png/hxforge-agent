"""Shared helpers for V09-01 final acceptance closure (P1-01..P1-03)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from hexagent.engineering_compute.constants import OFFICIAL_RATING_ENGINE_KEY

POSITIVE_SLOTS = frozenset({"P220", "P250", "P275", "P330"})
NEGATIVE_SLOTS = frozenset({"N1", "N2"})


def engineering_summary(eng: dict[str, Any]) -> dict[str, Any]:
    aggregates = eng.get("case_aggregates") or {}
    candidates = eng.get("structural_candidates") or []
    return {
        "engineering_case_id": eng.get("engineering_case_id"),
        "compute_status": eng.get("compute_status"),
        "engineering_feasibility_class": eng.get("engineering_feasibility_class"),
        "input_validation_ok": eng.get("input_validation_ok"),
        "candidate_count": len(candidates),
        "qualified_official_candidate_count": len(
            eng.get("qualified_official_candidate_ids") or []
        ),
        "qualified_official_candidate_ids": list(eng.get("qualified_official_candidate_ids") or []),
        "thermal_duty_pass_count": aggregates.get("thermal_duty_pass_count"),
        "successful_e2e_count": aggregates.get("successful_e2e_count"),
        "canonical_result_hash": eng.get("canonical_result_hash"),
        "kernel_report_hash": eng.get("kernel_report_hash"),
        "normalized_input_hash": eng.get("normalized_input_hash"),
        "field_parity_key": eng.get("canonical_result_hash"),
    }


def assert_positive_engineering(slot: str, eng: dict[str, Any]) -> None:
    assert slot in POSITIVE_SLOTS
    qual_ids = list(eng.get("qualified_official_candidate_ids") or [])
    rows = {str(r["candidate_id"]): r for r in (eng.get("structural_candidates") or [])}
    aggregates = eng.get("case_aggregates") or {}
    if slot in {"P220", "P250", "P275"}:
        assert len(qual_ids) >= 1, f"{slot}: expected joint-qualified candidates"
        for cid in qual_ids:
            row = rows[cid]
            assert row["final_qualification"] == "KERNEL_JOINT_E2E_SUCCESS"
            assert Decimal(str(row["actual_q_w"])) >= Decimal(str(row["target_q_w"]))
            assert len(row.get("k_scenarios") or ()) == 3
            assert row.get("energy_balance_pass") is True
    elif slot == "P330":
        assert eng.get("engineering_feasibility_class") == "HAS_OFFICIAL_QUALIFIED_CANDIDATE"
        assert aggregates.get("successful_e2e_count", 0) >= 1
        assert len(qual_ids) >= 1
        approved_tube_counts = {"955", "1075", "1585"}
        for cid in qual_ids:
            row = rows[cid]
            assert row["final_qualification"] == "KERNEL_JOINT_E2E_SUCCESS"
            geometry = row.get("geometry") or {}
            assert str(geometry.get("physical_tube_count")) in approved_tube_counts
        provenance = eng.get("provenance") or {}
        assert provenance.get("admitted_p330_pair_ids") == (
            "SHELL_0.94_L6.0_N955,SHELL_1.00_L5.5_N1075,"
            "SHELL_1.00_L6.0_N1075,SHELL_1.20_L6.0_N1585"
        )


def assert_negative_engineering(slot: str, eng: dict[str, Any]) -> None:
    assert slot in NEGATIVE_SLOTS
    assert (eng.get("qualified_official_candidate_ids") or []) == []
    if slot == "N1":
        assert eng.get("compute_status") == "INPUT_BLOCKED"
        assert eng.get("input_validation_ok") is False
    if slot == "N2":
        assert eng.get("compute_status") == "COMPUTE_COMPLETE"
        assert eng.get("engineering_feasibility_class") == "NO_FEASIBLE_OFFICIAL_CANDIDATE"


def minimal_case_json_form(case_json: str, *, max_candidates: int) -> dict[str, Any]:
    return {
        "case_json": case_json,
        "max_candidates": max_candidates,
        "rating_engine": OFFICIAL_RATING_ENGINE_KEY,
    }
