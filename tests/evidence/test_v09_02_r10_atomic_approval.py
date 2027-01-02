# ruff: noqa: E501
"""R10 atomic approval publication, state-model, and evidence-consistency cases."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "docs/tasks/evidence/scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v09_02_actual_evidence_closure as gate  # noqa: E402
from test_v09_02_r4_fail_closed_gate import MutatingRunner, _write_receipt  # noqa: E402
from v09_02_acceptance_integrity import bind_engineering_evidence  # noqa: E402
from v09_02_approval_state import (  # noqa: E402
    expected_published_package,
    schema_mutations,
    validate_package,
)
from v09_02_gate_fixture import _write, known_task174  # noqa: E402

RAW = REPO / "docs/tasks/evidence/V09-02-R9/raw"
RAW_EXECUTION_ID = "r9-full-gate-20270102"
PKG = "V09-02-consolidated-engineering-approval-package-r1.json"
SKIP_RAW = {
    "SANITIZATION.json",
    "EXECUTION_BATCH.json",
    "V09-02-actual-evidence-gate-r1.json",
    PKG,
}


class RawRunner:
    def __init__(self, mutator) -> None:
        self.mutator = mutator
        self._copied = False

    def __call__(self, cmd, *, cwd, timeout):
        del cwd, timeout
        output_dir = Path(os.environ["HX_EVIDENCE_OUTPUT_DIR"])
        if not self._copied:
            for path in RAW.rglob("*"):
                if path.is_file() and path.name not in SKIP_RAW:
                    dest = output_dir / path.relative_to(RAW)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, dest)
            self._copied = True
            manifest_path = output_dir / "reference-regen" / "IEC-BENCH-AMENDED-MANIFEST.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            regen = output_dir / "reference-regen"
            manifest["output_dir"] = str(regen)
            for row in manifest.get("benches") or []:
                row["path"] = str(regen / f"{row['iec_id']}-reference.json")
            _write(manifest_path, manifest)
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
            proc = subprocess.run(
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
        return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")


def _edit(filename: str, editor):
    def mutate(output_dir: Path) -> None:
        path = output_dir / filename
        if not path.is_file():
            return
        payload = json.loads(path.read_text(encoding="utf-8"))
        editor(payload)
        _write(path, payload)

    return mutate


def _clear_approval_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HX_APPROVAL_RECEIPT_PATH", raising=False)
    monkeypatch.delenv("HX_APPROVAL_SOURCE_ROOT", raising=False)
    monkeypatch.delenv("GITHUB_EVENT_PATH", raising=False)


def _apply_disk(path: Path, kind: str) -> None:
    if kind == "IO_ARRAY":
        path.write_text("[]\n", encoding="utf-8")
        return
    payload = json.loads(path.read_text(encoding="utf-8"))
    if kind == "DHEAD":
        payload["PR_HEAD_SHA"] = "0" * 40
    elif kind == "DMERGE":
        payload["MERGE_REF_COMMIT"] = "0" * 40
    elif kind == "DEXEC":
        payload["EXECUTION_COMPLETE"] = False
    elif kind == "DBIND":
        payload.setdefault("EVIDENCE_BINDING", {})["COMPLETE"] = 1
    elif kind == "DIO1":
        payload["READY_AUTHORIZED"] = True
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _run(tmp_path, monkeypatch, mutator, *, raw: bool, receipt: bool, disk=None, merge=False):
    _clear_approval_env(monkeypatch)
    output_dir = tmp_path / "execution"
    execution_id = RAW_EXECUTION_ID if raw else f"r10-{tmp_path.name}"
    monkeypatch.setenv("HX_EVIDENCE_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", execution_id)
    monkeypatch.setattr(sys, "argv", ["v09_02_actual_evidence_closure.py", "--ci"])
    if merge:
        parent = subprocess.check_output(["git", "rev-parse", "HEAD^"], cwd=REPO, text=True).strip()
        event = tmp_path / "event.json"
        event.write_text(
            json.dumps({"pull_request": {"head": {"sha": parent}, "base": {"sha": parent}}}),
            encoding="utf-8",
        )
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    if receipt:
        _write_receipt(tmp_path, monkeypatch)
    if disk:
        gate.set_disk_readback_hook(lambda path: _apply_disk(path, disk))
    runner = RawRunner(mutator) if raw else MutatingRunner(mutator)
    gate.set_command_runner(runner)
    gate.set_task174_locator(known_task174)
    try:
        exit_code = gate.main()
    finally:
        gate.set_command_runner(None)
        gate.set_task174_locator(None)
        gate.set_disk_readback_hook(None)
        _clear_approval_env(monkeypatch)
    report = json.loads(
        (output_dir / "V09-02-actual-evidence-gate-r1.json").read_text(encoding="utf-8")
    )
    package = json.loads((output_dir / PKG).read_text(encoding="utf-8"))
    return exit_code, report, package


def _closed(package: dict) -> None:
    assert package.get("FORMAL_APPROVAL") is False
    assert package.get("FINAL_ACCEPTANCE_RECORDED") is False
    assert package.get("READY_AUTHORIZED") is False
    assert package.get("MERGE_AUTHORIZED") is False
    assert package.get("RELEASE_AUTHORIZED") is False
    assert package.get("V09_03_AUTHORIZED") is False
    assert package.get("TAG_AUTHORIZED") is False


def _parity(report: dict, package: dict) -> None:
    evaluation = report.get("APPROVAL_EVALUATION") or {}
    assert evaluation.get("MISSING_AUTHORIZATIONS") == package.get("MISSING_AUTHORIZATIONS")
    assert evaluation.get("OBTAINED_AUTHORIZATIONS") == (
        package.get("OBTAINED_AUTHORIZATIONS") if report.get("FINAL_ACCEPTANCE_GATE_PASS") else []
    )
    summary = report.get("DISK_APPROVAL_PACKAGE") or {}
    assert summary.get("MISSING_AUTHORIZATIONS") == package.get("MISSING_AUTHORIZATIONS")
    assert summary.get("FORMAL_APPROVAL") is package.get("FORMAL_APPROVAL")


CASES = []


def _case(case_id, mutator, *, receipt=False, disk=None, merge=False, kind="approval"):
    CASES.append((case_id, mutator, receipt, disk, merge, kind))


_case("CP", lambda _d: None, receipt=True, kind="control")
_case("CN", lambda _d: None, kind="control")
_case("PFORM", _edit(PKG, lambda p: p.__setitem__("FORMAL_APPROVAL", True)), receipt=True)
_case(
    "PNEED",
    _edit(PKG, lambda p: p.__setitem__("ENGINEERING_APPROVAL_REQUIRED", False)),
    receipt=True,
)
_case("DHEAD", lambda _d: None, receipt=True, disk="DHEAD", merge=True, kind="disk")
_case("DMERGE", lambda _d: None, receipt=True, disk="DMERGE", merge=True, kind="disk")
_case("DEXEC", lambda _d: None, receipt=True, disk="DEXEC", merge=True, kind="disk")
_case("DBIND", lambda _d: None, receipt=True, disk="DBIND", merge=True, kind="disk")
_case(
    "R_TARGET_ONLY",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json",
        lambda p: p.__setitem__(
            "pytest_command",
            ["tests/exchangers/shell_tube/test_task169_selection_release.py"],
        ),
    ),
    kind="technical",
)
_case(
    "R_ALIAS",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json",
        lambda p: p["pytest_command"].insert(
            p["pytest_command"].index(
                "tests/exchangers/shell_tube/test_task169_selection_release.py"
            ),
            "--collectonly",
        ),
    ),
    kind="technical",
)
_case(
    "G_COPY",
    _edit(
        "V09-02-g06-fouling-actual-solve.json",
        lambda p: next(
            record
            for record in p["bench_rows"][0]["scenario_records"]
            if record["FOULING_SCENARIO"] == "CLEAN"
        ).__setitem__("Q_FOULED", "-1"),
    ),
    kind="technical",
)
_case("PC", _edit(PKG, lambda p: p.__setitem__("EXECUTION_COMPLETE", False)), receipt=True)
_case(
    "PD",
    _edit(PKG, lambda p: p.__setitem__("TECHNICAL_EXECUTION_COMPLETE", False)),
    receipt=True,
)


@pytest.mark.parametrize("raw", [False, True])
@pytest.mark.parametrize("case_id,mutator,receipt,disk,merge,kind", CASES)
def test_r10_case(tmp_path, monkeypatch, raw, case_id, mutator, receipt, disk, merge, kind) -> None:
    exit_code, report, package = _run(
        tmp_path, monkeypatch, mutator, raw=raw, receipt=receipt, disk=disk, merge=merge
    )
    _parity(report, package)
    if case_id == "CP":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["FINAL_ACCEPTANCE_GATE_PASS"] is True
        assert exit_code == 0
        return
    if case_id == "CN":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
        _closed(package)
        return
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    _closed(package)
    if kind == "technical":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
        assert exit_code != 0
        return
    if kind == "disk":
        assert exit_code != 0
        assert package.get("status") == "DISK_APPROVAL_PACKAGE_MISMATCH"
        assert package.get("EXECUTION_COMPLETE") is True
        return
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert package.get("EXECUTION_COMPLETE") is True


def _x_new_as_old(output_dir: Path) -> None:
    path = output_dir / "V09-02-cross-entry-acceptance-matrix-r1.json"
    if not path.is_file():
        return
    matrix = json.loads(path.read_text(encoding="utf-8"))
    row = matrix["rows_by_slot"]["P220"]["I1_CLI"]
    row.pop("CANONICAL_HASH_INPUT", None)
    row["HISTORICAL_HASH_BODY_UNRECOVERED"] = True
    matrix["HISTORICAL_OFFLINE_REPLAY_BINDING"] = "r7-full-gate-20270101"
    matrix["EXECUTION_ID"] = "r7-full-gate-20270101"
    path.write_text(json.dumps(matrix, indent=2) + "\n", encoding="utf-8")


def test_x_new_as_old_fixture_rejected(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", "r7-full-gate-20270101")
    exit_code, report, package = _run(
        tmp_path,
        monkeypatch,
        _x_new_as_old,
        raw=False,
        receipt=False,
    )
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert exit_code != 0
    _closed(package)


def test_generated_published_field_mutations_are_rejected() -> None:
    report = {
        "REVIEWED_SOURCE_COMMIT": "a" * 40,
        "PR_HEAD_SHA": None,
        "EXECUTION_COMMIT": "a" * 40,
        "CI_CHECKOUT_SHA": "a" * 40,
        "CI_CHECKOUT_IS_MERGE_PREVIEW": False,
        "EXECUTION_ID": "schema",
    }
    binding = {
        "RUNTIME_EVIDENCE_DIGEST": "1" * 64,
        "STABLE_NUMERICAL_PAYLOAD_DIGEST": "2" * 64,
        "SOURCE_AND_AUTHORITY_DIGEST": "3" * 64,
        "APPROVED_EVIDENCE_DIGEST": "4" * 64,
        "COMPLETE": True,
        "missing": [],
    }
    expected = expected_published_package(
        report=report,
        approval={},
        binding=binding,
        technical=True,
        final=False,
        rejected=False,
        blockers=["APPROVAL_RECORD_MISSING"],
    )
    package = dict(expected)
    package["approval_items"] = {
        group: dict(fields) for group, fields in expected["approval_items"].items()
    }
    package["EVIDENCE_BINDING"] = dict(expected["EVIDENCE_BINDING"])
    assert validate_package(package, expected) == []
    for _name, mutation in schema_mutations(expected):
        mutated = json.loads(json.dumps(package))
        kind = mutation[0]
        if kind == "pop":
            mutated.pop(mutation[1], None)
        elif kind == "set":
            mutated[mutation[1]] = mutation[2]
        elif kind == "bind":
            mutated["EVIDENCE_BINDING"]["COMPLETE"] = mutation[1]
        elif kind == "nested":
            mutated["approval_items"][mutation[1]][mutation[2]] = mutation[3]
        assert validate_package(mutated, expected)


def _child_env(tmp_path: Path, execution_id: str) -> dict[str, str]:
    env = os.environ.copy()
    env["HX_EVIDENCE_OUTPUT_DIR"] = str(tmp_path / "execution")
    env["HX_EVIDENCE_EXECUTION_ID"] = execution_id
    env["PYTHONPATH"] = f"{REPO}:{SCRIPTS}:{REPO / 'tests/evidence'}"
    env.pop("HX_APPROVAL_RECEIPT_PATH", None)
    env.pop("HX_APPROVAL_SOURCE_ROOT", None)
    return env


@pytest.mark.parametrize("fault", ["IO_FAULT_WRITE", "IO_REPORT", "IO_ARRAY"])
@pytest.mark.parametrize("raw", [False, True])
def test_io_fault_leaves_no_current_grant(tmp_path, monkeypatch, fault, raw) -> None:
    execution_id = RAW_EXECUTION_ID if raw else f"r10-io-{fault}-{tmp_path.name}"
    env = _child_env(tmp_path, execution_id)
    monkeypatch.setenv("HX_EVIDENCE_OUTPUT_DIR", env["HX_EVIDENCE_OUTPUT_DIR"])
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", execution_id)
    _write_receipt(tmp_path, monkeypatch)
    env["HX_APPROVAL_RECEIPT_PATH"] = os.environ["HX_APPROVAL_RECEIPT_PATH"]
    env["HX_APPROVAL_SOURCE_ROOT"] = os.environ["HX_APPROVAL_SOURCE_ROOT"]
    child = tmp_path / "child.py"
    child.write_text(
        "\n".join(
            [
                "import errno, json, os, sys",
                "from pathlib import Path",
                f"sys.path[:0] = {[str(SCRIPTS), str(REPO / 'tests/evidence')]!r}",
                "import v09_02_actual_evidence_closure as gate",
                "from test_v09_02_r4_fail_closed_gate import MutatingRunner",
                "from test_v09_02_r10_atomic_approval import RawRunner",
                "from v09_02_gate_fixture import known_task174",
                f"FAULT = {fault!r}",
                f"RAW = {raw!r}",
                "original = Path.write_text",
                "def write_text(self, data, *args, **kwargs):",
                "    if FAULT == 'IO_FAULT_WRITE' and self.name.endswith('.fault.json'):",
                "        raise OSError(errno.ENOSPC, 'No space left on device')",
                "    if FAULT == 'IO_REPORT' and self.name in {'V09-02-actual-evidence-gate-r1.json', 'V09-02-actual-evidence-gate-r1.json.tmp'}:",
                "        raise OSError(errno.ENOSPC, 'No space left on device')",
                "    return original(self, data, *args, **kwargs)",
                "Path.write_text = write_text",
                "def hook(path):",
                "    if FAULT == 'IO_ARRAY':",
                "        path.write_text('[]\\n', encoding='utf-8')",
                "    elif FAULT == 'IO_FAULT_WRITE':",
                "        payload = json.loads(path.read_text(encoding='utf-8'))",
                "        payload['READY_AUTHORIZED'] = True",
                "        path.write_text(json.dumps(payload, indent=2) + '\\n', encoding='utf-8')",
                "gate.set_disk_readback_hook(hook)",
                "gate.set_command_runner(RawRunner(lambda _d: None) if RAW else MutatingRunner(lambda _d: None))",
                "gate.set_task174_locator(known_task174)",
                "sys.argv = ['gate', '--ci']",
                "raise SystemExit(gate.main())",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, str(child)],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert proc.returncode != 0
    package_path = tmp_path / "execution" / PKG
    if package_path.is_file():
        payload = json.loads(package_path.read_text(encoding="utf-8"))
        assert isinstance(payload, dict)
        assert payload.get("FORMAL_APPROVAL") is not True
        assert payload.get("READY_AUTHORIZED") is not True
        assert payload.get("FINAL_ACCEPTANCE_RECORDED") is not True
    report_path = tmp_path / "execution" / "V09-02-actual-evidence-gate-r1.json"
    if fault == "IO_REPORT":
        assert not report_path.is_file()
    elif report_path.is_file():
        report = json.loads(report_path.read_text(encoding="utf-8"))
        assert report.get("FINAL_ACCEPTANCE_GATE_PASS") is not True
        package = json.loads(package_path.read_text(encoding="utf-8"))
        assert (report.get("APPROVAL_EVALUATION") or {}).get(
            "MISSING_AUTHORIZATIONS"
        ) == package.get("MISSING_AUTHORIZATIONS")
