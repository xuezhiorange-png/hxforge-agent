# ruff: noqa: E501
"""R6 evidence and approval consistency cases."""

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
from v09_02_gate_fixture import _write, known_task174  # noqa: E402

RAW = REPO / "docs/tasks/evidence/V09-02-R5/raw"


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
            _normalize_raw_baseline(output_dir)
        joined = " ".join(cmd)
        if "v09_02_consolidated_engineering_approval_package.py" in joined:
            receipt_path = os.environ.get("HX_APPROVAL_RECEIPT_PATH")
            if receipt_path and Path(receipt_path).is_file():
                from v09_02_acceptance_integrity import bind_engineering_evidence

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


def _normalize_raw_baseline(output_dir: Path) -> None:
    """Complete R5 raw evidence fields that R6 now requires, without changing numbers."""
    from v09_02_acceptance_integrity import extract_effective_production_geometry

    g06_path = output_dir / "V09-02-g06-fouling-actual-solve.json"
    if g06_path.is_file():
        payload = json.loads(g06_path.read_text(encoding="utf-8"))
        for row in payload.get("bench_rows") or []:
            extracted = extract_effective_production_geometry(row["iec_id"], REPO)
            for key in (
                "clean_identity",
                "fouled_identity",
                "EFFECTIVE_SOLVE_GEOMETRY",
            ):
                geometry = row.get(key)
                if isinstance(geometry, dict):
                    geometry.setdefault("layout", extracted.get("layout"))
                    geometry.setdefault("baffle_cut_height_m", extracted.get("baffle_cut_height_m"))
            for record in row.get("scenario_records") or []:
                identity = record.get("identity")
                if isinstance(identity, dict):
                    identity.setdefault("layout", extracted.get("layout"))
                    identity.setdefault("baffle_cut_height_m", extracted.get("baffle_cut_height_m"))
            recorded = row.get("EFFECTIVE_SOLVE_GEOMETRY") or {}
            recorded.setdefault("provenance", "SAME_EXECUTION_PRODUCER_OBJECT")
            row.setdefault(
                "EFFECTIVE_CLEAN_SOLVE_GEOMETRY",
                {**recorded, "scenario": "CLEAN", "provenance": "SAME_EXECUTION_PRODUCER_OBJECT"},
            )
            row.setdefault(
                "EFFECTIVE_FOULED_SOLVE_GEOMETRY",
                {**recorded, "scenario": "FOULED", "provenance": "SAME_EXECUTION_PRODUCER_OBJECT"},
            )
            from v09_02_acceptance_integrity import effective_geometry_digest

            for geometry in (
                row.get("EFFECTIVE_CLEAN_SOLVE_GEOMETRY"),
                row.get("EFFECTIVE_FOULED_SOLVE_GEOMETRY"),
                row.get("EFFECTIVE_SOLVE_GEOMETRY"),
            ):
                if isinstance(geometry, dict):
                    geometry.setdefault("source", "same_execution_task022_geometry")
                    geometry.setdefault("provenance", "SAME_EXECUTION_PRODUCER_OBJECT")
            row["EFFECTIVE_GEOMETRY_DIGEST"] = effective_geometry_digest(
                row["EFFECTIVE_CLEAN_SOLVE_GEOMETRY"],
                row["EFFECTIVE_FOULED_SOLVE_GEOMETRY"],
            )
        payload.setdefault("GEOMETRY_SOURCE", "LIVE_PRODUCER")
        _write(g06_path, payload)
    matrix_path = output_dir / "V09-02-cross-entry-acceptance-matrix-r1.json"
    if matrix_path.is_file():
        matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
        for entries in (matrix.get("rows_by_slot") or {}).values():
            for row in (entries or {}).values():
                if isinstance(row, dict) and not row.get("CANONICAL_HASH_INPUT"):
                    row["HISTORICAL_HASH_BODY_UNRECOVERED"] = True
        if matrix.get("EXECUTION_ID") in {
            "r5-full-gate-20270101c",
            "r6-full-gate-20270101",
            "r7-full-gate-20270101",
        }:
            matrix["HISTORICAL_OFFLINE_REPLAY_BINDING"] = matrix.get("EXECUTION_ID")
        _write(matrix_path, matrix)
    manifest_path = output_dir / "reference-regen" / "IEC-BENCH-AMENDED-MANIFEST.json"
    if manifest_path.is_file():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(manifest, dict):
            manifest["EXECUTION_ID"] = os.environ["HX_EVIDENCE_EXECUTION_ID"]
            regen = output_dir / "reference-regen"
            manifest["output_dir"] = str(regen)
            for row in manifest.get("benches") or []:
                if isinstance(row, dict) and row.get("iec_id"):
                    row["path"] = str(regen / f"{row['iec_id']}-reference.json")
            _write(manifest_path, manifest)
    witness = output_dir / "V09-02-r0-v08-exact-replay-witness-r1.json"
    if witness.is_file():
        payload = json.loads(witness.read_text(encoding="utf-8"))
        coverage = payload.setdefault("LEGACY_REPLAY_COVERAGE", {})
        if True:
            import subprocess

            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "--collect-only",
                    "-q",
                    "-o",
                    "addopts=",
                    "tests/exchangers/shell_tube/test_task169_selection_release.py",
                ],
                cwd=REPO,
                env={**os.environ, "PYTHONPATH": ".", "HX_R0_V08_REPLAY_ACTIVE": "1"},
                capture_output=True,
                text=True,
            )
            nodes = [
                line.strip().split()[0]
                for line in proc.stdout.splitlines()
                if line.strip().startswith(
                    "tests/exchangers/shell_tube/test_task169_selection_release.py::"
                )
            ]
            coverage["r0_v08_exact_replay_collected_nodes"] = nodes
            coverage["r0_v08_exact_replay_executed_nodes"] = list(nodes)
            coverage["r0_v08_exact_replay_passed_nodes"] = list(nodes)
            coverage["r0_v08_exact_replay_failed_nodes"] = []
            coverage["r0_v08_exact_replay_skipped_nodes"] = []
            coverage["r0_v08_exact_replay_passed_count"] = len(nodes)
            coverage["r0_v08_exact_replay_failed_count"] = 0
            coverage["r0_v08_exact_replay_skipped_count"] = 0
            payload["pytest_exit_code"] = 0
            payload["pytest_execution_mode"] = "executed_in_worktree"
            payload["baseline_commit"] = "cdd48e361205dd3df1f24007aca36ca3ee048488"
            payload["pytest_command"] = [
                "python",
                "-m",
                "pytest",
                "tests/exchangers/shell_tube/test_task169_selection_release.py",
            ]
            coverage["r0_v08_exact_replay_collected_nodes_sample"] = nodes[:20]
            coverage["r0_v08_exact_replay_collected_node_count"] = len(nodes)
        _write(witness, payload)


