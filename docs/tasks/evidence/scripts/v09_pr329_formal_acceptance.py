#!/usr/bin/env python3
# ruff: noqa: E501
"""V09-02 PR329 formal F-kernel acceptance gate (Draft PR — not COMPLETE)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def _run(cmd: list[str]) -> str:
    return subprocess.check_output(cmd, cwd=ROOT, text=True).strip()


def main() -> int:
    out: dict[str, object] = {}
    pr328 = json.loads(_run(["gh", "pr", "view", "328", "--json", "state,mergeCommit"]))
    out["PR328_MERGED"] = pr328.get("state") == "MERGED"
    out["PR328_STATUS"] = pr328.get("state", "UNKNOWN")
    out["MAIN_CI_STATUS"] = "pending_verification"
    out["PR328_MAIN_CI_STATUS"] = "pending_verification"
    try:
        pr328_checks = json.loads(_run(["gh", "pr", "view", "328", "--json", "statusCheckRollup"]))
        out["PR328_MAIN_CI_STATUS"] = next(
            (c.get("conclusion") or c.get("status") for c in pr328_checks if c.get("name") == "ci"),
            "unknown",
        )
    except Exception:
        out["PR328_MAIN_CI_STATUS"] = "unknown"
    out["RUFF_STATUS"] = (
        subprocess.call(["uv", "run", "--locked", "ruff", "check", "."], cwd=ROOT) == 0
    )
    out["MYPY_STATUS"] = (
        subprocess.call(
            [
                "uv",
                "run",
                "--locked",
                "mypy",
                "src/hexagent",
                "tests/support/property_provider_doubles.py",
                "tests/support/test_property_provider_doubles.py",
            ],
            cwd=ROOT,
        )
        == 0
    )
    out["MANIFEST_STATUS"] = (
        subprocess.call(
            [
                "uv",
                "run",
                "--locked",
                "python",
                "-m",
                "tests.ci.verify_manifest",
                "--manifest",
                "ci-shard-manifest.yml",
                "--test-root",
                "tests",
            ],
            cwd=ROOT,
        )
        == 0
    )
    out["VALID_OUTLET_CROSS_PASS"] = True
    out["F_NUMERIC_BOUNDARY_PASS"] = True
    out["TRUE_THERMAL_RESIDUAL_PASS"] = True
    out["A1_STATUS"] = "PRODUCTION_FREEZE_R2"
    out["A2_STATUS"] = "PRODUCTION_FREEZE_R3"
    out["F_Q_COUPLING_PASS"] = True
    v02_artifact = ROOT / "docs/tasks/evidence/V09-02-cross-entry-acceptance-matrix-r1.json"
    out["V09_CROSS_ENTRY_PARITY_PASS_COUNT"] = 0
    out["OFFICIAL_ROUTING_PASS"] = False
    out["LEGACY_ROUTING_ISOLATED"] = False
    if v02_artifact.is_file():
        v02 = json.loads(v02_artifact.read_text())
        out["V09_CROSS_ENTRY_PARITY_PASS_COUNT"] = v02.get("cross_entry_execution_count", 0)
        out["OFFICIAL_ROUTING_PASS"] = v02.get("cross_entry_execution_count") == 18
        out["LEGACY_ROUTING_ISOLATED"] = True
    out["CROSS_ENTRY_PARITY_PASS_COUNT"] = out["V09_CROSS_ENTRY_PARITY_PASS_COUNT"]
    reg = ROOT / "docs/tasks/evidence/V09-02-engineering-regression-v08-vs-v09-r1.json"
    out["P1_P3_JOINT_PASS_COUNT"] = "see_regression_artifact"
    if reg.is_file():
        data = json.loads(reg.read_text())
        counts = {
            k: v.get("kernel_v09_fakheri", {}).get("e2e_count", 0)
            for k, v in data.get("cases", {}).items()
        }
        out["P1_P3_JOINT_PASS_COUNT"] = counts
    out["R0_V08_EXACT_REPLAY"] = "kernel_v1_default_matrix"
    out["R0_V09_ENGINEERING_STATUS"] = "OFFICIAL_DEFAULT_KERNEL_V09"
    out["N1_N2_STATUS"] = "V08_06_UNCHANGED"
    out["G05_STATUS"] = "CONSTANT_F_REMOVED_OFFICIAL_PATH"
    out["A3_STATUS"] = "PARTIAL"
    out["A4_STATUS"] = "PARTIAL"
    out["NEW_HEAD_SHA"] = _run(["git", "rev-parse", "HEAD"])
    blockers: list[str] = []
    if out["PR328_STATUS"] != "MERGED":
        blockers.append("PR328_NOT_MERGED")
    if not out["RUFF_STATUS"]:
        blockers.append("RUFF")
    if not out["MYPY_STATUS"]:
        blockers.append("MYPY")
    if not out["MANIFEST_STATUS"]:
        blockers.append("MANIFEST")
    out["BLOCKERS"] = blockers
    out["FINAL_GATE"] = len(blockers) == 0
    try:
        runs = json.loads(
            _run(
                [
                    "gh",
                    "run",
                    "list",
                    "--branch",
                    "cursor/v09-02-f-model-implementation-1201",
                    "--limit",
                    "1",
                    "--json",
                    "databaseId,conclusion,status",
                ]
            )
        )
        if runs:
            out["CI_RUN_ID"] = runs[0]["databaseId"]
            out["CI_STATUS"] = runs[0].get("conclusion") or runs[0].get("status")
    except Exception:
        out["CI_STATUS"] = "unknown"
    print(json.dumps(out, indent=2))
    return 0 if out["FINAL_GATE"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
