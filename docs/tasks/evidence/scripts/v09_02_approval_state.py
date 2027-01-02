# ruff: noqa: E501
"""Approval-package state model for the V09-02 evidence gate.

Expected values are built from trusted runtime identity, the approval receipt,
the technical conclusion, the authorization scope, and the live evidence
binding. The package under review is never used as the source of those values.
"""

from __future__ import annotations

from typing import Any

TASK_ID = "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE"
FINAL_ITEMS = (
    "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
    "IEC_FINAL_ADMISSION_AUTHORIZED",
    "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
    "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
)
STATES = (
    "PENDING_TECHNICAL_VERIFICATION",
    "TECHNICAL_ACCEPTANCE_INCOMPLETE",
    "TECHNICAL_ACCEPTANCE_PASS",
    "FINAL_ACCEPTANCE_RECORDED",
    "REJECTED",
)
BOOL_FIELDS = (
    "TECHNICAL_ACCEPTANCE_PASS",
    "TECHNICAL_EXECUTION_COMPLETE",
    "EXECUTION_COMPLETE",
    "FORMAL_APPROVAL",
    "FINAL_ACCEPTANCE_RECORDED",
    "ENGINEERING_APPROVAL_REQUIRED",
    "ENGINEERING_DECISION_RECORDED",
    "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
    "authorization_flags_all_false",
    "READY_AUTHORIZED",
    "MERGE_AUTHORIZED",
    "RELEASE_AUTHORIZED",
    "V09_03_AUTHORIZED",
    "TAG_AUTHORIZED",
    "DECLARED_FORMAL_APPROVAL",
    "DECLARED_FINAL_ACCEPTANCE_RECORDED",
    "TECHNICAL_WORK_COMPLETE_PENDING_APPROVAL",
    "CODE_COMPLIANCE_CLAIMED",
)
NESTED_BOOLS = (
    ("approval_items", "A_P330_discrete_space_and_candidates", "P330_DISCRETE_PRODUCTION_APPROVAL"),
    (
        "approval_items",
        "B_churchill_transitional_model",
        "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED",
    ),
    ("approval_items", "E_multipass_return_loss", "production_authorized"),
    (
        "approval_items",
        "C_independent_reference_geometry_amendment",
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
    ),
    ("approval_items", "D_iec_admission_and_a3_a4_thresholds", "IEC_FINAL_ADMISSION_AUTHORIZED"),
    ("approval_items", "D_iec_admission_and_a3_a4_thresholds", "A3_A4_THRESHOLD_FREEZE_AUTHORIZED"),
)
BINDING_KEYS = (
    "RUNTIME_EVIDENCE_DIGEST",
    "STABLE_NUMERICAL_PAYLOAD_DIGEST",
    "SOURCE_AND_AUTHORITY_DIGEST",
    "APPROVED_EVIDENCE_DIGEST",
    "COMPLETE",
    "missing",
)


def missing_final_authorizations() -> list[str]:
    return list(FINAL_ITEMS)


def _strict_equal(actual: Any, expected: Any) -> bool:
    if isinstance(expected, bool) or isinstance(actual, bool):
        return type(actual) is bool and actual is expected
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return False
        if set(actual) != set(expected):
            return False
        return all(_strict_equal(actual[key], expected[key]) for key in expected)
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return False
        return all(_strict_equal(left, right) for left, right in zip(actual, expected, strict=True))
    return actual == expected and type(actual) is type(expected)


def recursive_mismatches(observed: Any, expected: Any, prefix: str = "") -> list[str]:
    """Compare every expected path. Extra descriptive keys are allowed."""
    mismatches: list[str] = []
    if isinstance(expected, dict):
        if not isinstance(observed, dict):
            return [prefix or "$"]
        for key, value in expected.items():
            path = f"{prefix}.{key}" if prefix else key
            if key not in observed:
                mismatches.append(path)
                continue
            mismatches.extend(recursive_mismatches(observed[key], value, path))
        return mismatches
    if not _strict_equal(observed, expected):
        mismatches.append(prefix or "$")
    return mismatches


def identity_from_report(report: dict) -> dict[str, Any]:
    merge_preview = report.get("CI_CHECKOUT_IS_MERGE_PREVIEW") is True
    return {
        "TASK_ID": TASK_ID,
        "HEAD_SHA": report.get("REVIEWED_SOURCE_COMMIT"),
        "PR_HEAD_SHA": report.get("PR_HEAD_SHA"),
        "REVIEWED_SOURCE_COMMIT": report.get("REVIEWED_SOURCE_COMMIT"),
        "EXECUTION_COMMIT": report.get("EXECUTION_COMMIT"),
        "CI_ACTUAL_CHECKOUT_SHA": report.get("CI_CHECKOUT_SHA"),
        "MERGE_REF_COMMIT": report.get("CI_CHECKOUT_SHA") if merge_preview else None,
        "EXECUTION_ID": report.get("EXECUTION_ID"),
        "EXECUTION_COMPLETE": True,
        "TECHNICAL_EXECUTION_COMPLETE": True,
    }


