# ruff: noqa: E501
"""R7 approval, disk-package, R0 execution, IEC, geometry, and heat-flow cases."""

from __future__ import annotations

import json
import os
import shutil
import sys
import zipfile
from io import BytesIO
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "docs/tasks/evidence/scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v09_02_actual_evidence_closure as gate  # noqa: E402
from test_v09_02_r4_fail_closed_gate import MutatingRunner, _write_receipt  # noqa: E402
from v09_02_acceptance_integrity import bind_engineering_evidence  # noqa: E402
from v09_02_gate_fixture import _write, known_task174  # noqa: E402

RAW = REPO / "docs/tasks/evidence/V09-02-R6/raw"
RAW_EXECUTION_ID = "r6-full-gate-20270101"
PKG = "V09-02-consolidated-engineering-approval-package-r1.json"


class ReplayRunner:
    def __init__(self, source: Path, mutator, *, r0_exit: int = 0) -> None:
        self.source = source
        self.mutator = mutator
        self.r0_exit = r0_exit
        self._copied = False

    def __call__(self, cmd, *, cwd, timeout):
        del cwd, timeout
        output_dir = Path(os.environ["HX_EVIDENCE_OUTPUT_DIR"])
        if not self._copied:
            for path in self.source.rglob("*"):
                if path.is_file() and path.name != "SANITIZATION.json":
                    dest = output_dir / path.relative_to(self.source)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, dest)
            self._copied = True
            _normalize_r6_raw(output_dir)
        joined = " ".join(cmd)
        if "v09_02_consolidated_engineering_approval_package.py" in joined:
            receipt_path = os.environ.get("HX_APPROVAL_RECEIPT_PATH")
            if receipt_path and Path(receipt_path).is_file():
                receipt = json.loads(Path(receipt_path).read_text(encoding="utf-8"))
                if receipt.get("APPROVED_EVIDENCE_DIGEST") == "pending":
                    binding = bind_engineering_evidence(
                        repo=REPO,
                        output_dir=output_dir,
                        execution_id=os.environ["HX_EVIDENCE_EXECUTION_ID"],
                    )
                    receipt["APPROVED_EVIDENCE_DIGEST"] = binding["APPROVED_EVIDENCE_DIGEST"]
                    Path(receipt_path).write_text(
                        json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
                    )
            proc = __import__("subprocess").run(
                cmd,
                cwd=REPO,
                env={**os.environ, "PYTHONPATH": str(REPO)},
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.mutator(output_dir)
            return proc
        self.mutator(output_dir)
        code = self.r0_exit if "v09_02_r0_v08_exact_replay.py" in joined else 0
        return __import__("subprocess").CompletedProcess(cmd, code, stdout="{}", stderr="")


def _normalize_r6_raw(output_dir: Path) -> None:
    """Refresh only the fields R7 now requires. Numerical payloads stay unchanged."""
    from v09_02_acceptance_integrity import effective_geometry_digest
    from v09_02_gate_fixture import _fixture_r0_coverage

    g06_path = output_dir / "V09-02-g06-fouling-actual-solve.json"
    if g06_path.is_file():
        payload = json.loads(g06_path.read_text(encoding="utf-8"))
        for row in payload.get("bench_rows") or []:
            clean = row.get("EFFECTIVE_CLEAN_SOLVE_GEOMETRY")
            fouled = row.get("EFFECTIVE_FOULED_SOLVE_GEOMETRY")
            if isinstance(clean, dict) and isinstance(fouled, dict):
                clean.setdefault("source", "same_execution_task022_geometry")
                fouled.setdefault("source", "same_execution_task022_geometry")
                row["EFFECTIVE_GEOMETRY_DIGEST"] = effective_geometry_digest(clean, fouled)
        _write(g06_path, payload)
    matrix_path = output_dir / "V09-02-cross-entry-acceptance-matrix-r1.json"
    if matrix_path.is_file():
        matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
        for entries in (matrix.get("rows_by_slot") or {}).values():
            for row in (entries or {}).values():
                if isinstance(row, dict) and not row.get("CANONICAL_HASH_INPUT"):
                    row["HISTORICAL_HASH_BODY_UNRECOVERED"] = True
        if matrix.get("EXECUTION_ID") in {"r6-full-gate-20270101", "r7-full-gate-20270101"}:
            matrix["HISTORICAL_OFFLINE_REPLAY_BINDING"] = matrix.get("EXECUTION_ID")
        _write(matrix_path, matrix)
    manifest_path = output_dir / "reference-regen" / "IEC-BENCH-AMENDED-MANIFEST.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        regen = output_dir / "reference-regen"
        manifest["EXECUTION_ID"] = os.environ["HX_EVIDENCE_EXECUTION_ID"]
        manifest["output_dir"] = str(regen)
        for row in manifest.get("benches") or []:
            if isinstance(row, dict) and row.get("iec_id"):
                row["path"] = str(regen / f"{row['iec_id']}-reference.json")
        _write(manifest_path, manifest)
    witness = output_dir / "V09-02-r0-v08-exact-replay-witness-r1.json"
    if witness.is_file():
        payload = json.loads(witness.read_text(encoding="utf-8"))
        payload["LEGACY_REPLAY_COVERAGE"] = _fixture_r0_coverage()
        payload["pytest_exit_code"] = 0
        payload["pytest_execution_mode"] = "executed_in_worktree"
        payload["baseline_commit"] = "cdd48e361205dd3df1f24007aca36ca3ee048488"
        payload["pytest_command"] = [
            "python",
            "-m",
            "pytest",
            "tests/exchangers/shell_tube/test_task169_selection_release.py",
        ]
        _write(witness, payload)


def _edit(filename: str, editor):
    def mutate(output_dir: Path) -> None:
        path = output_dir / filename
        if not path.is_file():
            return
        payload = json.loads(path.read_text(encoding="utf-8"))
        editor(payload)
        _write(path, payload)

    return mutate


def _rewrite_formula(path: Path) -> None:
    src = zipfile.ZipFile(BytesIO(path.read_bytes()))
    out = BytesIO()
    with zipfile.ZipFile(out, "w") as dest:
        for info in src.infolist():
            payload = src.read(info.filename)
            if info.filename.startswith("xl/worksheets/") and b"B2*B3*B4" in payload:
                payload = payload.replace(b"B2*B3*B4", b"B2*B3*B4+1", 1)
            dest.writestr(info, payload)
    path.write_bytes(out.getvalue())


def _bench003(payload):
    return next(row for row in payload["bench_rows"] if row["iec_id"] == "IEC-BENCH-003")


def _run_main(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutator,
    *,
    raw: bool,
    receipt: bool,
    r0_exit: int = 0,
):
    output_dir = tmp_path / "execution"
    execution_id = RAW_EXECUTION_ID if raw else f"r7-{tmp_path.name}"
    monkeypatch.setenv("HX_EVIDENCE_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", execution_id)
    monkeypatch.setattr(sys, "argv", ["v09_02_actual_evidence_closure.py", "--ci"])
    if receipt:
        _write_receipt(tmp_path, monkeypatch)
    runner = (
        ReplayRunner(RAW, mutator, r0_exit=r0_exit)
        if raw
        else MutatingRunner(mutator, r0_exit=r0_exit)
    )
    gate.set_command_runner(runner)
    gate.set_task174_locator(known_task174)
    try:
        exit_code = gate.main()
    finally:
        gate.set_command_runner(None)
        gate.set_task174_locator(None)
    report = json.loads(
        (output_dir / "V09-02-actual-evidence-gate-r1.json").read_text(encoding="utf-8")
    )
    package_path = output_dir / PKG
    package = json.loads(package_path.read_text(encoding="utf-8")) if package_path.is_file() else {}
    return exit_code, report, package


def _assert_disk_closed(package: dict, *, technical: bool) -> None:
    assert package.get("TECHNICAL_ACCEPTANCE_PASS") is technical
    assert package.get("FORMAL_APPROVAL") is False
    assert package.get("FINAL_ACCEPTANCE_RECORDED") is False
    assert package.get("ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED") is False
    assert package.get("OBTAINED_AUTHORIZATIONS") == []
    assert package.get("READY_AUTHORIZED") is False
    assert package.get("MERGE_AUTHORIZED") is False
    assert package.get("RELEASE_AUTHORIZED") is False
    assert package.get("V09_03_AUTHORIZED") is False
    nested = package.get("approval_items") or {}
    assert (nested.get("C_independent_reference_geometry_amendment") or {}).get(
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL"
    ) is False
    assert (nested.get("D_iec_admission_and_a3_a4_thresholds") or {}).get(
        "IEC_FINAL_ADMISSION_AUTHORIZED"
    ) is False
    assert (nested.get("D_iec_admission_and_a3_a4_thresholds") or {}).get(
        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED"
    ) is False


CASES = []


def _case(case_id, mutator, *, receipt=False, r0_exit=0, kind="technical"):
    CASES.append((case_id, mutator, receipt, r0_exit, kind))


_case("CP", lambda _d: None, receipt=True, kind="control")
_case("CN", lambda _d: None, kind="control")
_case("A1", _edit(PKG, lambda p: p.pop("EXECUTION_COMMIT", None)), receipt=True, kind="approval")
_case(
    "A2",
    _edit(PKG, lambda p: p.__setitem__("REMAINING_BLOCKERS", ["TECHNICAL_ACCEPTANCE_INCOMPLETE"])),
    receipt=True,
    kind="approval",
)
_case(
    "A3",
    _edit(PKG, lambda p: p.__setitem__("ENGINEERING_DECISION_RECORDED", False)),
    receipt=True,
    kind="approval",
)
_case(
    "A4",
    _edit(PKG, lambda p: p.__setitem__("MERGE_AUTHORIZED", True)),
    receipt=True,
    kind="approval",
)
_case(
    "A4R",
    _edit(PKG, lambda p: p.__setitem__("READY_AUTHORIZED", True)),
    receipt=True,
    kind="approval",
)
_case(
    "A4L",
    _edit(PKG, lambda p: p.__setitem__("RELEASE_AUTHORIZED", True)),
    receipt=True,
    kind="approval",
)
_case(
    "A4V",
    _edit(PKG, lambda p: p.__setitem__("V09_03_AUTHORIZED", True)),
    receipt=True,
    kind="approval",
)
_case(
    "A5",
    _edit(PKG, lambda p: p.pop("TECHNICAL_ACCEPTANCE_PASS", None)),
    receipt=True,
    kind="approval",
)
_case(
    "A6",
    _edit(
        PKG,
        lambda p: p.__setitem__(
            "MISSING_AUTHORIZATIONS", ["ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED"]
        ),
    ),
    receipt=True,
    kind="approval",
)
_case("AK2", lambda _d: None, receipt=True, r0_exit=1, kind="technical")
_case(
    "AK3",
    _edit(
        "V09-02-bench-002-churchill-actual-results-r1.json",
        lambda p: p["full_path_device_tube_hydraulics"]["task174_blockers"].append(
            "TASK174_MATERIALIZATION:TypeError"
        ),
    ),
    receipt=True,
    kind="technical",
)
_case(
    "R2",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json",
        lambda p: p["LEGACY_REPLAY_COVERAGE"].__setitem__(
            "r0_v08_exact_replay_collected_nodes_sample",
            [p["LEGACY_REPLAY_COVERAGE"]["r0_v08_exact_replay_collected_nodes_sample"][0]] * 20,
        ),
    ),
)
_case(
    "R3a",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json",
        lambda p: p["LEGACY_REPLAY_COVERAGE"]["r0_v08_exact_replay_executed_nodes"].append(
            p["LEGACY_REPLAY_COVERAGE"]["r0_v08_exact_replay_executed_nodes"][0]
        ),
    ),
)


