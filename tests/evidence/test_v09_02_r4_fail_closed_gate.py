# ruff: noqa: E501
"""R4 fail-closed diagnostic cases. Each case enters build_report."""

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
    verify_approval_receipt,
)
from v09_02_gate_fixture import FixtureRunner, _write, known_task174  # noqa: E402


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class MutatingRunner(FixtureRunner):
    def __init__(self, mutator, *, r0_exit: int = 0) -> None:
        super().__init__(None)
        self.mutator = mutator
        self.r0_exit = r0_exit

    def __call__(self, cmd, *, cwd, timeout):
        output_dir = Path(__import__("os").environ["HX_EVIDENCE_OUTPUT_DIR"])
        execution_id = __import__("os").environ["HX_EVIDENCE_EXECUTION_ID"]
        joined = " ".join(cmd)
        if not self._written:
            from v09_02_gate_fixture import write_valid_evidence

            write_valid_evidence(output_dir, execution_id)
            self._written = True
        if "v09_02_consolidated_engineering_approval_package.py" in joined:
            proc = self._package(cmd, output_dir)
            self.mutator(output_dir)
            return proc
        self.mutator(output_dir)
        code = self.r0_exit if "v09_02_r0_v08_exact_replay.py" in joined else 0
        return __import__("subprocess").CompletedProcess(cmd, code, stdout="{}", stderr="")


def _run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutator, *, r0_exit: int = 0) -> dict:
    output_dir = tmp_path / "execution"
    monkeypatch.setenv("HX_EVIDENCE_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", f"r4-{tmp_path.name}")
    gate.set_command_runner(MutatingRunner(mutator, r0_exit=r0_exit))
    gate.set_task174_locator(known_task174)
    try:
        return gate.build_report(skip_slow=False)
    finally:
        gate.set_command_runner(None)
        gate.set_task174_locator(None)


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
            }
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


def _mutate_json(output_dir: Path, name: str, mutator) -> None:
    path = output_dir / name
    payload = _load(path)
    mutator(payload)
    _write(path, payload)


def test_c01_valid_technical_evidence_without_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = _run(tmp_path, monkeypatch, lambda _d: None)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True, report["REMAINING_BLOCKERS"]
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert report["REGRESSION_18_OF_18"] is True
    assert report["CROSS_ENTRY_EXACT_18_VERIFIED"] is True
    assert report["EXECUTION_COMPLETE"] is True
    assert report["HEAD_SHA"] == gate._git_head()


def test_c02_r0_actual_exit_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    report = _run(tmp_path, monkeypatch, lambda _d: None, r0_exit=1)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert report["GENERATOR_EXITS"]["R0_EXIT_CODE"] == 1


def test_d01_r0_coverage_zero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mutate(output_dir: Path) -> None:
        def edit(payload: dict) -> None:
            payload["LEGACY_REPLAY_COVERAGE"]["r0_v08_exact_replay_collected_node_count"] = 0

        _mutate_json(output_dir, "V09-02-r0-v08-exact-replay-witness-r1.json", edit)

    report = _run(tmp_path, monkeypatch, mutate)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert "R0_COVERAGE_EMPTY" in report["REMAINING_BLOCKERS"]


def test_d02_r0_replay_not_executed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def mutate(output_dir: Path) -> None:
        def edit(payload: dict) -> None:
            payload["LEGACY_REPLAY_EXECUTED"] = False

        _mutate_json(output_dir, "V09-02-r0-v08-exact-replay-witness-r1.json", edit)

    report = _run(tmp_path, monkeypatch, mutate)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False


def test_d03_r0_hash_flag_false_with_original_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def mutate(output_dir: Path) -> None:
        def edit(payload: dict) -> None:
            payload["R0_V08_MATRIX_HASH_MATCH"] = False

        _mutate_json(output_dir, "V09-02-r0-v08-exact-replay-witness-r1.json", edit)

    report = _run(tmp_path, monkeypatch, mutate)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert "R0_HASH_FLAG_INCONSISTENT" in report["REMAINING_BLOCKERS"]


def test_d21_witness_exit_code_cannot_override_process_exit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def mutate(output_dir: Path) -> None:
        def edit(payload: dict) -> None:
            payload["script_exit_code"] = 0
            payload["pytest_r0_track_status"] = "PASS"

        _mutate_json(output_dir, "V09-02-r0-v08-exact-replay-witness-r1.json", edit)

    report = _run(tmp_path, monkeypatch, mutate, r0_exit=1)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert report["GENERATOR_EXITS"]["R0_EXIT_CODE"] == 1
    assert report["R0_PROCESS_EXIT_CODE"] == 1


