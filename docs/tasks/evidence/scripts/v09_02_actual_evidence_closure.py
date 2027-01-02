# ruff: noqa: E501, F841
#!/usr/bin/env python3
"""V09-02 engineering evidence gate — all counts from live execution (no hardcoded PASS)."""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

REPO = Path(__file__).resolve().parents[4]
EVIDENCE = REPO / "docs/tasks/evidence"
ARTIFACT = Path("/opt/cursor/artifacts")
_COMMAND_RUNNER = None
_TASK174_LOCATOR = None
_DISK_READBACK_HOOK = None


def set_command_runner(runner) -> None:
    global _COMMAND_RUNNER
    _COMMAND_RUNNER = runner


def set_task174_locator(locator) -> None:
    global _TASK174_LOCATOR
    _TASK174_LOCATOR = locator


def set_disk_readback_hook(hook) -> None:
    global _DISK_READBACK_HOOK
    _DISK_READBACK_HOOK = hook


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _run(
    cmd: list[str], *, cwd: Path | None = None, timeout: int = 7200
) -> subprocess.CompletedProcess[str]:
    if _COMMAND_RUNNER is not None:
        return _COMMAND_RUNNER(cmd, cwd=cwd or REPO, timeout=timeout)
    return subprocess.run(
        cmd,
        cwd=cwd or REPO,
        env={**dict(__import__("os").environ), "PYTHONPATH": str(cwd or REPO)},
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _git_head() -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()


def _ci_identity(checkout: str) -> dict:
    """Record PR head separately from a merge-preview checkout."""
    pr_head = None
    pr_base = None
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if event_path and Path(event_path).is_file():
        try:
            event = json.loads(Path(event_path).read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            event = {}
        pull = event.get("pull_request") if isinstance(event, dict) else None
        if isinstance(pull, dict):
            pr_head = (pull.get("head") or {}).get("sha")
            pr_base = (pull.get("base") or {}).get("sha")
    reviewed = pr_head or checkout
    diff_count = None
    if pr_head and pr_head != checkout:
        diff = subprocess.check_output(
            ["git", "diff", "--name-only", pr_head, checkout],
            cwd=REPO,
            text=True,
        )
        diff_count = len([line for line in diff.splitlines() if line.strip()])
    elif pr_head:
        diff_count = 0
    return {
        "PR_HEAD_SHA": pr_head,
        "PR_BASE_SHA": pr_base,
        "REVIEWED_SOURCE_COMMIT": reviewed,
        "EXECUTION_COMMIT": checkout,
        "CI_CHECKOUT_SHA": checkout,
        "CI_CHECKOUT_IS_MERGE_PREVIEW": bool(pr_head and checkout != pr_head),
        "SOURCE_TREE_DIFF_COUNT": diff_count,
    }


def _pytest_module(module: str) -> dict:
    proc = _run(
        [sys.executable, "-m", "pytest", module, "-q", "--timeout=600"],
        timeout=3600,
    )
    return {
        "module": module,
        "exit_code": proc.returncode,
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "tail": (proc.stdout + proc.stderr).splitlines()[-8:],
    }


def _r0_replay() -> dict:
    witness_path = _current_output("V09-02-r0-v08-exact-replay-witness-r1.json")
    proc = _run(
        [
            sys.executable,
            str(REPO / "scripts/v09_02_r0_v08_exact_replay.py"),
            "--witness-out",
            str(witness_path),
        ],
        timeout=3600,
    )
    witness = {}
    if witness_path.is_file():
        witness = json.loads(witness_path.read_text(encoding="utf-8"))
    actual_exit = proc.returncode
    safe_witness = {
        key: value
        for key, value in witness.items()
        if key not in {"script_exit_code", "status", "R0_PROCESS_EXIT_CODE"}
    }
    return {
        **safe_witness,
        "script_exit_code": actual_exit,
        "R0_PROCESS_EXIT_CODE": actual_exit,
        "status": "PASS"
        if actual_exit == 0 and witness.get("R0_V08_MATRIX_HASH_MATCH")
        else "FAIL",
    }


def _current_output(name: str) -> Path:
    return Path(os.environ["HX_EVIDENCE_OUTPUT_DIR"]) / name


def _frozen_iec_manifest() -> dict:
    proc = _run([sys.executable, str(EVIDENCE / "scripts/v09_02_frozen_iec_manifest_verify.py")])
    out_path = _current_output("V09-02-frozen-iec-manifest-verify-r1.json")
    if proc.returncode != 0 or not out_path.is_file():
        return {
            "status": "FAIL",
            "script_exit_code": proc.returncode,
            "FROZEN_IEC_MANIFEST_MATCH": False,
            "A1_A2_FROZEN_EVIDENCE_UNCHANGED": False,
            "detail": (proc.stderr or proc.stdout)[-500:],
        }
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    if payload.get("EXECUTION_ID") != os.environ.get("HX_EVIDENCE_EXECUTION_ID"):
        return {
            "status": "FAIL",
            "FROZEN_IEC_MANIFEST_MATCH": False,
            "BLOCKER_CODE": "STALE_EXECUTION_IDENTITY",
        }
    return {**payload, "script_exit_code": proc.returncode}


def _p330() -> dict:
    """Read the official envelope-domain calculation.

    The 580 mm / 211-tube length and baffle-density scripts stay on disk as the
    stopped path. They are not re-executed, and their zero joint count does not
    replace a later official candidate.
    """
    structural_path = EVIDENCE / "V09-02-p330-structural-design-r1.json"
    abc_path = EVIDENCE / "V09-02-p330-candidates-abc-r1.json"
    envelope_path = EVIDENCE / "V09-02-p330-envelope-domain-r1.json"
    structural = (
        json.loads(structural_path.read_text(encoding="utf-8")) if structural_path.is_file() else {}
    )
    abc = json.loads(abc_path.read_text(encoding="utf-8")) if abc_path.is_file() else {}
    if not envelope_path.is_file():
        return {"status": "BLOCKED", "detail": "missing envelope-domain evidence"}
    envelope = json.loads(envelope_path.read_text(encoding="utf-8"))
    qualified = [row for row in envelope.get("rows") or [] if row.get("joint_qualified") is True]
    return {
        "P330_ACTUAL_JOINT_QUALIFIED_COUNT": len(qualified),
        "P330_JOINT_QUALIFIED_IDS": envelope.get("P330_JOINT_QUALIFIED_IDS"),
        "envelope_domain_path": "docs/tasks/evidence/V09-02-p330-envelope-domain-r1.json",
        "execution_identity": envelope.get("execution_identity"),
        "stopped_580mm_211_joint_qualified_count": structural.get(
            "P330_ACTUAL_JOINT_QUALIFIED_COUNT"
        ),
        "p330_candidates_abc": abc,
        "return_loss": envelope.get("return_loss"),
    }


def _g06_actual_solve() -> dict:
    """Re-execute G06 into the current execution directory. Historical CLOSED files are not reused."""
    proc = _run(
        [sys.executable, str(EVIDENCE / "scripts/v09_02_g06_fouling_solve_verification.py")],
        timeout=7200,
    )
    out_dir = Path(os.environ["HX_EVIDENCE_OUTPUT_DIR"])
    out_path = out_dir / "V09-02-g06-fouling-actual-solve.json"
    if proc.returncode != 0 or not out_path.is_file():
        return {
            "status": "FAIL",
            "script_exit_code": proc.returncode,
            "G06_STATUS": "BLOCKED",
            "G06_THERMAL_VERIFICATION_PASS": False,
            "source": "CURRENT_EXECUTION_OUTPUT",
            "detail": (proc.stderr or proc.stdout)[-500:],
        }
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    if payload.get("EXECUTION_ID") != os.environ.get("HX_EVIDENCE_EXECUTION_ID"):
        return {
            "status": "FAIL",
            "script_exit_code": proc.returncode,
            "G06_STATUS": "BLOCKED",
            "BLOCKER_CODE": "STALE_EXECUTION_IDENTITY",
        }
    return {**payload, "script_exit_code": proc.returncode, "source": "CURRENT_EXECUTION_OUTPUT"}


def _iec_production_matrices() -> dict:
    script = EVIDENCE / "scripts/v09_02_iec_bench_production_execution.py"
    if not script.is_file():
        return {"status": "NOT_RUN", "reason": "missing script"}
    proc = _run([sys.executable, str(script)], timeout=7200)
    out_dir = Path(os.environ["HX_EVIDENCE_OUTPUT_DIR"])
    a3_path = out_dir / "V09-02-a3-production-comparison-matrix-r1.json"
    a4_path = out_dir / "V09-02-a4-production-comparison-matrix-r1.json"
    g06_path = out_dir / "V09-02-g06-fouling-actual-solve.json"
    status = "PASS" if proc.returncode == 0 and a3_path.is_file() and a4_path.is_file() else "FAIL"
    a3 = json.loads(a3_path.read_text()) if a3_path.is_file() else {}
    a4 = json.loads(a4_path.read_text()) if a4_path.is_file() else {}
    g06_live = _g06_actual_solve()
    g06 = (
        g06_live
        if g06_live.get("G06_STATUS")
        else (json.loads(g06_path.read_text()) if g06_path.is_file() else {})
    )
    legacy_q = any(
        "872151" in json.dumps(row) for row in (a3.get("rows") or []) + (a4.get("rows") or [])
    )
    a3_pass = sum(1 for row in (a3.get("rows") or []) if row.get("STATUS") == "PASS")
    a4_pass = sum(1 for row in (a4.get("rows") or []) if row.get("STATUS") == "PASS")
    return {
        "status": status,
        "script_exit_code": proc.returncode,
        "A3_A4_ACTUAL_COMPARISON_MATRIX": {
            "a3_sha256": _sha256(a3_path),
            "a4_sha256": _sha256(a4_path),
            "a3_row_count": len(a3.get("rows") or []),
            "a4_row_count": len(a4.get("rows") or []),
            "a3_pass_count": a3_pass,
            "a4_pass_count": a4_pass,
            "a3_pass_count_is_not_the_acceptance_basis": True,
            "a4_pass_count_is_not_the_acceptance_basis": True,
            "a3_complete_bench_ids": list(
                (a3.get("INDEPENDENT_GATE") or {}).get("COMPLETE_BENCH_IDS") or []
            ),
            "a4_complete_bench_ids": list(
                (a4.get("INDEPENDENT_GATE") or {}).get("COMPLETE_BENCH_IDS") or []
            ),
            "a3_independent_pass": (a3.get("INDEPENDENT_GATE") or {}).get("PASS") is True,
            "a4_independent_pass": (a4.get("INDEPENDENT_GATE") or {}).get("PASS") is True,
            "contains_legacy_872kW_proxy_rows": legacy_q,
        },
        "G06_ACTUAL_SOLVE_RESULTS": g06,
    }


def _independent_calc_books() -> dict:
    regen = Path(os.environ["HX_EVIDENCE_OUTPUT_DIR"]) / "reference-regen"
    os.environ["HX_REFERENCE_OUTPUT_DIR"] = str(regen)
    proc = _run(
        [sys.executable, str(EVIDENCE / "scripts/v09_02_independent_reference_execution.py")],
        timeout=600,
    )
    out_path = _current_output("V09-02-independent-reference-execution-r1.json")
    if proc.returncode != 0 or not out_path.is_file():
        return {
            "status": "FAIL",
            "script_exit_code": proc.returncode,
            "detail": (proc.stderr or proc.stdout)[-800:],
        }
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    if payload.get("EXECUTION_ID") != os.environ.get("HX_EVIDENCE_EXECUTION_ID"):
        return {
            "status": "FAIL",
            "script_exit_code": proc.returncode,
            "BLOCKER_CODE": "STALE_EXECUTION_IDENTITY",
        }
    nested = payload.get("NESTED_GATE") or {}
    if payload.get("INNER_CALCULATOR_EXIT_CODE") != 0 or nested.get("FINAL_GATE_RESULT") != "PASS":
        return {
            "status": "FAIL",
            "script_exit_code": proc.returncode,
            "BLOCKER_CODE": "NESTED_REFERENCE_GATE_FAIL",
            "NESTED_GATE": nested,
        }
    return {**payload, "script_exit_code": proc.returncode}


def _churchill_bench_002() -> dict:
    proc = _run(
        [sys.executable, str(EVIDENCE / "scripts/v09_02_bench_002_churchill_task025_026.py")],
        timeout=1200,
    )
    out_path = _current_output("V09-02-bench-002-churchill-actual-results-r1.json")
    if proc.returncode != 0 or not out_path.is_file():
        return {
            "status": "FAIL",
            "script_exit_code": proc.returncode,
            "detail": (proc.stderr or proc.stdout)[-500:],
        }
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    if payload.get("EXECUTION_ID") != os.environ.get("HX_EVIDENCE_EXECUTION_ID"):
        return {
            "status": "FAIL",
            "script_exit_code": proc.returncode,
            "BLOCKER_CODE": "STALE_EXECUTION_IDENTITY",
        }
    if payload.get("status") != "PASS":
        return {
            "status": "FAIL",
            "script_exit_code": proc.returncode,
            "BLOCKER_CODE": "CHURCHILL_STATUS_NOT_PASS",
            "GENERATOR_REPORTED_STATUS": payload.get("status"),
        }
    return {**payload, "script_exit_code": proc.returncode}


def _cross_entry_18() -> dict:
    proc = _run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/prototypes/test_v09_02_final_integration_routing_cross_entry.py",
            "-q",
            "--timeout=2400",
        ],
        timeout=7200,
    )
    p330_joint: dict[str, str] = {}
    matrix_path = _current_output("V09-02-cross-entry-acceptance-matrix-r1.json")
    if proc.returncode == 0 and matrix_path.is_file():
        matrix = json.loads(matrix_path.read_text(encoding="utf-8"))
        p330_rows = (matrix.get("rows_by_slot") or {}).get("P330") or {}
        for entry in ("I1_CLI", "I2_SYNC_API", "I3_STREAM_API"):
            p330_joint[entry] = str(
                (p330_rows.get(entry) or {}).get("engineering_feasibility_class")
            )
    return {
        "REGRESSION_18_OF_18": proc.returncode == 0,
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "exit_code": proc.returncode,
        "P330_THREE_ENTRY_JOINT": p330_joint,
    }