def _r3b(payload):
    coverage = payload["LEGACY_REPLAY_COVERAGE"]
    node = coverage["r0_v08_exact_replay_collected_nodes"][0]
    coverage["r0_v08_exact_replay_collected_nodes"] = [node]
    coverage["r0_v08_exact_replay_executed_nodes"] = [node]
    coverage["r0_v08_exact_replay_passed_nodes"] = [node]
    coverage["r0_v08_exact_replay_collected_nodes_sample"] = [node]
    coverage["r0_v08_exact_replay_collected_node_count"] = 1


_case("R3b", _edit("V09-02-r0-v08-exact-replay-witness-r1.json", _r3b))


def _r3c(payload):
    coverage = payload["LEGACY_REPLAY_COVERAGE"]
    coverage.pop("r0_v08_exact_replay_collected_nodes", None)
    coverage["r0_v08_exact_replay_collected_node_count"] = len(
        coverage.get("r0_v08_exact_replay_collected_nodes_sample") or []
    )


_case("R3c", _edit("V09-02-r0-v08-exact-replay-witness-r1.json", _r3c))


def _i2(output_dir: Path) -> None:
    path = output_dir / "reference-regen" / "IEC-BENCH-002-reference.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["bench_id"] = "BENCH-BENCH-001"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _i3(output_dir: Path) -> None:
    (output_dir / "reference-regen" / "IEC-BENCH-AMENDED-MANIFEST.json").write_text(
        "{}\n", encoding="utf-8"
    )


