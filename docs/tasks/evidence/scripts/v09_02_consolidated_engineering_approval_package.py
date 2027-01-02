# ruff: noqa: E501
#!/usr/bin/env python3
"""Assemble consolidated engineering approval package from live evidence JSON artifacts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parent
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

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
        try:
            shown = str(path.relative_to(REPO))
        except ValueError:
            shown = str(path)
        return {"missing": True, "path": shown}
    return json.loads(path.read_text(encoding="utf-8"))


def _current_execution(filename: str) -> dict:
    """Read this execution's output. A historical file is not a substitute."""
    raw = os.environ.get("HX_EVIDENCE_OUTPUT_DIR")
    execution_id = os.environ.get("HX_EVIDENCE_EXECUTION_ID")
    if not raw or not execution_id:
        return {"missing": True, "BLOCKER_CODE": "CURRENT_EXECUTION_NOT_SET", "path": filename}
    path = Path(raw) / filename
    payload = _load(path)
    if payload.get("missing"):
        payload["BLOCKER_CODE"] = "CURRENT_OUTPUT_MISSING"
        return payload
    if payload.get("EXECUTION_ID") != execution_id:
        return {
            "missing": True,
            "BLOCKER_CODE": "STALE_EXECUTION_IDENTITY",
            "path": str(path),
        }
    return payload


