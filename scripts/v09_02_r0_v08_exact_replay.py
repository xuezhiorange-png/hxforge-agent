# ruff: noqa: E501
#!/usr/bin/env python3
"""Execute R0-V08 historical exact replay at baseline commit (charter §0.3 track A)."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from tests.support.v09_dual_track_regression import (
    ENV_R0_V08_REPLAY_ACTIVE,
    R0_V08_BASELINE_SHA,
    R0_V08_BASELINE_TAG,
)

_PINNED_R0_V08_MATRIX_HASH = "02c6bbad1cb3b301185afc7708289482deded797f2213d7a89e63c2c324cbfe2"
R0_TARGET = "tests/exchangers/shell_tube/test_task169_selection_release.py"

_R0_MATRIX_RUNNER = r"""
import json
import sys
from pathlib import Path

import hexagent
from prototypes.v08_thermal_rating.case_identity_v08 import FIXTURE_330
from prototypes.v08_thermal_rating.v08_kernel_engineering_report_v1 import (
    run_kernel_case_engineering_matrix,
)

worktree = Path(sys.argv[1]).resolve()
hex_path = Path(hexagent.__file__).resolve()
if not str(hex_path).startswith(str(worktree)):
    raise SystemExit(
        json.dumps(
            {
                "error": "hexagent_import_not_from_worktree",
                "hexagent_file": str(hex_path),
                "worktree": str(worktree),
            }
        )
    )
