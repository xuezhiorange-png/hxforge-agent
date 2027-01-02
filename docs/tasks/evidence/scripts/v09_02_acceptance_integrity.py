# ruff: noqa: E501
"""Acceptance integrity helpers for V09-02 evidence remediation.

Technical results and human engineering approval are separate. This module
does not grant approval, does not invent an approver, and does not change
thermal or hydraulic formulas.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import zipfile
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

REQUIRED_BENCHES = ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003")

A3_REQUIRED = (
    "h_tube",
    "h_shell",
    "r_wall",
    "r_fouling_inside",
    "r_fouling_outside",
    "U",
    "UA",
    "Q",
    "T_out_tube",
    "T_out_shell",
)
A4_REQUIRED = (
    "tube_internals_dp",
    "shell_internals_dp",
    "nozzle_tube_inlet_dp",
    "nozzle_tube_outlet_dp",
    "nozzle_shell_inlet_dp",
    "nozzle_shell_outlet_dp",
    "tube_return_dp",
    "tube_full_path_dp",
    "shell_full_path_dp",
)

A3_REL_QUANTITIES = frozenset(
    {
        "h_tube",
        "h_shell",
        "r_wall",
        "r_fouling_inside",
        "r_fouling_outside",
        "U",
        "UA",
    }
)
A3_UNITS = {
    "h_tube": "W/m2K",
    "h_shell": "W/m2K",
    "r_wall": "m2K/W",
    "r_fouling_inside": "m2K/W",
    "r_fouling_outside": "m2K/W",
    "U": "W/m2K",
    "UA": "W/K",
    "Q": "W",
    "T_out_tube": "K",
    "T_out_shell": "K",
}
A4_UNITS = {quantity: "Pa" for quantity in A4_REQUIRED}

REL_LIMIT = Decimal("0.01")
Q_ABS_FLOOR_W = Decimal("1")
T_ABS_LIMIT_K = Decimal("0.1")
DP_ABS_FLOOR_PA = Decimal("50")
DP_REL_LIMIT = Decimal("0.05")
# Identity residual for a sum of reported pascal terms. This is not an acceptance band.
CLOSURE_IDENTITY_PA = Decimal("0.05")

APPROVAL_GRANT_KEYS = (
    "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
    "IEC_FINAL_ADMISSION_AUTHORIZED",
    "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
    "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
    "READY_AUTHORIZED",
    "MERGE_AUTHORIZED",
    "RELEASE_AUTHORIZED",
    "V09_03_AUTHORIZED",
)

RECEIPT_FIELDS = (
    "TASK_ID",
    "APPROVED_COMMIT_SHA",
    "APPROVED_SOURCE_TREE_OR_SCOPE_DIGEST",
    "APPROVAL_SCOPE",
    "APPROVAL_SOURCE",
    "APPROVED_THRESHOLD_REGISTER_DIGEST",
    "APPROVED_REFERENCE_MANIFEST_DIGEST",
    "APPROVED_EVIDENCE_DIGEST",
    "APPROVAL_TIMESTAMP",
)

SCOPE_PATHS = (
    "src/hexagent/properties/coolprop_provider.py",
    "src/hexagent/exchangers/shell_tube/baffle_geometry/geometry.py",
    "src/hexagent/exchangers/shell_tube/task172_local_runtime/service.py",
    "src/hexagent/exchangers/shell_tube/task173_integrated_sizing/service.py",
    "prototypes/v09_thermal_rating/official_full_path_hydraulic_closure_v1.py",
    "prototypes/v09_thermal_rating/v09_02_fixed_full_rating_v1.py",
    "prototypes/v09_thermal_rating/v09_02_fixed_hydraulic_verification_v1.py",
    "prototypes/v09_thermal_rating/v09_independent_engineering_rating_kernel_v1.py",
)

SHELL_INTERNALS_REFERENCE_FIELD = (
    "hydraulic_results.shell_bell_delaware_dp_pa.dp_total_internals_pa"
)

G06_REQUIRED_CHECKS = (
    "clean_solve_success",
    "fouled_solve_success",
    "clean_energy_balance_pass",
    "fouled_energy_balance_pass",
    "clean_converged",
    "fouled_converged",
    "same_geometry_and_boundary",
    "scenario_identity_correct",
    "u_positive_finite",
    "zero_fouling_u_equal_or_not_applicable",
    "positive_fouling_u_decreases",
    "fouled_q_le_clean_q",
    "fouling_area_basis_consistent",
    "clean_fouled_verification_pass",
)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str | None:
    if not path.is_file() or path.stat().st_size == 0:
        return None
    return sha256_bytes(path.read_bytes())


def evidence_output_path(filename: str, default_dir: Path) -> Path:
    """Current execution output. Historical files stay put when the env dir is set."""
    raw = os.environ.get("HX_EVIDENCE_OUTPUT_DIR")
    directory = Path(raw) if raw else default_dir
    directory.mkdir(parents=True, exist_ok=True)
    return directory / filename


def execution_id_from_env() -> str | None:
    value = os.environ.get("HX_EVIDENCE_EXECUTION_ID")
    return value or None


def scope_digest(repo: Path, paths: tuple[str, ...] = SCOPE_PATHS) -> str:
    lines: list[str] = []
    for relative in paths:
        path = repo / relative
        digest = sha256_file(path)
        if digest is None:
            raise FileNotFoundError(relative)
        lines.append(f"{relative}\0{digest}")
    return sha256_bytes("\n".join(lines).encode("utf-8"))


def _finite_decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str) and value.strip().lower() in {
        "",
        "nan",
        "infinity",
        "+infinity",
        "-infinity",
        "inf",
        "+inf",
        "-inf",
        "null",
    }:
        return None
    try:
        number = Decimal(str(value))
    except Exception:
        return None
    if not number.is_finite():
        return None
    return number


def acceptance_row(row: Mapping[str, Any]) -> bool:
    if row.get("DIAGNOSTIC_ONLY") is True:
        return False
    return row.get("COUNT_TOWARD_ACCEPTANCE") is not False


def compare_values(
    *,
    quantity: str,
    reference: Any,
    actual: Any,
) -> dict[str, Any]:
    """Recompute one comparison. Stored STATUS is ignored."""
    ref = _finite_decimal(reference)
    act = _finite_decimal(actual)
    result: dict[str, Any] = {
        "QUANTITY": quantity,
        "REFERENCE_VALUE": None if ref is None else format(ref, "f"),
        "ACTUAL_VALUE": None if act is None else format(act, "f"),
        "SIGNED_ERROR": None,
        "ABS_ERROR": None,
        "REL_ERROR": None,
        "EFFECTIVE_TOLERANCE": None,
        "ZERO_REFERENCE_RULE": None,
        "INDEPENDENT_STATUS": "BLOCKED",
        "BLOCKER_CODE": None,
    }
    if ref is None or act is None:
        result["BLOCKER_CODE"] = "MISSING_OR_NONFINITE_VALUE"
        return result
    signed = act - ref
    result["SIGNED_ERROR"] = format(signed, "f")
    result["ABS_ERROR"] = format(abs(signed), "f")
    if quantity in A3_REL_QUANTITIES:
        if ref == 0:
            result["ZERO_REFERENCE_RULE"] = "ZERO_REFERENCE_EXACT_ONLY"
            result["EFFECTIVE_TOLERANCE"] = "ABS==0"
            if signed == 0:
                result["INDEPENDENT_STATUS"] = "PASS"
            else:
                result["INDEPENDENT_STATUS"] = "FAIL"
                result["BLOCKER_CODE"] = "ZERO_REFERENCE_MISMATCH"
            return result
        result["REL_ERROR"] = format(abs(signed) / abs(ref), "f")
        limit = REL_LIMIT * abs(ref)
        result["EFFECTIVE_TOLERANCE"] = format(limit, "f")
        if abs(signed) <= limit:
            result["INDEPENDENT_STATUS"] = "PASS"
        else:
            result["INDEPENDENT_STATUS"] = "FAIL"
            result["BLOCKER_CODE"] = "REL_LIMIT_EXCEEDED"
        return result
    if quantity == "Q":
        limit = max(Q_ABS_FLOOR_W, REL_LIMIT * abs(ref))
        rule = "max(1 W, 0.01*|Q_ref|)"
    elif quantity in {"T_out_tube", "T_out_shell"}:
        limit = T_ABS_LIMIT_K
        rule = "0.1 K"
    elif quantity in A4_REQUIRED:
        limit = max(DP_ABS_FLOOR_PA, DP_REL_LIMIT * abs(ref))
        rule = "max(50 Pa, 0.05*|dp_ref|)"
    else:
        result["BLOCKER_CODE"] = "UNKNOWN_QUANTITY"
        return result
    if ref == 0:
        result["ZERO_REFERENCE_RULE"] = rule
    else:
        result["REL_ERROR"] = format(abs(signed) / abs(ref), "f")
    result["EFFECTIVE_TOLERANCE"] = f"{rule} => {format(limit, 'f')}"
    if abs(signed) <= limit:
        result["INDEPENDENT_STATUS"] = "PASS"
    else:
        result["INDEPENDENT_STATUS"] = "FAIL"
        result["BLOCKER_CODE"] = "ABSOLUTE_LIMIT_EXCEEDED"
    return result


def _pressure_identity(parts: list[Decimal | None], total: Decimal | None) -> dict[str, Any]:
    if total is None or any(part is None for part in parts):
        return {"pass": False, "blocker": "CLOSURE_TERM_MISSING", "residual_pa": None}
    summed = sum(parts, Decimal(0))
    residual = abs(summed - total)
    return {
        "pass": residual <= CLOSURE_IDENTITY_PA,
        "blocker": None if residual <= CLOSURE_IDENTITY_PA else "PRESSURE_CLOSURE_MISMATCH",
        "residual_pa": format(residual, "f"),
        "sum_pa": format(summed, "f"),
        "total_pa": format(total, "f"),
    }


def pressure_closure(indexed: Mapping[str, Mapping[str, Any]], *, value_key: str) -> dict[str, Any]:
    def _val(quantity: str) -> Decimal | None:
        row = indexed.get(quantity)
        if row is None:
            return None
        return _finite_decimal(row.get(value_key))

    tube = _pressure_identity(
        [
            _val("tube_internals_dp"),
            _val("nozzle_tube_inlet_dp"),
            _val("nozzle_tube_outlet_dp"),
            _val("tube_return_dp"),
        ],
        _val("tube_full_path_dp"),
    )
    shell = _pressure_identity(
        [
            _val("shell_internals_dp"),
            _val("nozzle_shell_inlet_dp"),
            _val("nozzle_shell_outlet_dp"),
        ],
        _val("shell_full_path_dp"),
    )
    return {"tube": tube, "shell": shell, "pass": tube["pass"] and shell["pass"]}


def evaluate_matrix(
    rows: list[Mapping[str, Any]], required: tuple[str, ...], units: Mapping[str, str]
) -> dict[str, Any]:
    """Ignore stored STATUS, complete-bench lists, and pass counts."""
    blockers: list[str] = []
    by_bench: dict[str, dict[str, list[Mapping[str, Any]]]] = {}
    for row in rows:
        if not acceptance_row(row):
            continue
        bench = str(row.get("BENCH_ID") or "")
        quantity = str(row.get("QUANTITY") or "")
        by_bench.setdefault(bench, {}).setdefault(quantity, []).append(row)
    evaluated: list[dict[str, Any]] = []
    complete: list[str] = []
    for bench in REQUIRED_BENCHES:
        quantities = by_bench.get(bench, {})
        bench_pass = True
        for quantity in required:
            copies = quantities.get(quantity, [])
            if len(copies) == 0:
                blockers.append(f"MISSING:{bench}:{quantity}")
                bench_pass = False
                continue
            if len(copies) > 1:
                blockers.append(f"DUPLICATE:{bench}:{quantity}")
                bench_pass = False
                continue
            row = copies[0]
            unit = row.get("UNIT")
            if unit != units[quantity]:
                blockers.append(f"UNIT:{bench}:{quantity}:{unit}")
                bench_pass = False
                evaluated.append(
                    {
                        "BENCH_ID": bench,
                        "QUANTITY": quantity,
                        "INDEPENDENT_STATUS": "BLOCKED",
                        "BLOCKER_CODE": "WRONG_UNIT",
                    }
                )
                continue
            compared = compare_values(
                quantity=quantity,
                reference=row.get("REFERENCE_VALUE"),
                actual=row.get("ACTUAL_VALUE"),
            )
            compared["BENCH_ID"] = bench
            compared["UNIT"] = unit
            evaluated.append(compared)
            if compared["INDEPENDENT_STATUS"] != "PASS":
                blockers.append(f"{compared['BLOCKER_CODE']}:{bench}:{quantity}")
                bench_pass = False
        if bench not in quantities and bench not in REQUIRED_BENCHES:
            continue
        closure_rows = {
            quantity: copies[0] for quantity, copies in quantities.items() if len(copies) == 1
        }
        if required == A4_REQUIRED:
            for label, key in (("ACTUAL", "ACTUAL_VALUE"), ("REFERENCE", "REFERENCE_VALUE")):
                closure = pressure_closure(closure_rows, value_key=key)
                if not closure["pass"]:
                    blockers.append(f"PRESSURE_CLOSURE_{label}:{bench}")
                    bench_pass = False
        if bench_pass:
            complete.append(bench)
    extra_benches = sorted(set(by_bench) - set(REQUIRED_BENCHES))
    for bench in extra_benches:
        blockers.append(f"UNEXPECTED_BENCH:{bench}")
    return {
        "INDEPENDENT_STATUS_ROWS": evaluated,
        "COMPLETE_BENCH_IDS": complete,
        "PASS_COUNT": sum(1 for row in evaluated if row.get("INDEPENDENT_STATUS") == "PASS"),
        "REQUIRED_ROW_COUNT": len(REQUIRED_BENCHES) * len(required),
        "BLOCKERS": blockers,
        "PASS": complete == list(REQUIRED_BENCHES) and not blockers,
    }


def official_breakdown_for_acceptance(closure: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Return official breakdown only when the production closure itself passed."""
    if not isinstance(closure, Mapping):
        return None
    if closure.get("full_path_pass") is not True:
        return None
    if (
        closure.get("tube_property_valid") is not True
        or closure.get("shell_property_valid") is not True
    ):
        return None
    breakdown = closure.get("breakdown_pa")
    if not isinstance(breakdown, Mapping):
        return None
    required = (
        "tube_internals_dp",
        "shell_internals_dp",
        "nozzle_tube_inlet_dp",
        "nozzle_tube_outlet_dp",
        "nozzle_shell_inlet_dp",
        "nozzle_shell_outlet_dp",
        "tube_return_dp",
        "tube_full_path_dp",
        "shell_full_path_dp",
    )
    produced: dict[str, Any] = {}
    for key in required:
        number = _finite_decimal(breakdown.get(key))
        if number is None:
            return None
        produced[key] = number
    return produced


