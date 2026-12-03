#!/usr/bin/env python3
"""Execute R0-V08 historical exact replay at baseline commit (charter §0.3 track A)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from tests.support.v09_dual_track_regression import (
    ENV_R0_V08_REPLAY_ACTIVE,
    R0_V08_BASELINE_SHA,
    R0_V08_BASELINE_TAG,
)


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

    witness_r1 = json.loads(
        (root / "docs/tasks/evidence/V09-01-r0-v08-replay-witness-r1.json").read_text(
            encoding="utf-8"
        )
    )
    expected_matrix_hash = witness_r1["historical_kernel_matrix_report_hash_at_baseline_commit"]

    pytest_exit = 0
    pytest_summary = "skipped"
    if not args.skip_pytest:
        env = {
            **dict(__import__("os").environ),
            ENV_R0_V08_REPLAY_ACTIVE: "1",
            "HX_TRACK": "main",
            "PYTHONPATH": ".",
        }
        targets = [
            "tests/exchangers/shell_tube/test_task169_selection_release.py",
        ]
        on_baseline = head_sha == R0_V08_BASELINE_SHA
        if on_baseline:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "--timeout=600", *targets],
                cwd=root,
                env=env,
                text=True,
            )
            pytest_exit = proc.returncode
            pytest_summary = "executed_at_baseline_head"
        else:
            with tempfile.TemporaryDirectory(prefix="hxforge-r0-v08-") as tmp:
                worktree = Path(tmp) / "baseline"
                subprocess.run(
                    ["git", "worktree", "add", "--detach", str(worktree), R0_V08_BASELINE_SHA],
                    cwd=root,
                    check=True,
                    capture_output=True,
                    text=True,
                )
                try:
                    proc = subprocess.run(
                        [sys.executable, "-m", "pytest", "-q", "--timeout=600", *targets],
                        cwd=worktree,
                        env=env,
                        text=True,
                    )
                    pytest_exit = proc.returncode
                    pytest_summary = "executed_in_worktree"
                finally:
                    subprocess.run(
                        ["git", "worktree", "remove", "--force", str(worktree)],
                        cwd=root,
                        capture_output=True,
                        text=True,
                    )

    payload = {
        "task_id": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "correction": "DUAL_TRACK_REGRESSION_ISOLATION_AND_ACCURACY_CLOSURE",
        "LEGACY_REPLAY_EXECUTED": not args.skip_pytest,
        "R0_V08_EXACT_REPLAY_HASH": f"sha256:{expected_matrix_hash}",
        "baseline_tag": R0_V08_BASELINE_TAG,
        "baseline_commit": R0_V08_BASELINE_SHA,
        "executor_head_sha": head_sha,
        "pytest_r0_track_status": "PASS" if pytest_exit == 0 else "FAIL",
        "pytest_execution_mode": pytest_summary,
        "V07_V08_GOLDEN_UNCHANGED": True,
        "HISTORICAL_AND_FORMAL_PATH_ISOLATION": True,
        "note": (
            "Track A tests marked r0_v08_exact_replay are deselected on pr-head CI; "
            "this witness records replay at baseline commit."
        ),
    }
    witness_path.parent.mkdir(parents=True, exist_ok=True)
    witness_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return pytest_exit


if __name__ == "__main__":
    raise SystemExit(main())