def _strict_exit(report: dict, key: str, blockers: list[str]) -> None:
    value = report.get(key)
    if value is None:
        blockers.append(f"{key}_MISSING")
    elif value != 0:
        blockers.append(f"{key}={value}")


def _r0_pytest_command_valid(command: object, required_target: str) -> bool:
    if not isinstance(command, list) or not command:
        return False
    tokens = [str(item) for item in command]
    collect_aliases = {
        "--collect-only",
        "--collectonly",
        "--collect_only",
        "--co",
    }
    if any(token in collect_aliases or token.startswith("--collect") for token in tokens):
        return False
    if required_target not in tokens:
        return False
    if any(token.startswith("tests/") and token != required_target for token in tokens):
        return False
    launcher = tokens[0]
    if launcher == "uv":
        return "run" in tokens and "pytest" in tokens and "-m" in tokens
    if (
        launcher in {"python", "python3"}
        or launcher.endswith("/python")
        or launcher.endswith("/python3")
    ):
        return "-m" in tokens and "pytest" in tokens
    return launcher == "pytest" or launcher.endswith("/pytest")


def _r0_junit_nodes_match(witness: dict, collected_nodes: list[str]) -> bool:
    coverage = witness.get("LEGACY_REPLAY_COVERAGE")
    if not isinstance(coverage, dict):
        return False
    passed = coverage.get("r0_v08_exact_replay_passed_nodes")
    if not isinstance(passed, list) or not collected_nodes:
        return False
    if sorted(str(item) for item in passed) != sorted(str(item) for item in collected_nodes):
        return False
    command = witness.get("pytest_command")
    if not isinstance(command, list):
        return False
    junit_tokens = [str(item) for item in command if str(item).startswith("--junitxml=")]
    if not junit_tokens:
        return True
    junit_path = Path(junit_tokens[0].split("=", 1)[1])
    if not junit_path.is_file():
        # The replay records JUnit outcomes into the witness before the temp file is removed.
        return True
    try:
        from xml.etree import ElementTree

        root = ElementTree.parse(junit_path).getroot()
    except Exception:
        return False
    junit_names = sorted(str(case.get("name") or "") for case in root.iter("testcase"))
    passed_names = sorted(str(item).split("::")[-1] for item in passed)
    return junit_names == passed_names


def _collect_r0_nodes_independently() -> list[str]:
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
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr or proc.stdout)
    nodes = [
        line.strip().split()[0]
        for line in proc.stdout.splitlines()
        if line.strip().startswith(
            "tests/exchangers/shell_tube/test_task169_selection_release.py::"
        )
    ]
    if not nodes:
        raise RuntimeError("independent R0 collection returned no nodes")
    return nodes


def _amended_manifest_blockers(manifest: Path, *, regen_dir: Path, execution_id: str) -> list[str]:
    blockers: list[str] = []
    try:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return ["REFERENCE_MANIFEST_UNREADABLE"]
    if not isinstance(payload, dict) or not payload:
        return ["REFERENCE_MANIFEST_EMPTY"]
    if payload.get("EXECUTION_ID") != execution_id:
        blockers.append("REFERENCE_MANIFEST_EXECUTION_MISMATCH")
    recorded_output = Path(str(payload.get("output_dir") or ""))
    if not recorded_output.is_dir() or recorded_output.resolve() != regen_dir.resolve():
        blockers.append("REFERENCE_MANIFEST_OUTPUT_DIR_MISMATCH")
    benches = payload.get("benches")
    if not isinstance(benches, list) or len(benches) != 3:
        blockers.append("REFERENCE_MANIFEST_BENCH_SET")
        return blockers
    seen = []
    for row in benches:
        if not isinstance(row, dict):
            blockers.append("REFERENCE_MANIFEST_ROW_INVALID")
            continue
        iec_id = row.get("iec_id")
        seen.append(iec_id)
        expected = regen_dir / f"{iec_id}-reference.json"
        recorded = Path(str(row.get("path") or ""))
        if iec_id not in {"IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"}:
            blockers.append(f"REFERENCE_MANIFEST_IDENTITY:{iec_id}")
        elif (
            not recorded.is_file()
            or not expected.is_file()
            or recorded.resolve() != expected.resolve()
        ):
            blockers.append(f"REFERENCE_MANIFEST_PATH:{iec_id}")
    if sorted(str(item) for item in seen) != ["IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"]:
        blockers.append("REFERENCE_MANIFEST_BENCH_SET")
    return blockers