def binding_from_live(binding: dict) -> dict[str, Any]:
    return {
        "RUNTIME_EVIDENCE_DIGEST": binding.get("RUNTIME_EVIDENCE_DIGEST"),
        "STABLE_NUMERICAL_PAYLOAD_DIGEST": binding.get("STABLE_NUMERICAL_PAYLOAD_DIGEST"),
        "SOURCE_AND_AUTHORITY_DIGEST": binding.get("SOURCE_AND_AUTHORITY_DIGEST"),
        "APPROVED_EVIDENCE_DIGEST": binding.get("APPROVED_EVIDENCE_DIGEST"),
        "COMPLETE": binding.get("COMPLETE") is True,
        "missing": list(binding.get("missing") or []),
    }


def expected_pending_package(
    *,
    report: dict,
    approval: dict,
    binding: dict,
    technical: bool,
) -> dict[str, Any]:
    grants = approval.get("grants") if isinstance(approval.get("grants"), dict) else {}
    declared_formal = approval.get("FORMAL_APPROVAL") is True
    obtained = list(approval.get("OBTAINED_AUTHORIZATIONS") or []) if declared_formal else []
    missing = (
        []
        if declared_formal and not approval.get("MISSING_AUTHORIZATIONS")
        else list(approval.get("MISSING_AUTHORIZATIONS") or missing_final_authorizations())
    )
    if not declared_formal and not missing:
        missing = missing_final_authorizations()
    expected = identity_from_report(report)
    expected.update(
        {
            "PACKAGE_STATUS": "PENDING_TECHNICAL_VERIFICATION",
            "status": (
                "TECHNICAL_ACCEPTANCE_PASS" if technical else "TECHNICAL_ACCEPTANCE_INCOMPLETE"
            ),
            "FORMAL_APPROVAL": False,
            "FINAL_ACCEPTANCE_RECORDED": False,
            "ENGINEERING_APPROVAL_REQUIRED": True,
            "ENGINEERING_DECISION_RECORDED": approval.get("ENGINEERING_DECISION_RECORDED") is True,
            "TECHNICAL_ACCEPTANCE_PASS": technical,
            "DECLARED_FORMAL_APPROVAL": declared_formal,
            "DECLARED_FINAL_ACCEPTANCE_RECORDED": approval.get("FINAL_ACCEPTANCE_RECORDED") is True,
            "TECHNICAL_WORK_COMPLETE_PENDING_APPROVAL": technical and not declared_formal,
            "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED": grants.get(
                "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED"
            )
            is True,
            "READY_AUTHORIZED": False,
            "MERGE_AUTHORIZED": False,
            "RELEASE_AUTHORIZED": False,
            "V09_03_AUTHORIZED": False,
            "TAG_AUTHORIZED": False,
            "CODE_COMPLIANCE_CLAIMED": False,
            "authorization_flags_all_false": not any(grants.get(key) is True for key in grants),
            "APPROVAL_BLOCKER": approval.get("BLOCKER_CODE"),
            "APPROVAL_SCOPE": approval.get("APPROVAL_SCOPE"),
            "OBTAINED_AUTHORIZATIONS": obtained,
            "MISSING_AUTHORIZATIONS": missing,
            "EVIDENCE_BINDING": binding_from_live(binding),
            "approval_items": {
                "A_P330_discrete_space_and_candidates": {
                    "P330_DISCRETE_PRODUCTION_APPROVAL": False,
                },
                "B_churchill_transitional_model": {
                    "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": False,
                },
                "C_independent_reference_geometry_amendment": {
                    "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL": grants.get(
                        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL"
                    )
                    is True,
                },
                "D_iec_admission_and_a3_a4_thresholds": {
                    "IEC_FINAL_ADMISSION_AUTHORIZED": grants.get("IEC_FINAL_ADMISSION_AUTHORIZED")
                    is True,
                    "A3_A4_THRESHOLD_FREEZE_AUTHORIZED": grants.get(
                        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED"
                    )
                    is True,
                },
                "E_multipass_return_loss": {"production_authorized": False},
            },
        }
    )
    if declared_formal:
        expected["REMAINING_BLOCKERS"] = [] if technical else ["TECHNICAL_ACCEPTANCE_INCOMPLETE"]
    else:
        expected["REMAINING_BLOCKERS"] = [
            code
            for code in (
                approval.get("BLOCKER_CODE"),
                None if technical else "TECHNICAL_ACCEPTANCE_INCOMPLETE",
            )
            if code
        ]
    return expected


def published_state(*, technical: bool, final: bool, rejected: bool) -> str:
    if rejected:
        return "REJECTED"
    if final:
        return "FINAL_ACCEPTANCE_RECORDED"
    if technical:
        return "TECHNICAL_ACCEPTANCE_PASS"
    return "TECHNICAL_ACCEPTANCE_INCOMPLETE"


