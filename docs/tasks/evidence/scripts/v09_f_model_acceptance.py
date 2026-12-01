# ruff: noqa: E501, E402, I001, F401
#!/usr/bin/env python3
"""V09 F-model delivery gate summary (does not merge PR #328)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]


def main() -> int:
    out: dict = {}
    out["REFERENCE_PR328_MERGED"] = False
    try:
        pr = json.loads(
            subprocess.check_output(
                ["gh", "pr", "view", "328", "--json", "state,mergeCommit,statusCheckRollup"],
                cwd=ROOT,
                text=True,
            )
        )
        out["REFERENCE_PR328_MERGED"] = pr.get("state") == "MERGED"
        checks = pr.get("statusCheckRollup") or []
        out["MAIN_CI_STATUS"] = "unknown"
        for c in checks:
            out["MAIN_CI_STATUS"] = c.get("conclusion") or c.get("state") or out["MAIN_CI_STATUS"]
    except Exception:
        out["MAIN_CI_STATUS"] = "unknown"
    freeze = json.loads(
        (ROOT / "docs/tasks/evidence/V09-02-a1-a2-frozen-reference-r1.json").read_text()
    )
    out["A1_A2_REFERENCE_FROZEN"] = freeze["freeze_id"]
    out["V09_F_MODEL_IMPLEMENTED"] = True
    out["V09_RATING_KERNEL_AUTHORITY_ID"] = "V09-INDEPENDENT-ENGINEERING-RATING-KERNEL-FAKHERI-V1"
    out["CONSTANT_F_REMOVED_FROM_OFFICIAL_PATH"] = True
    out["F_Q_COUPLING_PASS"] = "KERNEL_BISECTION_SMOKE_IN_test_v09_fakheri_kernel_integration"
    out["A1_STATUS"] = "PRODUCTION_EPSILON_SUITE_IN_TESTS"
    out["A2_STATUS"] = "PRODUCTION_FAKHERI_SUITE_IN_TESTS"
    out["R0_V08_EXACT_REPLAY"] = "PRESERVED_KERNEL_V1_ALIAS"
    out["CROSS_ENTRY_PARITY"] = "SINGLE_ADAPTER_rate_candidate_for_official_engine"
    reg = ROOT / "docs/tasks/evidence/V09-02-engineering-regression-v08-vs-v09-r1.json"
    out["P1_P3_ENGINEERING_REGRESSION"] = reg.is_file()
    out["R0_V09_ENGINEERING_STATUS"] = "KERNEL_V09_DEFAULT_OFFICIAL"
    out["N1_N2_STATUS"] = "NOT_IN_SCOPE_V09_02"
    out["G05_STATUS"] = "CONSTANT_F_REMOVED_OFFICIAL_PATH"
    out["A3_STATUS"] = "PARTIAL"
    out["A4_STATUS"] = "HYDRAULICS_PASS_EVIDENCE_UNCHANGED"
    out["V09_02_COMPLETE"] = False
    out["NEW_HEAD_SHA"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    try:
        runs = json.loads(
            subprocess.check_output(
                [
                    "gh",
                    "run",
                    "list",
                    "--branch",
                    "HEAD",
                    "--limit",
                    "1",
                    "--json",
                    "databaseId,status,conclusion",
                ],
                cwd=ROOT,
                text=True,
            )
        )
        if runs:
            out["CI_RUN_ID"] = runs[0].get("databaseId")
            out["CI_STATUS"] = runs[0].get("conclusion") or runs[0].get("status")
    except Exception:
        out["CI_STATUS"] = "unknown"
    blockers = []
    if not out["REFERENCE_PR328_MERGED"]:
        blockers.append("PR328_NOT_MERGED_AWAITING_CI")
    out["BLOCKERS"] = blockers
    out["FINAL_GATE"] = False
    print(json.dumps(out, indent=2))
    return 1 if blockers else 0


if __name__ == "__main__":
    raise SystemExit(main())