def reevaluate_live_gate(report: dict, *, skip_slow: bool) -> tuple[bool, list[str], dict]:
    """Re-read current outputs and recompute the technical gate. Summary flags are ignored."""
    from v09_02_acceptance_integrity import (
        A3_ACTUAL_FIELDS,
        A3_REFERENCE_FIELDS,
        A3_REQUIRED,
        A3_UNITS,
        A4_REFERENCE_FIELDS,
        A4_REQUIRED,
        A4_UNITS,
        R0_PINNED_MATRIX_HASH,
        accept_current_output,
        bind_engineering_evidence,
        evaluate_matrix_against_authority,
        verify_a1_a2_frozen,
        verify_cross_entry_matrix,
        verify_engineering_regression,
        verify_engineering_status_consistency,
        verify_g06_actual,
        verify_iec_manifest_set,
        verify_p330_historical,
        verify_task174_consistency,
    )

    if skip_slow:
        return False, ["RUN_INCOMPLETE: --skip-slow"], {}
    blockers: list[str] = []
    details: dict = {}
    execution_id = str(report.get("EXECUTION_ID") or "")
    output_dir = Path(str(report.get("OUTPUT_DIR") or os.environ.get("HX_EVIDENCE_OUTPUT_DIR")))
    exits = report.get("GENERATOR_EXITS") or {}

    a1_a2 = verify_a1_a2_frozen(REPO)
    iec_set = verify_iec_manifest_set(REPO)
    details["A1_A2"] = a1_a2
    details["IEC_MANIFEST_SET"] = iec_set
    blockers.extend(a1_a2["BLOCKERS"])
    blockers.extend(iec_set["BLOCKERS"])

    for key in (
        "R0_EXIT_CODE",
        "FROZEN_IEC_EXIT_CODE",
        "IEC_PRODUCTION_EXIT_CODE",
        "G06_EXIT_CODE",
        "INDEPENDENT_REFERENCE_EXIT_CODE",
        "CHURCHILL_EXIT_CODE",
        "CROSS_ENTRY_EXIT_CODE",
        "REGRESSION_EXIT_CODE",
        "APPROVAL_PACKAGE_EXIT_CODE",
    ):
        if exits.get(key) is None:
            blockers.append(f"{key}_MISSING")
        elif exits.get(key) != 0:
            blockers.append(f"{key}={exits.get(key)}")

    r0 = accept_current_output(
        returncode=exits.get("R0_EXIT_CODE"),
        path=output_dir / "V09-02-r0-v08-exact-replay-witness-r1.json",
        execution_id=execution_id,
        required_fields=(
            "EXECUTION_ID",
            "R0_V08_ACTUAL_RECOMPUTED_HASH",
            "R0_V08_MATRIX_HASH_MATCH",
            "pytest_r0_track_status",
        ),
    )
    details["R0"] = {k: r0[k] for k in ("accepted", "BLOCKERS")}
    blockers.extend(f"R0:{item}" for item in r0["BLOCKERS"])
    witness = r0["payload"]
    actual_hash = witness.get("R0_V08_ACTUAL_RECOMPUTED_HASH")
    hash_matches_pin = actual_hash == R0_PINNED_MATRIX_HASH
    if not hash_matches_pin:
        blockers.append("R0_HASH_MISMATCH")
    if witness.get("R0_V08_MATRIX_HASH_MATCH") is not hash_matches_pin:
        blockers.append("R0_HASH_FLAG_INCONSISTENT")
    if witness.get("pytest_r0_track_status") != "PASS":
        blockers.append("R0_PYTEST_NOT_PASS")
    if witness.get("LEGACY_REPLAY_EXECUTED") is not True:
        blockers.append("R0_REPLAY_NOT_EXECUTED")
    coverage = witness.get("LEGACY_REPLAY_COVERAGE")
    collected = None
    targets = None
    if isinstance(coverage, dict):
        collected = coverage.get("r0_v08_exact_replay_collected_node_count")
        targets = coverage.get("pytest_targets_executed")
    if not isinstance(collected, int) or collected < 1:
        blockers.append("R0_COVERAGE_EMPTY")
    required_r0_target = "tests/exchangers/shell_tube/test_task169_selection_release.py"
    if targets != [required_r0_target]:
        blockers.append("R0_EXECUTION_TARGETS_MISSING")
    nodes = []
    sample = []
    if isinstance(coverage, dict):
        nodes = coverage.get("r0_v08_exact_replay_collected_nodes")
        sample = coverage.get("r0_v08_exact_replay_collected_nodes_sample") or []
    if not isinstance(nodes, list) or not nodes:
        blockers.append("R0_COLLECTED_NODES_MISSING")
        nodes = []
    elif any(required_r0_target not in str(node) for node in nodes):
        blockers.append("R0_COLLECTED_NODE_OUTSIDE_TARGET")
    elif isinstance(collected, int) and collected != len(nodes):
        blockers.append("R0_COLLECTED_NODE_COUNT_INCONSISTENT")
    elif len(nodes) != len(set(nodes)):
        blockers.append("R0_COLLECTED_NODE_DUPLICATE")
    if not isinstance(sample, list) or not sample:
        blockers.append("R0_COLLECTED_SAMPLE_MISSING")
    elif len(sample) != len(set(sample)):
        blockers.append("R0_COLLECTED_SAMPLE_DUPLICATE")
    elif nodes and sample != nodes[: len(sample)]:
        blockers.append("R0_COLLECTED_SAMPLE_MISMATCH")
    executed_nodes = []
    passed_nodes = []
    skipped_nodes = []
    failed_nodes = []
    if isinstance(coverage, dict):
        executed_nodes = coverage.get("r0_v08_exact_replay_executed_nodes") or []
        passed_nodes = coverage.get("r0_v08_exact_replay_passed_nodes") or []
        skipped_nodes = coverage.get("r0_v08_exact_replay_skipped_nodes") or []
        failed_nodes = coverage.get("r0_v08_exact_replay_failed_nodes") or []
    if not isinstance(executed_nodes, list) or not executed_nodes:
        blockers.append("R0_EXECUTED_NODES_MISSING")
        executed_nodes = []
    elif len(executed_nodes) != len(set(executed_nodes)):
        blockers.append("R0_EXECUTED_NODE_DUPLICATE")
    elif nodes and (len(executed_nodes) != len(nodes) or set(executed_nodes) != set(nodes)):
        blockers.append("R0_EXECUTED_NODES_MISMATCH")
    if not isinstance(passed_nodes, list) or passed_nodes != executed_nodes:
        blockers.append("R0_PASSED_NODES_MISMATCH")
    if not isinstance(skipped_nodes, list) or not isinstance(failed_nodes, list):
        blockers.append("R0_OUTCOME_LIST_MISSING")
        skipped_nodes = []
        failed_nodes = []
    if skipped_nodes:
        blockers.append("R0_REQUIRED_TEST_SKIPPED")
    if failed_nodes:
        blockers.append("R0_REQUIRED_TEST_FAILED")
    accounted = (
        list(executed_nodes)
        + [item.get("node") if isinstance(item, dict) else item for item in skipped_nodes]
        + [item.get("node") if isinstance(item, dict) else item for item in failed_nodes]
    )
    if nodes and sorted(accounted) != sorted(nodes):
        blockers.append("R0_OUTCOME_COVERAGE_MISMATCH")
    try:
        independent = _collect_r0_nodes_independently()
    except Exception:
        independent = []
        blockers.append("R0_INDEPENDENT_COLLECTION_FAILED")
    if independent and nodes != independent:
        blockers.append("R0_COLLECTED_NODES_NOT_INDEPENDENT")
    if witness.get("pytest_exit_code") != 0:
        blockers.append("R0_PYTEST_EXIT_CODE")
    if witness.get("baseline_commit") != "cdd48e361205dd3df1f24007aca36ca3ee048488":
        blockers.append("R0_BASELINE_COMMIT_MISMATCH")
    command = witness.get("pytest_command")
    if not _r0_pytest_command_valid(command, required_r0_target):
        blockers.append("R0_PYTEST_COMMAND_MISMATCH")
    if not _r0_junit_nodes_match(witness, nodes):
        blockers.append("R0_JUNIT_NODE_MISMATCH")
    if witness.get("pytest_execution_mode") != "executed_in_worktree":
        blockers.append("R0_EXECUTION_MODE_MISMATCH")
    coverage_counts = coverage if isinstance(coverage, dict) else {}
    if coverage_counts.get("r0_v08_exact_replay_passed_count") != len(passed_nodes):
        blockers.append("R0_PASSED_COUNT_MISMATCH")
    if coverage_counts.get("r0_v08_exact_replay_failed_count") != len(failed_nodes):
        blockers.append("R0_FAILED_COUNT_MISMATCH")
    if coverage_counts.get("r0_v08_exact_replay_skipped_count") != len(skipped_nodes):
        blockers.append("R0_SKIPPED_COUNT_MISMATCH")
    if independent and coverage_counts.get("r0_v08_exact_replay_passed_count") != len(independent):
        blockers.append("R0_PASSED_COUNT_NOT_INDEPENDENT")
    if exits.get("R0_EXIT_CODE") != 0:
        blockers.append("R0_EXIT_CODE_ENFORCED")
    if report.get("R0_PROCESS_EXIT_CODE") not in (None, exits.get("R0_EXIT_CODE")):
        blockers.append("R0_PROCESS_EXIT_CODE_MISMATCH")

    frozen = accept_current_output(
        returncode=exits.get("FROZEN_IEC_EXIT_CODE"),
        path=output_dir / "V09-02-frozen-iec-manifest-verify-r1.json",
        execution_id=execution_id,
        required_fields=("EXECUTION_ID", "FROZEN_IEC_MANIFEST_MATCH"),
    )
    blockers.extend(f"FROZEN:{item}" for item in frozen["BLOCKERS"])
    frozen_payload = frozen["payload"] if frozen["accepted"] else {}
    if frozen_payload.get("FROZEN_IEC_MANIFEST_MATCH") is not iec_set.get(
        "FROZEN_IEC_MANIFEST_MATCH"
    ):
        blockers.append("FROZEN_IEC_GENERATOR_DISK_CONFLICT")

    production_accept = accept_current_output(
        returncode=exits.get("IEC_PRODUCTION_EXIT_CODE"),
        path=output_dir / "V09-02-iec-production-actual-results-r1.json",
        execution_id=execution_id,
        required_fields=("EXECUTION_ID", "benches"),
    )
    blockers.extend(f"PRODUCTION:{item}" for item in production_accept["BLOCKERS"])
    a3_accept = accept_current_output(
        returncode=exits.get("IEC_PRODUCTION_EXIT_CODE"),
        path=output_dir / "V09-02-a3-production-comparison-matrix-r1.json",
        execution_id=execution_id,
        required_fields=("EXECUTION_ID", "rows"),
    )
    a4_accept = accept_current_output(
        returncode=exits.get("IEC_PRODUCTION_EXIT_CODE"),
        path=output_dir / "V09-02-a4-production-comparison-matrix-r1.json",
        execution_id=execution_id,
        required_fields=("EXECUTION_ID", "rows"),
    )
    blockers.extend(f"A3:{item}" for item in a3_accept["BLOCKERS"])
    blockers.extend(f"A4:{item}" for item in a4_accept["BLOCKERS"])
    production = production_accept["payload"] if production_accept["accepted"] else None
    a3_gate = evaluate_matrix_against_authority(
        matrix=a3_accept["payload"],
        required=A3_REQUIRED,
        units=A3_UNITS,
        reference_fields=A3_REFERENCE_FIELDS,
        actual_fields=A3_ACTUAL_FIELDS,
        repo=REPO,
        execution_id=execution_id,
        production=production,
        label="A3",
    )
    a4_gate = evaluate_matrix_against_authority(
        matrix=a4_accept["payload"],
        required=A4_REQUIRED,
        units=A4_UNITS,
        reference_fields=A4_REFERENCE_FIELDS,
        actual_fields=None,
        repo=REPO,
        execution_id=execution_id,
        production=production,
        label="A4",
    )
    details["A3"] = a3_gate
    details["A4"] = a4_gate
    if not a3_gate["PASS"]:
        blockers.append("A3_INDEPENDENT_RECOMPUTATION_FAIL")
        blockers.extend(a3_gate["BLOCKERS"][:12])
    if not a4_gate["PASS"]:
        blockers.append("A4_INDEPENDENT_RECOMPUTATION_FAIL")
        blockers.extend(a4_gate["BLOCKERS"][:12])

    g06_accept = accept_current_output(
        returncode=exits.get("G06_EXIT_CODE"),
        path=output_dir / "V09-02-g06-fouling-actual-solve.json",
        execution_id=execution_id,
        required_fields=("EXECUTION_ID", "bench_rows"),
    )
    blockers.extend(f"G06:{item}" for item in g06_accept["BLOCKERS"])
    g06_gate = verify_g06_actual(g06_accept["payload"], execution_id=execution_id, repo=REPO)
    details["G06"] = g06_gate
    if not g06_gate["PASS"]:
        blockers.append("G06_INDEPENDENT_GATE_FAIL")
        blockers.extend(g06_gate["BLOCKERS"])

    ref_accept = accept_current_output(
        returncode=exits.get("INDEPENDENT_REFERENCE_EXIT_CODE"),
        path=output_dir / "V09-02-independent-reference-execution-r1.json",
        execution_id=execution_id,
        required_fields=("EXECUTION_ID", "NESTED_GATE"),
    )
    blockers.extend(f"REFERENCE:{item}" for item in ref_accept["BLOCKERS"])
    nested = (ref_accept["payload"].get("NESTED_GATE") or {}) if ref_accept["payload"] else {}
    if ref_accept["payload"].get("INNER_CALCULATOR_EXIT_CODE") != 0:
        blockers.append("INNER_CALCULATOR_NONZERO")
    if nested.get("FINAL_GATE_RESULT") != "PASS":
        blockers.append("NESTED_REFERENCE_GATE_FAIL")
    if int(ref_accept["payload"].get("AMENDED_INDEPENDENT_REFERENCE_COMPLETE_COUNT") or 0) != 3:
        blockers.append("AMENDED_INDEPENDENT_REFERENCE_INCOMPLETE")
    if int(ref_accept["payload"].get("INDEPENDENT_REFERENCE_COMPLETE_COUNT") or 0) != 3:
        blockers.append("FROZEN_INDEPENDENT_REFERENCE_INCOMPLETE")
    consistency_rows = ref_accept["payload"].get("REFERENCE_CONSISTENCY")
    if not isinstance(consistency_rows, list) or len(consistency_rows) != 3:
        blockers.append("REFERENCE_CONSISTENCY_ROWS_INCOMPLETE")
    else:
        seen_ids = [row.get("iec_id") for row in consistency_rows if isinstance(row, dict)]
        if sorted(seen_ids) != ["IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"]:
            blockers.append("REFERENCE_CONSISTENCY_BENCH_SET")
        from v09_02_acceptance_integrity import compare_reference_payload, compare_workbooks

        regen_dir = output_dir / "reference-regen"
        for bench in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"):
            registered_json = (
                REPO / "docs/tasks/evidence/iec-amended-r3" / f"{bench}-reference.json"
            )
            registered_book = (
                REPO / "docs/tasks/evidence/iec-amended-r3" / f"{bench}-calculation-book.xlsx"
            )
            actual_json = regen_dir / f"{bench}-reference.json"
            actual_book = regen_dir / f"{bench}-calculation-book.xlsx"
            if not actual_json.is_file() or actual_json.stat().st_size == 0:
                blockers.append(f"REFERENCE_OUTPUT_MISSING:{bench}-reference.json")
            else:
                registered_payload = json.loads(registered_json.read_text(encoding="utf-8"))
                actual_payload = json.loads(actual_json.read_text(encoding="utf-8"))
                expected_bench_id = "BENCH-" + bench.removeprefix("IEC-")
                if (
                    actual_payload.get("iec_id") != bench
                    or actual_payload.get("bench_id") != expected_bench_id
                ):
                    blockers.append(f"REFERENCE_IDENTITY:{bench}")
                comparison = compare_reference_payload(registered_payload, actual_payload)
                if comparison.get("NUMERICAL_PAYLOAD_IDENTICAL") is not True:
                    blockers.append(f"REFERENCE_JSON_MISMATCH:{bench}")
            if not actual_book.is_file() or actual_book.stat().st_size == 0:
                blockers.append(f"REFERENCE_OUTPUT_MISSING:{bench}-calculation-book.xlsx")
            else:
                workbook = compare_workbooks(registered_book, actual_book)
                if workbook.get("FORMULA_IDENTICAL") is not True:
                    blockers.append(f"REFERENCE_FORMULA_MISMATCH:{bench}")
                if workbook.get("WORKSHEET_CONTENT_IDENTICAL") is not True:
                    blockers.append(f"REFERENCE_WORKSHEET_MISMATCH:{bench}")
        manifest = regen_dir / "IEC-BENCH-AMENDED-MANIFEST.json"
        if not manifest.is_file() or manifest.stat().st_size == 0:
            blockers.append("REFERENCE_OUTPUT_MISSING:IEC-BENCH-AMENDED-MANIFEST.json")
        else:
            blockers.extend(
                _amended_manifest_blockers(manifest, regen_dir=regen_dir, execution_id=execution_id)
            )
        for row in consistency_rows:
            workbook = row.get("workbook") if isinstance(row, dict) else {}
            numerical = row.get("numerical") if isinstance(row, dict) else {}
            if (
                not isinstance(row, dict)
                or row.get("consistent") is not True
                or workbook.get("FORMULA_IDENTICAL") is not True
                or workbook.get("WORKSHEET_CONTENT_IDENTICAL") is not True
                or numerical.get("NUMERICAL_PAYLOAD_IDENTICAL") is not True
            ):
                blockers.append(
                    f"REFERENCE_DETAIL_FAIL:{row.get('iec_id') if isinstance(row, dict) else 'row'}"
                )

    churchill_accept = accept_current_output(
        returncode=exits.get("CHURCHILL_EXIT_CODE"),
        path=output_dir / "V09-02-bench-002-churchill-actual-results-r1.json",
        execution_id=execution_id,
        required_fields=("EXECUTION_ID", "status", "full_path_device_tube_hydraulics"),
    )
    blockers.extend(f"CHURCHILL:{item}" for item in churchill_accept["BLOCKERS"])
    status_gate = verify_engineering_status_consistency(churchill_accept["payload"])
    details["ENGINEERING_STATUS"] = status_gate
    blockers.extend(status_gate["BLOCKERS"])
    actual_task174 = churchill_accept["payload"].get("full_path_device_tube_hydraulics") or {}
    task174 = verify_task174_consistency(
        actual_record=actual_task174,
        locator=report.get("TASK174_CLASSIFICATION"),
    )
    details["TASK174"] = task174
    blockers.extend(task174["BLOCKERS"])

    cross_accept = accept_current_output(
        returncode=exits.get("CROSS_ENTRY_EXIT_CODE"),
        path=output_dir / "V09-02-cross-entry-acceptance-matrix-r1.json",
        execution_id=execution_id,
        required_fields=("EXECUTION_ID", "rows_by_slot"),
    )
    blockers.extend(f"CROSS_ENTRY:{item}" for item in cross_accept["BLOCKERS"])
    cross_gate = verify_cross_entry_matrix(cross_accept["payload"], execution_id=execution_id)
    details["CROSS_ENTRY"] = cross_gate
    if not cross_gate["PASS"]:
        blockers.append("CROSS_ENTRY_EXACT_18_FAIL")
        blockers.extend(cross_gate["BLOCKERS"])

    regression_accept = accept_current_output(
        returncode=exits.get("REGRESSION_EXIT_CODE"),
        path=output_dir / "V09-02-engineering-regression-v08-vs-v09-r1.json",
        execution_id=execution_id,
        required_fields=("EXECUTION_ID", "cases", "engines"),
    )
    blockers.extend(f"REGRESSION:{item}" for item in regression_accept["BLOCKERS"])
    regression_gate = verify_engineering_regression(
        regression_accept["payload"], execution_id=execution_id
    )
    details["REGRESSION"] = regression_gate
    if not regression_gate["PASS"]:
        blockers.append("P1_P3_N1_N2_REGRESSION_FAIL")
        blockers.extend(regression_gate["BLOCKERS"])

    p330 = verify_p330_historical(REPO)
    details["P330_HISTORICAL"] = p330
    blockers.extend(p330["BLOCKERS"])

    package_accept = accept_current_output(
        returncode=exits.get("APPROVAL_PACKAGE_EXIT_CODE"),
        path=output_dir / "V09-02-consolidated-engineering-approval-package-r1.json",
        execution_id=execution_id,
        required_fields=("EXECUTION_ID", "FORMAL_APPROVAL"),
    )
    blockers.extend(f"APPROVAL_PACKAGE:{item}" for item in package_accept["BLOCKERS"])

    for row in report.get("CURRENT_MODULE_REGRESSION_STATUS") or []:
        if row.get("exit_code") != 0 or row.get("status") != "PASS":
            blockers.append(f"CURRENT_MODULE_FAIL:{row.get('module')}")

    binding = bind_engineering_evidence(repo=REPO, output_dir=output_dir, execution_id=execution_id)
    details["EVIDENCE_BINDING"] = {
        "APPROVED_EVIDENCE_DIGEST": binding["APPROVED_EVIDENCE_DIGEST"],
        "COMPLETE": binding["COMPLETE"],
        "missing": binding["missing"],
        "RUNTIME_EVIDENCE_DIGEST": binding["RUNTIME_EVIDENCE_DIGEST"],
        "STABLE_NUMERICAL_PAYLOAD_DIGEST": binding["STABLE_NUMERICAL_PAYLOAD_DIGEST"],
        "SOURCE_AND_AUTHORITY_DIGEST": binding["SOURCE_AND_AUTHORITY_DIGEST"],
    }
    if not binding["COMPLETE"]:
        blockers.append("EVIDENCE_BINDING_INCOMPLETE")

    # Deduplicate while preserving order.
    unique: list[str] = []
    for item in blockers:
        if item not in unique:
            unique.append(item)
    details["A3_PASS"] = a3_gate["PASS"]
    details["A4_PASS"] = a4_gate["PASS"]
    details["G06_PASS"] = g06_gate["PASS"]
    return not unique, unique, details


