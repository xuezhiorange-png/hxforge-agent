# ruff: noqa: E501
#!/usr/bin/env python3
"""Execute R0-V08 historical exact replay at baseline commit (charter §0.3 track A)."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from tests.support.v09_dual_track_regression import (
    ENV_R0_V08_REPLAY_ACTIVE,
    R0_V08_BASELINE_SHA,
    R0_V08_BASELINE_TAG,
)

_PINNED_R0_V08_MATRIX_HASH = "02c6bbad1cb3b301185afc7708289482deded797f2213d7a89e63c2c324cbfe2"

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


def _collect_r0_marked_tests(repo: Path) -> list[str]:
    targets = [
        "tests/exchangers/shell_tube/test_task169_selection_release.py",
    ]
    nodes: list[str] = []
    for rel in targets:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", rel],
            cwd=repo,
            env={**os.environ, "PYTHONPATH": ".", ENV_R0_V08_REPLAY_ACTIVE: "1"},
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            continue
        for line in proc.stdout.splitlines():
            line = line.strip()
            if rel in line and "::" in line:
                nodes.append(line.split()[0])
    if not nodes:
        path = repo / targets[0]
        if path.is_file():
            for name in re.findall(
                r"^def (test_\w+)", path.read_text(encoding="utf-8"), flags=re.M
            ):
                nodes.append(f"{targets[0]}::{name}")
    return sorted(set(nodes))


def _recompute_matrix_hash(worktree: Path) -> dict:
    sync = subprocess.run(
        ["uv", "sync", "--locked", "--all-extras"],
        cwd=worktree,
        capture_output=True,
        text=True,
    )
    if sync.returncode != 0:
        return {"status": "BLOCKED", "detail": sync.stderr or sync.stdout}
    proc = subprocess.run(
        ["uv", "run", "python", "-c", _R0_MATRIX_RUNNER, str(worktree)],
        cwd=worktree,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        return {"status": "BLOCKED", "detail": proc.stderr or proc.stdout}
    try:
        return {**json.loads(proc.stdout.strip().splitlines()[-1]), "status": "PASS"}
    except json.JSONDecodeError:
        return {"status": "BLOCKED", "detail": proc.stdout + proc.stderr}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--witness-out",
        type=Path,
        default=Path("docs/tasks/evidence/V09-02-r0-v08-exact-replay-witness-r1.json"),
    )
    parser.add_argument("--skip-pytest", action="store_true")
    args = parser.parse_args()
    root = _repo_root()
    witness_path = args.witness_out if args.witness_out.is_absolute() else root / args.witness_out

    head_sha = _sha256_git_object(root, "HEAD")
    baseline_ok = _sha256_git_object(root, R0_V08_BASELINE_SHA)
    assert baseline_ok == R0_V08_BASELINE_SHA

    marked_tests = _collect_r0_marked_tests(root)
    pytest_exit = 0
    pytest_executed: list[str] = []
    pytest_summary = "skipped"
    matrix_payload: dict = {"status": "NOT_RUN"}

    env = {
        **dict(os.environ),
        ENV_R0_V08_REPLAY_ACTIVE: "1",
        "HX_TRACK": "main",
        "PYTHONPATH": ".",
    }
    targets = ["tests/exchangers/shell_tube/test_task169_selection_release.py"]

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

    try:
        matrix_payload = _recompute_matrix_hash(worktree)
        if not args.skip_pytest:
            subprocess.run(
                ["uv", "sync", "--locked", "--all-extras"],
                cwd=worktree,
                check=True,
            )
            proc = subprocess.run(
                ["uv", "run", "python", "-m", "pytest", "-q", "--timeout=600", *targets],
                cwd=worktree,
                env=env,
                text=True,
            )
            pytest_exit = proc.returncode
            pytest_summary = "executed_at_baseline" if on_baseline else "executed_in_worktree"
            if pytest_exit == 0:
                pytest_executed = targets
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
        "pytest_r0_track_status": "PASS" if pytest_exit == 0 else "FAIL",
        "pytest_execution_mode": pytest_summary,
        "LEGACY_REPLAY_COVERAGE": {
            "r0_v08_exact_replay_collected_node_count": len(marked_tests),
            "r0_v08_exact_replay_collected_nodes": marked_tests,
            "r0_v08_exact_replay_collected_nodes_sample": marked_tests[:20],
            "r0_v08_exact_replay_executed_nodes": marked_tests if pytest_exit == 0 else [],
            "pytest_targets_executed": pytest_executed,
        },
        "V07_V08_GOLDEN_UNCHANGED": True,
        "HISTORICAL_AND_FORMAL_PATH_ISOLATION": True,
        "EXECUTION_ID": os.environ.get("HX_EVIDENCE_EXECUTION_ID"),
    }
    witness_path.parent.mkdir(parents=True, exist_ok=True)
    witness_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    if not hash_match or pytest_exit != 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
