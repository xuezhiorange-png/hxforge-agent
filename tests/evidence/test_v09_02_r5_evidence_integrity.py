# ruff: noqa: E501
"""R5 independent evidence-integrity cases. Each fault enters build_report."""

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
from test_v09_02_r4_fail_closed_gate import MutatingRunner, _write_receipt  # noqa: E402
from v09_02_gate_fixture import _write, known_task174  # noqa: E402


def _edit(filename: str, editor):
    def mutate(output_dir: Path) -> None:
        path = output_dir / filename
        if not path.is_file():
            return
        payload = json.loads(path.read_text(encoding="utf-8"))
        editor(payload)
        _write(path, payload)

    return mutate


def _run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutator, *, r0_exit: int = 0) -> dict:
    output_dir = tmp_path / "execution"
    monkeypatch.setenv("HX_EVIDENCE_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", f"r5-{tmp_path.name}")
    gate.set_command_runner(MutatingRunner(mutator, r0_exit=r0_exit))
    gate.set_task174_locator(known_task174)
    try:
        return gate.build_report(skip_slow=False)
    finally:
        gate.set_command_runner(None)
        gate.set_task174_locator(None)


def _assert_technical_reject(report: dict) -> None:
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False


def _assert_approval_reject(report: dict) -> None:
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert (report.get("APPROVAL_EVALUATION") or {}).get("OBTAINED_AUTHORIZATIONS") == []


@pytest.mark.parametrize(
    ("case_id", "mutator"),
    [
        (
            "TASK174-TYPEERROR-KEEP-MESSAGE",
            _edit(
                "V09-02-bench-002-churchill-actual-results-r1.json",
                lambda payload: payload["full_path_device_tube_hydraulics"][
                    "task174_blockers"
                ].append("TASK174_MATERIALIZATION:TypeError"),
            ),
        ),
        (
            "TASK174-VALUEERROR-AND-RUNTIME",
            _edit(
                "V09-02-bench-002-churchill-actual-results-r1.json",
                lambda payload: payload["full_path_device_tube_hydraulics"][
                    "task174_blockers"
                ].append("TASK174_MATERIALIZATION:RuntimeError"),
            ),
        ),
        (
            "TASK174-TYPE-MESSAGE-MISMATCH",
            _edit(
                "V09-02-bench-002-churchill-actual-results-r1.json",
                lambda payload: payload["full_path_device_tube_hydraulics"].__setitem__(
                    "task174_exception_message",
                    "RuntimeError: candidate TASK171 blocked: UNSUPPORTED_TOPOLOGY:configuration",
                ),
            ),
        ),
        (
            "TASK174-FIRST-EXCEPTION-MISSING",
            _edit(
                "V09-02-bench-002-churchill-actual-results-r1.json",
                lambda payload: payload["full_path_device_tube_hydraulics"].update(
                    {
                        "task174_exception_message": None,
                        "TASK174_EXCEPTION_PROVENANCE": "EVIDENCE_INSUFFICIENT",
                        "ACTUAL_EXECUTION_EXCEPTION": {
                            "type": None,
                            "message": None,
                            "provenance": "ACTUAL_EXECUTION_EXCEPTION",
                        },
                    }
                ),
            ),
        ),
        (
            "TASK174-REPLAY-DISGUISED-AS-ACTUAL",
            _edit(
                "V09-02-bench-002-churchill-actual-results-r1.json",
                lambda payload: payload["full_path_device_tube_hydraulics"].__setitem__(
                    "TASK174_EXCEPTION_PROVENANCE", "REPLAY_EXCEPTION"
                ),
            ),
        ),
        (
            "TASK174-SUCCESS-WITH-BLOCKER",
            _edit(
                "V09-02-bench-002-churchill-actual-results-r1.json",
                lambda payload: payload["full_path_device_tube_hydraulics"].__setitem__(
                    "task174_status", "SUCCESS"
                ),
            ),
        ),
        (
            "TASK174-UNKNOWN-BLOCKER",
            _edit(
                "V09-02-bench-002-churchill-actual-results-r1.json",
                lambda payload: payload["full_path_device_tube_hydraulics"][
                    "task174_blockers"
                ].append("TASK174_UNKNOWN_BLOCK"),
            ),
        ),
        (
            "R5-G01",
            _edit(
                "V09-02-g06-fouling-actual-solve.json",
                lambda payload: payload["bench_rows"][0]["scenario_records"][1].__setitem__(
                    "KERNEL_Q_W", 0
                ),
            ),
        ),
        (
            "R5-G02",
            _edit(
                "V09-02-g06-fouling-actual-solve.json",
                lambda payload: payload["bench_rows"][0]["scenario_records"][1].__setitem__(
                    "UA_FOULED", 1
                ),
            ),
        ),
        (
            "R5-G03",
            _edit(
                "V09-02-g06-fouling-actual-solve.json",
                lambda payload: payload["bench_rows"][0]["scenario_records"][1].__setitem__(
                    "ENERGY_RESIDUAL", -1000000
                ),
            ),
        ),
        (
            "R5-G04",
            _edit(
                "V09-02-g06-fouling-actual-solve.json",
                lambda payload: payload["bench_rows"][0]["scenario_records"][1].__setitem__(
                    "ENERGY_BALANCE_PASS", False
                ),
            ),
        ),
        (
            "R5-G05",
            _edit(
                "V09-02-g06-fouling-actual-solve.json",
                lambda payload: payload["bench_rows"][0]["scenario_records"][1][
                    "identity"
                ].__setitem__("KERNEL_STATUS", "BLOCKED"),
            ),
        ),
        (
            "R5-G06",
            _edit(
                "V09-02-g06-fouling-actual-solve.json",
                lambda payload: _sync_shell(payload),
            ),
        ),
        (
            "R5-X01",
            _edit(
                "V09-02-cross-entry-acceptance-matrix-r1.json",
                lambda payload: payload["rows_by_slot"]["P250"]["I2_SYNC_API"].update(
                    {
                        "qualified_official_candidate_count": 0,
                        "qualified_official_candidate_ids": [],
                    }
                ),
            ),
        ),
        (
            "R5-X02",
            _edit(
                "V09-02-engineering-regression-v08-vs-v09-r1.json",
                lambda payload: payload["cases"]["P1_250kW"]["kernel_v09_fakheri"]["candidates"][
                    0
                ].__setitem__("actual_q_w", "NaN"),
            ),
        ),
        (
            "R5-X03",
            _edit(
                "V09-02-engineering-regression-v08-vs-v09-r1.json",
                lambda payload: payload["cases"]["P1_250kW"]["kernel_v09_fakheri"]["candidates"][
                    0
                ].__setitem__("energy_balance_pass", False),
            ),
        ),
        (
            "R5-R01",
            _edit(
                "V09-02-r0-v08-exact-replay-witness-r1.json",
                lambda payload: payload["LEGACY_REPLAY_COVERAGE"].__setitem__(
                    "pytest_targets_executed", ["tests/unit/test_units.py"]
                ),
            ),
        ),
        (
            "R5-I01",
            _edit(
                "V09-02-independent-reference-execution-r1.json",
                lambda payload: payload["REFERENCE_CONSISTENCY"][1].__setitem__(
                    "iec_id", "IEC-BENCH-001"
                ),
            ),
        ),
    ],
)
def test_r5_technical_fault_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case_id: str, mutator
) -> None:
    del case_id
    _assert_technical_reject(_run(tmp_path, monkeypatch, mutator))