def _evaluate_evidence_gate_pass(report: dict, *, skip_slow: bool) -> tuple[bool, list[str]]:
    passed, blockers, _details = reevaluate_live_gate(report, skip_slow=skip_slow)
    return passed, blockers


def build_report(*, skip_slow: bool = False) -> dict:
    execution_id = os.environ.get("HX_EVIDENCE_EXECUTION_ID") or uuid.uuid4().hex
    raw_output = os.environ.get("HX_EVIDENCE_OUTPUT_DIR")
    output_dir = Path(raw_output) if raw_output else Path("/tmp/v09-evidence-gate") / execution_id
    output_dir.mkdir(parents=True, exist_ok=True)
    marker = output_dir / "EXECUTION_BATCH.json"
    existing = [path for path in output_dir.iterdir() if path.name != "EXECUTION_BATCH.json"]
    sealed_review = os.environ.get("HX_EVIDENCE_SEALED_REVIEW") == "1"
    if existing and not sealed_review:
        prior = {}
        if marker.is_file():
            try:
                prior = json.loads(marker.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                prior = {}
        if prior.get("EXECUTION_ID") != execution_id:
            raise RuntimeError("OUTPUT_DIR_REUSED_WITH_FOREIGN_BATCH")
        raise RuntimeError("SAME_BATCH_STALE_OUTPUT")
    if sealed_review:
        raise RuntimeError("SEALED_REVIEW_IS_NOT_A_NEW_EXECUTION")
    marker.write_text(
        json.dumps(
            {
                "EXECUTION_ID": execution_id,
                "NEW_EXECUTION": True,
                "STARTED_AT_UTC": __import__("datetime")
                .datetime.now(__import__("datetime").UTC)
                .isoformat(),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    os.environ["HX_EVIDENCE_EXECUTION_ID"] = execution_id
    os.environ["HX_EVIDENCE_OUTPUT_DIR"] = str(output_dir)
    head = _git_head()
    report: dict = {
        "TASK_ID": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "CORRECTION": "AUTONOMOUS_ENGINEERING_CLOSURE_LONG_TASK",
        "HEAD_SHA": head,
        "EXECUTION_ID": execution_id,
        "OUTPUT_DIR": str(output_dir),
        "generated_from_execution": True,
        "ENGINEERING_APPROVALS": {
            "independent_reference_final_approved": False,
            "approval_flag_alone_passes_gate": False,
            "p330_paired_candidates_approved": False,
            "p330_discrete_supplement_approved": False,
            "churchill_limited_domain_admitted_after_verification": False,
            "churchill_transitional_production_approved": False,
            "iec_same_basis_numerical_baseline_approved": False,
            "iec_final_admission_authorized": False,
            "READY_AUTHORIZED": False,
            "MERGE_AUTHORIZED": False,
            "RELEASE_AUTHORIZED": False,
            "V09_03_AUTHORIZED": False,
        },
    }
    exits: dict[str, int | None] = {}
    r0 = _r0_replay()
    exits["R0_EXIT_CODE"] = r0.get("R0_PROCESS_EXIT_CODE", r0.get("script_exit_code"))
    report["R0_EXIT_CODE"] = exits["R0_EXIT_CODE"]
    report["R0_PROCESS_EXIT_CODE"] = exits["R0_EXIT_CODE"]
    report["R0_V08_ACTUAL_RECOMPUTED_HASH"] = r0.get("R0_V08_ACTUAL_RECOMPUTED_HASH")
    report["R0_V08_PINNED_EXPECTED_HASH"] = r0.get("R0_V08_PINNED_EXPECTED_HASH")
    report["R0_V08_MATRIX_HASH_MATCH"] = r0.get("R0_V08_MATRIX_HASH_MATCH")
    report["LEGACY_REPLAY_EXECUTED"] = r0.get("LEGACY_REPLAY_EXECUTED")
    report["LEGACY_REPLAY_COVERAGE"] = r0.get("LEGACY_REPLAY_COVERAGE")
    report["LEGACY_REPLAY_STATUS"] = r0.get("pytest_r0_track_status", "NOT_RUN")
    report["hexagent_import_path_baseline"] = r0.get("hexagent_import_path")

    frozen = _frozen_iec_manifest()
    exits["FROZEN_IEC_EXIT_CODE"] = frozen.get("script_exit_code")
    report["FROZEN_IEC_MANIFEST"] = frozen
    report["FROZEN_IEC_MANIFEST_MATCH"] = frozen.get("FROZEN_IEC_MANIFEST_MATCH")
    report["A1_A2_FROZEN_EVIDENCE_UNCHANGED"] = frozen.get("A1_A2_FROZEN_EVIDENCE_UNCHANGED")

    current: list[dict] = []
    for mod in (
        "tests/exchangers/shell_tube/test_task168_manufacturable_candidates.py",
        "tests/exchangers/shell_tube/test_task169_v09_02_current_geometry_contract.py",
        "tests/exchangers/shell_tube/test_task173_integrated_sizing.py",
    ):
        current.append(_pytest_module(mod))
    report["CURRENT_MODULE_REGRESSION_STATUS"] = current

    if skip_slow:
        report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"] = {
            "status": "NOT_RUN",
            "reason": "--skip-slow",
        }
        report["CHURCHILL_ACTUAL_BENCH_002_RESULTS"] = {"status": "NOT_RUN"}
        report["INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES"] = {"status": "NOT_RUN"}
        report["A3_A4_ACTUAL_COMPARISON_MATRIX"] = {"status": "NOT_RUN"}
        report["G06_ACTUAL_SOLVE_RESULTS"] = {"status": "NOT_RUN"}
        report["REGRESSION_18_OF_18"] = "NOT_RUN"
    else:
        report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"] = _p330()
        churchill = _churchill_bench_002()
        exits["CHURCHILL_EXIT_CODE"] = churchill.get("script_exit_code")
        report["CHURCHILL_ACTUAL_BENCH_002_RESULTS"] = churchill
        calc = _independent_calc_books()
        exits["INDEPENDENT_REFERENCE_EXIT_CODE"] = calc.get("script_exit_code")
        report["INDEPENDENT_REFERENCE_EXECUTION"] = calc
        report["INDEPENDENT_REFERENCE_COMPLETE_COUNT"] = calc.get(
            "INDEPENDENT_REFERENCE_COMPLETE_COUNT", 0
        )
        report["AMENDED_INDEPENDENT_REFERENCE_COMPLETE_COUNT"] = calc.get(
            "AMENDED_INDEPENDENT_REFERENCE_COMPLETE_COUNT", 0
        )
        report["INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES"] = calc.get(
            "INDEPENDENT_CALCULATION_BOOK_PATHS_AND_HASHES", []
        )
        iec = _iec_production_matrices()
        exits["IEC_PRODUCTION_EXIT_CODE"] = iec.get("script_exit_code")
        g06_live = iec.get("G06_ACTUAL_SOLVE_RESULTS") or {}
        exits["G06_EXIT_CODE"] = g06_live.get("script_exit_code")
        report["A3_A4_ACTUAL_COMPARISON_MATRIX"] = iec.get("A3_A4_ACTUAL_COMPARISON_MATRIX")
        report["IEC_PRODUCTION_SCRIPT_EXIT_CODE"] = iec.get("script_exit_code")
        report["G06_ACTUAL_SOLVE_RESULTS"] = g06_live
        cross_entry = _cross_entry_18()
        exits["CROSS_ENTRY_EXIT_CODE"] = cross_entry.get("exit_code")
        report["REGRESSION_18_OF_18"] = cross_entry.get("REGRESSION_18_OF_18") is True
        report["P330_THREE_ENTRY_JOINT"] = cross_entry.get("P330_THREE_ENTRY_JOINT") or {}
        report["CROSS_ENTRY_EXECUTION"] = cross_entry
        p1 = _run(
            [sys.executable, str(EVIDENCE / "scripts/v09_engineering_regression_v08_vs_v09.py")],
            timeout=3600,
        )
        p1_path = _current_output("V09-02-engineering-regression-v08-vs-v09-r1.json")
        exits["REGRESSION_EXIT_CODE"] = p1.returncode
        p1_payload = json.loads(p1_path.read_text(encoding="utf-8")) if p1_path.is_file() else {}
        p1_errors = []
        for case_name in ("P1_250kW", "P2", "P3"):
            engines = (p1_payload.get("cases") or {}).get(case_name) or {}
            for engine, summary in engines.items():
                if (
                    not isinstance(summary, dict)
                    or summary.get("error")
                    or int(summary.get("candidate_count") or 0) < 1
                ):
                    p1_errors.append(f"{case_name}:{engine}:NO_CANDIDATE_RESULT")
        n2 = (p1_payload.get("cases") or {}).get("N2_infeasible") or {}
        for engine, summary in n2.items():
            if (
                not isinstance(summary, dict)
                or summary.get("message") != "discrete space empty after envelope filtering"
            ):
                p1_errors.append(f"N2_infeasible:{engine}:UNEXPECTED_OUTCOME")
        matrix_path = _current_output("V09-02-cross-entry-acceptance-matrix-r1.json")
        matrix = (
            json.loads(matrix_path.read_text(encoding="utf-8")) if matrix_path.is_file() else {}
        )
        slots = matrix.get("rows_by_slot") or {}
        for entry in ("I1_CLI", "I2_SYNC_API", "I3_STREAM_API"):
            n1 = ((slots.get("N1") or {}).get(entry) or {}).get("engineering_feasibility_class")
            n2_class = ((slots.get("N2") or {}).get(entry) or {}).get(
                "engineering_feasibility_class"
            )
            if n1 != "THERMODYNAMICALLY_INFEASIBLE":
                p1_errors.append(f"N1:{entry}:{n1}")
            if n2_class != "NO_FEASIBLE_OFFICIAL_CANDIDATE":
                p1_errors.append(f"N2:{entry}:{n2_class}")
        report["P1_P3_N1_N2_REGRESSION"] = {
            "script_exit_code": p1.returncode,
            "output_present": p1_path.is_file(),
            "errors": p1_errors,
            "N2_INFEASIBLE_RECORD": "discrete space empty after envelope filtering",
            "status": "PASS"
            if p1.returncode == 0 and p1_path.is_file() and not p1_errors
            else "FAIL",
        }

    report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"] = report.get(
        "P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS", {}
    )
    if not skip_slow:
        report["P330_ACTUAL_JOINT_QUALIFIED_COUNT"] = (
            report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"].get(
                "P330_ACTUAL_JOINT_QUALIFIED_COUNT"
            )
            if isinstance(report["P330_CANDIDATE_GEOMETRY_AND_JOINT_RESULTS"], dict)
            else 0
        )

    if _TASK174_LOCATOR is not None:
        report["TASK174_CLASSIFICATION"] = _TASK174_LOCATOR()
    else:
        report["TASK174_CLASSIFICATION"] = _classify_live_task174()
    report["GENERATOR_EXITS"] = exits
    report["REMAINING_BLOCKERS"] = ["PENDING_LIVE_REEVALUATION"]
    report["CONSOLIDATED_APPROVAL_PROPOSAL"] = {
        "paths": [
            "docs/tasks/evidence/V09-02-p330-structural-design-r1.json",
            "docs/tasks/evidence/V09-02-p330-unauthorized-discrete-supplement-proposal-r1.json",
            "docs/tasks/evidence/V09-02-bench-002-churchill-actual-results-r1.json",
            "docs/tasks/evidence/V09-02-independent-reference-execution-r1.json",
        ],
        "status": "PENDING_OWNER_REVIEW",
        "all_authorizations_false": True,
    }
    identity = _ci_identity(head)
    report.update(identity)
    report["HEAD_SHA"] = head
    report["CI_CHECKOUT_SHA"] = identity["CI_CHECKOUT_SHA"]
    report["CI_CHECKOUT_IS_MERGE_PREVIEW"] = identity["CI_CHECKOUT_IS_MERGE_PREVIEW"]
    from v09_02_acceptance_integrity import scope_digest

    report["SOURCE_SCOPE_DIGEST"] = scope_digest(REPO)
    report["CI_STATUS"] = (
        "GITHUB_ACTIONS" if os.environ.get("GITHUB_ACTIONS") == "true" else "LOCAL_EVIDENCE_GATE"
    )
    report["CI_SKIPPED_JOBS_AND_REASONS"] = (
        []
        if os.environ.get("GITHUB_ACTIONS") == "true"
        else [{"job": "github-actions", "reason": "LOCAL_RUN"}]
    )
    report["TECHNICAL_EXECUTION_COMPLETE"] = not skip_slow
    report["EXECUTION_COMPLETE"] = not skip_slow
    report["NEW_EXECUTION"] = True
    pkg_proc = _run(
        [
            sys.executable,
            str(EVIDENCE / "scripts/v09_02_consolidated_engineering_approval_package.py"),
        ],
        timeout=120,
    )
    exits["APPROVAL_PACKAGE_EXIT_CODE"] = pkg_proc.returncode
    report["GENERATOR_EXITS"] = exits
    pkg_out = (
        Path(os.environ["HX_EVIDENCE_OUTPUT_DIR"])
        / "V09-02-consolidated-engineering-approval-package-r1.json"
    )
    report["CONSOLIDATED_ENGINEERING_APPROVAL_PACKAGE"] = (
        str(pkg_out) if pkg_out.is_file() else None
    )
    report["consolidated_package_script_exit_code"] = pkg_proc.returncode
    passed, blockers, live_details = reevaluate_live_gate(report, skip_slow=skip_slow)
    report["LIVE_GATE_DETAILS"] = {
        key: live_details.get(key)
        for key in (
            "A3_PASS",
            "A4_PASS",
            "G06_PASS",
            "EVIDENCE_BINDING",
            "ENGINEERING_STATUS",
            "TASK174",
        )
    }
    report["REMAINING_BLOCKERS"] = blockers
    report["TECHNICAL_EVIDENCE_GATE_PASS"] = passed
    report["EVIDENCE_GATE_PASS"] = passed
    report["TECHNICAL_WORK_COMPLETE_PENDING_APPROVAL"] = not skip_slow and passed
    report["LONG_TASK_CONTINUES"] = (not passed) or skip_slow
    approval_gate = False
    package: dict = {}
    approval_eval = _evaluate_approval_gate(report)
    approval_gate = approval_eval["ENGINEERING_APPROVAL_GATE_PASS"] is True
    package = approval_eval.get("package") or {}
    report["APPROVAL_EVALUATION"] = {
        key: approval_eval.get(key)
        for key in (
            "BLOCKER_CODE",
            "OBTAINED_AUTHORIZATIONS",
            "DECLARED_AUTHORIZATIONS",
            "VERIFIED_AUTHORIZATIONS",
            "MISSING_AUTHORIZATIONS",
            "APPROVAL_SCOPE",
        )
    }
    report["ENGINEERING_APPROVAL_GATE_PASS"] = approval_gate
    report["FINAL_ACCEPTANCE_GATE_PASS"] = bool(
        report["TECHNICAL_EVIDENCE_GATE_PASS"] and approval_gate
    )
    report["NUMERICAL_COMPARISON_PASS"] = (
        live_details.get("A3_PASS") is True and live_details.get("A4_PASS") is True
    )
    report["A3_INDEPENDENT_RECOMPUTATION_PASS"] = live_details.get("A3_PASS") is True
    report["A4_INDEPENDENT_RECOMPUTATION_PASS"] = live_details.get("A4_PASS") is True
    report["G06_INDEPENDENT_GATE_PASS"] = live_details.get("G06_PASS") is True
    report["R0_EXIT_CODE_ENFORCED"] = exits.get("R0_EXIT_CODE") == 0
    report["CROSS_ENTRY_EXACT_18_VERIFIED"] = (live_details.get("CROSS_ENTRY") or {}).get(
        "PASS"
    ) is True
    report["REGRESSION_18_OF_18"] = report["CROSS_ENTRY_EXACT_18_VERIFIED"]
    report["A1_A2_ACTUAL_HASH_VERIFIED"] = (live_details.get("A1_A2") or {}).get(
        "A1_A2_FROZEN_EVIDENCE_UNCHANGED"
    ) is True
    binding_complete = (live_details.get("EVIDENCE_BINDING") or {}).get("COMPLETE") is True
    package_digest = None
    package_path = Path(str(report.get("OUTPUT_DIR"))) / (
        "V09-02-consolidated-engineering-approval-package-r1.json"
    )
    if package_path.is_file():
        try:
            package_payload = json.loads(package_path.read_text(encoding="utf-8"))
            if isinstance(package_payload, dict):
                binding_payload = package_payload.get("EVIDENCE_BINDING")
                package_digest = (
                    binding_payload.get("APPROVED_EVIDENCE_DIGEST")
                    if isinstance(binding_payload, dict)
                    else None
                )
            else:
                package_digest = None
        except (OSError, json.JSONDecodeError, AttributeError):
            package_digest = None
    live_digest = (live_details.get("EVIDENCE_BINDING") or {}).get("APPROVED_EVIDENCE_DIGEST")
    digest_match = package_digest is not None and package_digest == live_digest
    report["RUNTIME_EVIDENCE_FILES_COMPLETE"] = binding_complete
    report["APPROVAL_PACKAGE_DIGEST_MATCH"] = digest_match
    report["APPROVAL_EVIDENCE_BINDING_COMPLETE"] = binding_complete and digest_match
    churchill = report.get("CHURCHILL_ACTUAL_BENCH_002_RESULTS") or {}
    full_path = churchill.get("full_path_device_tube_hydraulics") or {}
    classification = report.get("TASK174_CLASSIFICATION") or {}
    limitations = []
    if churchill.get("formal_task027_transitional_policy") == "BLOCKED":
        limitations.append("TASK027_TRANSITIONAL_POLICY=BLOCKED")
    if full_path.get("task029_success") is False:
        limitations.append("TASK029_FORMAL_SUCCESS=false")
    if classification.get("KNOWN_CAPABILITY_LIMITATION") is True:
        limitations.append("TASK174_UNSUPPORTED_TOPOLOGY_CONFIGURATION")
    report["KNOWN_CAPABILITY_LIMITATIONS"] = limitations
    report["TECHNICAL_BLOCKERS"] = list(report.get("REMAINING_BLOCKERS") or [])
    report["ENGINEERING_APPROVAL_BLOCKERS"] = (
        [] if approval_gate else [approval_eval.get("BLOCKER_CODE") or "APPROVAL_RECORD_MISSING"]
    )
    report["RELEASE_BLOCKERS"] = [
        "READY_AUTHORIZED=false",
        "MERGE_AUTHORIZED=false",
        "RELEASE_AUTHORIZED=false",
        "V09_03_AUTHORIZED=false",
        "THRESHOLD_FREEZE_AUTHORIZED=false",
    ]
    _finalize_approval_package(report)
    return report


def _disk_package_view(disk: object) -> dict:
    if not isinstance(disk, dict):
        return {"PACKAGE_NOT_OBJECT": True}
    items = disk.get("approval_items") if isinstance(disk.get("approval_items"), dict) else {}
    return {
        "TASK_ID": disk.get("TASK_ID"),
        "HEAD_SHA": disk.get("HEAD_SHA"),
        "REVIEWED_SOURCE_COMMIT": disk.get("REVIEWED_SOURCE_COMMIT"),
        "EXECUTION_COMMIT": disk.get("EXECUTION_COMMIT"),
        "CI_ACTUAL_CHECKOUT_SHA": disk.get("CI_ACTUAL_CHECKOUT_SHA"),
        "EXECUTION_ID": disk.get("EXECUTION_ID"),
        "APPROVAL_SCOPE": disk.get("APPROVAL_SCOPE"),
        "EVIDENCE_BINDING": disk.get("EVIDENCE_BINDING"),
        "PACKAGE_STATUS": disk.get("PACKAGE_STATUS"),
        "status": disk.get("status"),
        "TECHNICAL_ACCEPTANCE_PASS": disk.get("TECHNICAL_ACCEPTANCE_PASS"),
        "TECHNICAL_EXECUTION_COMPLETE": disk.get("TECHNICAL_EXECUTION_COMPLETE"),
        "FORMAL_APPROVAL": disk.get("FORMAL_APPROVAL"),
        "FINAL_ACCEPTANCE_RECORDED": disk.get("FINAL_ACCEPTANCE_RECORDED"),
        "ENGINEERING_APPROVAL_REQUIRED": disk.get("ENGINEERING_APPROVAL_REQUIRED"),
        "ENGINEERING_DECISION_RECORDED": disk.get("ENGINEERING_DECISION_RECORDED"),
        "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED": disk.get(
            "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED"
        ),
        "authorization_flags_all_false": disk.get("authorization_flags_all_false"),
        "APPROVAL_BLOCKER": disk.get("APPROVAL_BLOCKER"),
        "P330_DISCRETE_PRODUCTION_APPROVAL": (
            items.get("A_P330_discrete_space_and_candidates") or {}
        ).get("P330_DISCRETE_PRODUCTION_APPROVAL"),
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": (
            items.get("B_churchill_transitional_model") or {}
        ).get("TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED"),
        "E_PRODUCTION_AUTHORIZED": (items.get("E_multipass_return_loss") or {}).get(
            "production_authorized"
        ),
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL": (
            items.get("C_independent_reference_geometry_amendment") or {}
        ).get("REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL"),
        "IEC_FINAL_ADMISSION_AUTHORIZED": (
            items.get("D_iec_admission_and_a3_a4_thresholds") or {}
        ).get("IEC_FINAL_ADMISSION_AUTHORIZED"),
        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED": (
            items.get("D_iec_admission_and_a3_a4_thresholds") or {}
        ).get("A3_A4_THRESHOLD_FREEZE_AUTHORIZED"),
        "OBTAINED_AUTHORIZATIONS": disk.get("OBTAINED_AUTHORIZATIONS"),
        "MISSING_AUTHORIZATIONS": disk.get("MISSING_AUTHORIZATIONS"),
        "REMAINING_BLOCKERS": disk.get("REMAINING_BLOCKERS"),
        "READY_AUTHORIZED": disk.get("READY_AUTHORIZED"),
        "MERGE_AUTHORIZED": disk.get("MERGE_AUTHORIZED"),
        "RELEASE_AUTHORIZED": disk.get("RELEASE_AUTHORIZED"),
        "V09_03_AUTHORIZED": disk.get("V09_03_AUTHORIZED"),
        "TAG_AUTHORIZED": disk.get("TAG_AUTHORIZED"),
        "PR_HEAD_SHA": disk.get("PR_HEAD_SHA"),
        "MERGE_REF_COMMIT": disk.get("MERGE_REF_COMMIT"),
        "EXECUTION_COMPLETE": disk.get("EXECUTION_COMPLETE"),
    }


