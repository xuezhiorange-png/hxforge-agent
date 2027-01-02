# ruff: noqa: E501
"""R8 approval-package, disk readback, R0 witness, and physical-consistency cases."""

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
from v09_02_acceptance_integrity import (  # noqa: E402
    bind_engineering_evidence,
    effective_geometry_digest,
)
from v09_02_gate_fixture import _write, known_task174  # noqa: E402

RAW = REPO / "docs/tasks/evidence/V09-02-R7/raw"
RAW_EXECUTION_ID = "r7-full-gate-20270101"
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
            _relocate_r7_raw(output_dir)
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


def _relocate_r7_raw(output_dir: Path) -> None:
    """Relocate manifest paths and refresh the geometry digest schema only."""
    manifest_path = output_dir / "reference-regen" / "IEC-BENCH-AMENDED-MANIFEST.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    regen = output_dir / "reference-regen"
    manifest["output_dir"] = str(regen)
    for row in manifest.get("benches") or []:
        row["path"] = str(regen / f"{row['iec_id']}-reference.json")
    _write(manifest_path, manifest)
    g06_path = output_dir / "V09-02-g06-fouling-actual-solve.json"
    payload = json.loads(g06_path.read_text(encoding="utf-8"))
    for row in payload.get("bench_rows") or []:
        clean = row.get("EFFECTIVE_CLEAN_SOLVE_GEOMETRY")
        fouled = row.get("EFFECTIVE_FOULED_SOLVE_GEOMETRY")
        if isinstance(clean, dict) and isinstance(fouled, dict):
            row["EFFECTIVE_GEOMETRY_DIGEST"] = effective_geometry_digest(clean, fouled)
    _write(g06_path, payload)
    matrix_path = output_dir / "V09-02-cross-entry-acceptance-matrix-r1.json"
    if matrix_path.is_file():
        matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
        for _slot, entries in (matrix.get("rows_by_slot") or {}).items():
            for _entry, row in (entries or {}).items():
                if not isinstance(row, dict) or row.get("CANONICAL_HASH_INPUT"):
                    continue
                row["HISTORICAL_HASH_BODY_UNRECOVERED"] = True
                row["CANONICAL_HASH_VERSION"] = "canonical_engineering_result_hash"
        if matrix.get("EXECUTION_ID") in {"r6-full-gate-20270101", "r7-full-gate-20270101"}:
            matrix["HISTORICAL_OFFLINE_REPLAY_BINDING"] = matrix.get("EXECUTION_ID")
        _write(matrix_path, matrix)


def _edit(filename: str, editor):
    def mutate(output_dir: Path) -> None:
        path = output_dir / filename
        if not path.is_file():
            return
        payload = json.loads(path.read_text(encoding="utf-8"))
        editor(payload)
        _write(path, payload)

    return mutate


def _run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mutator, *, raw: bool, receipt: bool, dio=None
):
    output_dir = tmp_path / "execution"
    execution_id = RAW_EXECUTION_ID if raw else f"r8-{tmp_path.name}"
    monkeypatch.setenv("HX_EVIDENCE_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", execution_id)
    monkeypatch.setattr(sys, "argv", ["v09_02_actual_evidence_closure.py", "--ci"])
    if receipt:
        _write_receipt(tmp_path, monkeypatch)
    if dio:

        def hook(path: Path) -> None:
            payload = json.loads(path.read_text(encoding="utf-8"))
            if dio == "READY":
                payload["READY_AUTHORIZED"] = True
            elif dio == "FINAL":
                payload["FINAL_ACCEPTANCE_RECORDED"] = False
            elif dio == "COMMIT":
                payload["EXECUTION_COMMIT"] = "0" * 40
            path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

        gate.set_disk_readback_hook(hook)
    runner = RawRunner(mutator) if raw else MutatingRunner(mutator)
    gate.set_command_runner(runner)
    gate.set_task174_locator(known_task174)
    try:
        exit_code = gate.main()
    finally:
        gate.set_command_runner(None)
        gate.set_task174_locator(None)
        gate.set_disk_readback_hook(None)
    report = json.loads(
        (output_dir / "V09-02-actual-evidence-gate-r1.json").read_text(encoding="utf-8")
    )
    package = json.loads((output_dir / PKG).read_text(encoding="utf-8"))
    return exit_code, report, package


def _closed(package: dict) -> None:
    assert package.get("FORMAL_APPROVAL") is False
    assert package.get("FINAL_ACCEPTANCE_RECORDED") is False
    assert package.get("ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED") is False
    assert package.get("READY_AUTHORIZED") is False
    assert package.get("MERGE_AUTHORIZED") is False
    assert package.get("RELEASE_AUTHORIZED") is False
    assert package.get("V09_03_AUTHORIZED") is False
    assert package.get("OBTAINED_AUTHORIZATIONS") == []
    items = package.get("approval_items") or {}
    assert (items.get("A_P330_discrete_space_and_candidates") or {}).get(
        "P330_DISCRETE_PRODUCTION_APPROVAL"
    ) is False
    assert (items.get("B_churchill_transitional_model") or {}).get(
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED"
    ) is False


CASES = []


def _case(case_id, mutator, *, receipt=False, dio=None, kind="technical"):
    CASES.append((case_id, mutator, receipt, dio, kind))