def main() -> int:
    frozen = _current_execution("V09-02-frozen-iec-manifest-verify-r1.json")
    p330 = _load(ARTIFACTS["p330_structural"])
    p330_abc = _load(ARTIFACTS["p330_abc"])
    envelope = _load(ARTIFACTS["p330_envelope"])
    churchill = _current_execution("V09-02-bench-002-churchill-actual-results-r1.json")
    churchill_review = _load(ARTIFACTS["churchill_review"])
    return_loss = _load(ARTIFACTS["return_loss"])
    g06 = _current_execution("V09-02-g06-fouling-actual-solve.json")
    a3 = _current_execution("V09-02-a3-production-comparison-matrix-r1.json")
    a4 = _current_execution("V09-02-a4-production-comparison-matrix-r1.json")
    cross_entry = _current_execution("V09-02-cross-entry-acceptance-matrix-r1.json")
    indep = _current_execution("V09-02-independent-reference-execution-r1.json")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO, text=True).strip()
    pr_head = None
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if event_path and Path(event_path).is_file():
        try:
            event = json.loads(Path(event_path).read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            event = {}
        pull = event.get("pull_request") if isinstance(event, dict) else None
        if isinstance(pull, dict):
            pr_head = (pull.get("head") or {}).get("sha")
    reviewed = pr_head or head
    merge_ref = head if pr_head and head != pr_head else None
    qualified = [row for row in envelope.get("rows") or [] if row.get("joint_qualified") is True]
    a3_pass, _ = _pass_count(a3)
    a4_pass, a4_blocked = _pass_count(a4)
    a3_complete = list(a3.get("a3_complete_bench_ids") or [])
    a4_complete = list(a4.get("a4_complete_bench_ids") or [])
    cross_count = int(cross_entry.get("cross_entry_execution_count") or 0)
    p330_rows = (cross_entry.get("rows_by_slot") or {}).get("P330") or {}
    p330_three_entry = all(
        (p330_rows.get(entry) or {}).get("engineering_feasibility_class")
        == "HAS_OFFICIAL_QUALIFIED_CANDIDATE"
        for entry in ("I1_CLI", "I2_SYNC_API", "I3_STREAM_API")
    )
    churchill_proposal = churchill_review.get("formal_admission_proposal") or {}
    limited = (
        churchill_review.get("limited_domain_admission")
        or churchill.get("limited_domain_admission")
        or {}
    )
    return_proposal = return_loss.get("formal_admission_proposal") or {}
    from v09_02_acceptance_integrity import (
        A3_ACTUAL_FIELDS,
        A3_REFERENCE_FIELDS,
        A3_REQUIRED,
        A3_UNITS,
        A4_REFERENCE_FIELDS,
        A4_REQUIRED,
        A4_UNITS,
        evaluate_matrix_against_authority,
        verify_g06_actual,
    )

    production = _current_execution("V09-02-iec-production-actual-results-r1.json")
    execution_for_gate = os.environ.get("HX_EVIDENCE_EXECUTION_ID") or ""
    a3_gate = evaluate_matrix_against_authority(
        matrix=a3,
        required=A3_REQUIRED,
        units=A3_UNITS,
        reference_fields=A3_REFERENCE_FIELDS,
        actual_fields=A3_ACTUAL_FIELDS,
        repo=REPO,
        execution_id=execution_for_gate,
        production=None if production.get("missing") else production,
        label="A3",
    )
    a4_gate = evaluate_matrix_against_authority(
        matrix=a4,
        required=A4_REQUIRED,
        units=A4_UNITS,
        reference_fields=A4_REFERENCE_FIELDS,
        actual_fields=None,
        repo=REPO,
        execution_id=execution_for_gate,
        production=None if production.get("missing") else production,
        label="A4",
    )
    g06_gate = verify_g06_actual(g06, execution_id=execution_for_gate, repo=REPO)
    a3_independent = a3_gate["PASS"] is True
    a4_independent = a4_gate["PASS"] is True
    g06_independent = g06_gate["PASS"] is True
    technical_ready = (
        len(qualified) >= 4
        and a3_independent
        and a4_independent
        and g06_independent
        and return_loss.get("count_toward_a4_pass") is False
        and churchill_review.get("TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED") is False
        and churchill_proposal.get("count_toward_a4_pass") is False
        and limited.get("LIMITED_DOMAIN_ADMITTED") is True
        and p330_three_entry
        and cross_count == 18
    )
    from v09_02_acceptance_integrity import (
        approval_receipt_path,
        bind_engineering_evidence,
        execution_id_from_env,
        load_receipt,
        scope_digest,
        sha256_file,
        verify_approval_receipt,
    )

    receipt_path = approval_receipt_path(REPO)
    receipt = load_receipt(receipt_path)
    if isinstance(receipt, dict) and receipt.get("_unreadable"):
        receipt = None
        receipt_blocker = "APPROVAL_RECORD_UNREADABLE"
    else:
        receipt_blocker = None
    threshold_path = EVIDENCE / "candidate" / "V09-02-accuracy-threshold-register-candidate-r1.json"
    reference_path = EVIDENCE / "V09-02-iec-review-and-sha256-manifest-r4.json"
    output_dir = Path(os.environ.get("HX_EVIDENCE_OUTPUT_DIR") or EVIDENCE)
    execution_id = execution_id_from_env() or ""
    binding = bind_engineering_evidence(repo=REPO, output_dir=output_dir, execution_id=execution_id)
    evidence_digest = binding["APPROVED_EVIDENCE_DIGEST"]
    approval = verify_approval_receipt(
        None if receipt_blocker else receipt,
        task_id="V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        commit_sha=reviewed,
        scope_digest_value=scope_digest(REPO),
        threshold_digest=sha256_file(threshold_path) or "",
        reference_digest=sha256_file(reference_path) or "",
        evidence_digest=evidence_digest,
    )
    if receipt_blocker:
        approval["BLOCKER_CODE"] = receipt_blocker
        approval["FORMAL_APPROVAL"] = False
        approval["FINAL_ACCEPTANCE_RECORDED"] = False
        approval["ENGINEERING_APPROVAL_REQUIRED"] = True
    technical_pass = bool(technical_ready)
    grants = approval["grants"]
    engineering_items = (
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
        "IEC_FINAL_ADMISSION_AUTHORIZED",
        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
        "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
    )
    formal = (
        approval.get("BLOCKER_CODE") is None
        and grants["ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED"] is True
    )
    final_recorded = (
        formal and technical_pass and all(grants[key] is True for key in engineering_items)
    )
    pkg = {
        "package_id": "V09-02-CONSOLIDATED-ENGINEERING-APPROVAL-PACKAGE-R1",
        "TASK_ID": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "CORRECTION": "AUTONOMOUS_ENGINEERING_CLOSURE_LONG_TASK",
        "HEAD_SHA": reviewed,
        "PR_HEAD_SHA": pr_head,
        "EXECUTION_COMMIT": head,
        "CI_ACTUAL_CHECKOUT_SHA": head,
        "MERGE_REF_COMMIT": merge_ref,
        "REVIEWED_SOURCE_COMMIT": reviewed,
        "EXECUTION_COMPLETE": True,
        "TECHNICAL_EXECUTION_COMPLETE": True,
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
                "admitted_pair_ids": [
                    "SHELL_0.94_L6.0_N955",
                    "SHELL_1.00_L5.5_N1075",
                    "SHELL_1.00_L6.0_N1075",
                    "SHELL_1.20_L6.0_N1585",
                ],
                "pairs_are_not_a_cartesian_product": True,
                "p330_three_entry_joint_qualified": p330_three_entry,
                "P330_DISCRETE_PRODUCTION_APPROVAL": False,
            },
            "B_churchill_transitional_model": {
                "experimental_results_path": str(ARTIFACTS["churchill_002"].relative_to(REPO)),
                "review_path": str(ARTIFACTS["churchill_review"].relative_to(REPO)),
                "churchill_payload": churchill,
                "formal_admission_proposal": churchill_proposal,
                "correlation_id": churchill_review.get("correlation_id"),
                "limited_domain_admitted": limited.get("LIMITED_DOMAIN_ADMITTED"),
                "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": False,
                "count_toward_a4_pass": False,
            },
            "C_independent_reference_geometry_amendment": {
                "frozen_manifest_match": frozen.get("FROZEN_IEC_MANIFEST_MATCH"),
                "amended_complete_count": indep.get("AMENDED_INDEPENDENT_REFERENCE_COMPLETE_COUNT"),
                "frozen_xlsx_untouched": indep.get("FROZEN_IEC_XLSX_UNTOUCHED"),
                "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL": approval["grants"][
                    "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL"
                ],
            },
            "D_iec_admission_and_a3_a4_thresholds": {
                "a3_path": str(ARTIFACTS["a3"].relative_to(REPO)),
                "a4_path": str(ARTIFACTS["a4"].relative_to(REPO)),
                "a3_pass_count": a3_pass,
                "a4_pass_count": a4_pass,
                "a4_blocked_count": a4_blocked,
                "a3_pass_count_is_not_the_acceptance_basis": True,
                "a4_pass_count_is_not_the_acceptance_basis": True,
                "a3_complete_bench_ids": a3_complete,
                "a4_complete_bench_ids": a4_complete,
                "same_basis_numerical_check_is_not_device_accuracy": True,
                "IEC_FINAL_ADMISSION_AUTHORIZED": approval["grants"][
                    "IEC_FINAL_ADMISSION_AUTHORIZED"
                ],
                "A3_A4_THRESHOLD_FREEZE_AUTHORIZED": approval["grants"][
                    "A3_A4_THRESHOLD_FREEZE_AUTHORIZED"
                ],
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
                "k468_universal_constants_rejected": True,
                "official_return_model": "prototypes/v09_thermal_rating/official_multipass_return_loss_v1.py",
            },
        },
        "G06_STATUS": g06.get("G06_STATUS"),
        "cross_entry_execution_count": cross_count,
        "authorization_flags_all_false": not any(approval["grants"].values()),
        "ENGINEERING_DECISION_RECORDED": approval["ENGINEERING_DECISION_RECORDED"],
        "PACKAGE_STATUS": "PENDING_TECHNICAL_VERIFICATION",
        "FORMAL_APPROVAL": False,
        "FINAL_ACCEPTANCE_RECORDED": False,
        "ENGINEERING_APPROVAL_REQUIRED": True,
        "TECHNICAL_ACCEPTANCE_PASS": technical_pass,
        "DECLARED_FORMAL_APPROVAL": formal,
        "DECLARED_FINAL_ACCEPTANCE_RECORDED": final_recorded,
        "TECHNICAL_WORK_COMPLETE_PENDING_APPROVAL": technical_pass and not formal,
        "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED": approval["grants"][
            "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED"
        ],
        "MERGE_AUTHORIZED": approval["grants"]["MERGE_AUTHORIZED"],
        "RELEASE_AUTHORIZED": approval["grants"]["RELEASE_AUTHORIZED"],
        "READY_AUTHORIZED": approval["grants"]["READY_AUTHORIZED"],
        "V09_03_AUTHORIZED": approval["grants"]["V09_03_AUTHORIZED"],
        "TAG_AUTHORIZED": False,
        "CODE_COMPLIANCE_CLAIMED": False,
        "APPROVAL_BLOCKER": approval.get("BLOCKER_CODE"),
        "EVIDENCE_BINDING": {
            "RUNTIME_EVIDENCE_DIGEST": binding["RUNTIME_EVIDENCE_DIGEST"],
            "STABLE_NUMERICAL_PAYLOAD_DIGEST": binding["STABLE_NUMERICAL_PAYLOAD_DIGEST"],
            "SOURCE_AND_AUTHORITY_DIGEST": binding["SOURCE_AND_AUTHORITY_DIGEST"],
            "APPROVED_EVIDENCE_DIGEST": binding["APPROVED_EVIDENCE_DIGEST"],
            "COMPLETE": binding["COMPLETE"],
            "missing": binding["missing"],
        },
        "OBTAINED_AUTHORIZATIONS": approval.get("OBTAINED_AUTHORIZATIONS") or [],
        "MISSING_AUTHORIZATIONS": approval.get("MISSING_AUTHORIZATIONS") or [],
        "APPROVAL_SCOPE": approval.get("APPROVAL_SCOPE"),
        "EXECUTION_ID": execution_id_from_env(),
        "status": "TECHNICAL_ACCEPTANCE_PASS"
        if technical_pass
        else "TECHNICAL_ACCEPTANCE_INCOMPLETE",
        "REMAINING_BLOCKERS": []
        if technical_pass and formal
        else [
            code
            for code in [
                approval.get("BLOCKER_CODE"),
                None if technical_pass else "TECHNICAL_ACCEPTANCE_INCOMPLETE",
            ]
            if code
        ],
    }
    from v09_02_acceptance_integrity import evidence_output_path

    out = evidence_output_path("V09-02-consolidated-engineering-approval-package-r1.json", EVIDENCE)
    out.write_text(json.dumps(pkg, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"written": str(out)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