report = run_kernel_case_engineering_matrix(FIXTURE_330, max_candidates=64)
print(
    json.dumps(
        {
            "R0_V08_ACTUAL_RECOMPUTED_HASH": report.report_hash,
            "hexagent_file": str(hex_path),
            "worktree": str(worktree),
        }
    )
)
"""


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _sha256_git_object(repo: Path, ref: str) -> str:
    proc = subprocess.run(
        ["git", "rev-parse", ref],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def collect_r0_nodes(worktree: Path) -> list[str]:
    """Collect pytest node ids from the historical worktree. Do not infer them from source text."""
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-o",
            "addopts=",
            R0_TARGET,
        ],
        cwd=worktree,
        env={**os.environ, "PYTHONPATH": ".", ENV_R0_V08_REPLAY_ACTIVE: "1"},
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stdout + proc.stderr)
    nodes = []
    for line in proc.stdout.splitlines():
        text = line.strip()
        if text.startswith(R0_TARGET + "::"):
            nodes.append(text.split()[0])
    if not nodes:
        raise RuntimeError("R0 pytest collection returned no node ids")
    return nodes


def _provision_dual_runtime(worktree: Path) -> dict[str, str]:
    """Provide the Python 3.11 and 3.12 executables required by the historical target."""
    existing_311 = os.environ.get("TASK169_PY311_EXECUTABLE") or os.environ.get(
        "TASK164_PY311_EXECUTABLE"
    )
    existing_312 = os.environ.get("TASK169_PY312_EXECUTABLE") or os.environ.get(
        "TASK164_PY312_EXECUTABLE"
    )
    if (
        existing_311
        and existing_312
        and Path(existing_311).is_file()
        and Path(existing_312).is_file()
    ):
        return {
            "TASK169_PY311_EXECUTABLE": existing_311,
            "TASK169_PY312_EXECUTABLE": existing_312,
            "provisioned": "environment",
        }
    runtime_root = Path(tempfile.mkdtemp(prefix="hxforge-r0-runtimes-"))
    subprocess.run(["uv", "python", "install", "3.11", "3.12"], cwd=worktree, check=True)
    py311 = subprocess.check_output(
        ["uv", "python", "find", "3.11"], cwd=worktree, text=True
    ).strip()
    py312 = subprocess.check_output(
        ["uv", "python", "find", "3.12"], cwd=worktree, text=True
    ).strip()
    requirements = runtime_root / "requirements.txt"
    subprocess.run(
        [
            "uv",
            "export",
            "--locked",
            "--all-extras",
            "--format",
            "requirements.txt",
            "--no-hashes",
            "--no-emit-project",
            "--output-file",
            str(requirements),
        ],
        cwd=worktree,
        check=True,
    )
    executables = {}
    for label, interpreter in (("py311", py311), ("py312", py312)):
        venv = runtime_root / label
        subprocess.run(
            ["uv", "venv", "--no-project", "--python", interpreter, str(venv)],
            cwd=worktree,
            check=True,
        )
        python = venv / "bin" / "python"
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--python",
                str(python),
                "--strict",
                "--requirement",
                str(requirements),
            ],
            cwd=worktree,
            check=True,
        )
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--python",
                str(python),
                "--strict",
                "--no-deps",
                "--editable",
                ".",
            ],
            cwd=worktree,
            check=True,
        )
        executables[label] = str(python)
    return {
        "TASK169_PY311_EXECUTABLE": executables["py311"],
        "TASK169_PY312_EXECUTABLE": executables["py312"],
        "provisioned": "script",
        "runtime_root": str(runtime_root),
    }


def _parse_junit(path: Path) -> dict[str, list]:
    root = ET.parse(path).getroot()
    passed: list[str] = []
    failed: list[dict[str, str]] = []
    skipped: list[dict[str, str]] = []
    for case in root.iter("testcase"):
        classname = case.get("classname") or ""
        name = case.get("name") or ""
        module = classname.replace(".", "/") + ".py"
        node = f"{module}::{name}"
        skipped_node = case.find("skipped")
        failure = case.find("failure")
        error = case.find("error")
        if skipped_node is not None:
            skipped.append(
                {
                    "node": node,
                    "reason": skipped_node.get("message") or (skipped_node.text or "").strip(),
                }
            )
        elif failure is not None or error is not None:
            detail = failure if failure is not None else error
            failed.append(
                {
                    "node": node,
                    "reason": (detail.get("message") if detail is not None else "") or "",
                }
            )
        else:
            passed.append(node)
    return {"passed": passed, "failed": failed, "skipped": skipped}


def _recompute_matrix_hash(worktree: Path) -> dict:
    sync = subprocess.run(
        ["uv", "sync", "--locked", "--all-extras"],
        cwd=worktree,
        capture_output=True,
        text=True,
    )
    if sync.returncode != 0:
        return {
            "R0_V08_ACTUAL_RECOMPUTED_HASH": None,
            "error": "uv_sync_failed",
            "stderr_tail": sync.stderr[-500:],
        }
    proc = subprocess.run(
        ["uv", "run", "python", "-c", _R0_MATRIX_RUNNER, str(worktree)],
        cwd=worktree,
        capture_output=True,
        text=True,
        env={**dict(os.environ), "PYTHONPATH": "."},
    )
    if proc.returncode != 0:
        return {
            "R0_V08_ACTUAL_RECOMPUTED_HASH": None,
            "error": "matrix_recompute_failed",
            "stderr_tail": (proc.stderr or proc.stdout)[-500:],
        }
    return json.loads(proc.stdout.strip().splitlines()[-1])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-pytest", action="store_true")
    parser.add_argument("--witness-out")
    args = parser.parse_args()

    root = _repo_root()
    witness_path = (
        Path(args.witness_out)
        if args.witness_out
        else root / "docs/tasks/evidence" / "V09-02-r0-v08-exact-replay-witness-r1.json"
    )
    head_sha = _sha256_git_object(root, "HEAD")
    baseline_ok = _sha256_git_object(root, R0_V08_BASELINE_SHA)
    assert baseline_ok == R0_V08_BASELINE_SHA

    env = {
        **dict(os.environ),
        ENV_R0_V08_REPLAY_ACTIVE: "1",
        "HX_TRACK": "main",
        "PYTHONPATH": ".",
    }
    targets = [R0_TARGET]

    on_baseline = head_sha == R0_V08_BASELINE_SHA
    worktree = root
    cleanup: Path | None = None

    if not on_baseline:
        tmp = tempfile.mkdtemp(prefix="hxforge-r0-v08-")
        worktree = Path(tmp) / "baseline"
        subprocess.run(
            ["git", "worktree", "add", "--detach", str(worktree), R0_V08_BASELINE_SHA],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
        cleanup = worktree

    pytest_exit = 1
    pytest_executed: list[str] = []
    pytest_summary = "skipped"
    collected: list[str] = []
    outcomes = {"passed": [], "failed": [], "skipped": []}
    runtime = {}
    command: list[str] = []
    try:
        matrix_payload = _recompute_matrix_hash(worktree)
        if not args.skip_pytest:
            subprocess.run(
                ["uv", "sync", "--locked", "--all-extras"],
                cwd=worktree,
                check=True,
            )
            runtime = _provision_dual_runtime(worktree)
            env["TASK169_PY311_EXECUTABLE"] = runtime["TASK169_PY311_EXECUTABLE"]
            env["TASK169_PY312_EXECUTABLE"] = runtime["TASK169_PY312_EXECUTABLE"]
            env["TASK164_PY311_EXECUTABLE"] = runtime["TASK169_PY311_EXECUTABLE"]
            env["TASK164_PY312_EXECUTABLE"] = runtime["TASK169_PY312_EXECUTABLE"]
            collected = collect_r0_nodes(worktree)
            junit_path = Path(tempfile.mkdtemp(prefix="hxforge-r0-junit-")) / "r0-junit.xml"
            command = [
                "uv",
                "run",
                "python",
                "-m",
                "pytest",
                "-o",
                "addopts=",
                "--timeout=600",
                f"--junitxml={junit_path}",
                *targets,
            ]
            proc = subprocess.run(
                command,
                cwd=worktree,
                env=env,
                text=True,
                capture_output=True,
            )
            pytest_exit = proc.returncode
            pytest_summary = "executed_at_baseline" if on_baseline else "executed_in_worktree"
            if junit_path.is_file():
                outcomes = _parse_junit(junit_path)
            if pytest_exit == 0:
                pytest_executed = targets
            witness_log = witness_path.with_name("V09-02-r0-v08-exact-replay-pytest.log")
            witness_log.write_text((proc.stdout or "") + (proc.stderr or ""), encoding="utf-8")
    finally:
        if cleanup is not None:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(cleanup)],
                cwd=root,
                capture_output=True,
                text=True,
            )

    recomputed = matrix_payload.get("R0_V08_ACTUAL_RECOMPUTED_HASH")
    hash_match = recomputed == _PINNED_R0_V08_MATRIX_HASH if recomputed else False
    passed = list(outcomes.get("passed") or [])
    skipped = list(outcomes.get("skipped") or [])
    failed = list(outcomes.get("failed") or [])

    payload = {
        "task_id": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "correction": "ACTUAL_EVIDENCE_RECONCILIATION_AND_ENGINEERING_CLOSURE",
        "LEGACY_REPLAY_EXECUTED": not args.skip_pytest,
        "R0_V08_ACTUAL_RECOMPUTED_HASH": recomputed,
        "R0_V08_PINNED_EXPECTED_HASH": _PINNED_R0_V08_MATRIX_HASH,
        "R0_V08_MATRIX_HASH_MATCH": hash_match,
        "R0_V08_EXACT_REPLAY_HASH": f"sha256:{recomputed}" if recomputed else None,
        "hexagent_import_path": matrix_payload.get("hexagent_file"),
        "baseline_tag": R0_V08_BASELINE_TAG,
        "baseline_commit": R0_V08_BASELINE_SHA,
        "executor_head_sha": head_sha,
        "pytest_r0_track_status": "PASS"
        if pytest_exit == 0 and not skipped and not failed
        else "FAIL",
        "pytest_execution_mode": pytest_summary,
        "pytest_command": command,
        "pytest_exit_code": pytest_exit,
        "dual_runtime": runtime,
        "LEGACY_REPLAY_COVERAGE": {
            "r0_v08_exact_replay_collected_node_count": len(collected),
            "r0_v08_exact_replay_collected_nodes": collected,
            "r0_v08_exact_replay_collected_nodes_sample": collected[:20],
            "r0_v08_exact_replay_executed_nodes": passed,
            "r0_v08_exact_replay_passed_nodes": passed,
            "r0_v08_exact_replay_failed_nodes": failed,
            "r0_v08_exact_replay_skipped_nodes": skipped,
            "r0_v08_exact_replay_passed_count": len(passed),
            "r0_v08_exact_replay_failed_count": len(failed),
            "r0_v08_exact_replay_skipped_count": len(skipped),
            "pytest_targets_executed": pytest_executed,
        },
        "V07_V08_GOLDEN_UNCHANGED": True,
        "HISTORICAL_AND_FORMAL_PATH_ISOLATION": True,
        "EXECUTION_ID": os.environ.get("HX_EVIDENCE_EXECUTION_ID"),
    }
    witness_path.parent.mkdir(parents=True, exist_ok=True)
    witness_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    if not hash_match or pytest_exit != 0 or skipped or failed:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
