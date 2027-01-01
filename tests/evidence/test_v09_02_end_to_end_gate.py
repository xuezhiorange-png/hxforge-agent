# ruff: noqa: E501
"""End-to-end V09-02 gate faults. Each case enters build_report."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "docs/tasks/evidence/scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v09_02_actual_evidence_closure as gate  # noqa: E402
from v09_02_acceptance_integrity import (  # noqa: E402
    bind_engineering_evidence,
    scope_digest,
    sha256_file,
)
from v09_02_gate_fixture import FixtureRunner, known_task174  # noqa: E402


def _run_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fault: str | None) -> dict:
    output_dir = tmp_path / "execution"
    monkeypatch.setenv("HX_EVIDENCE_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", f"r3-{fault or 'valid'}")
    gate.set_command_runner(FixtureRunner(fault))
    gate.set_task174_locator(known_task174)
    try:
        return gate.build_report(skip_slow=False)
    finally:
        gate.set_command_runner(None)
        gate.set_task174_locator(None)


def _assert_technical_rejected(report: dict) -> None:
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert report["REMAINING_BLOCKERS"]


def test_55_a3_execution_id_from_another_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _assert_technical_rejected(_run_gate(tmp_path, monkeypatch, "a3_foreign_execution"))


def test_56_a3_bench001_q_zero_keeps_pass_summaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run_gate(tmp_path, monkeypatch, "a3_q_zero")
    _assert_technical_rejected(report)
    assert report["A3_INDEPENDENT_RECOMPUTATION_PASS"] is False


def test_57_a4_reference_digest_wrong(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    report = _run_gate(tmp_path, monkeypatch, "a4_bad_digest")
    _assert_technical_rejected(report)
    assert report["A4_INDEPENDENT_RECOMPUTATION_PASS"] is False


def test_58_r0_nonzero_exit_with_historical_pass_witness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run_gate(tmp_path, monkeypatch, "r0_nonzero")
    _assert_technical_rejected(report)
    assert report["GENERATOR_EXITS"]["R0_EXIT_CODE"] == 1


def test_59_approval_package_exit_zero_without_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _assert_technical_rejected(_run_gate(tmp_path, monkeypatch, "package_missing"))


def test_60_approval_package_json_corrupt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _assert_technical_rejected(_run_gate(tmp_path, monkeypatch, "package_corrupt"))


def test_61_engineering_regression_cases_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _assert_technical_rejected(_run_gate(tmp_path, monkeypatch, "regression_empty"))


def test_62_engineering_regression_missing_p1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _assert_technical_rejected(_run_gate(tmp_path, monkeypatch, "regression_missing_p1"))


def test_63_cross_entry_matrix_only_nine_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run_gate(tmp_path, monkeypatch, "cross_entry_nine")
    _assert_technical_rejected(report)
    assert report["CROSS_ENTRY_EXACT_18_VERIFIED"] is False


def test_64_g06_empty_bench_rows_with_closed_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run_gate(tmp_path, monkeypatch, "g06_empty_rows")
    _assert_technical_rejected(report)
    assert report["G06_INDEPENDENT_GATE_PASS"] is False


def test_65_task029_declared_success_while_task027_blocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _assert_technical_rejected(_run_gate(tmp_path, monkeypatch, "task029_false_success"))


def test_66_task174_runtime_error_not_masked_by_locator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run_gate(tmp_path, monkeypatch, "task174_runtime")
    _assert_technical_rejected(report)
    assert "TASK174_UNEXPECTED_FAILURE" in report["REMAINING_BLOCKERS"] or any(
        "TASK174" in item for item in report["REMAINING_BLOCKERS"]
    )


def _write_receipt(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **overrides: object) -> Path:
    source = tmp_path / "owner-approval-source.json"
    source_text = "owner-record:owner-approval-source.json#iso-r4-receipt"
    source.write_text(
        json.dumps(
            {
                "record_id": "iso-r4-receipt",
                "authorization_basis": "isolated-test-authority",
                "TASK_ID": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
                "APPROVAL_SOURCE": source_text,
                "decision": "APPROVED",
                "APPROVAL_SCOPE": ["engineering-final-acceptance"],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("HX_APPROVAL_SOURCE_ROOT", str(tmp_path))
    receipt = {
        "TASK_ID": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "APPROVED_COMMIT_SHA": gate._ci_identity(gate._git_head())["REVIEWED_SOURCE_COMMIT"],
        "APPROVED_SOURCE_TREE_OR_SCOPE_DIGEST": scope_digest(REPO),
        "APPROVAL_SCOPE": ["engineering-final-acceptance"],
        "APPROVAL_SOURCE": source_text,
        "APPROVAL_SOURCE_RECORD": "owner-approval-source.json",
        "APPROVED_THRESHOLD_REGISTER_DIGEST": sha256_file(
            REPO
            / "docs/tasks/evidence/candidate/V09-02-accuracy-threshold-register-candidate-r1.json"
        ),
        "APPROVED_REFERENCE_MANIFEST_DIGEST": sha256_file(
            REPO / "docs/tasks/evidence/V09-02-iec-review-and-sha256-manifest-r4.json"
        ),
        "APPROVED_EVIDENCE_DIGEST": "pending",
        "APPROVAL_TIMESTAMP": "2026-12-19T03:00:00Z",
        "grants": {
            "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL": True,
            "IEC_FINAL_ADMISSION_AUTHORIZED": True,
            "A3_A4_THRESHOLD_FREEZE_AUTHORIZED": True,
            "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED": True,
            "READY_AUTHORIZED": False,
            "MERGE_AUTHORIZED": False,
            "RELEASE_AUTHORIZED": False,
            "V09_03_AUTHORIZED": False,
        },
    }
    receipt.update(overrides)
    path = tmp_path / "receipt.json"
    path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    monkeypatch.setenv("HX_APPROVAL_RECEIPT_PATH", str(path))
    return path


def test_67_invalid_approval_timestamp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _write_receipt(tmp_path, monkeypatch, APPROVAL_TIMESTAMP="not-a-time")
    report = _run_gate(tmp_path, monkeypatch, None)
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["APPROVAL_EVALUATION"]["BLOCKER_CODE"] == "APPROVAL_TIMESTAMP_INVALID"
    assert report["APPROVAL_EVALUATION"]["OBTAINED_AUTHORIZATIONS"] == []
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True


def test_68_review_only_scope_cannot_grant_final_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_receipt(tmp_path, monkeypatch, APPROVAL_SCOPE=["review-only"])
    report = _run_gate(tmp_path, monkeypatch, None)
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["APPROVAL_EVALUATION"]["BLOCKER_CODE"] == "APPROVAL_SCOPE_INSUFFICIENT"
    assert report["APPROVAL_EVALUATION"]["OBTAINED_AUTHORIZATIONS"] == []
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True


def test_69_final_flag_without_threshold_and_iec_grants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write_receipt(tmp_path, monkeypatch)
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["grants"]["IEC_FINAL_ADMISSION_AUTHORIZED"] = False
    payload["grants"]["A3_A4_THRESHOLD_FREEZE_AUTHORIZED"] = False
    payload["grants"]["REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL"] = False
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    report = _run_gate(tmp_path, monkeypatch, None)
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert report["APPROVAL_EVALUATION"]["BLOCKER_CODE"] == "PARTIAL_ENGINEERING_AUTHORIZATION"
    assert report["APPROVAL_EVALUATION"]["OBTAINED_AUTHORIZATIONS"] == []
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True


def test_70_replaced_a4_is_not_covered_by_old_a3_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run_gate(tmp_path, monkeypatch, "a4_replaced")
    _assert_technical_rejected(report)
    binding = bind_engineering_evidence(
        repo=REPO,
        output_dir=Path(report["OUTPUT_DIR"]),
        execution_id=report["EXECUTION_ID"],
    )
    old_a3 = sha256_file(
        Path(report["OUTPUT_DIR"]) / "V09-02-a3-production-comparison-matrix-r1.json"
    )
    assert binding["APPROVED_EVIDENCE_DIGEST"] != old_a3


def test_71_replaced_g06_is_not_covered_by_old_a3_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run_gate(tmp_path, monkeypatch, "g06_replaced")
    _assert_technical_rejected(report)
    binding = bind_engineering_evidence(
        repo=REPO,
        output_dir=Path(report["OUTPUT_DIR"]),
        execution_id=report["EXECUTION_ID"],
    )
    old_a3 = sha256_file(
        Path(report["OUTPUT_DIR"]) / "V09-02-a3-production-comparison-matrix-r1.json"
    )
    assert binding["APPROVED_EVIDENCE_DIGEST"] != old_a3


def test_72_a1_reference_content_changed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = REPO / "docs/tasks/evidence/V09-02-a1-analytic-epsilon-ntu-reference-r2.json"
    original = path.read_bytes()
    try:
        path.write_bytes(original + b"\n")
        report = _run_gate(tmp_path, monkeypatch, None)
        _assert_technical_rejected(report)
        assert report["A1_A2_ACTUAL_HASH_VERIFIED"] is False
    finally:
        path.write_bytes(original)


def test_73_clean_and_fouled_geometry_differ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run_gate(tmp_path, monkeypatch, "g06_geometry")
    _assert_technical_rejected(report)
    assert report["G06_INDEPENDENT_GATE_PASS"] is False


def test_74_clean_and_fouled_boundary_differ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run_gate(tmp_path, monkeypatch, "g06_boundary")
    _assert_technical_rejected(report)
    assert report["G06_INDEPENDENT_GATE_PASS"] is False


def test_75_valid_technical_evidence_without_approval_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run_gate(tmp_path, monkeypatch, None)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True, report["REMAINING_BLOCKERS"]
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert report["ENGINEERING_APPROVAL_BLOCKERS"] == ["APPROVAL_RECORD_MISSING"]