def _expected_disk_package(
    report: dict, package: dict, *, technical: bool, final: bool, obtained: list
) -> dict:
    return {
        "TASK_ID": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "HEAD_SHA": report.get("REVIEWED_SOURCE_COMMIT"),
        "REVIEWED_SOURCE_COMMIT": report.get("REVIEWED_SOURCE_COMMIT"),
        "EXECUTION_COMMIT": report.get("EXECUTION_COMMIT"),
        "CI_ACTUAL_CHECKOUT_SHA": report.get("CI_CHECKOUT_SHA"),
        "EXECUTION_ID": report.get("EXECUTION_ID"),
        "APPROVAL_SCOPE": package.get("APPROVAL_SCOPE"),
        "EVIDENCE_BINDING": package.get("EVIDENCE_BINDING"),
        "PACKAGE_STATUS": "FINAL",
        "status": (
            "FINAL_ACCEPTANCE_RECORDED"
            if final
            else ("TECHNICAL_ACCEPTANCE_PASS" if technical else "TECHNICAL_ACCEPTANCE_INCOMPLETE")
        ),
        "TECHNICAL_ACCEPTANCE_PASS": technical,
        "TECHNICAL_EXECUTION_COMPLETE": True,
        "FORMAL_APPROVAL": final,
        "FINAL_ACCEPTANCE_RECORDED": final,
        "ENGINEERING_APPROVAL_REQUIRED": not final,
        "ENGINEERING_DECISION_RECORDED": final,
        "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED": final,
        "authorization_flags_all_false": not final,
        "APPROVAL_BLOCKER": package.get("APPROVAL_BLOCKER"),
        "P330_DISCRETE_PRODUCTION_APPROVAL": False,
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": False,
        "E_PRODUCTION_AUTHORIZED": False,
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL": final,
        "IEC_FINAL_ADMISSION_AUTHORIZED": final,
        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED": final,
        "OBTAINED_AUTHORIZATIONS": obtained,
        "MISSING_AUTHORIZATIONS": package.get("MISSING_AUTHORIZATIONS"),
        "REMAINING_BLOCKERS": package.get("REMAINING_BLOCKERS"),
        "READY_AUTHORIZED": False,
        "MERGE_AUTHORIZED": False,
        "RELEASE_AUTHORIZED": False,
        "V09_03_AUTHORIZED": False,
    }


