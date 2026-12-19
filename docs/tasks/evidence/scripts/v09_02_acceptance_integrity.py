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
import zipfile
from collections.abc import Mapping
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
    if blocker is None:
        for key in APPROVAL_GRANT_KEYS:
            grants[key] = raw_grants.get(key) is True
    formal = blocker is None and grants["ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED"] is True
    final_items = (
        "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL",
        "IEC_FINAL_ADMISSION_AUTHORIZED",
        "A3_A4_THRESHOLD_FREEZE_AUTHORIZED",
        "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED",
    )
    final_recorded = blocker is None and all(grants[key] is True for key in final_items)
    return {
        "FORMAL_APPROVAL": formal,
        "FINAL_ACCEPTANCE_RECORDED": final_recorded,
        "ENGINEERING_APPROVAL_REQUIRED": not formal,
        "ENGINEERING_DECISION_RECORDED": blocker is None,
        "BLOCKER_CODE": blocker,
        "APPROVAL_SOURCE": receipt.get("APPROVAL_SOURCE"),
        "APPROVAL_TIMESTAMP": receipt.get("APPROVAL_TIMESTAMP"),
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