def verify_approval_receipt(
    receipt: Mapping[str, Any] | None,
    *,
    task_id: str,
    commit_sha: str,
    scope_digest_value: str,
    threshold_digest: str,
    reference_digest: str,
    evidence_digest: str,
) -> dict[str, Any]:
    grants = {key: False for key in APPROVAL_GRANT_KEYS}
    if receipt is None:
        return {
            "FORMAL_APPROVAL": False,
            "FINAL_ACCEPTANCE_RECORDED": False,
            "ENGINEERING_APPROVAL_REQUIRED": True,
            "ENGINEERING_DECISION_RECORDED": False,
            "BLOCKER_CODE": "APPROVAL_RECORD_MISSING",
            "DECLARED_AUTHORIZATIONS": [],
            "VERIFIED_AUTHORIZATIONS": [],
            "OBTAINED_AUTHORIZATIONS": [],
            "MISSING_AUTHORIZATIONS": [
                "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
                "IEC_FINAL_ADMISSION_AUTHORIZED",
                "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
                "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
            ],
            "grants": grants,
        }
    missing = [
        field
        for field in RECEIPT_FIELDS
        if field not in receipt or receipt.get(field) in (None, "")
    ]
    if missing:
        return {
            "FORMAL_APPROVAL": False,
            "FINAL_ACCEPTANCE_RECORDED": False,
            "ENGINEERING_APPROVAL_REQUIRED": True,
            "ENGINEERING_DECISION_RECORDED": False,
            "BLOCKER_CODE": "APPROVAL_RECORD_INCOMPLETE",
            "missing_fields": missing,
            "DECLARED_AUTHORIZATIONS": [],
            "VERIFIED_AUTHORIZATIONS": [],
            "OBTAINED_AUTHORIZATIONS": [],
            "MISSING_AUTHORIZATIONS": [
                "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
                "IEC_FINAL_ADMISSION_AUTHORIZED",
                "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
                "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
            ],
            "grants": grants,
        }
    if receipt.get("TASK_ID") != task_id:
        blocker = "APPROVAL_TASK_MISMATCH"
    elif receipt.get("APPROVED_COMMIT_SHA") != commit_sha:
        blocker = "APPROVAL_HEAD_MISMATCH"
    elif receipt.get("APPROVED_SOURCE_TREE_OR_SCOPE_DIGEST") != scope_digest_value:
        blocker = "APPROVAL_SCOPE_DIGEST_MISMATCH"
    elif receipt.get("APPROVED_THRESHOLD_REGISTER_DIGEST") != threshold_digest:
        blocker = "APPROVAL_THRESHOLD_DIGEST_MISMATCH"
    elif receipt.get("APPROVED_REFERENCE_MANIFEST_DIGEST") != reference_digest:
        blocker = "APPROVAL_REFERENCE_DIGEST_MISMATCH"
    elif receipt.get("APPROVED_EVIDENCE_DIGEST") != evidence_digest:
        blocker = "APPROVAL_EVIDENCE_DIGEST_MISMATCH"
    else:
        blocker = None
    raw_grants = receipt.get("grants") if isinstance(receipt.get("grants"), Mapping) else {}
    declared = [key for key in APPROVAL_GRANT_KEYS if raw_grants.get(key) is True]
    declared_flags = {key: raw_grants.get(key) is True for key in APPROVAL_GRANT_KEYS}
    if blocker is None:
        blocker = approval_timestamp_blocker(receipt.get("APPROVAL_TIMESTAMP"))
    if blocker is None:
        blocker = approval_source_blocker(receipt.get("APPROVAL_SOURCE"), receipt=receipt)
    if blocker is None:
        blocker = approval_scope_blocker(receipt.get("APPROVAL_SCOPE"), declared_flags)
    final_items = (
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
        "IEC_FINAL_ADMISSION_AUTHORIZED",
        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
        "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
    )
    if (
        blocker is None
        and declared_flags["ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED"]
        and any(declared_flags[key] is not True for key in final_items)
    ):
        blocker = "PARTIAL_ENGINEERING_AUTHORIZATION"
    verified = blocker is None
    if verified:
        for key in APPROVAL_GRANT_KEYS:
            grants[key] = declared_flags[key]
    obtained = [key for key in final_items if grants[key] is True]
    missing_grants = [key for key in final_items if grants[key] is not True]
    formal = verified and not missing_grants
    final_recorded = formal
    return {
        "FORMAL_APPROVAL": formal,
        "FINAL_ACCEPTANCE_RECORDED": final_recorded,
        "ENGINEERING_APPROVAL_REQUIRED": not formal,
        "ENGINEERING_DECISION_RECORDED": verified,
        "BLOCKER_CODE": blocker,
        "APPROVAL_SOURCE": receipt.get("APPROVAL_SOURCE"),
        "APPROVAL_TIMESTAMP": receipt.get("APPROVAL_TIMESTAMP"),
        "APPROVAL_SCOPE": receipt.get("APPROVAL_SCOPE"),
        "DECLARED_AUTHORIZATIONS": declared,
        "VERIFIED_AUTHORIZATIONS": obtained,
        "OBTAINED_AUTHORIZATIONS": obtained,
        "MISSING_AUTHORIZATIONS": missing_grants,
        "grants": grants,
    }


def generator_accepted(
    *,
    returncode: int | None,
    output_path: Path | None,
    execution_id: str,
    file_execution_id: str | None,
    parsed: bool,
) -> dict[str, Any]:
    if returncode is None:
        return {"accepted": False, "BLOCKER_CODE": "GENERATOR_EXIT_MISSING"}
    if returncode != 0:
        return {
            "accepted": False,
            "BLOCKER_CODE": "GENERATOR_NONZERO_EXIT",
            "returncode": returncode,
        }
    if output_path is None or not output_path.is_file() or output_path.stat().st_size == 0:
        return {"accepted": False, "BLOCKER_CODE": "GENERATOR_OUTPUT_MISSING"}
    if not parsed:
        return {"accepted": False, "BLOCKER_CODE": "GENERATOR_OUTPUT_UNPARSEABLE"}
    if file_execution_id != execution_id:
        return {"accepted": False, "BLOCKER_CODE": "STALE_EXECUTION_IDENTITY"}
    return {"accepted": True, "BLOCKER_CODE": None}


def g06_row_passes(checks: Mapping[str, Any]) -> bool:
    return all(checks.get(name) is True for name in G06_REQUIRED_CHECKS)