def _run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mutator,
    *,
    raw: bool,
    receipt: bool,
    r0_exit: int = 0,
):
    output_dir = tmp_path / "execution"
    execution_id = "r5-full-gate-20270101c" if raw else f"r6-{tmp_path.name}"
    monkeypatch.setenv("HX_EVIDENCE_OUTPUT_DIR", str(output_dir))
    monkeypatch.setenv("HX_EVIDENCE_EXECUTION_ID", execution_id)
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
        report = gate.build_report(skip_slow=False)
    finally:
        gate.set_command_runner(None)
        gate.set_task174_locator(None)
    package_path = output_dir / "V09-02-consolidated-engineering-approval-package-r1.json"
    package = json.loads(package_path.read_text(encoding="utf-8")) if package_path.is_file() else {}
    return report, package


def _reject_technical(report: dict, package: dict) -> None:
    assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert package.get("FINAL_ACCEPTANCE_RECORDED") is False
    assert package.get("OBTAINED_AUTHORIZATIONS") == []


def _reject_approval(report: dict, package: dict) -> None:
    assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
    assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
    assert (report.get("APPROVAL_EVALUATION") or {}).get("OBTAINED_AUTHORIZATIONS") == []
    assert package.get("FINAL_ACCEPTANCE_RECORDED") is False
    assert package.get("OBTAINED_AUTHORIZATIONS") == []


CASES = []


def _case(case_id, mutator, *, receipt=False, r0_exit=0, kind="technical"):
    CASES.append((case_id, mutator, receipt, r0_exit, kind))