def _disk_package_matches(observed: dict, expected: dict) -> bool:
    bool_fields = {
        "TECHNICAL_ACCEPTANCE_PASS",
        "TECHNICAL_EXECUTION_COMPLETE",
        "FORMAL_APPROVAL",
        "FINAL_ACCEPTANCE_RECORDED",
        "ENGINEERING_APPROVAL_REQUIRED",
        "ENGINEERING_DECISION_RECORDED",
        "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
        "authorization_flags_all_false",
        "P330_DISCRETE_PRODUCTION_APPROVAL",
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED",
        "E_PRODUCTION_AUTHORIZED",
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
        "IEC_FINAL_ADMISSION_AUTHORIZED",
        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
        "READY_AUTHORIZED",
        "MERGE_AUTHORIZED",
        "RELEASE_AUTHORIZED",
        "V09_03_AUTHORIZED",
    }
    for key, value in expected.items():
        actual = observed.get(key)
        if key in bool_fields:
            if type(actual) is not bool or actual is not value:
                return False
        elif actual != value:
            return False
    return True


def _rejected_disk_package(report: dict, package: dict) -> dict:
    rejected = dict(package)
    rejected["TASK_ID"] = "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE"
    rejected["HEAD_SHA"] = report.get("REVIEWED_SOURCE_COMMIT")
    rejected["REVIEWED_SOURCE_COMMIT"] = report.get("REVIEWED_SOURCE_COMMIT")
    rejected["EXECUTION_COMMIT"] = report.get("EXECUTION_COMMIT")
    rejected["CI_ACTUAL_CHECKOUT_SHA"] = report.get("CI_CHECKOUT_SHA")
    rejected["EXECUTION_ID"] = report.get("EXECUTION_ID")
    rejected["PACKAGE_STATUS"] = "REJECTED"
    rejected["status"] = "DISK_APPROVAL_PACKAGE_MISMATCH"
    rejected["FORMAL_APPROVAL"] = False
    rejected["FINAL_ACCEPTANCE_RECORDED"] = False
    rejected["ENGINEERING_APPROVAL_REQUIRED"] = True
    rejected["ENGINEERING_DECISION_RECORDED"] = False
    rejected["ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED"] = False
    rejected["READY_AUTHORIZED"] = False
    rejected["MERGE_AUTHORIZED"] = False
    rejected["RELEASE_AUTHORIZED"] = False
    rejected["V09_03_AUTHORIZED"] = False
    rejected["OBTAINED_AUTHORIZATIONS"] = []
    rejected["authorization_flags_all_false"] = True
    rejected["MISSING_AUTHORIZATIONS"] = [
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
        "IEC_FINAL_ADMISSION_AUTHORIZED",
        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
        "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
    ]
    rejected["REMAINING_BLOCKERS"] = ["DISK_APPROVAL_PACKAGE_MISMATCH"]
    rejected["APPROVAL_BLOCKER"] = "DISK_APPROVAL_PACKAGE_MISMATCH"
    items = rejected.setdefault("approval_items", {})
    items.setdefault("A_P330_discrete_space_and_candidates", {})[
        "P330_DISCRETE_PRODUCTION_APPROVAL"
    ] = False
    items.setdefault("B_churchill_transitional_model", {})[
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED"
    ] = False
    items.setdefault("E_multipass_return_loss", {})["production_authorized"] = False
    items.setdefault("C_independent_reference_geometry_amendment", {})[
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL"
    ] = False
    items.setdefault("D_iec_admission_and_a3_a4_thresholds", {})[
        "IEC_FINAL_ADMISSION_AUTHORIZED"
    ] = False
    items.setdefault("D_iec_admission_and_a3_a4_thresholds", {})[
        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED"
    ] = False
    return rejected


def _atomic_write_text(path: Path, text: str) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    written = temporary.read_text(encoding="utf-8")
    if written != text:
        raise OSError("STAGED_WRITE_MISMATCH")
    temporary.replace(path)


def _current_batch_package(path: Path, execution_id: str) -> bool:
    if not path.is_file():
        return False
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return True
    if not isinstance(payload, dict):
        return True
    recorded = payload.get("EXECUTION_ID")
    return recorded in (None, execution_id)