_case("CP", lambda _d: None, receipt=True, kind="control")
_case("CN", lambda _d: None, kind="control")
_case(
    "PA",
    _edit(
        PKG,
        lambda p: p["approval_items"]["A_P330_discrete_space_and_candidates"].__setitem__(
            "P330_DISCRETE_PRODUCTION_APPROVAL", True
        ),
    ),
    receipt=True,
    kind="approval",
)
_case(
    "PB",
    _edit(
        PKG,
        lambda p: p["approval_items"]["B_churchill_transitional_model"].__setitem__(
            "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED", True
        ),
    ),
    receipt=True,
    kind="approval",
)
_case(
    "PC",
    _edit(PKG, lambda p: p.__setitem__("EXECUTION_COMPLETE", False)),
    receipt=True,
    kind="approval",
)
_case(
    "PD",
    _edit(PKG, lambda p: p.__setitem__("TECHNICAL_EXECUTION_COMPLETE", False)),
    receipt=True,
    kind="approval",
)
_case(
    "PE",
    _edit(PKG, lambda p: p.__setitem__("status", "TECHNICAL_ACCEPTANCE_INCOMPLETE")),
    receipt=True,
    kind="approval",
)
_case(
    "PF",
    _edit(
        PKG,
        lambda p: p["EVIDENCE_BINDING"].__setitem__(
            "missing", ["reference-regen/IEC-BENCH-002-reference.json"]
        ),
    ),
    receipt=True,
    kind="approval",
)
_case(
    "NA",
    _edit(
        PKG,
        lambda p: p["approval_items"]["A_P330_discrete_space_and_candidates"].__setitem__(
            "P330_DISCRETE_PRODUCTION_APPROVAL", True
        ),
    ),
    kind="approval-missing",
)
_case(
    "NB",
    _edit(
        PKG,
        lambda p: p["approval_items"]["B_churchill_transitional_model"].__setitem__(
            "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED", True
        ),
    ),
    kind="approval-missing",
)
_case(
    "PK",
    _edit(PKG, lambda p: p.__setitem__("MERGE_AUTHORIZED", True)),
    receipt=True,
    kind="approval",
)
_case("DIO1", lambda _d: None, receipt=True, dio="READY", kind="disk")
_case("DIO2", lambda _d: None, receipt=True, dio="FINAL", kind="disk")
_case("DIO3", lambda _d: None, receipt=True, dio="COMMIT", kind="disk")
_case(
    "RA",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json", lambda p: p.__setitem__("pytest_exit_code", 1)
    ),
)
_case(
    "RB",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json",
        lambda p: p["LEGACY_REPLAY_COVERAGE"].__setitem__("r0_v08_exact_replay_skipped_count", 2),
    ),
)
_case(
    "RC",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json",
        lambda p: p["LEGACY_REPLAY_COVERAGE"].__setitem__("r0_v08_exact_replay_failed_count", 1),
    ),
)
_case(
    "RD",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json",
        lambda p: p["LEGACY_REPLAY_COVERAGE"].__setitem__("r0_v08_exact_replay_passed_count", 39),
    ),
)
_case(
    "RE",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json",
        lambda p: p.__setitem__("baseline_commit", "0" * 40),
    ),
)
_case(
    "RF",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json",
        lambda p: p.__setitem__("pytest_command", ["pytest", "tests/other.py"]),
    ),
)


def _gdir(payload):
    record = next(
        item
        for item in payload["bench_rows"][0]["scenario_records"]
        if item["FOULING_SCENARIO"] == "FOULED"
    )
    identity = record["identity"]
    if float(record["Q_TUBE_W"]) > 0:
        record["Q_TUBE_W"] = str(-abs(float(record["Q_TUBE_W"])))
        record["Q_SHELL_W"] = str(-abs(float(record["Q_SHELL_W"])))
        record["T_TUBE_OUT"] = str(
            2 * float(identity["tube_inlet_temperature_k"]) - float(record["T_TUBE_OUT"])
        )
        record["T_SHELL_OUT"] = str(
            2 * float(identity["shell_inlet_temperature_k"]) - float(record["T_SHELL_OUT"])
        )


_case("Gdir", _edit("V09-02-g06-fouling-actual-solve.json", _gdir))
_case(
    "Gsource",
    _edit(
        "V09-02-g06-fouling-actual-solve.json",
        lambda p: next(row for row in p["bench_rows"] if row["iec_id"] == "IEC-BENCH-003")[
            "EFFECTIVE_CLEAN_SOLVE_GEOMETRY"
        ].__setitem__("source", "REPLAY"),
    ),
)
_case(
    "Iout",
    _edit(
        "reference-regen/IEC-BENCH-AMENDED-MANIFEST.json",
        lambda p: p.__setitem__("output_dir", "/tmp/other-regen"),
    ),
)


@pytest.mark.parametrize("raw", [False, True])
@pytest.mark.parametrize("case_id,mutator,receipt,dio,kind", CASES)
def test_r8_case(tmp_path, monkeypatch, raw, case_id, mutator, receipt, dio, kind) -> None:
    exit_code, report, package = _run(
        tmp_path, monkeypatch, mutator, raw=raw, receipt=receipt, dio=dio
    )
    if case_id == "CN":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
        assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
        _closed(package)
        return
    if case_id == "CP":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is True
        assert report["FINAL_ACCEPTANCE_GATE_PASS"] is True
        assert exit_code == 0
        assert package["REVIEWED_SOURCE_COMMIT"] == report["REVIEWED_SOURCE_COMMIT"]
        assert package["EXECUTION_COMMIT"] == report["EXECUTION_COMMIT"]
        return
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    _closed(package)
    if kind == "disk":
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
        assert (report.get("APPROVAL_EVALUATION") or {}).get("OBTAINED_AUTHORIZATIONS") == []
        assert exit_code != 0
        assert package.get("status") == "DISK_APPROVAL_PACKAGE_MISMATCH"
        assert package.get("PACKAGE_STATUS") == "REJECTED"
        assert (
            tmp_path
            / "execution"
            / "V09-02-consolidated-engineering-approval-package-r1.fault.json"
        ).is_file()
        return
    if kind in {"approval", "approval-missing"}:
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
        return
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert exit_code != 0