def _sync_shell(payload: dict) -> None:
    row = payload["bench_rows"][0]
    row["clean_identity"]["shell_id_m"] = "9.9"
    row["fouled_identity"]["shell_id_m"] = "9.9"
    for record in row["scenario_records"]:
        record["identity"]["shell_id_m"] = "9.9"


def test_r5_i02_missing_workbook_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def mutate(output_dir: Path) -> None:
        target = output_dir / "reference-regen" / "IEC-BENCH-002-calculation-book.xlsx"
        if target.is_file():
            target.unlink()

    _assert_technical_reject(_run(tmp_path, monkeypatch, mutate))


@pytest.mark.parametrize(
    ("case_id", "mutator"),
    [
        (
            "R5-A01",
            _edit(
                "V09-02-consolidated-engineering-approval-package-r1.json",
                lambda payload: payload.__setitem__(
                    "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED", False
                ),
            ),
        ),
        (
            "R5-A02",
            _edit(
                "V09-02-consolidated-engineering-approval-package-r1.json",
                lambda payload: payload.__setitem__("APPROVAL_SCOPE", ["review-only"]),
            ),
        ),
        (
            "R5-A03",
            _edit(
                "V09-02-consolidated-engineering-approval-package-r1.json",
                lambda payload: payload["approval_items"][
                    "D_iec_admission_and_a3_a4_thresholds"
                ].__setitem__("A3_A4_THRESHOLD_FREEZE_AUTHORIZED", False),
            ),
        ),
        (
            "R5-A05",
            _edit(
                "V09-02-consolidated-engineering-approval-package-r1.json",
                lambda payload: payload.update(
                    {
                        "TECHNICAL_ACCEPTANCE_PASS": False,
                        "REMAINING_BLOCKERS": ["TECHNICAL_ACCEPTANCE_INCOMPLETE"],
                    }
                ),
            ),
        ),
        (
            "R5-A06",
            _edit(
                "V09-02-consolidated-engineering-approval-package-r1.json",
                lambda payload: payload.__setitem__("EXECUTION_ID", "other-batch"),
            ),
        ),
    ],
)
def test_r5_approval_package_fault_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case_id: str, mutator
) -> None:
    del case_id
    _write_receipt(tmp_path, monkeypatch)
    _assert_approval_reject(_run(tmp_path, monkeypatch, mutator))


def test_r5_a04_source_denial_overrides_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    receipt = _write_receipt(tmp_path, monkeypatch)
    del receipt
    source = tmp_path / "owner-approval-source.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    payload["decision"] = "REJECTED"
    source.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    _assert_approval_reject(_run(tmp_path, monkeypatch, lambda _output: None))


def test_r5_a07_r0_failure_cannot_record_final_acceptance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_receipt(tmp_path, monkeypatch)
    report = _run(tmp_path, monkeypatch, lambda _output: None, r0_exit=1)
    _assert_technical_reject(report)
    _assert_approval_reject(report)


def test_r5_a08_task174_extra_exception_with_valid_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_receipt(tmp_path, monkeypatch)
    report = _run(
        tmp_path,
        monkeypatch,
        _edit(
            "V09-02-bench-002-churchill-actual-results-r1.json",
            lambda payload: payload["full_path_device_tube_hydraulics"]["task174_blockers"].append(
                "TASK174_MATERIALIZATION:TypeError"
            ),
        ),
    )
    _assert_technical_reject(report)
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False


def test_r5_positive_isolated_approval_still_passes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_receipt(tmp_path, monkeypatch)
    report = _run(tmp_path, monkeypatch, lambda _output: None)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is True
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is True


def test_r5_technical_pass_without_approval_keeps_final_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run(tmp_path, monkeypatch, lambda _output: None)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