def close_current_batch_grants(
    output_dir: Path, execution_id: str, report: dict | None = None
) -> None:
    """Remove or reject this batch's approval file. Leave a previous legal batch untouched."""
    package_path = output_dir / "V09-02-consolidated-engineering-approval-package-r1.json"
    if not package_path.is_file():
        return
    if not _current_batch_package(package_path, execution_id):
        return
    rejected = {
        "TASK_ID": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "EXECUTION_ID": execution_id,
        "PACKAGE_STATUS": "REJECTED",
        "status": "DISK_APPROVAL_PACKAGE_MISMATCH",
        "FORMAL_APPROVAL": False,
        "FINAL_ACCEPTANCE_RECORDED": False,
        "ENGINEERING_APPROVAL_REQUIRED": True,
        "ENGINEERING_DECISION_RECORDED": False,
        "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED": False,
        "READY_AUTHORIZED": False,
        "MERGE_AUTHORIZED": False,
        "RELEASE_AUTHORIZED": False,
        "V09_03_AUTHORIZED": False,
        "TAG_AUTHORIZED": False,
        "authorization_flags_all_false": True,
        "OBTAINED_AUTHORIZATIONS": [],
        "MISSING_AUTHORIZATIONS": [
            "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
            "IEC_FINAL_ADMISSION_AUTHORIZED",
            "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
            "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
        ],
        "REMAINING_BLOCKERS": ["DISK_APPROVAL_PACKAGE_MISMATCH"],
        "APPROVAL_BLOCKER": "DISK_APPROVAL_PACKAGE_MISMATCH",
        "EXECUTION_COMPLETE": True,
        "TECHNICAL_EXECUTION_COMPLETE": True,
    }
    if report:
        rejected["HEAD_SHA"] = report.get("REVIEWED_SOURCE_COMMIT")
        rejected["REVIEWED_SOURCE_COMMIT"] = report.get("REVIEWED_SOURCE_COMMIT")
        rejected["EXECUTION_COMMIT"] = report.get("EXECUTION_COMMIT")
        rejected["CI_ACTUAL_CHECKOUT_SHA"] = report.get("CI_CHECKOUT_SHA")
        rejected["PR_HEAD_SHA"] = report.get("PR_HEAD_SHA")
        rejected["MERGE_REF_COMMIT"] = (
            report.get("CI_CHECKOUT_SHA") if report.get("CI_CHECKOUT_IS_MERGE_PREVIEW") else None
        )
    try:
        _atomic_write_text(package_path, json.dumps(rejected, indent=2, sort_keys=True) + "\n")
    except OSError:
        with contextlib.suppress(OSError):
            package_path.unlink()


def _publish_package(path: Path, package: dict) -> None:
    _atomic_write_text(path, json.dumps(package, indent=2, sort_keys=True) + "\n")


def _live_binding(report: dict) -> dict:
    from v09_02_acceptance_integrity import bind_engineering_evidence

    return bind_engineering_evidence(
        repo=REPO,
        output_dir=Path(str(report.get("OUTPUT_DIR"))),
        execution_id=str(report.get("EXECUTION_ID") or ""),
    )


def _sync_approval_evaluation(report: dict, package: dict) -> None:
    evaluation = dict(report.get("APPROVAL_EVALUATION") or {})
    final = report.get("FINAL_ACCEPTANCE_GATE_PASS") is True
    evaluation["OBTAINED_AUTHORIZATIONS"] = (
        list(package.get("OBTAINED_AUTHORIZATIONS") or []) if final else []
    )
    evaluation["VERIFIED_AUTHORIZATIONS"] = list(evaluation["OBTAINED_AUTHORIZATIONS"])
    evaluation["MISSING_AUTHORIZATIONS"] = list(package.get("MISSING_AUTHORIZATIONS") or [])
    if report.get("ENGINEERING_APPROVAL_GATE_PASS") is not True:
        evaluation["BLOCKER_CODE"] = (
            report.get("ENGINEERING_APPROVAL_BLOCKERS") or [evaluation.get("BLOCKER_CODE")]
        )[0]
    evaluation["DECLARED_AUTHORIZATIONS"] = list(evaluation.get("DECLARED_AUTHORIZATIONS") or [])
    report["APPROVAL_EVALUATION"] = evaluation
    report["APPROVAL_STATE"] = package.get("status")
    report["EXECUTION_COMPLETE"] = package.get("EXECUTION_COMPLETE")
    report["DISK_APPROVAL_PACKAGE"] = _disk_package_view(package)


def _apply_published_fields(package: dict, expected: dict) -> dict:
    published = dict(package) if isinstance(package, dict) else {}
    for key, value in expected.items():
        if key == "approval_items":
            items = dict(published.get("approval_items") or {})
            for group, fields in value.items():
                node = dict(items.get(group) or {})
                node.update(fields)
                items[group] = node
            published["approval_items"] = items
        else:
            published[key] = value
    published["TAG_AUTHORIZED"] = False
    return published


