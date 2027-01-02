# ruff: noqa: E501
"""R9 pending-package, disk-readback, G06, R0, and hash-evidence cases."""

from __future__ import annotations

import json
import os
import shutil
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
from v09_02_gate_fixture import _write, known_task174  # noqa: E402

RAW = REPO / "docs/tasks/evidence/V09-02-R8/raw"
RAW_EXECUTION_ID = "r8-full-gate-20270101"
PKG = "V09-02-consolidated-engineering-approval-package-r1.json"


class RawRunner:
    def __init__(self, mutator) -> None:
        self.mutator = mutator
        self._copied = False

    def __call__(self, cmd, *, cwd, timeout):
        del cwd, timeout
        output_dir = Path(os.environ["HX_EVIDENCE_OUTPUT_DIR"])
        if not self._copied:
            for path in RAW.rglob("*"):
                if path.is_file() and path.name != "SANITIZATION.json":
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
        return __import__("subprocess").CompletedProcess(cmd, 0, stdout="{}", stderr="")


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


def _apply_disk(path: Path, kind: str) -> None:
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = payload.setdefault("approval_items", {})
    if kind == "DA":
        items["A_P330_discrete_space_and_candidates"]["P330_DISCRETE_PRODUCTION_APPROVAL"] = True
    elif kind == "DB":
        items["B_churchill_transitional_model"]["TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED"] = True
    elif kind == "DE":
        items["E_multipass_return_loss"]["production_authorized"] = True
    elif kind == "DSTATE":
        payload["PACKAGE_STATUS"] = "REJECTED"
    elif kind == "DREQ":
        payload["ENGINEERING_APPROVAL_REQUIRED"] = True
    elif kind == "DDEC":
        payload["ENGINEERING_DECISION_RECORDED"] = False
    elif kind == "DBLK":
        payload["APPROVAL_BLOCKER"] = "APPROVAL_RECORD_MISSING"
    elif kind == "DALL":
        payload["authorization_flags_all_false"] = True
    elif kind == "DCI":
        payload["CI_ACTUAL_CHECKOUT_SHA"] = "0" * 40
    elif kind == "DPRE":
        payload["TECHNICAL_EXECUTION_COMPLETE"] = False
    elif kind == "DTYPE":
        payload["FORMAL_APPROVAL"] = 1
    elif kind == "DIO1":
        payload["READY_AUTHORIZED"] = True
    elif kind == "DIO2":
        payload["FINAL_ACCEPTANCE_RECORDED"] = False
    elif kind == "DIO3":
        payload["EXECUTION_COMMIT"] = "0" * 40
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _run(tmp_path, monkeypatch, mutator, *, raw: bool, receipt: bool, disk=None):
    _clear_approval_env(monkeypatch)
    output_dir = tmp_path / "execution"
    execution_id = RAW_EXECUTION_ID if raw else f"r9-{tmp_path.name}"
    monkeypatch.setenv("HX_EVIDENCE_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", execution_id)
    monkeypatch.setattr(sys, "argv", ["v09_02_actual_evidence_closure.py", "--ci"])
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
    items = package.get("approval_items") or {}
    assert package.get("FORMAL_APPROVAL") is False
    assert package.get("FINAL_ACCEPTANCE_RECORDED") is False
    assert package.get("ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED") is False
    assert package.get("READY_AUTHORIZED") is False
    assert package.get("MERGE_AUTHORIZED") is False
    assert package.get("RELEASE_AUTHORIZED") is False
    assert package.get("V09_03_AUTHORIZED") is False
    assert (items.get("A_P330_discrete_space_and_candidates") or {}).get(
        "P330_DISCRETE_PRODUCTION_APPROVAL"
    ) is False
    assert (items.get("B_churchill_transitional_model") or {}).get(
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED"
    ) is False
    assert (items.get("E_multipass_return_loss") or {}).get("production_authorized") is False
    assert (items.get("C_independent_reference_geometry_amendment") or {}).get(
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL"
    ) is False
    assert (items.get("D_iec_admission_and_a3_a4_thresholds") or {}).get(
        "IEC_FINAL_ADMISSION_AUTHORIZED"
    ) is False
    assert (items.get("D_iec_admission_and_a3_a4_thresholds") or {}).get(
        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED"
    ) is False


def _gneg(payload):
    row = payload["bench_rows"][0]
    if float(row["q_fouled_w"]) > 0:
        row["q_fouled_w"] = str(-abs(float(row["q_fouled_w"])))
        for record in row["scenario_records"]:
            record["Q_FOULED"] = str(-abs(float(record["Q_FOULED"])))
            if record.get("FOULING_SCENARIO") == "FOULED":
                record["KERNEL_Q_W"] = str(-abs(float(record["KERNEL_Q_W"])))


def _rcollect(payload):
    command = list(payload.get("pytest_command") or [])
    target = "tests/exchangers/shell_tube/test_task169_selection_release.py"
    if "--collect-only" not in command and target in command:
        command.insert(command.index(target), "--collect-only")
    payload["pytest_command"] = command