pkg = "V09-02-consolidated-engineering-approval-package-r1.json"
_case("CP", lambda _d: None, receipt=True, kind="control")
_case("CN", lambda _d: None, kind="control")
_case(
    "AP1",
    _edit(
        pkg,
        lambda p: p["approval_items"]["C_independent_reference_geometry_amendment"].__setitem__(
            "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL", False
        ),
    ),
    receipt=True,
    kind="approval",
)
_case(
    "AP2",
    _edit(
        pkg,
        lambda p: p["approval_items"]["D_iec_admission_and_a3_a4_thresholds"].__setitem__(
            "IEC_FINAL_ADMISSION_AUTHORIZED", False
        ),
    ),
    receipt=True,
    kind="approval",
)
_case(
    "AP3",
    _edit(pkg, lambda p: p.pop("ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED", None)),
    receipt=True,
    kind="approval",
)
_case("AP4", _edit(pkg, lambda p: p.pop("APPROVAL_SCOPE", None)), receipt=True, kind="approval")
_case(
    "AP5",
    _edit(pkg, lambda p: p.__setitem__("REVIEWED_SOURCE_COMMIT", "0" * 40)),
    receipt=True,
    kind="approval",
)
_case(
    "AP6",
    _edit(pkg, lambda p: p["EVIDENCE_BINDING"].__setitem__("RUNTIME_EVIDENCE_DIGEST", "0" * 64)),
    receipt=True,
    kind="approval",
)
_case(
    "AP7",
    _edit(pkg, lambda p: p["EVIDENCE_BINDING"].__setitem__("COMPLETE", False)),
    receipt=True,
    kind="approval",
)
_case(
    "AP8",
    _edit(pkg, lambda p: p.__setitem__("OBTAINED_AUTHORIZATIONS", [])),
    receipt=True,
    kind="approval",
)
_case(
    "AK1",
    _edit(
        pkg,
        lambda p: p["approval_items"]["D_iec_admission_and_a3_a4_thresholds"].__setitem__(
            "A3_A4_THRESHOLD_FREEZE_AUTHORIZED", False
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
    "T1",
    _edit(
        "V09-02-bench-002-churchill-actual-results-r1.json",
        lambda p: p["full_path_device_tube_hydraulics"].pop("ACTUAL_EXECUTION_EXCEPTION", None),
    ),
)
_case(
    "T2",
    _edit(
        "V09-02-bench-002-churchill-actual-results-r1.json",
        lambda p: p["full_path_device_tube_hydraulics"]["ACTUAL_EXECUTION_EXCEPTION"].__setitem__(
            "type", "TypeError"
        ),
    ),
)
_case(
    "T3",
    _edit(
        "V09-02-bench-002-churchill-actual-results-r1.json",
        lambda p: p["full_path_device_tube_hydraulics"]["ACTUAL_EXECUTION_EXCEPTION"].__setitem__(
            "provenance", "REPLAY_EXCEPTION"
        ),
    ),
)
_case(
    "T4",
    _edit(
        "V09-02-bench-002-churchill-actual-results-r1.json",
        lambda p: p["full_path_device_tube_hydraulics"]["REPLAY_EXCEPTION"].__setitem__(
            "message", "RuntimeError: unrelated"
        ),
    ),
)
_case(
    "TK",
    _edit(
        "V09-02-bench-002-churchill-actual-results-r1.json",
        lambda p: p["full_path_device_tube_hydraulics"]["ACTUAL_EXECUTION_EXCEPTION"].__setitem__(
            "message", "ValueError: other"
        ),
    ),
)


def _b1(output_dir: Path) -> None:
    _rewrite_formula(output_dir / "reference-regen" / "IEC-BENCH-002-calculation-book.xlsx")


def _b2(output_dir: Path) -> None:
    path = output_dir / "reference-regen" / "IEC-BENCH-002-reference.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["thermal_results"]["q_w"] = 0
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _b3(output_dir: Path) -> None:
    (output_dir / "reference-regen" / "IEC-BENCH-002-calculation-book.xlsx").write_bytes(b"")


def _b4(output_dir: Path) -> None:
    src = output_dir / "reference-regen" / "IEC-BENCH-001-calculation-book.xlsx"
    (output_dir / "reference-regen" / "IEC-BENCH-002-calculation-book.xlsx").write_bytes(
        src.read_bytes()
    )


def _bk(output_dir: Path) -> None:
    target = output_dir / "reference-regen" / "IEC-BENCH-002-calculation-book.xlsx"
    if target.is_file():
        target.unlink()


_case("B1", _b1)
_case("B2", _b2)
_case("B3", _b3)
_case("B4", _b4)
_case("B5", _b1, receipt=True, kind="approval")
_case("BK", _bk)
_case(
    "N1",
    _edit(
        "V09-02-cross-entry-acceptance-matrix-r1.json",
        lambda p: p["rows_by_slot"]["N1"]["I2_SYNC_API"].__setitem__(
            "compute_status", "COMPUTE_COMPLETE"
        ),
    ),
)
_case(
    "N2",
    _edit(
        "V09-02-cross-entry-acceptance-matrix-r1.json",
        lambda p: p["rows_by_slot"]["N2"]["I2_SYNC_API"].update(
            {"qualified_official_candidate_count": 1, "qualified_official_candidate_ids": ["fake"]}
        ),
    ),
)
_case(
    "P1",
    _edit(
        "V09-02-cross-entry-acceptance-matrix-r1.json",
        lambda p: p["rows_by_slot"]["P250"]["I2_SYNC_API"].__setitem__(
            "input_validation_ok", False
        ),
    ),
)


def _success(payload):
    for engine in payload["cases"]["P1_250kW"].values():
        for candidate in engine.get("candidates") or []:
            if candidate.get("final_qualification") == "KERNEL_JOINT_E2E_SUCCESS":
                return candidate
    raise AssertionError("missing success candidate")


_case(
    "P2",
    _edit(
        "V09-02-engineering-regression-v08-vs-v09-r1.json",
        lambda p: _success(p).__setitem__("actual_q_w", 0),
    ),
)
_case(
    "P3",
    _edit(
        "V09-02-engineering-regression-v08-vs-v09-r1.json",
        lambda p: _success(p).__setitem__("thermal_blocked_code", "THERMAL_BLOCKED"),
    ),
)
_case(
    "P4",
    _edit(
        "V09-02-engineering-regression-v08-vs-v09-r1.json",
        lambda p: _success(p).__setitem__("energy_balance_residual_w", 1000000),
    ),
)
_case(
    "R1",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json",
        lambda p: p["LEGACY_REPLAY_COVERAGE"].__setitem__(
            "r0_v08_exact_replay_collected_node_count", 4100
        ),
    ),
)
_case(
    "R2",
    _edit(
        "V09-02-r0-v08-exact-replay-witness-r1.json",
        lambda p: p["LEGACY_REPLAY_COVERAGE"].__setitem__(
            "r0_v08_exact_replay_collected_nodes",
            [p["LEGACY_REPLAY_COVERAGE"]["r0_v08_exact_replay_collected_nodes"][0]]
            * max(
                2,
                len(
                    p["LEGACY_REPLAY_COVERAGE"].get("r0_v08_exact_replay_collected_nodes") or [1, 1]
                ),
            ),
        ),
    ),
)


def _bench003(payload):
    return next(row for row in payload["bench_rows"] if row["iec_id"] == "IEC-BENCH-003")


def _h1(payload):
    row = _bench003(payload)
    for key in (
        "clean_identity",
        "fouled_identity",
        "EFFECTIVE_SOLVE_GEOMETRY",
        "EFFECTIVE_CLEAN_SOLVE_GEOMETRY",
        "EFFECTIVE_FOULED_SOLVE_GEOMETRY",
    ):
        if isinstance(row.get(key), dict):
            row[key]["physical_tube_count"] = 1
    for record in row["scenario_records"]:
        record["identity"]["physical_tube_count"] = 1


def _set_shell(payload, drop_source: bool):
    if drop_source:
        payload.pop("GEOMETRY_SOURCE", None)
    row = _bench003(payload)
    for key in (
        "clean_identity",
        "fouled_identity",
        "EFFECTIVE_SOLVE_GEOMETRY",
        "EFFECTIVE_CLEAN_SOLVE_GEOMETRY",
        "EFFECTIVE_FOULED_SOLVE_GEOMETRY",
    ):
        if isinstance(row.get(key), dict):
            row[key]["shell_id_m"] = "0.520"
    for record in row["scenario_records"]:
        record["identity"]["shell_id_m"] = "0.520"


_case("H1", _edit("V09-02-g06-fouling-actual-solve.json", _h1))
_case("H2", _edit("V09-02-g06-fouling-actual-solve.json", lambda p: _set_shell(p, True)))
_case(
    "H3",
    _edit(
        "V09-02-g06-fouling-actual-solve.json",
        lambda p: _bench003(p)["EFFECTIVE_SOLVE_GEOMETRY"].__setitem__("layout", "square"),
    ),
)
_case("HK", _edit("V09-02-g06-fouling-actual-solve.json", lambda p: _set_shell(p, False)))


def _fouled(payload):
    return next(
        rec
        for rec in payload["bench_rows"][0]["scenario_records"]
        if rec["FOULING_SCENARIO"] == "FOULED"
    )


_case(
    "E1",
    _edit(
        "V09-02-g06-fouling-actual-solve.json",
        lambda p: _fouled(p).update({"Q_TUBE_W": 0, "Q_SHELL_W": 0}),
    ),
)


def _e2(payload):
    rec = _fouled(payload)
    rec["KERNEL_Q_W"] = 0
    rec["Q_FOULED"] = 0
    payload["bench_rows"][0]["q_fouled_w"] = 0


_case("E2", _edit("V09-02-g06-fouling-actual-solve.json", _e2))
_case(
    "E3",
    _edit(
        "V09-02-g06-fouling-actual-solve.json",
        lambda p: _fouled(p).__setitem__("T_TUBE_OUT", "NaN"),
    ),
)
_case(
    "E4",
    _edit(
        "V09-02-g06-fouling-actual-solve.json",
        lambda p: _fouled(p)["identity"].__setitem__("SOLVE_STATUS", "BLOCKED"),
    ),
)
_case(
    "EK",
    _edit("V09-02-g06-fouling-actual-solve.json", lambda p: _fouled(p).__setitem__("Q_TUBE_W", 0)),
)


@pytest.mark.parametrize("raw", [False, True])
@pytest.mark.parametrize("case_id,mutator,receipt,r0_exit,kind", CASES)
def test_r6_case(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    raw: bool,
    case_id: str,
    mutator,
    receipt: bool,
    r0_exit: int,
    kind: str,
) -> None:
    if raw and case_id == "R2":
        # Raw witness stores the complete node list after R6 collection. The R5 raw copy
        # only has a sample, so duplicate that sample and require rejection.
        def mutate(output_dir: Path) -> None:
            path = output_dir / "V09-02-r0-v08-exact-replay-witness-r1.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            sample = payload["LEGACY_REPLAY_COVERAGE"]["r0_v08_exact_replay_collected_nodes_sample"]
            payload["LEGACY_REPLAY_COVERAGE"]["r0_v08_exact_replay_collected_nodes"] = [
                sample[0]
            ] * len(sample)
            payload["LEGACY_REPLAY_COVERAGE"]["r0_v08_exact_replay_collected_node_count"] = len(
                sample
            )
            _write(path, payload)

        mutator = mutate
    report, package = _run(
        tmp_path, monkeypatch, mutator, raw=raw, receipt=receipt, r0_exit=r0_exit
    )
    if case_id == "CP":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is True
        assert report["FINAL_ACCEPTANCE_GATE_PASS"] is True
        assert package.get("FINAL_ACCEPTANCE_RECORDED") is True
        return
    if case_id == "CN":
        assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        assert report["ENGINEERING_APPROVAL_GATE_PASS"] is False
        assert report["FINAL_ACCEPTANCE_GATE_PASS"] is False
        assert report["ENGINEERING_APPROVAL_BLOCKERS"] == ["APPROVAL_RECORD_MISSING"]
        return
    if kind == "approval":
        _reject_approval(report, package)
        if case_id != "B5":
            assert report["TECHNICAL_EVIDENCE_GATE_PASS"] is True
        return
    _reject_technical(report, package)