def expected_published_package(
    *,
    report: dict,
    approval: dict,
    binding: dict,
    technical: bool,
    final: bool,
    rejected: bool,
    blockers: list[str],
) -> dict[str, Any]:
    expected = identity_from_report(report)
    obtained = list(FINAL_ITEMS) if final else []
    missing = [] if final else missing_final_authorizations()
    state = published_state(technical=technical, final=final, rejected=rejected)
    expected.update(
        {
            "PACKAGE_STATUS": "REJECTED" if rejected else "FINAL",
            "status": "DISK_APPROVAL_PACKAGE_MISMATCH" if rejected else state,
            "FORMAL_APPROVAL": final,
            "FINAL_ACCEPTANCE_RECORDED": final,
            "ENGINEERING_APPROVAL_REQUIRED": not final,
            "ENGINEERING_DECISION_RECORDED": final,
            "TECHNICAL_ACCEPTANCE_PASS": technical if not rejected else technical,
            "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED": final,
            "READY_AUTHORIZED": False,
            "MERGE_AUTHORIZED": False,
            "RELEASE_AUTHORIZED": False,
            "V09_03_AUTHORIZED": False,
            "TAG_AUTHORIZED": False,
            "authorization_flags_all_false": not final,
            "APPROVAL_BLOCKER": (
                "DISK_APPROVAL_PACKAGE_MISMATCH"
                if rejected
                else (None if final else (blockers[0] if blockers else "APPROVAL_RECORD_MISSING"))
            ),
            "OBTAINED_AUTHORIZATIONS": obtained,
            "MISSING_AUTHORIZATIONS": missing,
            "REMAINING_BLOCKERS": (
                ["DISK_APPROVAL_PACKAGE_MISMATCH"] if rejected else list(blockers)
            ),
            "EVIDENCE_BINDING": binding_from_live(binding),
            "approval_items": {
                "A_P330_discrete_space_and_candidates": {
                    "P330_DISCRETE_PRODUCTION_APPROVAL": False,
                },
                "B_churchill_transitional_model": {
                    "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": False,
                },
                "C_independent_reference_geometry_amendment": {
                    "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL": final,
                },
                "D_iec_admission_and_a3_a4_thresholds": {
                    "IEC_FINAL_ADMISSION_AUTHORIZED": final,
                    "A3_A4_THRESHOLD_FREEZE_AUTHORIZED": final,
                },
                "E_multipass_return_loss": {"production_authorized": False},
            },
        }
    )
    if final:
        expected["APPROVAL_SCOPE"] = ["engineering-final-acceptance"]
        expected["DECLARED_FORMAL_APPROVAL"] = True
        expected["DECLARED_FINAL_ACCEPTANCE_RECORDED"] = True
    del approval
    return expected


def validate_package(package: Any, expected: dict) -> list[str]:
    if not isinstance(package, dict):
        return ["PACKAGE_NOT_OBJECT"]
    mismatches = recursive_mismatches(package, expected)
    binding = package.get("EVIDENCE_BINDING")
    if (
        isinstance(binding, dict)
        and "COMPLETE" in binding
        and type(binding.get("COMPLETE")) is not bool
    ):
        mismatches.append("EVIDENCE_BINDING.COMPLETE")
    for field in BOOL_FIELDS:
        if field in package and type(package.get(field)) is not bool:
            mismatches.append(field)
    items = package.get("approval_items")
    if isinstance(items, dict):
        for _root, group, field in NESTED_BOOLS:
            node = items.get(group)
            if isinstance(node, dict) and field in node and type(node.get(field)) is not bool:
                mismatches.append(f"approval_items.{group}.{field}")
    # Preserve order while dropping duplicates.
    unique: list[str] = []
    for item in mismatches:
        if item not in unique:
            unique.append(item)
    return unique


def schema_mutations(expected: dict) -> list[tuple[str, Any]]:
    """Generate missing, wrong-type, and contradictory mutations from a state definition."""
    mutations: list[tuple[str, Any]] = []
    for key, value in expected.items():
        if key in {"approval_items", "EVIDENCE_BINDING"}:
            continue
        mutations.append((f"missing:{key}", ("pop", key)))
        if isinstance(value, bool):
            mutations.append((f"type:{key}", ("set", key, 1 if value else 0)))
            mutations.append((f"flip:{key}", ("set", key, not value)))
        elif value is None:
            mutations.append((f"value:{key}", ("set", key, "0" * 40)))
        elif isinstance(value, str):
            mutations.append((f"value:{key}", ("set", key, "mutated")))
    mutations.append(("binding-complete-int", ("bind", 1)))
    mutations.append(
        (
            "nested-p330",
            (
                "nested",
                "A_P330_discrete_space_and_candidates",
                "P330_DISCRETE_PRODUCTION_APPROVAL",
                True,
            ),
        )
    )
    return mutations