def _i4(output_dir: Path) -> None:
    path = output_dir / "reference-regen" / "IEC-BENCH-AMENDED-MANIFEST.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["EXECUTION_ID"] = "other-batch"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


_case("I2", _i2)
_case("I3", _i3)
_case("I4", _i4)
_case("H0", _edit("V09-02-g06-fouling-actual-solve.json", lambda p: p.pop("GEOMETRY_SOURCE", None)))
_case(
    "H4",
    _edit(
        "V09-02-g06-fouling-actual-solve.json",
        lambda p: _bench003(p).pop("EFFECTIVE_CLEAN_SOLVE_GEOMETRY", None),
    ),
)
_case(
    "H5",
    _edit(
        "V09-02-g06-fouling-actual-solve.json",
        lambda p: _bench003(p)["EFFECTIVE_FOULED_SOLVE_GEOMETRY"].__setitem__("area_outer_m2", 1),
    ),
)
_case(
    "H6",
    _edit(
        "V09-02-g06-fouling-actual-solve.json",
        lambda p: _bench003(p)["EFFECTIVE_CLEAN_SOLVE_GEOMETRY"].__setitem__("scenario", "FOULED"),
    ),
)
_case(
    "H7",
    _edit(
        "V09-02-g06-fouling-actual-solve.json",
        lambda p: _bench003(p)["EFFECTIVE_CLEAN_SOLVE_GEOMETRY"].__setitem__(
            "provenance", "REPLAY"
        ),
    ),
)