def test_d21_ci_entry_returns_nonzero(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    output_dir = tmp_path / "execution"
    monkeypatch.setenv("HX_EVIDENCE_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", "r4-d21-ci")
    monkeypatch.setattr(sys, "argv", ["v09_02_actual_evidence_closure.py", "--ci"])

    def mutate(directory: Path) -> None:
        def edit(payload: dict) -> None:
            payload["script_exit_code"] = 0

        if (directory / "V09-02-r0-v08-exact-replay-witness-r1.json").is_file():
            _mutate_json(directory, "V09-02-r0-v08-exact-replay-witness-r1.json", edit)

    gate.set_command_runner(MutatingRunner(mutate, r0_exit=1))
    gate.set_task174_locator(known_task174)
    try:
        code = gate.main()
    finally:
        gate.set_command_runner(None)
        gate.set_task174_locator(None)
    assert code != 0


def test_d22_same_batch_without_new_outputs_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = _run(tmp_path, monkeypatch, lambda _d: None)
    assert first["TECHNICAL_EVIDENCE_GATE_PASS"] is True, first["REMAINING_BLOCKERS"]
    monkeypatch.setenv("HX_EVIDENCE_OUTPUT_DIR", first["OUTPUT_DIR"])
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", first["EXECUTION_ID"])

    class Silent(FixtureRunner):
        def __call__(self, cmd, *, cwd, timeout):
            return __import__("subprocess").CompletedProcess(cmd, 0, stdout="{}", stderr="")

    gate.set_command_runner(Silent(None))
    gate.set_task174_locator(known_task174)
    try:
        with pytest.raises(RuntimeError, match="SAME_BATCH_STALE_OUTPUT"):
            gate.build_report(skip_slow=False)
    finally:
        gate.set_command_runner(None)
        gate.set_task174_locator(None)


@pytest.mark.parametrize(
    ("case_id", "filename", "editor", "blocker_fragment"),
    [
        (
            "D04",
            "V09-02-g06-fouling-actual-solve.json",
            lambda payload: payload["bench_rows"][0]["scenario_records"][1].__setitem__(
                "ENERGY_RESIDUAL", 1000000
            ),
            "G06",
        ),
        (
            "D05",
            "V09-02-g06-fouling-actual-solve.json",
            lambda payload: payload["bench_rows"][0]["scenario_records"][1].__setitem__(
                "Q_FOULED", 300000
            ),
            "G06",
        ),
        (
            "D06",
            "V09-02-g06-fouling-actual-solve.json",
            lambda payload: payload["bench_rows"][0]["scenario_records"][1]["identity"].__setitem__(
                "shell_id_m", "9.9"
            ),
            "G06",
        ),
        (
            "D07",
            "V09-02-g06-fouling-actual-solve.json",
            lambda payload: payload["bench_rows"][0]["scenario_records"][1].__setitem__(
                "BENCH_ID", "IEC-BENCH-003"
            ),
            "G06",
        ),
        (
            "D08",
            "V09-02-g06-fouling-actual-solve.json",
            lambda payload: payload["bench_rows"][0].__setitem__("status", "BLOCKED"),
            "G06",
        ),
        (
            "C03",
            "V09-02-g06-fouling-actual-solve.json",
            lambda payload: payload["bench_rows"][0]["scenario_records"][1].__setitem__(
                "CONVERGENCE_STATUS", False
            ),
            "G06",
        ),
        (
            "D09",
            "V09-02-iec-production-actual-results-r1.json",
            lambda payload: payload.__setitem__("producer", "DIAGNOSTIC_ONLY"),
            "PRODUCER",
        ),
        (
            "D10",
            "V09-02-cross-entry-acceptance-matrix-r1.json",
            lambda payload: payload["rows_by_slot"]["P250"]["I2_SYNC_API"].__setitem__(
                "engineering_feasibility_class", "THERMODYNAMICALLY_INFEASIBLE"
            ),
            "P250",
        ),
        (
            "D11",
            "V09-02-cross-entry-acceptance-matrix-r1.json",
            lambda payload: payload["rows_by_slot"]["P250"]["I2_SYNC_API"].__setitem__(
                "canonical_result_hash", "tampered-hash"
            ),
            "HASH_PARITY",
        ),
        (
            "C04",
            "V09-02-cross-entry-acceptance-matrix-r1.json",
            lambda payload: payload["rows_by_slot"]["P220"].pop("I3_STREAM_API", None),
            "CROSS_ENTRY",
        ),
        (
            "D12",
            "V09-02-engineering-regression-v08-vs-v09-r1.json",
            lambda payload: payload["cases"]["P1_250kW"]["kernel_v09_fakheri"].__setitem__(
                "candidates", [{}]
            ),
            "REGRESSION",
        ),
        (
            "D13",
            "V09-02-engineering-regression-v08-vs-v09-r1.json",
            lambda payload: payload["cases"]["P1_250kW"]["kernel_v09_fakheri"].__setitem__(
                "candidate_count", 999
            ),
            "REGRESSION",
        ),
        (
            "D14",
            "V09-02-bench-002-churchill-actual-results-r1.json",
            lambda payload: payload.__setitem__("status", "PARTIAL"),
            "CHURCHILL_STATUS",
        ),
        (
            "D15",
            "V09-02-bench-002-churchill-actual-results-r1.json",
            lambda payload: payload["full_path_device_tube_hydraulics"][
                "official_hydraulic_closure"
            ].__setitem__("tube_property_valid", False),
            "TUBE_PROPERTY",
        ),
        (
            "D16",
            "V09-02-bench-002-churchill-actual-results-r1.json",
            lambda payload: payload["full_path_device_tube_hydraulics"][
                "official_hydraulic_closure"
            ].__setitem__("limited_churchill_friction_used", False),
            "LIMITED_CHURCHILL",
        ),
        (
            "D17",
            "V09-02-bench-002-churchill-actual-results-r1.json",
            lambda payload: payload["full_path_device_tube_hydraulics"].update(
                {
                    "task174_blockers": [
                        "TASK174_MATERIALIZATION:ValueError",
                        "TASK174_MATERIALIZATION:TypeError",
                    ],
                    "task174_exception_message": None,
                }
            ),
            "TASK174",
        ),
        (
            "D18",
            "V09-02-frozen-iec-manifest-verify-r1.json",
            lambda payload: payload.__setitem__("FROZEN_IEC_MANIFEST_MATCH", False),
            "FROZEN_IEC_GENERATOR_DISK_CONFLICT",
        ),
        (
            "D19",
            "V09-02-independent-reference-execution-r1.json",
            lambda payload: payload.__setitem__("INDEPENDENT_REFERENCE_COMPLETE_COUNT", 0),
            "FROZEN_INDEPENDENT_REFERENCE_INCOMPLETE",
        ),
        (
            "D20",
            "V09-02-independent-reference-execution-r1.json",
            lambda payload: payload["REFERENCE_CONSISTENCY"][0]["workbook"].__setitem__(
                "FORMULA_IDENTICAL", False
            ),
            "REFERENCE_DETAIL_FAIL",
        ),
    ],
)
def test_r4_technical_counterexample(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case_id: str,
    filename: str,
    editor,
    blocker_fragment: str,
) -> None:
    del case_id

    def mutate(output_dir: Path) -> None:
        _mutate_json(output_dir, filename, editor)

    report = _run(tmp_path, monkeypatch, mutate)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert any(blocker_fragment in item for item in report["REMAINING_BLOCKERS"]), report[
        "REMAINING_BLOCKERS"
    ]


def test_d23_package_digest_mismatch_is_not_reported_as_missing_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def mutate(output_dir: Path) -> None:
        path = output_dir / "V09-02-consolidated-engineering-approval-package-r1.json"
        if not path.is_file():
            return
        payload = _load(path)
        payload["EVIDENCE_BINDING"]["APPROVED_EVIDENCE_DIGEST"] = "0" * 64
        _write(path, payload)

    report = _run(tmp_path, monkeypatch, mutate)
    assert report["APPROVAL_EVIDENCE_BINDING_COMPLETE"] is False
    assert report["ENGINEERING_APPROVAL_BLOCKERS"] == ["APPROVAL_EVIDENCE_DIGEST_MISMATCH"]
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False


def test_c06_package_digest_mismatch_with_valid_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_receipt(tmp_path, monkeypatch)

    def mutate(output_dir: Path) -> None:
        path = output_dir / "V09-02-consolidated-engineering-approval-package-r1.json"
        if not path.is_file():
            return
        payload = _load(path)
        payload["EVIDENCE_BINDING"]["APPROVED_EVIDENCE_DIGEST"] = "0" * 64
        _write(path, payload)

    report = _run(tmp_path, monkeypatch, mutate)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True, report["REMAINING_BLOCKERS"]
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert report["ENGINEERING_APPROVAL_BLOCKERS"] == ["APPROVAL_EVIDENCE_DIGEST_MISMATCH"]
    assert report["APPROVAL_EVALUATION"]["OBTAINED_AUTHORIZATIONS"] == []


def test_d24_bare_github_source_cannot_grant_final_acceptance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_receipt(tmp_path, monkeypatch, APPROVAL_SOURCE="github:")
    report = _run(tmp_path, monkeypatch, lambda _d: None)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True, report["REMAINING_BLOCKERS"]
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert report["APPROVAL_EVALUATION"]["OBTAINED_AUTHORIZATIONS"] == []


def test_d25_future_approval_timestamp_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_receipt(tmp_path, monkeypatch, APPROVAL_TIMESTAMP="2099-12-31T00:00:00Z")
    report = _run(tmp_path, monkeypatch, lambda _d: None)
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert report["APPROVAL_EVALUATION"]["BLOCKER_CODE"] == "APPROVAL_TIMESTAMP_IN_FUTURE"
    assert report["APPROVAL_EVALUATION"]["OBTAINED_AUTHORIZATIONS"] == []


def test_d26_package_rejection_overrides_valid_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_receipt(tmp_path, monkeypatch)

    def mutate(output_dir: Path) -> None:
        path = output_dir / "V09-02-consolidated-engineering-approval-package-r1.json"
        if not path.is_file():
            return
        payload = _load(path)
        payload["FORMAL_APPROVAL"] = False
        payload["FINAL_ACCEPTANCE_RECORDED"] = False
        payload["APPROVAL_BLOCKER"] = "APPROVAL_RECORD_MISSING"
        _write(path, payload)

    report = _run(tmp_path, monkeypatch, mutate)
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["ENGINEERING_APPROVAL_BLOCKERS"] == ["APPROVAL_PACKAGE_REJECTED"]


def test_d27_package_head_mismatch_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_receipt(tmp_path, monkeypatch)

    def mutate(output_dir: Path) -> None:
        path = output_dir / "V09-02-consolidated-engineering-approval-package-r1.json"
        if not path.is_file():
            return
        payload = _load(path)
        payload["HEAD_SHA"] = "42d4886a09c7c4377b15acd3be7818b626e23bb0"
        _write(path, payload)

    report = _run(tmp_path, monkeypatch, mutate)
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert report["ENGINEERING_APPROVAL_BLOCKERS"] == ["APPROVAL_PACKAGE_HEAD_MISMATCH"]


def test_c05_review_only_receipt_does_not_leak_grants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_receipt(tmp_path, monkeypatch, APPROVAL_SCOPE=["review-only"])
    report = _run(tmp_path, monkeypatch, lambda _d: None)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True, report["REMAINING_BLOCKERS"]
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert report["APPROVAL_EVALUATION"]["OBTAINED_AUTHORIZATIONS"] == []


def test_isolated_positive_approval_requires_complete_grants(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_receipt(tmp_path, monkeypatch)
    report = _run(tmp_path, monkeypatch, lambda _d: None)
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True, report["REMAINING_BLOCKERS"]
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is True, report["ENGINEERING_APPROVAL_BLOCKERS"]
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is True
    assert not (REPO / "docs/tasks/evidence/approvals").exists()


@pytest.mark.parametrize(
    "filename",
    ["V09-02-a4-production-comparison-matrix-r1.json", "V09-02-g06-fouling-actual-solve.json"],
)
def test_stale_receipt_rejected_after_non_numeric_evidence_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: str
) -> None:
    receipt_path = _write_receipt(tmp_path, monkeypatch)
    report = _run(tmp_path, monkeypatch, lambda _d: None)
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is True, report["ENGINEERING_APPROVAL_BLOCKERS"]
    receipt_bytes = receipt_path.read_bytes()
    output_dir = Path(report["OUTPUT_DIR"])
    payload = _load(output_dir / filename)
    payload["REVIEW_NOTE"] = "non-numeric-binding-change"
    _write(output_dir / filename, payload)
    assert receipt_path.read_bytes() == receipt_bytes
    binding = bind_engineering_evidence(
        repo=REPO, output_dir=output_dir, execution_id=report["EXECUTION_ID"]
    )
    receipt = json.loads(receipt_bytes.decode("utf-8"))
    checked = verify_approval_receipt(
        receipt,
        task_id="V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        commit_sha=report["REVIEWED_SOURCE_COMMIT"],
        scope_digest_value=scope_digest(REPO),
        threshold_digest=receipt["APPROVED_THRESHOLD_REGISTER_DIGEST"],
        reference_digest=receipt["APPROVED_REFERENCE_MANIFEST_DIGEST"],
        evidence_digest=binding["APPROVED_EVIDENCE_DIGEST"],
    )
    assert checked["BLOCKER_CODE"] == "APPROVAL_EVIDENCE_DIGEST_MISMATCH"
    assert checked["OBTAINED_AUTHORIZATIONS"] == []
    assert (
        binding["STABLE_NUMERICAL_PAYLOAD_DIGEST"]
        == report["LIVE_GATE_DETAILS"]["EVIDENCE_BINDING"]["STABLE_NUMERICAL_PAYLOAD_DIGEST"]
    )