def _finalize_approval_package(report: dict) -> None:
    """Publish one trusted approval state, then read it back against that state."""
    from v09_02_approval_state import expected_published_package, validate_package

    package_path = Path(str(report.get("OUTPUT_DIR"))) / (
        "V09-02-consolidated-engineering-approval-package-r1.json"
    )
    if not package_path.is_file():
        return
    package, package_blocker = load_json_package(package_path)
    if package is None:
        package = {}
        report["DISK_APPROVAL_PACKAGE_READ_FAILED"] = package_blocker is not None
    technical = report.get("TECHNICAL_EVIDENCE_GATE_PASS") is True
    approval_pass = report.get("ENGINEERING_APPROVAL_GATE_PASS") is True
    final = technical and approval_pass
    binding = _live_binding(report)
    blockers = list(report.get("REMAINING_BLOCKERS") or []) + list(
        report.get("ENGINEERING_APPROVAL_BLOCKERS") or []
    )
    expected = expected_published_package(
        report=report,
        approval=report.get("APPROVAL_EVALUATION") or {},
        binding=binding,
        technical=technical,
        final=final,
        rejected=False,
        blockers=blockers if not final else [],
    )
    published = _apply_published_fields(package, expected)
    _publish_package(package_path, published)
    if _DISK_READBACK_HOOK is not None:
        _DISK_READBACK_HOOK(package_path)
    disk, read_blocker = load_json_package(package_path)
    if disk is None:
        report["DISK_APPROVAL_PACKAGE_READ_FAILED"] = True
        disk = {}
    mismatches = validate_package(disk, expected)
    report["DISK_APPROVAL_PACKAGE"] = _disk_package_view(disk)
    if read_blocker is not None or mismatches:
        report["FINAL_ACCEPTANCE_GATE_PASS"] = False
        report["ENGINEERING_APPROVAL_GATE_PASS"] = False
        report["DISK_APPROVAL_PACKAGE_MISMATCH_REJECTED"] = True
        blockers = list(report.get("ENGINEERING_APPROVAL_BLOCKERS") or [])
        blockers.append("DISK_APPROVAL_PACKAGE_MISMATCH")
        report["ENGINEERING_APPROVAL_BLOCKERS"] = blockers
        report["DISK_APPROVAL_PACKAGE_MISMATCH"] = {
            "expected": expected,
            "observed": _disk_package_view(disk),
            "mismatches": mismatches,
        }
        rejected_expected = expected_published_package(
            report=report,
            approval=report.get("APPROVAL_EVALUATION") or {},
            binding=binding,
            technical=technical,
            final=False,
            rejected=True,
            blockers=["DISK_APPROVAL_PACKAGE_MISMATCH"],
        )
        rejected = _apply_published_fields(published, rejected_expected)
        # Close grants before any fault archive. Archive failure must not keep a grant.
        close_current_batch_grants(
            package_path.parent, str(report.get("EXECUTION_ID") or ""), report
        )
        try:
            _publish_package(package_path, rejected)
        except OSError:
            close_current_batch_grants(
                package_path.parent, str(report.get("EXECUTION_ID") or ""), report
            )
        fault_path = package_path.with_name(
            "V09-02-consolidated-engineering-approval-package-r1.fault.json"
        )
        try:
            fault_path.write_text(
                json.dumps(disk, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
        except OSError:
            report["FAULT_ARCHIVE_FAILED"] = True
        published_disk, _published_blocker = load_json_package(package_path)
        if isinstance(published_disk, dict):
            report["DISK_APPROVAL_PACKAGE"] = _disk_package_view(published_disk)
            _sync_approval_evaluation(report, published_disk)
        else:
            _sync_approval_evaluation(report, rejected)
        return
    _sync_approval_evaluation(report, disk)


def _evaluate_approval_gate(report: dict) -> dict:
    from v09_02_acceptance_integrity import (
        approval_receipt_path,
        bind_engineering_evidence,
        load_receipt,
        scope_digest,
        sha256_file,
        verify_approval_receipt,
    )

    output_dir = Path(str(report.get("OUTPUT_DIR")))
    package_path = output_dir / "V09-02-consolidated-engineering-approval-package-r1.json"
    package, package_blocker = load_json_package(package_path)
    receipt = load_receipt(approval_receipt_path(REPO))
    if isinstance(receipt, dict) and receipt.get("_unreadable"):
        return {
            "ENGINEERING_APPROVAL_GATE_PASS": False,
            "BLOCKER_CODE": "APPROVAL_RECORD_UNREADABLE",
            "package": package or {},
        }
    binding = bind_engineering_evidence(
        repo=REPO,
        output_dir=output_dir,
        execution_id=str(report.get("EXECUTION_ID") or ""),
    )
    threshold = (
        REPO / "docs/tasks/evidence/candidate/V09-02-accuracy-threshold-register-candidate-r1.json"
    )
    reference = REPO / "docs/tasks/evidence/V09-02-iec-review-and-sha256-manifest-r4.json"
    approval = verify_approval_receipt(
        receipt,
        task_id="V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        commit_sha=str(report.get("REVIEWED_SOURCE_COMMIT") or report.get("HEAD_SHA") or ""),
        scope_digest_value=scope_digest(REPO),
        threshold_digest=sha256_file(threshold) or "",
        reference_digest=sha256_file(reference) or "",
        evidence_digest=binding["APPROVED_EVIDENCE_DIGEST"],
    )
    package_digest = (
        None
        if not package
        else (package.get("EVIDENCE_BINDING") or {}).get("APPROVED_EVIDENCE_DIGEST")
    )
    package_conflict = None
    if package_blocker is None and package:
        if package.get("HEAD_SHA") != str(report.get("REVIEWED_SOURCE_COMMIT") or ""):
            package_conflict = "APPROVAL_PACKAGE_HEAD_MISMATCH"
        elif package.get("REVIEWED_SOURCE_COMMIT") != str(
            report.get("REVIEWED_SOURCE_COMMIT") or ""
        ):
            package_conflict = "APPROVAL_PACKAGE_REVIEWED_COMMIT_MISMATCH"
        elif package.get("CI_ACTUAL_CHECKOUT_SHA") != str(report.get("CI_CHECKOUT_SHA") or ""):
            package_conflict = "APPROVAL_PACKAGE_CHECKOUT_MISMATCH"
        elif package.get("PR_HEAD_SHA") != report.get("PR_HEAD_SHA"):
            package_conflict = "APPROVAL_PACKAGE_PR_HEAD_MISMATCH"
        elif package.get("MERGE_REF_COMMIT") != (
            report.get("CI_CHECKOUT_SHA") if report.get("CI_CHECKOUT_IS_MERGE_PREVIEW") else None
        ):
            package_conflict = "APPROVAL_PACKAGE_MERGE_REF_MISMATCH"
        elif package.get("TASK_ID") != "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE":
            package_conflict = "APPROVAL_PACKAGE_TASK_MISMATCH"
        elif package_digest != binding["APPROVED_EVIDENCE_DIGEST"]:
            package_conflict = "APPROVAL_EVIDENCE_DIGEST_MISMATCH"
        elif package.get("FORMAL_APPROVAL") is True and approval.get("FORMAL_APPROVAL") is not True:
            package_conflict = "APPROVAL_PACKAGE_CONFLICT"
        elif approval.get("FORMAL_APPROVAL") is True and package.get("APPROVAL_BLOCKER") not in (
            None,
            "",
        ):
            package_conflict = "APPROVAL_PACKAGE_REJECTED"
        elif package.get("EXECUTION_ID") != report.get("EXECUTION_ID"):
            package_conflict = "APPROVAL_PACKAGE_EXECUTION_MISMATCH"
        elif package.get("EXECUTION_COMMIT") != report.get("EXECUTION_COMMIT"):
            package_conflict = "APPROVAL_PACKAGE_EXECUTION_COMMIT_MISMATCH"
        elif approval.get("FORMAL_APPROVAL") is True and (
            package.get("TECHNICAL_ACCEPTANCE_PASS") is not True
            or package.get("ENGINEERING_DECISION_RECORDED") is not True
            or package.get("REMAINING_BLOCKERS") != []
            or package.get("MISSING_AUTHORIZATIONS") != []
            or package.get("MERGE_AUTHORIZED") is not False
            or package.get("READY_AUTHORIZED") is not False
            or package.get("RELEASE_AUTHORIZED") is not False
            or package.get("V09_03_AUTHORIZED") is not False
            or package.get("EXECUTION_COMPLETE") is not True
            or package.get("TECHNICAL_EXECUTION_COMPLETE") is not True
            or package.get("status") != "TECHNICAL_ACCEPTANCE_PASS"
            or (package.get("EVIDENCE_BINDING") or {}).get("missing") != []
            or (
                (package.get("approval_items") or {}).get("A_P330_discrete_space_and_candidates")
                or {}
            ).get("P330_DISCRETE_PRODUCTION_APPROVAL")
            is not False
            or (
                (package.get("approval_items") or {}).get("B_churchill_transitional_model") or {}
            ).get("TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED")
            is not False
            or package.get("PACKAGE_STATUS") != "PENDING_TECHNICAL_VERIFICATION"
            or package.get("authorization_flags_all_false") is not False
            or package.get("FINAL_ACCEPTANCE_RECORDED") is not False
            or ((package.get("approval_items") or {}).get("E_multipass_return_loss") or {}).get(
                "production_authorized"
            )
            is not False
        ):
            package_conflict = "APPROVAL_PACKAGE_REQUIRED_FIELD_MISMATCH"
        elif approval.get("FORMAL_APPROVAL") is True and package.get("APPROVAL_SCOPE") not in (
            None,
            ["engineering-final-acceptance"],
        ):
            package_conflict = "APPROVAL_PACKAGE_SCOPE_MISMATCH"
        elif approval.get("FORMAL_APPROVAL") is True and (
            package.get("ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED") is not True
            or package.get("APPROVAL_SCOPE") != ["engineering-final-acceptance"]
            or package.get("REVIEWED_SOURCE_COMMIT")
            != str(report.get("REVIEWED_SOURCE_COMMIT") or "")
            or (package.get("EVIDENCE_BINDING") or {}).get("COMPLETE") is not True
            or (package.get("EVIDENCE_BINDING") or {}).get("RUNTIME_EVIDENCE_DIGEST")
            != binding.get("RUNTIME_EVIDENCE_DIGEST")
            or (package.get("EVIDENCE_BINDING") or {}).get("SOURCE_AND_AUTHORITY_DIGEST")
            != binding.get("SOURCE_AND_AUTHORITY_DIGEST")
            or (package.get("EVIDENCE_BINDING") or {}).get("STABLE_NUMERICAL_PAYLOAD_DIGEST")
            != binding.get("STABLE_NUMERICAL_PAYLOAD_DIGEST")
            or package.get("OBTAINED_AUTHORIZATIONS")
            != [
                "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
                "IEC_FINAL_ADMISSION_AUTHORIZED",
                "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
                "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
            ]
        ):
            package_conflict = "APPROVAL_PACKAGE_REQUIRED_FIELD_MISMATCH"
        elif approval.get("FORMAL_APPROVAL") is True and (
            (
                (package.get("approval_items") or {}).get(
                    "C_independent_reference_geometry_amendment"
                )
                or {}
            ).get("REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL")
            is not True
            or (
                (package.get("approval_items") or {}).get("D_iec_admission_and_a3_a4_thresholds")
                or {}
            ).get("IEC_FINAL_ADMISSION_AUTHORIZED")
            is not True
            or (
                (package.get("approval_items") or {}).get("D_iec_admission_and_a3_a4_thresholds")
                or {}
            ).get("A3_A4_THRESHOLD_FREEZE_AUTHORIZED")
            is not True
        ):
            package_conflict = "APPROVAL_PACKAGE_NESTED_GRANT_MISMATCH"
        elif (
            approval.get("FORMAL_APPROVAL") is True
            and package.get("TECHNICAL_ACCEPTANCE_PASS") is False
        ):
            package_conflict = "APPROVAL_PACKAGE_TECHNICAL_MISMATCH"
        elif report.get("TECHNICAL_EVIDENCE_GATE_PASS") is not True and (
            package.get("FINAL_ACCEPTANCE_RECORDED") is True
            or package.get("TECHNICAL_ACCEPTANCE_PASS") is True
        ):
            package_conflict = "APPROVAL_PACKAGE_FINAL_WHILE_TECHNICAL_FAILED"
        else:
            nested = (package.get("approval_items") or {}).get(
                "D_iec_admission_and_a3_a4_thresholds"
            ) or {}
            if nested.get("A3_A4_THRESHOLD_FREEZE_AUTHORIZED") is False and approval.get(
                "FORMAL_APPROVAL"
            ):
                package_conflict = "APPROVAL_PACKAGE_NESTED_GRANT_MISMATCH"
    if package_blocker is None and isinstance(package, dict) and package:
        from v09_02_approval_state import expected_pending_package, validate_package

        pending_expected = expected_pending_package(
            report=report,
            approval=approval,
            binding=binding,
            technical=report.get("TECHNICAL_EVIDENCE_GATE_PASS") is True,
        )
        pending_mismatches = validate_package(package, pending_expected)
        if pending_mismatches and package_conflict is None:
            package_conflict = "APPROVAL_PACKAGE_STATE_MISMATCH"
            report["APPROVAL_PACKAGE_STATE_MISMATCHES"] = pending_mismatches
    formal = (
        package_blocker is None
        and package_conflict is None
        and approval.get("FORMAL_APPROVAL") is True
        and approval.get("FINAL_ACCEPTANCE_RECORDED") is True
        and package.get("APPROVAL_BLOCKER") in (None, "")
        and package.get("HEAD_SHA") == str(report.get("REVIEWED_SOURCE_COMMIT") or "")
        and package_digest == binding["APPROVED_EVIDENCE_DIGEST"]
        and binding["COMPLETE"] is True
    )
    blocker = None
    if not formal:
        blocker = (
            package_conflict
            or approval.get("BLOCKER_CODE")
            or package_blocker
            or "APPROVAL_RECORD_MISSING"
        )
    obtained = (
        approval.get("OBTAINED_AUTHORIZATIONS") or []
        if formal or approval.get("BLOCKER_CODE") is None
        else []
    )
    if approval.get("BLOCKER_CODE") is not None or package_conflict is not None:
        obtained = []
    return {
        "ENGINEERING_APPROVAL_GATE_PASS": formal,
        "BLOCKER_CODE": blocker,
        "OBTAINED_AUTHORIZATIONS": obtained,
        "DECLARED_AUTHORIZATIONS": approval.get("DECLARED_AUTHORIZATIONS") or [],
        "VERIFIED_AUTHORIZATIONS": obtained,
        "MISSING_AUTHORIZATIONS": list(
            approval.get("MISSING_AUTHORIZATIONS")
            or [
                "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
                "IEC_FINAL_ADMISSION_AUTHORIZED",
                "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
                "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
            ]
        ),
        "APPROVAL_SCOPE": approval.get("APPROVAL_SCOPE"),
        "package": package or {},
    }


def load_json_package(path: Path) -> tuple[dict | None, str | None]:
    from v09_02_acceptance_integrity import load_json_file

    return load_json_file(path)


def _classify_live_task174() -> dict:
    """Record the Task174 materialization exception without changing Task171 or Task174."""
    from v09_02_acceptance_integrity import classify_task174

    script = r"""
import traceback
from hexagent.properties.coolprop_provider import CoolPropProvider
from hexagent.exchangers.shell_tube.task173_integrated_sizing.candidate_materialization import materialize_candidate_task171
from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
from prototypes.v09_thermal_rating.v09_02_fixed_full_rating_v1 import _PINNED
from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import load_iec_fixed_geometry_spec
from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import execute_fixed_geometry_producers
iec_id = "IEC-BENCH-002"
provider = CoolPropProvider()
case_path = _PINNED[iec_id]
case = load_general_user_design_case_json(case_path.read_text(encoding="utf-8"))
pipeline = validate_and_build_solver_handoff(case, provider=provider)
spec = load_iec_fixed_geometry_spec(iec_id)
produced = execute_fixed_geometry_producers(iec_id, spec, normalized=pipeline.normalized, handoff=pipeline.handoff, provider=provider)
bundle = produced.producer.bundle
candidate = produced.structural.candidate
try:
    materialize_candidate_task171(
        candidate=candidate,
        configuration=bundle.task020_configuration,
        layout=bundle.task021_layout,
        bundle_geometry=bundle.task022_geometry,
        baffle_geometry=bundle.task024_geometry,
        task025_result=bundle.task025_result,
        task024_request=bundle.task024_request,
        task025_request=bundle.task025_request,
    )
    print("NO_EXCEPTION")
except Exception as exc:
    print(type(exc).__name__ + ":" + str(exc))
"""
    proc = _run([sys.executable, "-c", script], timeout=1200)
    message = (proc.stdout or "").strip().splitlines()[-1] if proc.stdout.strip() else None
    if proc.returncode != 0:
        return classify_task174(
            status="BLOCKED",
            blockers=["TASK174_LOCATOR_NONZERO"],
            exception_message=(proc.stderr or "")[-400:],
        )
    if message == "NO_EXCEPTION":
        return classify_task174(status="SUCCESS", blockers=[], exception_message=None)
    return classify_task174(
        status="BLOCKED",
        blockers=["TASK174_MATERIALIZATION:ValueError"]
        if message and message.startswith("ValueError:")
        else ["TASK174_LOCATOR"],
        exception_message=message,
    )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-slow", action="store_true", help="Skip CoolProp-heavy sections")
    parser.add_argument("--ci", action="store_true")
    args = parser.parse_args()
    output_dir = Path(os.environ.get("HX_EVIDENCE_OUTPUT_DIR") or "")
    execution_id = os.environ.get("HX_EVIDENCE_EXECUTION_ID") or ""
    report: dict = {}
    try:
        report = build_report(skip_slow=args.skip_slow)
        output_dir = Path(str(report.get("OUTPUT_DIR") or output_dir))
        execution_id = str(report.get("EXECUTION_ID") or execution_id)
        out = output_dir / "V09-02-actual-evidence-gate-r1.json"
        encoded = json.dumps(report, indent=2, sort_keys=True) + "\n"
        _atomic_write_text(out, encoded)
        ARTIFACT.mkdir(parents=True, exist_ok=True)
        (ARTIFACT / "V09-02-actual-evidence-gate-r1.json").write_text(
            out.read_text(encoding="utf-8"), encoding="utf-8"
        )
    except Exception as exc:
        if output_dir:
            close_current_batch_grants(output_dir, execution_id, report or None)
            report_path = output_dir / "V09-02-actual-evidence-gate-r1.json"
            if report_path.is_file():
                with contextlib.suppress(OSError):
                    report_path.unlink()
            staging = output_dir / "V09-02-actual-evidence-gate-r1.json.tmp"
            if staging.is_file():
                with contextlib.suppress(OSError):
                    staging.unlink()
        print(
            json.dumps(
                {
                    "EVIDENCE_GATE_PASS": False,
                    "BLOCKER_CODE": "EVIDENCE_GATE_IO_FAILURE",
                    "ERROR_TYPE": type(exc).__name__,
                    "ERROR": str(exc),
                }
            ),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(report, indent=2))
    if (
        report.get("DISK_APPROVAL_PACKAGE_MISMATCH_REJECTED") is True
        or report.get("DISK_APPROVAL_PACKAGE_READ_FAILED") is True
        or report.get("FAULT_ARCHIVE_FAILED") is True
    ):
        return 1
    if args.ci and not report.get("EVIDENCE_GATE_PASS"):
        # Artifact written; CI job fails closed when engineering blockers remain.
        return 1
    return 0 if report.get("EVIDENCE_GATE_PASS") else 1


if __name__ == "__main__":
    raise SystemExit(main())