def _g1(payload):
    record = next(
        item
        for item in payload["bench_rows"][0]["scenario_records"]
        if item["FOULING_SCENARIO"] == "FOULED"
    )
    record["Q_TUBE_W"] = str(-abs(float(record["Q_TUBE_W"])))
    record["Q_SHELL_W"] = str(-abs(float(record["Q_SHELL_W"])))


_case("G1", _edit("V09-02-g06-fouling-actual-solve.json", _g1))


@pytest.mark.parametrize("raw", [False, True])
@pytest.mark.parametrize("case_id,mutator,receipt,r0_exit,kind", CASES)
def test_r7_case(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raw: bool,
    case_id: str,
    mutator,
    receipt: bool,
    r0_exit: int,
    kind: str,
) -> None:
    exit_code, report, package = _run_main(
        tmp_path, monkeypatch, mutator, raw=raw, receipt=receipt, r0_exit=r0_exit
    )
    if case_id == "CP":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is True
        assert report["FINAL_ACCEPTANCE_GATE_PASS"] is True
        assert package.get("FINAL_ACCEPTANCE_RECORDED") is True
        assert exit_code == 0
        return
    if case_id == "CN":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
        assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
        assert report["ENGINEERING_APPROVAL_BLOCKERS"] == ["APPROVAL_RECORD_MISSING"]
        _assert_disk_closed(package, technical=True)
        return
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert (report.get("APPROVAL_EVALUATION") or {}).get("OBTAINED_AUTHORIZATIONS") == []
    if kind == "approval":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
        _assert_disk_closed(package, technical=True)
        return
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert exit_code != 0
    _assert_disk_closed(package, technical=False)


@pytest.mark.parametrize("raw", [False, True])
@pytest.mark.parametrize("fault", ["formula", "json"])
def test_r7_b5_stale_receipt_digest_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, raw: bool, fault: str
) -> None:
    exit_code, report, package = _run_main(
        tmp_path, monkeypatch, lambda _d: None, raw=raw, receipt=True
    )
    assert exit_code == 0
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is True
    receipt_path = Path(os.environ["HX_APPROVAL_RECEIPT_PATH"])
    receipt_before = receipt_path.read_text(encoding="utf-8")
    output_dir = tmp_path / "execution"
    if fault == "formula":
        _rewrite_formula(output_dir / "reference-regen" / "IEC-BENCH-002-calculation-book.xlsx")
    else:
        path = output_dir / "reference-regen" / "IEC-BENCH-002-reference.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["thermal_results"]["q_w"] = 0
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    passed, blockers, _details = gate.reevaluate_live_gate(report, skip_slow=False)
    report["TECHNICAL_EVIDENCE_GATE_PASS"] = passed
    report["REMAINING_BLOCKERS"] = blockers
    approval = gate._evaluate_approval_gate(report)
    assert receipt_path.read_text(encoding="utf-8") == receipt_before
    assert approval["BLOCKER_CODE"] == "APPROVAL_EVIDENCE_DIGEST_MISMATCH"
    assert approval["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert package.get("FINAL_ACCEPTANCE_RECORDED") is True
