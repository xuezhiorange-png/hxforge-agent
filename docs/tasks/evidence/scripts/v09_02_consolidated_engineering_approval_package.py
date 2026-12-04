# ruff: noqa: E501
#!/usr/bin/env python3
"""Assemble consolidated engineering approval package from live evidence JSON artifacts."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
EVIDENCE = REPO / "docs/tasks/evidence"

ARTIFACTS = {
    "frozen_iec": EVIDENCE / "V09-02-frozen-iec-manifest-verify-r1.json",
    "p330_structural": EVIDENCE / "V09-02-p330-structural-design-r1.json",
    "p330_abc": EVIDENCE / "V09-02-p330-candidates-abc-r1.json",
    "p330_discrete_proposal": EVIDENCE
    / "V09-02-p330-unauthorized-discrete-supplement-proposal-r1.json",
    "churchill_002": EVIDENCE / "V09-02-bench-002-churchill-actual-results-r1.json",
    "independent_ref": EVIDENCE / "V09-02-independent-reference-execution-r1.json",
    "a3": EVIDENCE / "V09-02-a3-production-comparison-matrix-r1.json",
    "a4": EVIDENCE / "V09-02-a4-production-comparison-matrix-r1.json",
    "g06": EVIDENCE / "V09-02-g06-fouling-semantic-audit-r1.json",
    "evidence_gate": EVIDENCE / "V09-02-actual-evidence-gate-r1.json",
    "p330_envelope": EVIDENCE / "V09-02-p330-envelope-domain-r1.json",
    "churchill_review": EVIDENCE / "V09-02-bench-002-churchill-transition-review-r1.json",
    "return_loss": EVIDENCE / "V09-02-multipass-return-loss-admission-r1.json",
    "cross_entry": EVIDENCE / "V09-02-cross-entry-acceptance-matrix-r1.json",
}


def _pass_count(matrix: dict) -> tuple[int, int]:
    rows = matrix.get("rows") or []
    passed = sum(1 for row in rows if row.get("STATUS") == "PASS")
    blocked = sum(1 for row in rows if row.get("STATUS") == "BLOCKED")
    return passed, blocked


def _load(path: Path) -> dict:
    if not path.is_file():
        return {"missing": True, "path": str(path.relative_to(REPO))}
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    frozen = _load(ARTIFACTS["frozen_iec"])
    p330 = _load(ARTIFACTS["p330_structural"])
    p330_abc = _load(ARTIFACTS["p330_abc"])
    envelope = _load(ARTIFACTS["p330_envelope"])
    churchill = _load(ARTIFACTS["churchill_002"])
    churchill_review = _load(ARTIFACTS["churchill_review"])
    return_loss = _load(ARTIFACTS["return_loss"])
    g06 = _load(ARTIFACTS["g06"])
    a3 = _load(ARTIFACTS["a3"])
    a4 = _load(ARTIFACTS["a4"])
    cross_entry = _load(ARTIFACTS["cross_entry"])
    indep = _load(ARTIFACTS["independent_ref"])
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
    qualified = [row for row in envelope.get("rows") or [] if row.get("joint_qualified") is True]
    a3_pass, _ = _pass_count(a3)
    a4_pass, a4_blocked = _pass_count(a4)
    cross_count = int(cross_entry.get("cross_entry_execution_count") or 0)
    churchill_proposal = churchill_review.get("formal_admission_proposal") or {}
    return_proposal = return_loss.get("formal_admission_proposal") or {}
    technical_ready = (
        len(qualified) >= 4
        and a3_pass >= 3
        and a4_pass >= 3
        and a4_blocked >= 1
        and g06.get("G06_STATUS") == "CLOSED"
        and return_loss.get("production_authorized") is False
        and return_loss.get("count_toward_a4_pass") is False
        and return_proposal.get("status") == "PROPOSAL_PENDING_OWNER_APPROVAL"
        and churchill_review.get("TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED") is False
        and churchill_proposal.get("count_toward_a4_pass") is False
        and churchill_proposal.get("status") == "PROPOSAL_PENDING_OWNER_APPROVAL"
        and cross_count == 18
    )
    pkg = {
        "package_id": "V09-02-CONSOLIDATED-ENGINEERING-APPROVAL-PACKAGE-R1",
        "TASK_ID": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "CORRECTION": "AUTONOMOUS_ENGINEERING_CLOSURE_LONG_TASK",
        "HEAD_SHA": head,
        "EXECUTION_COMPLETE": False,
        "approval_items": {
            "A_P330_discrete_space_and_candidates": {
                "stopped_580mm_211_joint_qualified_count": p330.get(
                    "P330_ACTUAL_JOINT_QUALIFIED_COUNT"
                ),
                "envelope_joint_qualified_count": len(qualified),
                "envelope_joint_qualified_ids": envelope.get("P330_JOINT_QUALIFIED_IDS"),
                "envelope_execution_identity": envelope.get("execution_identity"),
                "envelope_calculated_boundary": envelope.get("calculated_boundary"),
                "envelope_return_loss": envelope.get("return_loss"),
                "abc_trial_count": p330_abc.get("P330_ACTUAL_RATED_TRIAL_COUNT"),
                "abc_joint_qualified": p330_abc.get("P330_ACTUAL_JOINT_QUALIFIED_CANDIDATE_COUNT"),
                "infeasibility_summary": p330.get("infeasibility_summary"),
                "discrete_proposal": str(ARTIFACTS["p330_discrete_proposal"].relative_to(REPO)),
                "P330_DISCRETE_PRODUCTION_APPROVAL": False,
            },
            "B_churchill_transitional_model": {
                "experimental_results_path": str(ARTIFACTS["churchill_002"].relative_to(REPO)),
                "review_path": str(ARTIFACTS["churchill_review"].relative_to(REPO)),
                "churchill_payload": churchill,
                "formal_admission_proposal": churchill_proposal,
                "correlation_id": churchill_review.get("correlation_id"),
                "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": False,
                "count_toward_a4_pass": False,
            },
            "C_independent_reference_geometry_amendment": {
                "frozen_manifest_match": frozen.get("FROZEN_IEC_MANIFEST_MATCH"),
                "amended_complete_count": indep.get("AMENDED_INDEPENDENT_REFERENCE_COMPLETE_COUNT"),
                "frozen_xlsx_untouched": indep.get("FROZEN_IEC_XLSX_UNTOUCHED"),
                "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL": False,
            },
            "D_iec_admission_and_a3_a4_thresholds": {
                "a3_path": str(ARTIFACTS["a3"].relative_to(REPO)),
                "a4_path": str(ARTIFACTS["a4"].relative_to(REPO)),
                "a3_pass_count": a3_pass,
                "a4_pass_count": a4_pass,
                "a4_blocked_count": a4_blocked,
                "IEC_FINAL_ADMISSION_AUTHORIZED": False,
                "A3_A4_THRESHOLD_FREEZE_AUTHORIZED": False,
            },
            "E_multipass_return_loss": {
                "admission_path": str(ARTIFACTS["return_loss"].relative_to(REPO)),
                "correlation_id": return_loss.get("correlation_id"),
                "formula": return_loss.get("formula"),
                "admitted_equipment_path": return_loss.get("admitted_equipment_path"),
                "return_term_in_admitted_path": return_loss.get("return_term_in_admitted_path"),
                "formal_admission_proposal": return_proposal,
                "rows": return_loss.get("rows"),
                "production_authorized": False,
                "count_toward_a4_pass": False,
            },
        },
        "G06_STATUS": g06.get("G06_STATUS"),
        "cross_entry_execution_count": cross_count,
        "authorization_flags_all_false": True,
        "FORMAL_APPROVAL": False,
        "MERGE_AUTHORIZED": False,
        "RELEASE_AUTHORIZED": False,
        "CODE_COMPLIANCE_CLAIMED": False,
        "status": "PENDING_OWNER_REVIEW",
        "TECHNICAL_WORK_COMPLETE_PENDING_APPROVAL": technical_ready,
        "REMAINING_BLOCKERS": [
            "OWNER_APPROVALS_FALSE",
            "IEC_MULTIPASS_RETURN_BEND_ADMISSION_PENDING",
            "CHURCHILL_1977_ADMISSION_PENDING",
            "IEC_FINAL_ADMISSION_PENDING",
            "A3_A4_THRESHOLD_FREEZE_PENDING",
            "P330_DISCRETE_PRODUCTION_APPROVAL_PENDING",
            "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL_PENDING",
        ]
        + ([] if technical_ready else ["TECHNICAL_ACCEPTANCE_INCOMPLETE"]),
    }
    out = EVIDENCE / "V09-02-consolidated-engineering-approval-package-r1.json"
    out.write_text(json.dumps(pkg, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"written": str(out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