CASES = []


def _case(case_id, mutator, *, receipt=False, disk=None, kind="technical"):
    CASES.append((case_id, mutator, receipt, disk, kind))


_case("CP", lambda _d: None, receipt=True, kind="control")
_case("CN", lambda _d: None, kind="control")
_case(
    "PSTATE",
    _edit(PKG, lambda p: p.__setitem__("PACKAGE_STATUS", "REJECTED")),
    receipt=True,
    kind="approval",
)
_case(
    "PALL",
    _edit(PKG, lambda p: p.__setitem__("authorization_flags_all_false", True)),
    receipt=True,
    kind="approval",
)
_case(
    "PREC",
    _edit(PKG, lambda p: p.__setitem__("FINAL_ACCEPTANCE_RECORDED", True)),
    receipt=True,
    kind="approval",
)
_case(
    "PE0",
    _edit(
        PKG,
        lambda p: p["approval_items"]["E_multipass_return_loss"].__setitem__(
            "production_authorized", True
        ),
    ),
    receipt=True,
    kind="approval",
)
for disk_id in (
    "DA",
    "DB",
    "DE",
    "DSTATE",
    "DREQ",
    "DDEC",
    "DBLK",
    "DALL",
    "DCI",
    "DPRE",
    "DTYPE",
    "DIO1",
    "DIO2",
    "DIO3",
):
    _case(disk_id, lambda _d: None, receipt=True, disk=disk_id, kind="disk")
_case("DA0", lambda _d: None, disk="DA", kind="disk-missing")
_case("DB0", lambda _d: None, disk="DB", kind="disk-missing")
_case("DE0", lambda _d: None, disk="DE", kind="disk-missing")
_case("G_NEG_FOUL", _edit("V09-02-g06-fouling-actual-solve.json", _gneg))
_case("R_COLLECT", _edit("V09-02-r0-v08-exact-replay-witness-r1.json", _rcollect))
_case(
    "Xold",
    _edit(
        "V09-02-cross-entry-acceptance-matrix-r1.json",
        lambda p: (
            p["rows_by_slot"]["P220"]["I1_CLI"].pop("CANONICAL_HASH_INPUT", None),
            p["rows_by_slot"]["P220"]["I1_CLI"].__setitem__(
                "HISTORICAL_HASH_BODY_UNRECOVERED", True
            ),
        ),
    ),
)
_case(
    "Xversion",
    _edit(
        "V09-02-cross-entry-acceptance-matrix-r1.json",
        lambda p: p["rows_by_slot"]["P220"]["I1_CLI"].pop("CANONICAL_HASH_VERSION", None),
    ),
)
_case(
    "Xrecomputed",
    _edit(
        "V09-02-cross-entry-acceptance-matrix-r1.json",
        lambda p: p["rows_by_slot"]["P220"]["I1_CLI"].__setitem__(
            "CANONICAL_HASH_RECOMPUTED", "0" * 64
        ),
    ),
)
_case(
    "Xbody",
    _edit(
        "V09-02-cross-entry-acceptance-matrix-r1.json",
        lambda p: p["rows_by_slot"]["P220"]["I1_CLI"].pop("CANONICAL_HASH_INPUT", None),
    ),
)


@pytest.mark.parametrize("raw", [False, True])
@pytest.mark.parametrize("case_id,mutator,receipt,disk,kind", CASES)
def test_r9_case(tmp_path, monkeypatch, raw, case_id, mutator, receipt, disk, kind) -> None:
    exit_code, report, package = _run(
        tmp_path, monkeypatch, mutator, raw=raw, receipt=receipt, disk=disk
    )
    if case_id == "CP":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is True
        assert report["FINAL_ACCEPTANCE_GATE_PASS"] is True
        assert exit_code == 0
        return
    if case_id == "CN":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
        assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
        assert report["ENGINEERING_APPROVAL_BLOCKERS"] == ["APPROVAL_RECORD_MISSING"]
        _closed(package)
        return
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    _closed(package)
    if kind in {"disk", "disk-missing"}:
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
        assert exit_code != 0
        assert package.get("status") == "DISK_APPROVAL_PACKAGE_MISMATCH"
        assert package.get("EXECUTION_COMMIT") == report.get("EXECUTION_COMMIT")
        assert package.get("ENGINEERING_DECISION_RECORDED") is False
        assert package.get("ENGINEERING_APPROVAL_REQUIRED") is True
        assert package.get("MISSING_AUTHORIZATIONS")
        assert package.get("REMAINING_BLOCKERS")
        summary = report.get("DISK_APPROVAL_PACKAGE") or {}
        assert summary.get("status") == package.get("status")
        assert summary.get("REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL") is False
        assert summary.get("IEC_FINAL_ADMISSION_AUTHORIZED") is False
        assert summary.get("A3_A4_THRESHOLD_FREEZE_AUTHORIZED") is False
        return
    if kind == "approval":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
        return
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert exit_code != 0