def g06_bundle_status(bench_checks: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    missing = [bench for bench in REQUIRED_BENCHES if bench not in bench_checks]
    failed = [
        bench
        for bench in REQUIRED_BENCHES
        if bench in bench_checks and not g06_row_passes(bench_checks[bench])
    ]
    closed = not missing and not failed
    return {
        "G06_THERMAL_VERIFICATION_PASS": closed,
        "G06_STATUS": "CLOSED" if closed else "BLOCKED",
        "MISSING_BENCHES": missing,
        "FAILED_BENCHES": failed,
    }


KNOWN_TASK174_TOPOLOGY = "UNSUPPORTED_TOPOLOGY:configuration"
AUTHORITY_REFERENCE_DIRS = (
    "docs/tasks/evidence/iec",
    "docs/tasks/evidence/iec-amended-r3",
)


def reference_write_allowed(output_dir: Path, repo: Path) -> dict[str, Any]:
    """Refuse a regeneration directory that is, or contains, a registered reference tree."""
    resolved = output_dir.resolve()
    for relative in AUTHORITY_REFERENCE_DIRS:
        authority = (repo / relative).resolve()
        if resolved == authority or authority in resolved.parents or resolved in authority.parents:
            return {
                "allowed": False,
                "BLOCKER_CODE": "REFERENCE_OUTPUT_POINTS_AT_AUTHORITY",
                "output_dir": str(resolved),
                "authority_dir": str(authority),
            }
    return {"allowed": True, "BLOCKER_CODE": None, "output_dir": str(resolved)}


def numeric_leaves(value: Any, prefix: str = "") -> dict[str, str]:
    found: dict[str, str] = {}
    if isinstance(value, bool) or value is None:
        return found
    if isinstance(value, (int, float, Decimal)):
        found[prefix] = format(Decimal(str(value)), "f")
        return found
    if isinstance(value, Mapping):
        for key, item in value.items():
            child = f"{prefix}.{key}" if prefix else str(key)
            found.update(numeric_leaves(item, child))
        return found
    if isinstance(value, list):
        for index, item in enumerate(value):
            found.update(numeric_leaves(item, f"{prefix}[{index}]"))
    return found


def compare_reference_payload(
    registered: Mapping[str, Any], regenerated: Mapping[str, Any]
) -> dict[str, Any]:
    left = numeric_leaves(registered)
    right = numeric_leaves(regenerated)
    missing = sorted(set(left) - set(right))
    extra = sorted(set(right) - set(left))
    changed = sorted(key for key in set(left) & set(right) if left[key] != right[key])
    identical = not missing and not extra and not changed
    return {
        "NUMERICAL_PAYLOAD_IDENTICAL": identical,
        "missing_paths": missing[:20],
        "extra_paths": extra[:20],
        "changed_paths": changed[:20],
        "changed_count": len(changed),
    }


def _sheet_members(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {
            info.filename: archive.read(info.filename)
            for info in archive.infolist()
            if info.filename != "docProps/core.xml"
        }


def _formulas(data: bytes) -> dict[str, str]:
    formulas: dict[str, str] = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if not name.startswith("xl/worksheets/") or not name.endswith(".xml"):
                continue
            root = ElementTree.fromstring(archive.read(name))
            for cell in root.iter():
                if not cell.tag.endswith("}c"):
                    continue
                ref = cell.attrib.get("r", "")
                formula = None
                for child in cell:
                    if child.tag.endswith("}f"):
                        formula = child.text or ""
                if formula is not None:
                    formulas[f"{name}:{ref}"] = formula
    return formulas


def compare_workbooks(registered: Path, regenerated: Path) -> dict[str, Any]:
    if not registered.is_file() or not regenerated.is_file():
        return {
            "BYTE_IDENTICAL": False,
            "WORKSHEET_CONTENT_IDENTICAL": False,
            "FORMULA_IDENTICAL": False,
            "BLOCKER_CODE": "CALCULATION_BOOK_MISSING",
        }
    left = registered.read_bytes()
    right = regenerated.read_bytes()
    left_sheets = _sheet_members(left)
    right_sheets = _sheet_members(right)
    left_formulas = _formulas(left)
    right_formulas = _formulas(right)
    return {
        "BYTE_IDENTICAL": left == right,
        "WORKSHEET_CONTENT_IDENTICAL": left_sheets == right_sheets,
        "FORMULA_IDENTICAL": left_formulas == right_formulas,
        "registered_formula_count": len(left_formulas),
        "regenerated_formula_count": len(right_formulas),
        "BLOCKER_CODE": None
        if left_sheets == right_sheets and left_formulas == right_formulas
        else "WORKBOOK_CONTENT_MISMATCH",
    }


def evaluate_reference_execution(
    *,
    inner_exit: int | None,
    outer_exit: int | None,
    reported_status: str | None,
    execution_id: str,
    required_files: list[Mapping[str, Any]],
    consistency_pass: bool,
) -> dict[str, Any]:
    """Reject stale, partial, or nested-failure reference regeneration."""
    blockers: list[str] = []
    if inner_exit is None:
        blockers.append("INNER_CALCULATOR_EXIT_MISSING")
    elif inner_exit != 0:
        blockers.append("INNER_CALCULATOR_NONZERO")
    if outer_exit is None:
        blockers.append("OUTER_GENERATOR_EXIT_MISSING")
    elif outer_exit != 0:
        blockers.append("OUTER_GENERATOR_NONZERO")
    if inner_exit not in (None, 0) and outer_exit == 0:
        blockers.append("INNER_FAILED_OUTER_ZERO")
    if reported_status != "PASS":
        blockers.append(f"GENERATOR_REPORTED_STATUS={reported_status}")
    if reported_status == "PARTIAL" and outer_exit == 0:
        blockers.append("PARTIAL_STATUS_WITH_ZERO_EXIT")
    for item in required_files:
        name = str(item.get("name") or "")
        if item.get("present") is not True:
            blockers.append(f"CURRENT_OUTPUT_MISSING:{name}")
            continue
        if item.get("execution_id") != execution_id:
            blockers.append(f"STALE_OR_FOREIGN_OUTPUT:{name}")
    if not consistency_pass:
        blockers.append("REFERENCE_CONSISTENCY_FAIL")
    return {
        "INNER_CALCULATOR_EXIT_CODE": inner_exit,
        "OUTER_GENERATOR_EXIT_CODE": outer_exit,
        "GENERATOR_REPORTED_STATUS": reported_status,
        "CURRENT_OUTPUT_VERIFIED": not any(
            code.startswith("CURRENT_OUTPUT_MISSING") or code.startswith("STALE_OR_FOREIGN_OUTPUT")
            for code in blockers
        ),
        "FINAL_GATE_RESULT": "PASS" if not blockers else "FAIL",
        "BLOCKERS": blockers,
    }


def classify_task174(
    *,
    status: str | None,
    blockers: list[str] | tuple[str, ...],
    exception_message: str | None,
) -> dict[str, Any]:
    """Separate the known multipass topology limit from an unexpected Task174 failure."""
    blocker_list = [str(item) for item in blockers]
    if status == "SUCCESS":
        return {"TASK174_STATUS": status, "CLASS": "SUCCESS", "KNOWN_CAPABILITY_LIMITATION": False}
    known = (
        status == "BLOCKED"
        and "TASK174_MATERIALIZATION:ValueError" in blocker_list
        and exception_message is not None
        and KNOWN_TASK174_TOPOLOGY in exception_message
    )
    if known:
        return {
            "TASK174_STATUS": "BLOCKED",
            "CLASS": "KNOWN_CAPABILITY_LIMITATION",
            "KNOWN_CAPABILITY_LIMITATION": True,
            "exception_message": exception_message,
        }
    return {
        "TASK174_STATUS": status,
        "CLASS": "UNEXPECTED_OR_UNCLASSIFIED_FAILURE",
        "KNOWN_CAPABILITY_LIMITATION": False,
        "exception_message": exception_message,
        "blockers": blocker_list,
    }


def limited_hydraulic_acceptance(
    *,
    task027_policy: str | None,
    task029_success: bool | None,
    official_full_path_pass: bool | None,
    limited_churchill_used: bool | None,
    a4_independent_pass: bool | None,
) -> dict[str, Any]:
    """The limited path may pass while Task027 and Task029 stay blocked."""
    blockers: list[str] = []
    if official_full_path_pass is not True:
        blockers.append("OFFICIAL_LIMITED_PATH_FAIL")
    if limited_churchill_used is not True:
        blockers.append("LIMITED_CHURCHILL_NOT_USED")
    if a4_independent_pass is not True:
        blockers.append("A4_INDEPENDENT_GATE_FAIL")
    return {
        "LIMITED_PATH_ACCEPTANCE_PASS": not blockers,
        "TASK027_TRANSITIONAL_POLICY": task027_policy,
        "TASK029_FORMAL_SUCCESS": task029_success,
        "TASK027_REWRITTEN_TO_SUCCESS": False,
        "TASK029_REWRITTEN_TO_SUCCESS": False,
        "BLOCKERS": blockers,
    }


def separate_acceptance_gates(
    *,
    numerical_pass: bool,
    technical_pass: bool,
    approval_pass: bool,
) -> dict[str, bool]:
    return {
        "NUMERICAL_COMPARISON_PASS": numerical_pass,
        "TECHNICAL_EVIDENCE_GATE_PASS": technical_pass,
        "ENGINEERING_APPROVAL_GATE_PASS": approval_pass,
        "FINAL_ACCEPTANCE_GATE_PASS": technical_pass and approval_pass,
    }


def load_receipt(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"_unreadable": True}
    if not isinstance(payload, dict):
        return {"_unreadable": True}
    return payload


# Pinned identities from the approved freeze baseline and the R2 isolation audit.
# These digests are not recomputed from whatever file is currently on disk.
A1_FROZEN_SHA256 = "1d9c088836f9e49f635c4f8ab98fcf299f4cf0fe2f37b3e049941bd1616b4628"
A2_FROZEN_SHA256 = "e03b39f04195ab19342a66f92d7340345fcf41a3474faa8bd585f5dc41be4db1"
A1_A2_FREEZE_RECORD_SHA256 = "89961aca9c364bcb779ba2886e7b31f32a393c7192f4a2ffc3e670d9e2d26135"
A1_REFERENCE_PATH = "docs/tasks/evidence/V09-02-a1-analytic-epsilon-ntu-reference-r2.json"
A2_REFERENCE_PATH = "docs/tasks/evidence/V09-02-a2-f-factor-reference-r3.json"
A1_A2_FREEZE_RECORD_PATH = "docs/tasks/evidence/V09-02-a1-a2-frozen-reference-r1.json"
IEC_MANIFEST_PATH = "docs/tasks/evidence/V09-02-iec-review-and-sha256-manifest-r4.json"
IEC_MANIFEST_FILE_COUNT = 15
R0_PINNED_MATRIX_HASH = "02c6bbad1cb3b301185afc7708289482deded797f2213d7a89e63c2c324cbfe2"
P330_HISTORICAL_SHA256 = {
    "docs/tasks/evidence/V09-02-p330-envelope-domain-r1.json": (
        "7790915639fe226a039ed5818fce2d5d28f4c6fed36f9c0ae1e45d455e197e84"
    ),
    "docs/tasks/evidence/V09-02-p330-structural-design-r1.json": (
        "7be8ddc745afe81ef5fe0f9244dfa1ac34bc2c05c367b151b08eaa37342eae3e"
    ),
    "docs/tasks/evidence/V09-02-p330-candidates-abc-r1.json": (
        "984de31ff5cc7b20c7d95b757b7d771239eda6631038c1d995af6785a8d93e44"
    ),
}
CROSS_ENTRY_SLOTS = ("P220", "P250", "P275", "P330", "N1", "N2")
CROSS_ENTRY_ENTRIES = ("I1_CLI", "I2_SYNC_API", "I3_STREAM_API")
REGRESSION_CASES = ("P1_250kW", "P2", "P3", "R0_V09_330kW", "N2_infeasible")
REGRESSION_ENGINES = ("kernel_v1", "kernel_v09_fakheri")
ENGINEERING_APPROVAL_ITEMS = (
    "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
    "IEC_FINAL_ADMISSION_AUTHORIZED",
    "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
    "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
)
REQUIRED_FINAL_SCOPE = "engineering-final-acceptance"
REVIEW_ONLY_SCOPES = frozenset({"technical-evidence", "review-only", "review"})
PLACEHOLDER_APPROVAL_SOURCES = frozenset(
    {"", "external-record", "placeholder", "todo", "none", "n/a", "self"}
)
PLACEHOLDER_AUTHORIZATION_BASES = frozenset(
    {"", "placeholder", "todo", "none", "n/a", "self", "external-record"}
)
APPROVAL_CLOCK_SKEW_SECONDS = 300
APPROVAL_TIMESTAMP_NOT_BEFORE = datetime(2020, 1, 1, tzinfo=UTC)
OFFICIAL_PRODUCTION_PRODUCER = "run_bench_full_rating"
OFFICIAL_RATING_ENGINE = "kernel_v09_fakheri"
V09_THERMAL_AUTHORITY_PREFIX = "V09-INDEPENDENT"
GITHUB_SOURCE_RE = re.compile(r"^github:[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#[A-Za-z0-9._-]+$")
HTTPS_GITHUB_SOURCE_RE = re.compile(
    r"^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/"
    r"(?:issues|pull|commit|discussions)/[A-Za-z0-9._-]+$"
)
OWNER_RECORD_SOURCE_RE = re.compile(r"^owner-record:[^#]+#[A-Za-z0-9._-]+$")

A3_REFERENCE_FIELDS = {
    "Q": "thermal_results.q_w",
    "h_tube": "thermal_results.hi_w_m2_k",
    "h_shell": "thermal_results.ho_w_m2_k",
    "r_wall": "thermal_results.r_wall_m2_k_w",
    "r_fouling_inside": "thermal_results.r_fouling_inside_m2_k_w",
    "r_fouling_outside": "thermal_results.r_fouling_outside_m2_k_w",
    "U": "thermal_results.u_clean_outer_w_m2_k",
    "UA": "thermal_results.ua_w_per_k",
    "T_out_tube": "thermal_results.t_out_tube_k",
    "T_out_shell": "thermal_results.t_out_shell_k",
}
A4_REFERENCE_FIELDS = {
    "tube_internals_dp": "hydraulic_results.tube_internals.dp_internals_pa",
    "shell_internals_dp": "hydraulic_results.shell_bell_delaware_dp_pa.dp_total_internals_pa",
    "nozzle_tube_inlet_dp": "hydraulic_results.four_nozzles.tube_inlet.dp_pa",
    "nozzle_tube_outlet_dp": "hydraulic_results.four_nozzles.tube_outlet.dp_pa",
    "nozzle_shell_inlet_dp": "hydraulic_results.four_nozzles.shell_inlet.dp_pa",
    "nozzle_shell_outlet_dp": "hydraulic_results.four_nozzles.shell_outlet.dp_pa",
    "tube_return_dp": "hydraulic_results.tube_return.dp_return_pa",
    "tube_full_path_dp": "hydraulic_results.dp_tube_full_path_pa",
    "shell_full_path_dp": "hydraulic_results.dp_shell_full_path_pa",
}
A3_ACTUAL_FIELDS = {
    "Q": "kernel_clean.q_w",
    "h_tube": "kernel_clean.tube_htc_w_m2_k",
    "h_shell": "kernel_clean.shell_htc_w_m2_k",
    "r_wall": "kernel_clean.resistance.r_wall_m2_k_w",
    "r_fouling_inside": "kernel_clean.resistance.r_fouling_inside_m2_k_w",
    "r_fouling_outside": "kernel_clean.resistance.r_fouling_outside_m2_k_w",
    "U": "kernel_clean.resistance.u_clean_outer_w_m2_k",
    "UA": "kernel_clean.ua_w_per_k",
    "T_out_tube": "kernel_clean.tube_outlet_t_k",
    "T_out_shell": "kernel_clean.shell_outlet_t_k",
}
G06_IDENTITY_FIELDS = (
    "geometry_identity",
    "area_outer_m2",
    "physical_tube_count",
    "tube_pass_count",
    "tube_od_m",
    "tube_length_m",
    "shell_id_m",
    "baffle_count",
    "baffle_spacing_m",
    "arrangement",
    "tube_inlet_temperature_k",
    "shell_inlet_temperature_k",
    "tube_inlet_pressure_pa",
    "shell_inlet_pressure_pa",
    "tube_mass_flow_kg_s",
    "shell_mass_flow_kg_s",
    "tube_fluid",
    "shell_fluid",
    "property_provider",
)
RUNTIME_EVIDENCE_FILES = (
    "V09-02-r0-v08-exact-replay-witness-r1.json",
    "V09-02-frozen-iec-manifest-verify-r1.json",
    "V09-02-independent-reference-execution-r1.json",
    "V09-02-a3-production-comparison-matrix-r1.json",
    "V09-02-a4-production-comparison-matrix-r1.json",
    "V09-02-iec-production-actual-results-r1.json",
    "V09-02-g06-fouling-actual-solve.json",
    "V09-02-bench-002-churchill-actual-results-r1.json",
    "V09-02-cross-entry-acceptance-matrix-r1.json",
    "V09-02-engineering-regression-v08-vs-v09-r1.json",
    "reference-regen/IEC-BENCH-001-reference.json",
    "reference-regen/IEC-BENCH-002-reference.json",
    "reference-regen/IEC-BENCH-003-reference.json",
    "reference-regen/IEC-BENCH-001-calculation-book.xlsx",
    "reference-regen/IEC-BENCH-002-calculation-book.xlsx",
    "reference-regen/IEC-BENCH-003-calculation-book.xlsx",
    "reference-regen/IEC-BENCH-AMENDED-MANIFEST.json",
)
AUTHORITY_SOURCE_PATHS = SCOPE_PATHS + (
    "docs/tasks/evidence/scripts/v09_02_actual_evidence_closure.py",
    "docs/tasks/evidence/scripts/v09_02_acceptance_integrity.py",
    "docs/tasks/evidence/scripts/v09_02_consolidated_engineering_approval_package.py",
    "docs/tasks/evidence/scripts/v09_02_iec_bench_production_execution.py",
    "docs/tasks/evidence/scripts/v09_02_g06_fouling_solve_verification.py",
    "docs/tasks/evidence/candidate/V09-02-accuracy-threshold-register-candidate-r1.json",
    IEC_MANIFEST_PATH,
    A1_REFERENCE_PATH,
    A2_REFERENCE_PATH,
    "docs/tasks/evidence/iec-amended-r3/IEC-BENCH-001-reference.json",
    "docs/tasks/evidence/iec-amended-r3/IEC-BENCH-002-reference.json",
    "docs/tasks/evidence/iec-amended-r3/IEC-BENCH-003-reference.json",
)


def nested_get(payload: Any, dotted: str) -> Any:
    current = payload
    for part in dotted.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return None
        current = current[part]
    return current


def values_equal(left: Any, right: Any) -> bool:
    left_n = _finite_decimal(left)
    right_n = _finite_decimal(right)
    if left_n is None or right_n is None:
        return left == right and left is not None
    return left_n == right_n


def approval_timestamp_blocker(value: Any, *, now: datetime | None = None) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return "APPROVAL_TIMESTAMP_INVALID"
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return "APPROVAL_TIMESTAMP_INVALID"
    if parsed.tzinfo is None:
        return "APPROVAL_TIMESTAMP_INVALID"
    current = now or datetime.now(UTC)
    if parsed < APPROVAL_TIMESTAMP_NOT_BEFORE:
        return "APPROVAL_TIMESTAMP_INVALID"
    if parsed > current + timedelta(seconds=APPROVAL_CLOCK_SKEW_SECONDS):
        return "APPROVAL_TIMESTAMP_IN_FUTURE"
    return None


def _source_record_id(source: str) -> str | None:
    if OWNER_RECORD_SOURCE_RE.match(source):
        return source.rsplit("#", 1)[1]
    if GITHUB_SOURCE_RE.match(source):
        return source.rsplit("#", 1)[1]
    if HTTPS_GITHUB_SOURCE_RE.match(source):
        return source.rstrip("/").rsplit("/", 1)[1]
    return None


def approval_source_blocker(
    value: Any,
    *,
    source_root: Path | None = None,
    receipt: Mapping[str, Any] | None = None,
) -> str | None:
    if not isinstance(value, str):
        return "APPROVAL_SOURCE_UNVERIFIABLE"
    text = value.strip()
    if text.lower() in PLACEHOLDER_APPROVAL_SOURCES:
        return "APPROVAL_SOURCE_UNVERIFIABLE"
    record_id = _source_record_id(text)
    if record_id is None:
        return "APPROVAL_SOURCE_UNVERIFIABLE"
    if not isinstance(receipt, Mapping):
        return "APPROVAL_SOURCE_UNVERIFIABLE"
    locator = receipt.get("APPROVAL_SOURCE_RECORD")
    if not isinstance(locator, str) or not locator.strip():
        return "APPROVAL_SOURCE_UNVERIFIABLE"
    root = source_root or Path(os.environ.get("HX_APPROVAL_SOURCE_ROOT") or ".")
    path = Path(locator)
    if not path.is_absolute():
        path = root / locator
    payload, blocker = load_json_file(path)
    if blocker or payload is None:
        return "APPROVAL_SOURCE_UNVERIFIABLE"
    basis = str(payload.get("authorization_basis") or "").strip()
    if (
        str(payload.get("record_id") or "") != record_id
        or basis.lower() in PLACEHOLDER_AUTHORIZATION_BASES
        or payload.get("TASK_ID") != "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE"
        or payload.get("APPROVAL_SOURCE") != text
        or payload.get("decision") != "APPROVED"
        or payload.get("APPROVAL_SCOPE") != ["engineering-final-acceptance"]
    ):
        return "APPROVAL_SOURCE_UNVERIFIABLE"
    return None


def approval_scope_blocker(scope: Any, grants: Mapping[str, bool]) -> str | None:
    if isinstance(scope, str):
        items = [scope]
    elif isinstance(scope, list) and all(isinstance(item, str) for item in scope):
        items = list(scope)
    else:
        return "APPROVAL_SCOPE_INVALID"
    normalized = {item.strip() for item in items if item.strip()}
    if not normalized:
        return "APPROVAL_SCOPE_INVALID"
    wants_final = grants.get("ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED") is True
    if wants_final and REQUIRED_FINAL_SCOPE not in normalized:
        return "APPROVAL_SCOPE_INSUFFICIENT"
    if wants_final and normalized <= REVIEW_ONLY_SCOPES:
        return "APPROVAL_SCOPE_INSUFFICIENT"
    return None


def verify_pinned_file(repo: Path, relative: str, expected: str) -> dict[str, Any]:
    path = repo / relative
    actual = sha256_file(path)
    return {
        "path": relative,
        "expected_sha256": expected,
        "actual_sha256": actual,
        "match": actual == expected,
        "present": path.is_file(),
    }


def verify_a1_a2_frozen(repo: Path) -> dict[str, Any]:
    rows = [
        verify_pinned_file(repo, A1_REFERENCE_PATH, A1_FROZEN_SHA256),
        verify_pinned_file(repo, A2_REFERENCE_PATH, A2_FROZEN_SHA256),
        verify_pinned_file(repo, A1_A2_FREEZE_RECORD_PATH, A1_A2_FREEZE_RECORD_SHA256),
    ]
    blockers = [f"FROZEN_HASH_MISMATCH:{row['path']}" for row in rows if not row["match"]]
    return {
        "A1_A2_FROZEN_EVIDENCE_UNCHANGED": not blockers,
        "A1_ACTUAL_HASH_VERIFIED": rows[0]["match"],
        "A2_ACTUAL_HASH_VERIFIED": rows[1]["match"],
        "rows": rows,
        "BLOCKERS": blockers,
    }


def verify_iec_manifest_set(repo: Path) -> dict[str, Any]:
    manifest_path = repo / IEC_MANIFEST_PATH
    blockers: list[str] = []
    if not manifest_path.is_file():
        return {"FROZEN_IEC_MANIFEST_MATCH": False, "BLOCKERS": ["IEC_MANIFEST_MISSING"]}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files") or []
    paths = [str(row.get("path") or "") for row in files]
    if len(files) != IEC_MANIFEST_FILE_COUNT:
        blockers.append(f"IEC_MANIFEST_COUNT={len(files)}")
    if len(paths) != len(set(paths)):
        blockers.append("IEC_MANIFEST_DUPLICATE_PATH")
    mismatches = []
    for row in files:
        relative = str(row.get("path") or "")
        expected = str(row.get("sha256") or "")
        actual = sha256_file(repo / relative)
        if actual != expected:
            mismatches.append(relative)
            blockers.append(f"IEC_MANIFEST_MISMATCH:{relative}")
    return {
        "FROZEN_IEC_MANIFEST_MATCH": not blockers,
        "FROZEN_IEC_FILE_COUNT": len(files),
        "mismatches": mismatches,
        "BLOCKERS": blockers,
    }


def verify_p330_historical(repo: Path) -> dict[str, Any]:
    rows = [
        verify_pinned_file(repo, relative, digest)
        for relative, digest in P330_HISTORICAL_SHA256.items()
    ]
    blockers = [
        f"P330_HISTORICAL_IDENTITY_MISMATCH:{row['path']}" for row in rows if not row["match"]
    ]
    envelope = {}
    envelope_path = repo / "docs/tasks/evidence/V09-02-p330-envelope-domain-r1.json"
    if envelope_path.is_file():
        envelope = json.loads(envelope_path.read_text(encoding="utf-8"))
    qualified = [row for row in envelope.get("rows") or [] if row.get("joint_qualified") is True]
    if envelope.get("execution_identity") != "OFFICIAL_V09":
        blockers.append("P330_HISTORICAL_EXECUTION_IDENTITY")
    if len(qualified) < 1:
        blockers.append("P330_NO_JOINT_QUALIFIED_CANDIDATE")
    return {
        "historical_fixed_design_envelope": True,
        "P330_ACTUAL_JOINT_QUALIFIED_COUNT": len(qualified),
        "rows": rows,
        "BLOCKERS": blockers,
        "PASS": not blockers,
    }


def load_json_file(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.is_file() or path.stat().st_size == 0:
        return None, "GENERATOR_OUTPUT_MISSING"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None, "GENERATOR_OUTPUT_UNPARSEABLE"
    if not isinstance(payload, dict):
        return None, "GENERATOR_OUTPUT_UNPARSEABLE"
    return payload, None


def accept_current_output(
    *,
    returncode: int | None,
    path: Path,
    execution_id: str,
    required_fields: tuple[str, ...] = (),
) -> dict[str, Any]:
    payload, parse_blocker = load_json_file(path)
    accepted = generator_accepted(
        returncode=returncode,
        output_path=path,
        execution_id=execution_id,
        file_execution_id=None if payload is None else payload.get("EXECUTION_ID"),
        parsed=payload is not None,
    )
    blockers: list[str] = []
    if not accepted["accepted"]:
        blockers.append(str(accepted["BLOCKER_CODE"]))
    if parse_blocker and parse_blocker not in blockers:
        blockers.append(parse_blocker)
    if payload is not None:
        missing = [field for field in required_fields if field not in payload]
        if missing:
            blockers.append("REQUIRED_FIELDS_MISSING:" + ",".join(missing))
    return {
        "accepted": not blockers,
        "payload": payload or {},
        "BLOCKERS": blockers,
        "BLOCKER_CODE": None if not blockers else blockers[0],
    }


def registered_reference_path(repo: Path, bench_id: str) -> Path:
    return repo / "docs/tasks/evidence/iec-amended-r3" / f"{bench_id}-reference.json"


def evaluate_matrix_against_authority(
    *,
    matrix: Mapping[str, Any],
    required: tuple[str, ...],
    units: Mapping[str, str],
    reference_fields: Mapping[str, str],
    actual_fields: Mapping[str, str] | None,
    repo: Path,
    execution_id: str,
    production: Mapping[str, Any] | None,
    label: str,
) -> dict[str, Any]:
    rows = list(matrix.get("rows") or [])
    independent = evaluate_matrix(rows, required, units)
    blockers = list(independent.get("BLOCKERS") or [])
    if matrix.get("EXECUTION_ID") != execution_id:
        blockers.append(f"{label}_MATRIX_EXECUTION_ID")
    if production is None:
        blockers.append(f"{label}_PRODUCTION_SNAPSHOT_MISSING")
        production = {}
    elif production.get("EXECUTION_ID") != execution_id:
        blockers.append(f"{label}_PRODUCTION_EXECUTION_ID")
    benches = production.get("benches") if isinstance(production.get("benches"), Mapping) else {}
    for row in rows:
        if not acceptance_row(row):
            continue
        bench = str(row.get("BENCH_ID") or "")
        quantity = str(row.get("QUANTITY") or "")
        prefix = f"{label}:{bench}:{quantity}"
        if row.get("ACTUAL_EXECUTION_ID") != execution_id:
            blockers.append(f"{prefix}:ACTUAL_EXECUTION_ID")
        expected_source = f"iec-amended-r3/{bench}-reference.json"
        if row.get("REFERENCE_SOURCE") != expected_source:
            blockers.append(f"{prefix}:REFERENCE_SOURCE")
        ref_path = registered_reference_path(repo, bench)
        digest = sha256_file(ref_path)
        if digest is None or row.get("REFERENCE_DIGEST") != digest:
            blockers.append(f"{prefix}:REFERENCE_DIGEST")
        expected_ref_field = reference_fields.get(quantity)
        if row.get("REFERENCE_SOURCE_FIELD") != expected_ref_field:
            blockers.append(f"{prefix}:REFERENCE_SOURCE_FIELD")
        registered = {}
        if ref_path.is_file():
            registered = json.loads(ref_path.read_text(encoding="utf-8"))
        registered_value = nested_get(registered, expected_ref_field or "")
        if not values_equal(row.get("REFERENCE_VALUE"), registered_value):
            blockers.append(f"{prefix}:REFERENCE_VALUE")
        if row.get("ACTUAL_PRODUCER") != OFFICIAL_PRODUCTION_PRODUCER:
            blockers.append(f"{prefix}:ACTUAL_PRODUCER")
        if production.get("producer") != OFFICIAL_PRODUCTION_PRODUCER:
            blockers.append(f"{label}_PRODUCTION_PRODUCER")
        expected_actual_field = None
        if actual_fields is not None:
            expected_actual_field = actual_fields.get(quantity)
        elif quantity in A4_REQUIRED:
            expected_actual_field = f"official_hydraulic_closure.breakdown_pa.{quantity}"
        if row.get("ACTUAL_SOURCE_FIELD") != expected_actual_field:
            blockers.append(f"{prefix}:ACTUAL_SOURCE_FIELD")
        bench_actual = benches.get(bench) if isinstance(benches, Mapping) else None
        actual_value = nested_get(bench_actual or {}, expected_actual_field or "")
        if not values_equal(row.get("ACTUAL_VALUE"), actual_value):
            blockers.append(f"{prefix}:ACTUAL_VALUE")
        if row.get("UNIT") != units.get(quantity):
            blockers.append(f"{prefix}:UNIT")
    passed = independent.get("PASS") is True and not blockers
    return {
        "PASS": passed,
        "INDEPENDENT": independent,
        "COMPLETE_BENCH_IDS": independent.get("COMPLETE_BENCH_IDS"),
        "BLOCKERS": blockers,
    }


_GEOMETRY_CACHE: dict[str, dict[str, Any]] = {}


def extract_effective_production_geometry(iec_id: str, repo: Path) -> dict[str, Any]:
    """Extract the producer shell diameter from live Task022 objects."""
    del repo
    if iec_id in _GEOMETRY_CACHE:
        return dict(_GEOMETRY_CACHE[iec_id])
    from hexagent.properties.coolprop_provider import CoolPropProvider
    from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
    from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
    from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import (
        load_iec_fixed_geometry_spec,
    )
    from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import (
        execute_fixed_geometry_producers,
    )

    spec = load_iec_fixed_geometry_spec(iec_id)
    provider = CoolPropProvider()
    case_path = {
        "IEC-BENCH-001": "tests/fixtures/v09_iec_bench_001_pinned_case.json",
        "IEC-BENCH-002": "tests/fixtures/v09_iec_bench_002_pinned_case.json",
        "IEC-BENCH-003": "tests/fixtures/v09_iec_bench_003_pinned_case.json",
    }[iec_id]
    case = load_general_user_design_case_json(
        (Path(__file__).resolve().parents[4] / case_path).read_text(encoding="utf-8")
    )
    pipeline = validate_and_build_solver_handoff(case, provider=provider)
    produced = execute_fixed_geometry_producers(
        iec_id,
        spec,
        normalized=pipeline.normalized,
        handoff=pipeline.handoff,
        provider=provider,
    )
    bundle = produced.producer.bundle if produced.producer else None
    task022 = getattr(bundle, "task022_geometry", None) if bundle else None
    task024 = getattr(bundle, "task024_geometry", None) if bundle else None
    result = {
        "shell_id_m": None
        if task022 is None
        else str(getattr(task022, "shell_inside_diameter_m", None)),
        "tube_od_m": str(spec.tube_od_m),
        "tube_id_m": str(spec.tube_id_m),
        "tube_length_m": str(spec.tube_length_m),
        "tube_pass_count": spec.tube_passes,
        "baffle_count": spec.baffle_count,
        "baffle_spacing_m": str(spec.baffle_spacing_m),
        "physical_tube_count": produced.physical_tube_count,
        "baffle_cut_fraction": None
        if task024 is None
        else str(getattr(getattr(task024, "design_authority", None), "baffle_cut_fraction", None)),
        "baffle_cut_height_m": None
        if task024 is None
        else str(getattr(task024, "cut_height_m", None)),
        "layout": spec.layout,
    }
    _GEOMETRY_CACHE[iec_id] = dict(result)
    return result


def g06_identity_snapshot(
    *,
    scenario: str,
    geometry_identity: str | None,
    area_outer_m2: Any,
    physical_tube_count: Any,
    spec: Any,
    case: Mapping[str, Any],
    arrangement: str | None,
    property_provider: str | None,
    effective_geometry: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    tube = case.get("tube_side") or {}
    shell = case.get("shell_side") or {}
    effective = effective_geometry or {}
    shell_id = effective.get("shell_id_m")
    if shell_id in (None, ""):
        shell_id = None if spec is None else str(spec.shell_id_m)
    return {
        "FOULING_SCENARIO": scenario,
        "geometry_identity": geometry_identity,
        "area_outer_m2": None if area_outer_m2 is None else str(area_outer_m2),
        "physical_tube_count": physical_tube_count,
        "tube_pass_count": getattr(spec, "tube_passes", None),
        "tube_od_m": None if spec is None else str(spec.tube_od_m),
        "tube_id_m": effective.get("tube_id_m")
        if effective.get("tube_id_m") not in (None, "")
        else (None if spec is None else str(spec.tube_id_m)),
        "tube_length_m": None if spec is None else str(spec.tube_length_m),
        "shell_id_m": None if shell_id is None else str(shell_id),
        "baffle_count": getattr(spec, "baffle_count", None),
        "baffle_spacing_m": None if spec is None else str(spec.baffle_spacing_m),
        "baffle_cut_fraction": effective.get("baffle_cut_fraction"),
        "baffle_cut_height_m": effective.get("baffle_cut_height_m"),
        "layout": effective.get("layout"),
        "arrangement": arrangement,
        "tube_inlet_temperature_k": tube.get("inlet_temperature_k"),
        "shell_inlet_temperature_k": shell.get("inlet_temperature_k"),
        "tube_inlet_pressure_pa": tube.get("inlet_pressure_pa"),
        "shell_inlet_pressure_pa": shell.get("inlet_pressure_pa"),
        "tube_mass_flow_kg_s": tube.get("mass_flow_kg_s"),
        "shell_mass_flow_kg_s": shell.get("mass_flow_kg_s"),
        "tube_fluid": tube.get("fluid"),
        "shell_fluid": shell.get("fluid"),
        "property_provider": property_provider,
    }


def same_geometry_and_boundary(
    clean: Mapping[str, Any] | None, fouled: Mapping[str, Any] | None
) -> bool:
    if not isinstance(clean, Mapping) or not isinstance(fouled, Mapping):
        return False
    if clean.get("FOULING_SCENARIO") != "CLEAN" or fouled.get("FOULING_SCENARIO") != "FOULED":
        return False
    for field in G06_IDENTITY_FIELDS:
        if clean.get(field) in (None, "") or fouled.get(field) in (None, ""):
            return False
        if str(clean.get(field)) != str(fouled.get(field)):
            return False
    return True


def energy_residual_within_kernel_limit(residual: Any, duty_w: Any) -> bool:
    """Existing kernel energy-balance criterion: residual <= max(10 W, 1e-4 * duty)."""
    residual_n = _finite_decimal(residual)
    duty = _finite_decimal(duty_w)
    if residual_n is None or duty is None or residual_n < 0:
        return False
    limit = max(Decimal("10"), Decimal("0.0001") * max(duty, Decimal("1")))
    return residual_n <= limit


def _identity_matches_pinned_case(identity: Mapping[str, Any], bench: str, repo: Path) -> bool:
    case_name = {
        "IEC-BENCH-001": "tests/fixtures/v09_iec_bench_001_pinned_case.json",
        "IEC-BENCH-002": "tests/fixtures/v09_iec_bench_002_pinned_case.json",
        "IEC-BENCH-003": "tests/fixtures/v09_iec_bench_003_pinned_case.json",
    }.get(bench)
    if case_name is None:
        return False
    case_path = repo / case_name
    if not case_path.is_file():
        return False
    case = json.loads(case_path.read_text(encoding="utf-8"))
    tube = case.get("tube_side") or {}
    shell = case.get("shell_side") or {}
    expected = {
        "tube_inlet_temperature_k": tube.get("inlet_temperature_k"),
        "shell_inlet_temperature_k": shell.get("inlet_temperature_k"),
        "tube_inlet_pressure_pa": tube.get("inlet_pressure_pa"),
        "shell_inlet_pressure_pa": shell.get("inlet_pressure_pa"),
        "tube_mass_flow_kg_s": tube.get("mass_flow_kg_s"),
        "shell_mass_flow_kg_s": shell.get("mass_flow_kg_s"),
        "tube_fluid": tube.get("fluid"),
        "shell_fluid": shell.get("fluid"),
    }
    return all(values_equal(identity.get(field), value) for field, value in expected.items())


def _scenario_pair(row: Mapping[str, Any]) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    blockers: list[str] = []
    records = row.get("scenario_records")
    if not isinstance(records, list):
        return {}, {}, ["G06_SCENARIO_RECORDS_MISSING"]
    clean_rows = [
        item
        for item in records
        if isinstance(item, Mapping) and item.get("FOULING_SCENARIO") == "CLEAN"
    ]
    fouled_rows = [
        item
        for item in records
        if isinstance(item, Mapping) and item.get("FOULING_SCENARIO") == "FOULED"
    ]
    if len(records) != 2 or len(clean_rows) != 1 or len(fouled_rows) != 1:
        blockers.append("G06_SCENARIO_CARDINALITY")
    clean = dict(clean_rows[0]) if len(clean_rows) == 1 else {}
    fouled = dict(fouled_rows[0]) if len(fouled_rows) == 1 else {}
    return clean, fouled, blockers


def recompute_g06_checks(row: Mapping[str, Any], *, repo: Path | None = None) -> dict[str, bool]:
    clean, fouled, _pair_blockers = _scenario_pair(row)
    bench = str(row.get("iec_id") or "")
    clean_id = clean.get("identity") if isinstance(clean.get("identity"), Mapping) else None
    fouled_id = fouled.get("identity") if isinstance(fouled.get("identity"), Mapping) else None
    row_clean_id = (
        row.get("clean_identity") if isinstance(row.get("clean_identity"), Mapping) else None
    )
    row_fouled_id = (
        row.get("fouled_identity") if isinstance(row.get("fouled_identity"), Mapping) else None
    )
    u_clean = _finite_decimal(clean.get("U_CLEAN"))
    u_foul = _finite_decimal(fouled.get("U_FOULED"))
    q_clean = _finite_decimal(clean.get("Q_CLEAN"))
    q_foul = _finite_decimal(fouled.get("Q_FOULED"))
    ua_clean = _finite_decimal(clean.get("UA_CLEAN"))
    ua_foul = _finite_decimal(fouled.get("UA_FOULED"))
    r_fi = _finite_decimal(fouled.get("R_FOULING_INSIDE"))
    r_fo = _finite_decimal(fouled.get("R_FOULING_OUTSIDE"))
    clean_r_fi = _finite_decimal(clean.get("R_FOULING_INSIDE"))
    clean_r_fo = _finite_decimal(clean.get("R_FOULING_OUTSIDE"))
    positive = r_fi is not None and r_fo is not None and (r_fi > 0 or r_fo > 0)
    zero = r_fi is not None and r_fo is not None and r_fi == 0 and r_fo == 0
    area_basis = False
    if u_clean and u_foul and u_clean > 0 and u_foul > 0 and r_fi is not None and r_fo is not None:
        gap = (Decimal(1) / u_foul) - (Decimal(1) / u_clean)
        area_basis = abs(gap - (r_fi + r_fo)) <= Decimal("1e-9")
    identities_agree = (
        isinstance(clean_id, Mapping)
        and isinstance(fouled_id, Mapping)
        and isinstance(row_clean_id, Mapping)
        and isinstance(row_fouled_id, Mapping)
        and all(
            values_equal(clean_id.get(field), row_clean_id.get(field))
            for field in G06_IDENTITY_FIELDS
        )
        and all(
            values_equal(fouled_id.get(field), row_fouled_id.get(field))
            for field in G06_IDENTITY_FIELDS
        )
    )
    pinned_ok = True
    if repo is not None and isinstance(clean_id, Mapping) and isinstance(fouled_id, Mapping):
        pinned_ok = _identity_matches_pinned_case(
            clean_id, bench, repo
        ) and _identity_matches_pinned_case(fouled_id, bench, repo)
    summary_agree = (
        values_equal(row.get("q_clean_w"), clean.get("Q_CLEAN"))
        and values_equal(row.get("q_fouled_w"), fouled.get("Q_FOULED"))
        and values_equal(row.get("u_clean_outer_w_m2_k"), clean.get("U_CLEAN"))
        and values_equal(row.get("u_fouled_outer_w_m2_k"), fouled.get("U_FOULED"))
    )

    def _kernel_q_matches(record: Mapping[str, Any], quantity_key: str) -> bool:
        return values_equal(record.get("KERNEL_Q_W"), record.get(quantity_key))

    def _ua_matches(
        record: Mapping[str, Any],
        u_key: str,
        ua_key: str,
        identity: Mapping[str, Any] | None,
    ) -> bool:
        u_value = _finite_decimal(record.get(u_key))
        ua_value = _finite_decimal(record.get(ua_key))
        area = _finite_decimal(
            None if not isinstance(identity, Mapping) else identity.get("area_outer_m2")
        )
        if (
            u_value is None
            or ua_value is None
            or area is None
            or u_value <= 0
            or ua_value <= 0
            or area <= 0
        ):
            return False
        return abs(ua_value - (u_value * area)) <= Decimal("1e-9") * max(ua_value, Decimal(1))

    def _signed_heat_flow_matches(record: Mapping[str, Any]) -> bool:
        """Kernel sign: q_tube = mdot_t * (h_ti - h_to), q_shell = mdot_s * (h_so - h_si)."""
        identity = record.get("identity") if isinstance(record.get("identity"), Mapping) else {}
        q_tube = _finite_decimal(record.get("Q_TUBE_W"))
        q_shell = _finite_decimal(record.get("Q_SHELL_W"))
        tube_in = _finite_decimal(identity.get("tube_inlet_temperature_k"))
        shell_in = _finite_decimal(identity.get("shell_inlet_temperature_k"))
        tube_out = _finite_decimal(record.get("T_TUBE_OUT"))
        shell_out = _finite_decimal(record.get("T_SHELL_OUT"))
        if None in (q_tube, q_shell, tube_in, shell_in, tube_out, shell_out):
            return False
        if q_tube == 0 or q_shell == 0 or tube_in == tube_out or shell_in == shell_out:
            return False
        tube_cooled = tube_in > tube_out
        shell_heated = shell_out > shell_in
        # Kernel rule: tube_is_hot = tube inlet hotter than shell inlet.
        tube_is_hot = tube_in > shell_in
        if tube_in == shell_in:
            return False
        if tube_is_hot:
            return q_tube > 0 and q_shell > 0 and tube_cooled and shell_heated
        return q_tube < 0 and q_shell < 0 and (not tube_cooled) and (not shell_heated)

    def _energy_sides_match(record: Mapping[str, Any], quantity_key: str) -> bool:
        q_tube = _finite_decimal(record.get("Q_TUBE_W"))
        q_shell = _finite_decimal(record.get("Q_SHELL_W"))
        residual = _finite_decimal(record.get("ENERGY_RESIDUAL"))
        duty = _finite_decimal(record.get("KERNEL_Q_W"))
        quantity = _finite_decimal(record.get(quantity_key))
        tube_out = _finite_decimal(record.get("T_TUBE_OUT"))
        shell_out = _finite_decimal(record.get("T_SHELL_OUT"))
        if (
            q_tube is None
            or q_shell is None
            or residual is None
            or residual < 0
            or duty is None
            or quantity is None
            or duty <= 0
            or quantity <= 0
            or tube_out is None
            or shell_out is None
        ):
            return False
        recomputed = abs(q_tube - q_shell)
        if abs(recomputed - residual) > Decimal("1e-9"):
            return False
        if not energy_residual_within_kernel_limit(abs(abs(q_tube) - abs(duty)), duty):
            return False
        if not energy_residual_within_kernel_limit(abs(abs(q_shell) - abs(duty)), duty):
            return False
        expected = energy_residual_within_kernel_limit(residual, record.get(quantity_key))
        return (
            record.get("ENERGY_BALANCE_PASS") is True
            and expected
            and _signed_heat_flow_matches(record)
        )

    effective = (
        row.get("EFFECTIVE_SOLVE_GEOMETRY")
        if isinstance(row.get("EFFECTIVE_SOLVE_GEOMETRY"), Mapping)
        else {}
    )
    geometry_fields = (
        "shell_id_m",
        "tube_od_m",
        "tube_id_m",
        "tube_length_m",
        "physical_tube_count",
        "tube_pass_count",
        "baffle_count",
        "baffle_spacing_m",
        "baffle_cut_fraction",
        "baffle_cut_height_m",
        "layout",
        "area_outer_m2",
    )
    effective_match = (
        bool(effective) and isinstance(clean_id, Mapping) and isinstance(fouled_id, Mapping)
    )
    if effective_match:
        for field in geometry_fields:
            if field not in effective or field not in clean_id or field not in fouled_id:
                effective_match = False
                break
            if not values_equal(clean_id.get(field), effective.get(field)) or not values_equal(
                fouled_id.get(field), effective.get(field)
            ):
                effective_match = False
                break
    success_status = {"RATING_SUCCESS", "KernelStatus.RATING_SUCCESS"}
    kernel_status_ok = (
        isinstance(clean_id, Mapping)
        and isinstance(fouled_id, Mapping)
        and clean_id.get("KERNEL_STATUS") in success_status
        and fouled_id.get("KERNEL_STATUS") in success_status
        and clean_id.get("SOLVE_STATUS") == "RATING_COMPUTATION_VALID"
        and fouled_id.get("SOLVE_STATUS") == "RATING_COMPUTATION_VALID"
        and clean.get("SOLVE_STATUS") == "RATING_COMPUTATION_VALID"
        and fouled.get("SOLVE_STATUS") == "RATING_COMPUTATION_VALID"
    )
    solve_ok = (
        row.get("status") in (None, "RATING_COMPUTATION_VALID")
        and clean.get("SOLVE_STATUS", "RATING_COMPUTATION_VALID") == "RATING_COMPUTATION_VALID"
        and fouled.get("SOLVE_STATUS", "RATING_COMPUTATION_VALID") == ("RATING_COMPUTATION_VALID")
    )
    # Row status is required on live records. Fixture and historical rows without
    # SOLVE_STATUS still have to carry an explicit successful row status.
    if row.get("status") != "RATING_COMPUTATION_VALID":
        solve_ok = False
    return {
        "clean_solve_success": bool(clean)
        and solve_ok
        and kernel_status_ok
        and _kernel_q_matches(clean, "Q_CLEAN"),
        "fouled_solve_success": bool(fouled)
        and solve_ok
        and kernel_status_ok
        and _kernel_q_matches(fouled, "Q_FOULED"),
        "clean_energy_balance_pass": _energy_sides_match(clean, "Q_CLEAN"),
        "fouled_energy_balance_pass": _energy_sides_match(fouled, "Q_FOULED"),
        "clean_converged": clean.get("CONVERGENCE_STATUS") is True,
        "fouled_converged": fouled.get("CONVERGENCE_STATUS") is True,
        "same_geometry_and_boundary": same_geometry_and_boundary(clean_id, fouled_id)
        and identities_agree
        and pinned_ok
        and effective_match,
        "scenario_identity_correct": clean.get("FOULING_SCENARIO") == "CLEAN"
        and fouled.get("FOULING_SCENARIO") == "FOULED"
        and clean.get("BENCH_ID") == bench
        and fouled.get("BENCH_ID") == bench,
        "u_positive_finite": bool(
            u_clean is not None and u_foul is not None and u_clean > 0 and u_foul > 0
        ),
        "zero_fouling_u_equal_or_not_applicable": (not zero)
        or (u_clean is not None and u_foul is not None and u_clean == u_foul),
        "positive_fouling_u_decreases": (not positive)
        or (u_clean is not None and u_foul is not None and u_foul < u_clean),
        "fouled_q_le_clean_q": q_clean is not None and q_foul is not None and q_foul <= q_clean,
        "fouling_area_basis_consistent": area_basis,
        "clean_fouled_verification_pass": summary_agree
        and ua_clean is not None
        and ua_foul is not None
        and ua_clean > 0
        and ua_foul > 0
        and ((not positive) or ua_foul < ua_clean)
        and clean_r_fi == 0
        and clean_r_fo == 0
        and _ua_matches(clean, "U_CLEAN", "UA_CLEAN", clean_id)
        and _ua_matches(fouled, "U_FOULED", "UA_FOULED", fouled_id),
    }


def verify_g06_actual(
    payload: Mapping[str, Any], *, execution_id: str, repo: Path | None = None
) -> dict[str, Any]:
    blockers: list[str] = []
    if payload.get("EXECUTION_ID") != execution_id:
        blockers.append("G06_EXECUTION_ID")
    if payload.get("GEOMETRY_SOURCE") != "LIVE_PRODUCER":
        blockers.append("G06_GEOMETRY_SOURCE_MISSING")
    rows = payload.get("bench_rows")
    if not isinstance(rows, list) or len(rows) != len(REQUIRED_BENCHES):
        blockers.append("G06_BENCH_ROWS_INCOMPLETE")
        rows = rows if isinstance(rows, list) else []
    seen = []
    recomputed: dict[str, dict[str, bool]] = {}
    scenario_count = 0
    for row in rows:
        if not isinstance(row, Mapping):
            blockers.append("G06_ROW_INVALID")
            continue
        bench = str(row.get("iec_id") or "")
        seen.append(bench)
        records = row.get("scenario_records") or []
        scenario_count += len(records) if isinstance(records, list) else 0
        _clean, _fouled, pair_blockers = _scenario_pair(row)
        blockers.extend(f"{bench}:{item}" for item in pair_blockers)
        checks = recompute_g06_checks(row, repo=repo)
        recomputed[bench] = checks
        if row.get("status") != "RATING_COMPUTATION_VALID":
            blockers.append(f"G06_SOLVE_STATUS:{bench}")
        clean_record, fouled_record, _pair = _scenario_pair(row)
        for label, record, summary_key, quantity_key in (
            ("CLEAN", clean_record, "q_clean_w", "Q_CLEAN"),
            ("FOULED", fouled_record, "q_fouled_w", "Q_FOULED"),
        ):
            duty = _finite_decimal((record or {}).get("KERNEL_Q_W"))
            quantity = _finite_decimal((record or {}).get(quantity_key))
            summary = _finite_decimal(row.get(summary_key))
            if (
                duty is None
                or duty <= 0
                or quantity is None
                or quantity <= 0
                or summary is None
                or summary <= 0
            ):
                blockers.append(f"G06_KERNEL_DUTY_NOT_POSITIVE:{bench}:{label}")
            elif duty != quantity or duty != summary:
                blockers.append(f"G06_KERNEL_DUTY_MISMATCH:{bench}:{label}")
        clean_kernel = _finite_decimal((clean_record or {}).get("KERNEL_Q_W"))
        fouled_kernel = _finite_decimal((fouled_record or {}).get("KERNEL_Q_W"))
        clean_summary = _finite_decimal(row.get("q_clean_w"))
        fouled_summary = _finite_decimal(row.get("q_fouled_w"))
        for label, record in (("CLEAN", clean_record), ("FOULED", fouled_record)):
            if not isinstance(record, Mapping):
                continue
            copied_clean = _finite_decimal(record.get("Q_CLEAN"))
            copied_fouled = _finite_decimal(record.get("Q_FOULED"))
            if (
                copied_clean is None
                or copied_fouled is None
                or clean_kernel is None
                or fouled_kernel is None
                or clean_summary is None
                or fouled_summary is None
                or copied_clean != clean_kernel
                or copied_clean != clean_summary
                or copied_fouled != fouled_kernel
                or copied_fouled != fouled_summary
            ):
                blockers.append(f"G06_DUPLICATE_DUTY_MISMATCH:{bench}:{label}")
        if not g06_row_passes(checks):
            blockers.append(f"G06_ROW_FAIL:{bench}")
        if checks.get("same_geometry_and_boundary") is not True:
            blockers.append(f"G06_GEOMETRY_OR_BOUNDARY:{bench}")
        if repo is not None:
            extracted = extract_effective_production_geometry(bench, repo)
            recorded = row.get("EFFECTIVE_SOLVE_GEOMETRY")
            clean_geometry = row.get("EFFECTIVE_CLEAN_SOLVE_GEOMETRY")
            fouled_geometry = row.get("EFFECTIVE_FOULED_SOLVE_GEOMETRY")
            if not isinstance(recorded, Mapping):
                blockers.append(f"G06_EFFECTIVE_GEOMETRY_MISSING:{bench}:EFFECTIVE_SOLVE_GEOMETRY")
                recorded = {}
            if not isinstance(clean_geometry, Mapping):
                blockers.append(
                    f"G06_EFFECTIVE_GEOMETRY_MISSING:{bench}:EFFECTIVE_CLEAN_SOLVE_GEOMETRY"
                )
                clean_geometry = {}
            if not isinstance(fouled_geometry, Mapping):
                blockers.append(
                    f"G06_EFFECTIVE_GEOMETRY_MISSING:{bench}:EFFECTIVE_FOULED_SOLVE_GEOMETRY"
                )
                fouled_geometry = {}
            if clean_geometry.get("scenario") != "CLEAN":
                blockers.append(f"G06_GEOMETRY_SCENARIO:{bench}:CLEAN")
            if fouled_geometry.get("scenario") != "FOULED":
                blockers.append(f"G06_GEOMETRY_SCENARIO:{bench}:FOULED")
            for label, geometry in (("clean", clean_geometry), ("fouled", fouled_geometry)):
                if geometry.get("provenance") != "SAME_EXECUTION_PRODUCER_OBJECT":
                    blockers.append(f"G06_GEOMETRY_PROVENANCE:{bench}:{label}")
                if geometry.get("source") not in {
                    "same_execution_task022_geometry",
                    "task022_geometry.shell_inside_diameter_m",
                }:
                    blockers.append(f"G06_GEOMETRY_SOURCE:{bench}:{label}")
            recorded_digest = row.get("EFFECTIVE_GEOMETRY_DIGEST")
            recomputed_digest = effective_geometry_digest(clean_geometry, fouled_geometry)
            if recorded_digest != recomputed_digest:
                blockers.append(f"G06_GEOMETRY_DIGEST:{bench}")
            for field in (
                "shell_id_m",
                "tube_od_m",
                "tube_id_m",
                "tube_length_m",
                "physical_tube_count",
                "tube_pass_count",
                "baffle_count",
                "baffle_spacing_m",
                "baffle_cut_fraction",
                "baffle_cut_height_m",
                "layout",
            ):
                if field not in extracted or extracted.get(field) in (None, ""):
                    blockers.append(f"G06_EFFECTIVE_GEOMETRY_MISSING:{bench}:{field}")
                    continue
                for label, geometry in (
                    ("recorded", recorded),
                    ("clean", clean_geometry),
                    ("fouled", fouled_geometry),
                    ("clean_identity", row.get("clean_identity") or {}),
                    ("fouled_identity", row.get("fouled_identity") or {}),
                ):
                    if not values_equal(geometry.get(field), extracted.get(field)):
                        blockers.append(f"G06_EFFECTIVE_GEOMETRY:{bench}:{label}:{field}")
            area = (row.get("clean_identity") or {}).get("area_outer_m2")
            if area in (None, ""):
                blockers.append(f"G06_EFFECTIVE_GEOMETRY_MISSING:{bench}:area_outer_m2")
            else:
                for label, geometry in (
                    ("recorded", recorded),
                    ("clean", clean_geometry),
                    ("fouled", fouled_geometry),
                    ("fouled_identity", row.get("fouled_identity") or {}),
                ):
                    if not values_equal(geometry.get("area_outer_m2"), area):
                        blockers.append(f"G06_EFFECTIVE_GEOMETRY:{bench}:{label}:area_outer_m2")
        if (
            checks.get("clean_energy_balance_pass") is not True
            or checks.get("fouled_energy_balance_pass") is not True
        ):
            blockers.append(f"G06_ENERGY_RESIDUAL:{bench}")
    if sorted(seen) != sorted(REQUIRED_BENCHES) or len(seen) != len(set(seen)):
        blockers.append("G06_BENCH_SET")
    if scenario_count != 6:
        blockers.append(f"G06_SCENARIO_COUNT={scenario_count}")
    status = g06_bundle_status(recomputed)
    if status["G06_STATUS"] != "CLOSED":
        blockers.append("G06_RECOMPUTED_NOT_CLOSED")
    return {
        "PASS": not blockers,
        "G06_STATUS": "CLOSED" if not blockers else "BLOCKED",
        "recomputed_checks": recomputed,
        "BLOCKERS": blockers,
    }


HISTORICAL_CROSS_ENTRY_ORIGINALS = {
    "r5-full-gate-20270101c": (
        "docs/tasks/evidence/V09-02-R5/raw/V09-02-cross-entry-acceptance-matrix-r1.json",
        "bc0c98e69996f12971f6bde6f6ce37d8505a6ff9046c0cb2e540290e76066518",
    ),
    "r6-full-gate-20270101": (
        "docs/tasks/evidence/V09-02-R6/raw/V09-02-cross-entry-acceptance-matrix-r1.json",
        "8cbf885370a24cd603ff9381493169dcb3f26300658d34e8f3057ead752928d0",
    ),
    "r7-full-gate-20270101": (
        "docs/tasks/evidence/V09-02-R7/raw/V09-02-cross-entry-acceptance-matrix-r1.json",
        "cfc0933755bb3f6964f3714ba4229a231e189dc24b66bbcdcb8838fa5009d0c4",
    ),
}


def historical_original_verified(payload: Mapping[str, Any], *, repo: Path) -> bool:
    """Accept a historical hash exemption only after the repo original is verified."""
    binding = payload.get("HISTORICAL_OFFLINE_REPLAY_BINDING")
    record = HISTORICAL_CROSS_ENTRY_ORIGINALS.get(str(binding or ""))
    if record is None or payload.get("EXECUTION_ID") != binding:
        return False
    relative, digest = record
    path = repo / relative
    if sha256_file(path) != digest:
        return False
    original, blocker = load_json_file(path)
    if blocker is not None or original is None:
        return False
    if original.get("EXECUTION_ID") != binding:
        return False
    original_slots = original.get("rows_by_slot")
    current_slots = payload.get("rows_by_slot")
    if not isinstance(original_slots, Mapping) or not isinstance(current_slots, Mapping):
        return False
    for slot in CROSS_ENTRY_SLOTS:
        original_entries = original_slots.get(slot)
        current_entries = current_slots.get(slot)
        if not isinstance(original_entries, Mapping) or not isinstance(current_entries, Mapping):
            return False
        for entry in CROSS_ENTRY_ENTRIES:
            original_row = original_entries.get(entry)
            current_row = current_entries.get(entry)
            if not isinstance(original_row, Mapping) or not isinstance(current_row, Mapping):
                return False
            if original_row.get("canonical_result_hash") != current_row.get(
                "canonical_result_hash"
            ):
                return False
    return True


def verify_cross_entry_matrix(payload: Mapping[str, Any], *, execution_id: str) -> dict[str, Any]:
    blockers: list[str] = []
    if payload.get("EXECUTION_ID") != execution_id:
        blockers.append("CROSS_ENTRY_EXECUTION_ID")
    slots = payload.get("rows_by_slot")
    if not isinstance(slots, Mapping):
        return {"PASS": False, "BLOCKERS": ["CROSS_ENTRY_MATRIX_MISSING"], "unique_count": 0}
    pairs: list[tuple[str, str]] = []
    for slot in CROSS_ENTRY_SLOTS:
        entries = slots.get(slot)
        if not isinstance(entries, Mapping):
            blockers.append(f"CROSS_ENTRY_SLOT_MISSING:{slot}")
            continue
        for entry in CROSS_ENTRY_ENTRIES:
            row = entries.get(entry)
            if not isinstance(row, Mapping):
                blockers.append(f"CROSS_ENTRY_MISSING:{slot}:{entry}")
                continue
            if row.get("slot") not in (None, slot) or row.get("entry") not in (None, entry):
                blockers.append(f"CROSS_ENTRY_IDENTITY:{slot}:{entry}")
            if not row.get("canonical_result_hash"):
                blockers.append(f"CROSS_ENTRY_RESULT_MISSING:{slot}:{entry}")
            if row.get("rating_engine") != OFFICIAL_RATING_ENGINE:
                blockers.append(f"CROSS_ENTRY_ENGINE:{slot}:{entry}")
            thermal = str(row.get("thermal_authority_id") or "")
            if not thermal.startswith(V09_THERMAL_AUTHORITY_PREFIX):
                blockers.append(f"CROSS_ENTRY_THERMAL_AUTHORITY:{slot}:{entry}")
            pairs.append((slot, entry))
        extra_entries = sorted(set(entries) - set(CROSS_ENTRY_ENTRIES))
        for entry in extra_entries:
            blockers.append(f"CROSS_ENTRY_UNEXPECTED_ENTRY:{slot}:{entry}")
    extra_slots = sorted(set(slots) - set(CROSS_ENTRY_SLOTS))
    for slot in extra_slots:
        blockers.append(f"CROSS_ENTRY_UNEXPECTED_SLOT:{slot}")
    unique = set(pairs)
    if len(pairs) != 18 or len(unique) != 18:
        blockers.append(f"CROSS_ENTRY_UNIQUE_COUNT={len(unique)}")
    if int(payload.get("cross_entry_execution_count") or 0) != 18:
        blockers.append("CROSS_ENTRY_DECLARED_COUNT")
    from hexagent.engineering_compute.canonical_hash import canonical_engineering_result_hash

    for slot in CROSS_ENTRY_SLOTS:
        entries = slots.get(slot) if isinstance(slots.get(slot), Mapping) else {}
        for entry in CROSS_ENTRY_ENTRIES:
            row = entries.get(entry) if isinstance(entries, Mapping) else None
            if not isinstance(row, Mapping):
                continue
            hash_input = row.get("CANONICAL_HASH_INPUT")
            historical_ok = historical_original_verified(
                payload, repo=Path(__file__).resolve().parents[4]
            )
            if not isinstance(hash_input, Mapping):
                if (
                    historical_ok
                    and row.get("HISTORICAL_HASH_BODY_UNRECOVERED") is True
                    and row.get("canonical_result_hash")
                ):
                    continue
                blockers.append(f"CROSS_ENTRY_HASH_INPUT_MISSING:{slot}:{entry}")
                continue
            if row.get("CANONICAL_HASH_VERSION") != "canonical_engineering_result_hash":
                blockers.append(f"CROSS_ENTRY_HASH_VERSION:{slot}:{entry}")
            recomputed = canonical_engineering_result_hash(dict(hash_input))
            if recomputed != row.get("canonical_result_hash"):
                blockers.append(f"CROSS_ENTRY_HASH_RECOMPUTE:{slot}:{entry}")
            if row.get("CANONICAL_HASH_RECOMPUTED") != recomputed:
                blockers.append(f"CROSS_ENTRY_HASH_RECOMPUTED_FIELD:{slot}:{entry}")
            if row.get("entry") != entry or row.get("slot") != slot:
                blockers.append(f"CROSS_ENTRY_HASH_IDENTITY:{slot}:{entry}")
    p330 = slots.get("P330") if isinstance(slots.get("P330"), Mapping) else {}
    joint = {}
    for entry in CROSS_ENTRY_ENTRIES:
        klass = (p330.get(entry) or {}).get("engineering_feasibility_class")
        joint[entry] = klass
        if klass != "HAS_OFFICIAL_QUALIFIED_CANDIDATE":
            blockers.append(f"P330_{entry}_NOT_JOINT_QUALIFIED")
    for entry in CROSS_ENTRY_ENTRIES:
        n1 = ((slots.get("N1") or {}).get(entry) or {}).get("engineering_feasibility_class")
        n2 = ((slots.get("N2") or {}).get(entry) or {}).get("engineering_feasibility_class")
        if n1 != "THERMODYNAMICALLY_INFEASIBLE":
            blockers.append(f"N1:{entry}:{n1}")
        if n2 != "NO_FEASIBLE_OFFICIAL_CANDIDATE":
            blockers.append(f"N2:{entry}:{n2}")
    for slot in ("P220", "P250", "P275", "P330"):
        entries = slots.get(slot) if isinstance(slots.get(slot), Mapping) else {}
        hashes = []
        classes = []
        for entry in CROSS_ENTRY_ENTRIES:
            row = entries.get(entry) if isinstance(entries, Mapping) else None
            klass = (
                None if not isinstance(row, Mapping) else row.get("engineering_feasibility_class")
            )
            if klass != "HAS_OFFICIAL_QUALIFIED_CANDIDATE":
                blockers.append(f"{slot}_{entry}_NOT_OFFICIAL_FEASIBLE")
            if isinstance(row, Mapping):
                hashes.append(row.get("canonical_result_hash"))
                classes.append(klass)
                qualified_count = row.get("qualified_official_candidate_count")
                qualified_ids = row.get("qualified_official_candidate_ids")
                if not isinstance(qualified_count, int) or qualified_count < 1:
                    blockers.append(f"CROSS_ENTRY_QUALIFIED_COUNT:{slot}:{entry}")
                if not isinstance(qualified_ids, list) or len(qualified_ids) != qualified_count:
                    blockers.append(f"CROSS_ENTRY_QUALIFIED_IDS:{slot}:{entry}")
                if row.get("compute_status") != "COMPUTE_COMPLETE":
                    blockers.append(f"CROSS_ENTRY_COMPUTE_STATUS:{slot}:{entry}")
                if row.get("input_validation_ok") is not True:
                    blockers.append(f"CROSS_ENTRY_INPUT_INVALID:{slot}:{entry}")
        if len(set(hashes)) != 1 or not hashes or hashes[0] in (None, ""):
            blockers.append(f"CROSS_ENTRY_HASH_PARITY:{slot}")
        if len(set(classes)) != 1:
            blockers.append(f"CROSS_ENTRY_CLASS_PARITY:{slot}")
        content_keys = (
            "qualified_official_candidate_count",
            "candidate_count",
            "thermal_duty_pass_count",
            "successful_e2e_count",
            "compute_status",
            "engineering_case_id",
            "normalized_input_hash",
            "kernel_report_hash",
        )
        for key in content_keys:
            values = []
            for entry in CROSS_ENTRY_ENTRIES:
                row = entries.get(entry) if isinstance(entries, Mapping) else None
                values.append(None if not isinstance(row, Mapping) else row.get(key))
            if (
                any(value in (None, "") for value in values)
                or len({json.dumps(value, sort_keys=True, default=str) for value in values}) != 1
            ):
                blockers.append(f"CROSS_ENTRY_CONTENT_PARITY:{slot}:{key}")
        id_sets = []
        for entry in CROSS_ENTRY_ENTRIES:
            row = entries.get(entry) if isinstance(entries, Mapping) else None
            ids = (
                None
                if not isinstance(row, Mapping)
                else row.get("qualified_official_candidate_ids")
            )
            id_sets.append(tuple(ids) if isinstance(ids, list) else None)
        if len(set(id_sets)) != 1 or id_sets[0] in (None, ()):
            blockers.append(f"CROSS_ENTRY_CONTENT_PARITY:{slot}:qualified_official_candidate_ids")
    for slot in ("N1", "N2"):
        entries = slots.get(slot) if isinstance(slots.get(slot), Mapping) else {}
        hashes = [
            (entries.get(entry) or {}).get("canonical_result_hash")
            for entry in CROSS_ENTRY_ENTRIES
            if isinstance(entries, Mapping)
        ]
        if len(set(hashes)) != 1 or not hashes or hashes[0] in (None, ""):
            blockers.append(f"CROSS_ENTRY_HASH_PARITY:{slot}")
        expected_status = "INPUT_BLOCKED" if slot == "N1" else "COMPUTE_COMPLETE"
        expected_input = slot != "N1"
        for entry in CROSS_ENTRY_ENTRIES:
            row = entries.get(entry) if isinstance(entries, Mapping) else None
            if not isinstance(row, Mapping):
                continue
            if row.get("compute_status") != expected_status:
                blockers.append(f"CROSS_ENTRY_NEGATIVE_STATUS:{slot}:{entry}")
            if row.get("input_validation_ok") is not expected_input:
                blockers.append(f"CROSS_ENTRY_NEGATIVE_INPUT:{slot}:{entry}")
            if row.get("qualified_official_candidate_count") != 0:
                blockers.append(f"CROSS_ENTRY_NEGATIVE_QUALIFIED:{slot}:{entry}")
            if row.get("qualified_official_candidate_ids") not in ([], None):
                blockers.append(f"CROSS_ENTRY_NEGATIVE_IDS:{slot}:{entry}")
            if row.get("candidate_count") not in (0, None) and slot == "N1":
                blockers.append(f"CROSS_ENTRY_NEGATIVE_CANDIDATES:{slot}:{entry}")
    return {
        "PASS": not blockers,
        "unique_count": len(unique),
        "P330_THREE_ENTRY_JOINT": joint,
        "BLOCKERS": blockers,
    }


def verify_engineering_regression(
    payload: Mapping[str, Any], *, execution_id: str
) -> dict[str, Any]:
    blockers: list[str] = []
    if payload.get("EXECUTION_ID") != execution_id:
        blockers.append("REGRESSION_EXECUTION_ID")
    engines = payload.get("engines")
    if list(engines or []) != list(REGRESSION_ENGINES):
        blockers.append("REGRESSION_ENGINE_SET")
    cases = payload.get("cases")
    if not isinstance(cases, Mapping) or not cases:
        return {"PASS": False, "BLOCKERS": blockers + ["REGRESSION_CASES_EMPTY"]}
    if set(cases) != set(REGRESSION_CASES):
        missing = [name for name in REGRESSION_CASES if name not in cases]
        extra = [name for name in cases if name not in REGRESSION_CASES]
        if missing:
            blockers.append("REGRESSION_CASE_MISSING:" + ",".join(missing))
        if extra:
            blockers.append("REGRESSION_CASE_UNEXPECTED:" + ",".join(extra))
    for case_name in ("P1_250kW", "P2", "P3", "R0_V09_330kW"):
        engines_payload = cases.get(case_name) if isinstance(cases.get(case_name), Mapping) else {}
        if set(engines_payload) != set(REGRESSION_ENGINES):
            blockers.append(f"REGRESSION_ENGINE_SET:{case_name}")
        for engine in REGRESSION_ENGINES:
            summary = engines_payload.get(engine)
            candidates = summary.get("candidates") if isinstance(summary, Mapping) else None
            declared = summary.get("candidate_count") if isinstance(summary, Mapping) else None
            if (
                not isinstance(summary, Mapping)
                or summary.get("error")
                or not isinstance(candidates, list)
                or not candidates
                or declared != len(candidates)
            ):
                blockers.append(f"{case_name}:{engine}:NO_CANDIDATE_RESULT")
                continue
            for index, candidate in enumerate(candidates):
                if not isinstance(candidate, Mapping) or not candidate.get("candidate_id"):
                    blockers.append(f"{case_name}:{engine}:CANDIDATE_IDENTITY:{index}")
                    continue
                content_keys = (
                    "actual_q_w",
                    "final_qualification",
                    "thermal_blocked_code",
                    "failed_constraints",
                    "joint_class",
                )
                if not any(candidate.get(key) not in (None, "", []) for key in content_keys):
                    blockers.append(f"{case_name}:{engine}:CANDIDATE_CONTENT:{index}")
                    continue
                qualification = candidate.get("final_qualification")
                if qualification == "KERNEL_JOINT_E2E_SUCCESS":
                    duty = _finite_decimal(candidate.get("actual_q_w"))
                    if duty is None or duty <= 0:
                        blockers.append(f"{case_name}:{engine}:CANDIDATE_Q:{index}")
                    if candidate.get("energy_balance_pass") is not True:
                        blockers.append(f"{case_name}:{engine}:CANDIDATE_ENERGY:{index}")
                    if candidate.get("thermal_blocked_code") not in (None, ""):
                        blockers.append(f"{case_name}:{engine}:CANDIDATE_THERMAL_BLOCK:{index}")
                    residual = candidate.get("energy_balance_residual_w")
                    if residual is not None and not energy_residual_within_kernel_limit(
                        residual, candidate.get("actual_q_w")
                    ):
                        blockers.append(f"{case_name}:{engine}:CANDIDATE_RESIDUAL:{index}")
                elif not (
                    candidate.get("thermal_blocked_code")
                    or candidate.get("failed_constraints")
                    or candidate.get("joint_class")
                ):
                    blockers.append(f"{case_name}:{engine}:CANDIDATE_FAILURE_REASON:{index}")
    n2 = cases.get("N2_infeasible") if isinstance(cases.get("N2_infeasible"), Mapping) else {}
    if set(n2) != set(REGRESSION_ENGINES):
        blockers.append("REGRESSION_ENGINE_SET:N2_infeasible")
    for engine in REGRESSION_ENGINES:
        summary = n2.get(engine)
        if (
            not isinstance(summary, Mapping)
            or summary.get("message") != "discrete space empty after envelope filtering"
        ):
            blockers.append(f"N2_infeasible:{engine}:UNEXPECTED_OUTCOME")
    return {"PASS": not blockers, "BLOCKERS": blockers}


def classify_task174_actual_record(record: Mapping[str, Any] | None) -> dict[str, Any]:
    if not isinstance(record, Mapping):
        return classify_task174(
            status="BLOCKED",
            blockers=["TASK174_ACTUAL_RECORD_MISSING"],
            exception_message=None,
        )
    status = record.get("task174_status")
    blockers = [str(item) for item in (record.get("task174_blockers") or [])]
    message = record.get("task174_exception_message")
    exception_types = []
    for item in blockers:
        if "TASK174_MATERIALIZATION:" in item:
            exception_types.append(item.split("TASK174_MATERIALIZATION:", 1)[1])
    if isinstance(message, str) and ":" in message:
        exception_types.append(message.split(":", 1)[0])
    unique_types = sorted({item for item in exception_types if item})
    if len(unique_types) > 1 or any(item != "ValueError" for item in unique_types):
        return {
            "TASK174_STATUS": "BLOCKED",
            "CLASS": "UNEXPECTED_OR_UNCLASSIFIED_FAILURE",
            "KNOWN_CAPABILITY_LIMITATION": False,
            "exception_message": message,
            "blockers": blockers or ["TASK174_UNEXPECTED_EXCEPTION"],
        }
    if status == "SUCCESS" and blockers:
        return {
            "TASK174_STATUS": status,
            "CLASS": "UNEXPECTED_OR_UNCLASSIFIED_FAILURE",
            "KNOWN_CAPABILITY_LIMITATION": False,
            "exception_message": message,
            "blockers": blockers,
        }
    unknown_blockers = [
        item for item in blockers if item not in {"TASK174_MATERIALIZATION:ValueError"}
    ]
    if unknown_blockers:
        return {
            "TASK174_STATUS": "BLOCKED",
            "CLASS": "UNEXPECTED_OR_UNCLASSIFIED_FAILURE",
            "KNOWN_CAPABILITY_LIMITATION": False,
            "exception_message": message,
            "blockers": blockers,
        }
    provenance = record.get("TASK174_EXCEPTION_PROVENANCE")
    if provenance not in (None, "ACTUAL_EXECUTION_EXCEPTION"):
        return {
            "TASK174_STATUS": "BLOCKED",
            "CLASS": "UNEXPECTED_OR_UNCLASSIFIED_FAILURE",
            "KNOWN_CAPABILITY_LIMITATION": False,
            "exception_message": message,
            "blockers": blockers or ["TASK174_FIRST_EXCEPTION_MISSING"],
        }
    actual_exception = record.get("ACTUAL_EXECUTION_EXCEPTION")
    replay = record.get("REPLAY_EXCEPTION")
    if not isinstance(actual_exception, Mapping):
        return {
            "TASK174_STATUS": "BLOCKED",
            "CLASS": "UNEXPECTED_OR_UNCLASSIFIED_FAILURE",
            "KNOWN_CAPABILITY_LIMITATION": False,
            "exception_message": message,
            "blockers": blockers or ["TASK174_FIRST_EXCEPTION_OBJECT_MISSING"],
        }
    actual_message = actual_exception.get("message")
    actual_type = actual_exception.get("type")
    if (
        actual_exception.get("provenance") != "ACTUAL_EXECUTION_EXCEPTION"
        or actual_type != "ValueError"
        or actual_message != message
        or not isinstance(actual_message, str)
        or not actual_message.startswith("ValueError:")
    ):
        return {
            "TASK174_STATUS": "BLOCKED",
            "CLASS": "UNEXPECTED_OR_UNCLASSIFIED_FAILURE",
            "KNOWN_CAPABILITY_LIMITATION": False,
            "exception_message": message,
            "blockers": blockers or ["TASK174_ACTUAL_EXCEPTION_MISMATCH"],
        }
    if not isinstance(replay, Mapping) or replay.get("provenance") != "REPLAY_EXCEPTION":
        return {
            "TASK174_STATUS": "BLOCKED",
            "CLASS": "UNEXPECTED_OR_UNCLASSIFIED_FAILURE",
            "KNOWN_CAPABILITY_LIMITATION": False,
            "exception_message": message,
            "blockers": blockers or ["TASK174_REPLAY_MISSING"],
        }
    if replay.get("message") != actual_message:
        return {
            "TASK174_STATUS": "BLOCKED",
            "CLASS": "UNEXPECTED_OR_UNCLASSIFIED_FAILURE",
            "KNOWN_CAPABILITY_LIMITATION": False,
            "exception_message": message,
            "blockers": blockers or ["TASK174_REPLAY_CONFLICT"],
        }
    if status == "BLOCKED" and (
        not isinstance(message, str) or KNOWN_TASK174_TOPOLOGY not in message
    ):
        return {
            "TASK174_STATUS": "BLOCKED",
            "CLASS": "UNEXPECTED_OR_UNCLASSIFIED_FAILURE",
            "KNOWN_CAPABILITY_LIMITATION": False,
            "exception_message": message,
            "blockers": blockers or ["TASK174_ACTUAL_EXCEPTION_MISSING"],
        }
    return classify_task174(status=status, blockers=blockers, exception_message=message)


def verify_task174_consistency(
    *,
    actual_record: Mapping[str, Any] | None,
    locator: Mapping[str, Any] | None,
) -> dict[str, Any]:
    actual = classify_task174_actual_record(actual_record)
    blockers: list[str] = []
    if actual.get("CLASS") == "UNEXPECTED_OR_UNCLASSIFIED_FAILURE":
        blockers.append("TASK174_UNEXPECTED_FAILURE")
    if actual.get("CLASS") == "KNOWN_CAPABILITY_CANDIDATE":
        if (
            not isinstance(locator, Mapping)
            or locator.get("CLASS") != "KNOWN_CAPABILITY_LIMITATION"
        ):
            blockers.append("TASK174_KNOWN_LIMITATION_UNCONFIRMED")
        else:
            actual = dict(locator)
    elif isinstance(locator, Mapping) and locator.get("CLASS") != actual.get("CLASS"):
        blockers.append("TASK174_LOCATOR_OVERRODE_ACTUAL_RECORD")
    if actual.get("CLASS") == "KNOWN_CAPABILITY_LIMITATION" and (
        not isinstance(locator, Mapping) or locator.get("CLASS") != "KNOWN_CAPABILITY_LIMITATION"
    ):
        blockers.append("TASK174_KNOWN_LIMITATION_UNCONFIRMED")
    if (
        actual.get("CLASS") == "UNEXPECTED_OR_UNCLASSIFIED_FAILURE"
        and isinstance(locator, Mapping)
        and locator.get("CLASS") == "KNOWN_CAPABILITY_LIMITATION"
    ):
        blockers.append("TASK174_LOCATOR_MASKED_UNEXPECTED_FAILURE")
    return {"PASS": not blockers, "actual": actual, "locator": locator, "BLOCKERS": blockers}


def verify_engineering_status_consistency(churchill: Mapping[str, Any]) -> dict[str, Any]:
    blockers: list[str] = []
    full_path = churchill.get("full_path_device_tube_hydraulics") or {}
    official = full_path.get("official_hydraulic_closure") or {}
    task027 = churchill.get("formal_task027_transitional_policy")
    task029 = full_path.get("task029_success")
    official_pass = official.get("full_path_pass")
    rating_pass = full_path.get("rating_hydraulic_full_path_pass")
    if task027 != "BLOCKED":
        blockers.append(f"TASK027_TRANSITIONAL_POLICY={task027}")
    if task029 is not False:
        blockers.append("TASK029_FORMAL_SUCCESS_CONTRADICTION")
    if official_pass is not True:
        blockers.append("OFFICIAL_HYDRAULIC_CLOSURE_PASS=false")
    if rating_pass is not True:
        blockers.append("RATING_HYDRAULIC_FULL_PATH_PASS=false")
    if official_pass is True and rating_pass is not True:
        blockers.append("HYDRAULIC_STATUS_CONTRADICTION")
    if task029 is True and task027 == "BLOCKED":
        blockers.append("TASK029_SUCCESS_WHILE_TASK027_BLOCKED")
    limited = churchill.get("limited_domain_admission") or {}
    if limited.get("LIMITED_DOMAIN_ADMITTED") is not True:
        blockers.append("CHURCHILL_LIMITED_DOMAIN_NOT_ADMITTED")
    if churchill.get("status") != "PASS":
        blockers.append(f"CHURCHILL_STATUS={churchill.get('status')}")
    if official.get("tube_property_valid") is not True:
        blockers.append("TUBE_PROPERTY_INVALID")
    if official.get("shell_property_valid") is not True:
        blockers.append("SHELL_PROPERTY_INVALID")
    if official.get("limited_churchill_friction_used") is not True:
        blockers.append("LIMITED_CHURCHILL_FRICTION_NOT_USED")
    if churchill.get("TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED") is True:
        blockers.append("CHURCHILL_DOMAIN_EXPANDED")
    return {
        "PASS": not blockers,
        "TASK027_TRANSITIONAL_POLICY": task027,
        "TASK029_FORMAL_SUCCESS": task029,
        "OFFICIAL_HYDRAULIC_CLOSURE_PASS": official_pass,
        "RATING_HYDRAULIC_FULL_PATH_PASS": rating_pass,
        "BLOCKERS": blockers,
    }


GEOMETRY_DIGEST_FIELDS = (
    "shell_id_m",
    "tube_od_m",
    "tube_id_m",
    "tube_length_m",
    "physical_tube_count",
    "tube_pass_count",
    "baffle_count",
    "baffle_spacing_m",
    "baffle_cut_fraction",
    "baffle_cut_height_m",
    "layout",
    "area_outer_m2",
    "scenario",
    "provenance",
    "source",
)


def effective_geometry_digest(clean: Mapping[str, Any], fouled: Mapping[str, Any]) -> str:
    """Digest the solved geometry. This is separate from the historical geometry identity hash."""
    payload = {
        "clean": {field: clean.get(field) for field in GEOMETRY_DIGEST_FIELDS},
        "fouled": {field: fouled.get(field) for field in GEOMETRY_DIGEST_FIELDS},
    }
    return canonical_digest(payload)


def canonical_digest(payload: Any) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return sha256_bytes(encoded.encode("utf-8"))


def stable_numerical_payload(output_dir: Path) -> dict[str, Any]:
    collected: dict[str, Any] = {}
    for name in (
        "V09-02-a3-production-comparison-matrix-r1.json",
        "V09-02-a4-production-comparison-matrix-r1.json",
        "V09-02-g06-fouling-actual-solve.json",
        "V09-02-bench-002-churchill-actual-results-r1.json",
        "V09-02-iec-production-actual-results-r1.json",
    ):
        payload, _blocker = load_json_file(output_dir / name)
        if payload is None:
            collected[name] = None
            continue
        collected[name] = numeric_leaves(payload)
    return collected


def bind_engineering_evidence(*, repo: Path, output_dir: Path, execution_id: str) -> dict[str, Any]:
    runtime_files = []
    missing = []
    for name in RUNTIME_EVIDENCE_FILES:
        path = output_dir / name
        digest = sha256_file(path)
        present = path.is_file() and path.stat().st_size > 0 and digest is not None
        file_id = None
        if name.endswith(".json"):
            payload, _blocker = load_json_file(path)
            file_id = None if payload is None else payload.get("EXECUTION_ID")
        runtime_files.append(
            {
                "name": name,
                "sha256": digest,
                "EXECUTION_ID": file_id,
                "present": present,
                "size": path.stat().st_size if path.is_file() else 0,
            }
        )
        if not present or (name.startswith("V09-02-") and file_id != execution_id):
            missing.append(name)
    authority = []
    for relative in AUTHORITY_SOURCE_PATHS:
        digest = sha256_file(repo / relative)
        authority.append({"path": relative, "sha256": digest})
        if digest is None:
            missing.append(relative)
    runtime_digest = canonical_digest({"EXECUTION_ID": execution_id, "files": runtime_files})
    stable_digest = canonical_digest(stable_numerical_payload(output_dir))
    authority_digest = canonical_digest(authority)
    binding = {
        "EXECUTION_ID": execution_id,
        "RUNTIME_EVIDENCE_DIGEST": runtime_digest,
        "STABLE_NUMERICAL_PAYLOAD_DIGEST": stable_digest,
        "SOURCE_AND_AUTHORITY_DIGEST": authority_digest,
        "runtime_files": runtime_files,
        "authority_files": authority,
        "missing": missing,
    }
    binding["APPROVED_EVIDENCE_DIGEST"] = canonical_digest(
        {
            "RUNTIME_EVIDENCE_DIGEST": runtime_digest,
            "STABLE_NUMERICAL_PAYLOAD_DIGEST": stable_digest,
            "SOURCE_AND_AUTHORITY_DIGEST": authority_digest,
        }
    )
    binding["COMPLETE"] = not missing
    return binding


def approval_receipt_path(repo: Path) -> Path:
    override = os.environ.get("HX_APPROVAL_RECEIPT_PATH")
    if override:
        return Path(override)
    return repo / "docs/tasks/evidence/approvals/V09-02-engineering-approval-receipt.json"
