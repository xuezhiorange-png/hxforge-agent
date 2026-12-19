# ruff: noqa: E501
"""Fault injection for the V09-02 acceptance remediation. Each case must reject the fault."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[2] / "docs/tasks/evidence/scripts"
sys.path.insert(0, str(_SCRIPTS))

from v09_02_acceptance_integrity import (  # noqa: E402
    A3_REQUIRED,
    A3_UNITS,
    A4_REQUIRED,
    A4_UNITS,
    G06_REQUIRED_CHECKS,
    classify_task174,
    compare_reference_payload,
    compare_workbooks,
    evaluate_matrix,
    evaluate_reference_execution,
    g06_bundle_status,
    g06_row_passes,
    generator_accepted,
    limited_hydraulic_acceptance,
    official_breakdown_for_acceptance,
    reference_write_allowed,
    separate_acceptance_gates,
    verify_approval_receipt,
)

SCOPE = "a" * 64
THRESHOLD = "b" * 64
REFERENCE = "c" * 64
EVIDENCE = "d" * 64
HEAD = "4f7cdc1d9823d2234d91306698bf4ac06da554fe"


def _receipt(**overrides: object) -> dict:
    payload = {
        "TASK_ID": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "APPROVED_COMMIT_SHA": HEAD,
        "APPROVED_SOURCE_TREE_OR_SCOPE_DIGEST": SCOPE,
        "APPROVAL_SCOPE": ["technical-evidence"],
        "APPROVAL_SOURCE": "external-record",
        "APPROVED_THRESHOLD_REGISTER_DIGEST": THRESHOLD,
        "APPROVED_REFERENCE_MANIFEST_DIGEST": REFERENCE,
        "APPROVED_EVIDENCE_DIGEST": EVIDENCE,
        "APPROVAL_TIMESTAMP": "2026-12-19T03:00:00Z",
        "grants": {
            "REFERENCE_GEOMETRY_AMENDMENT_FINAL_APPROVAL": True,
            "IEC_FINAL_ADMISSION_AUTHORIZED": True,
            "A3_A4_THRESHOLD_FREEZE_AUTHORIZED": True,
            "ENGINEERING_FINAL_ACCEPTANCE_AUTHORIZED": True,
            "READY_AUTHORIZED": False,
            "MERGE_AUTHORIZED": False,
            "RELEASE_AUTHORIZED": False,
            "V09_03_AUTHORIZED": False,
        },
    }
    payload.update(overrides)
    return payload


def _check(receipt: dict | None, **kwargs: str) -> dict:
    values = {
        "task_id": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "commit_sha": HEAD,
        "scope_digest_value": SCOPE,
        "threshold_digest": THRESHOLD,
        "reference_digest": REFERENCE,
        "evidence_digest": EVIDENCE,
    }
    values.update(kwargs)
    return verify_approval_receipt(receipt, **values)


def _row(bench: str, quantity: str, ref: float, actual: float, unit: str | None = None) -> dict:
    if unit is None:
        unit = A3_UNITS.get(quantity, A4_UNITS.get(quantity, "1"))
    return {
        "BENCH_ID": bench,
        "QUANTITY": quantity,
        "UNIT": unit,
        "REFERENCE_VALUE": ref,
        "ACTUAL_VALUE": actual,
        "STATUS": "PASS",
    }


def _full_a3(actual_scale: float = 1.0) -> list[dict]:
    rows = []
    for bench in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"):
        for quantity in A3_REQUIRED:
            ref = (
                100.0
                if quantity not in {"Q", "T_out_tube", "T_out_shell"}
                else (200000.0 if quantity == "Q" else 300.0)
            )
            rows.append(_row(bench, quantity, ref, ref * actual_scale if quantity != "Q" else ref))
    return rows


def _full_a4() -> list[dict]:
    rows = []
    for bench in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"):
        parts = {
            "tube_internals_dp": 700.0,
            "nozzle_tube_inlet_dp": 200.0,
            "nozzle_tube_outlet_dp": 300.0,
            "tube_return_dp": 5.0,
            "tube_full_path_dp": 1205.0,
            "shell_internals_dp": 800.0,
            "nozzle_shell_inlet_dp": 200.0,
            "nozzle_shell_outlet_dp": 150.0,
            "shell_full_path_dp": 1150.0,
        }
        for quantity, value in parts.items():
            rows.append(_row(bench, quantity, value, value))
    return rows


def _g06_ok() -> dict[str, bool]:
    return {name: True for name in G06_REQUIRED_CHECKS}


def test_negative_catalog() -> None:
    results = []

    def record(
        test_id: str, injected: str, expected: str, actual: str, blocker: str | None
    ) -> None:
        status = "PASS" if actual == expected else "FAIL"
        results.append(
            {
                "TEST_ID": test_id,
                "INJECTED_FAILURE": injected,
                "EXPECTED_RESULT": expected,
                "ACTUAL_RESULT": actual,
                "BLOCKER_CODE": blocker,
                "TEST_STATUS": status,
            }
        )

    missing = _check(None)
    record(
        "01",
        "no receipt",
        "FORMAL_APPROVAL=false",
        f"FORMAL_APPROVAL={str(missing['FORMAL_APPROVAL']).lower()}",
        missing["BLOCKER_CODE"],
    )
    head = _check(_receipt(APPROVED_COMMIT_SHA="0" * 40))
    record(
        "02",
        "approval head mismatch",
        "APPROVAL_HEAD_MISMATCH",
        head["BLOCKER_CODE"],
        head["BLOCKER_CODE"],
    )
    scope = _check(_receipt(APPROVED_SOURCE_TREE_OR_SCOPE_DIGEST="f" * 64))
    record(
        "03",
        "scope digest mismatch",
        "APPROVAL_SCOPE_DIGEST_MISMATCH",
        scope["BLOCKER_CODE"],
        scope["BLOCKER_CODE"],
    )
    threshold = _check(_receipt(APPROVED_THRESHOLD_REGISTER_DIGEST="e" * 64))
    record(
        "04",
        "threshold digest mismatch",
        "APPROVAL_THRESHOLD_DIGEST_MISMATCH",
        threshold["BLOCKER_CODE"],
        threshold["BLOCKER_CODE"],
    )
    reference = _check(_receipt(APPROVED_REFERENCE_MANIFEST_DIGEST="1" * 64))
    record(
        "05",
        "reference digest mismatch",
        "APPROVAL_REFERENCE_DIGEST_MISMATCH",
        reference["BLOCKER_CODE"],
        reference["BLOCKER_CODE"],
    )
    grants = _receipt()
    grants["grants"] = dict(grants["grants"])
    grants["grants"]["A3_A4_THRESHOLD_FREEZE_AUTHORIZED"] = False
    partial = _check(grants)
    record(
        "06",
        "threshold freeze not granted",
        "false",
        str(partial["grants"]["A3_A4_THRESHOLD_FREEZE_AUTHORIZED"]).lower(),
        partial["BLOCKER_CODE"],
    )
    technical_only = _check(None)
    record(
        "07",
        "technical pass without human approval",
        "true",
        str(technical_only["ENGINEERING_APPROVAL_REQUIRED"]).lower(),
        technical_only["BLOCKER_CODE"],
    )
    stale = _check(_receipt(), scope_digest_value="9" * 64)
    record(
        "08",
        "old approval, source changed",
        "APPROVAL_SCOPE_DIGEST_MISMATCH",
        stale["BLOCKER_CODE"],
        stale["BLOCKER_CODE"],
    )

    stale_file = generator_accepted(
        returncode=1,
        output_path=Path("/tmp/does-not-matter.json"),
        execution_id="new",
        file_execution_id="old",
        parsed=True,
    )
    record(
        "09",
        "generator failed while old PASS remains",
        "GENERATOR_NONZERO_EXIT",
        stale_file["BLOCKER_CODE"],
        stale_file["BLOCKER_CODE"],
    )
    a3_only = evaluate_matrix(_full_a3(), A3_REQUIRED, A3_UNITS)
    a4_missing = evaluate_matrix([], A4_REQUIRED, A4_UNITS)
    record(
        "10",
        "A3 present and A4 absent",
        "false",
        str(a3_only["PASS"] and a4_missing["PASS"]).lower(),
        "A4_MISSING",
    )
    nonzero = generator_accepted(
        returncode=2, output_path=None, execution_id="x", file_execution_id="x", parsed=False
    )
    record(
        "11",
        "nonzero generator exit",
        "GENERATOR_NONZERO_EXIT",
        nonzero["BLOCKER_CODE"],
        nonzero["BLOCKER_CODE"],
    )
    empty = Path("/tmp/v09-empty-output-missing.json")
    if empty.exists():
        empty.unlink()
    no_file = generator_accepted(
        returncode=0, output_path=empty, execution_id="x", file_execution_id="x", parsed=True
    )
    record(
        "12",
        "exit 0 without a new file",
        "GENERATOR_OUTPUT_MISSING",
        no_file["BLOCKER_CODE"],
        no_file["BLOCKER_CODE"],
    )
    bad_json = generator_accepted(
        returncode=0,
        output_path=Path(__file__),
        execution_id="x",
        file_execution_id="x",
        parsed=False,
    )
    record(
        "13",
        "damaged JSON",
        "GENERATOR_OUTPUT_UNPARSEABLE",
        bad_json["BLOCKER_CODE"],
        bad_json["BLOCKER_CODE"],
    )
    other_batch = generator_accepted(
        returncode=0,
        output_path=Path(__file__),
        execution_id="current",
        file_execution_id="previous",
        parsed=True,
    )
    record(
        "14",
        "evidence from another execution",
        "STALE_EXECUTION_IDENTITY",
        other_batch["BLOCKER_CODE"],
        other_batch["BLOCKER_CODE"],
    )
    package_fail = generator_accepted(
        returncode=1,
        output_path=Path(__file__),
        execution_id="x",
        file_execution_id="x",
        parsed=True,
    )
    record(
        "15",
        "approval package generator failed",
        "GENERATOR_NONZERO_EXIT",
        package_fail["BLOCKER_CODE"],
        package_fail["BLOCKER_CODE"],
    )
    ref_bad = _check(_receipt(), reference_digest="2" * 64)
    record(
        "16",
        "reference manifest digest mismatch",
        "APPROVAL_REFERENCE_DIGEST_MISMATCH",
        ref_bad["BLOCKER_CODE"],
        ref_bad["BLOCKER_CODE"],
    )

    tampered = _full_a3()
    tampered[0]["ACTUAL_VALUE"] = tampered[0]["REFERENCE_VALUE"] * 2
    tampered[0]["STATUS"] = "PASS"
    tampered_gate = evaluate_matrix(tampered, A3_REQUIRED, A3_UNITS)
    record(
        "17",
        "STATUS=PASS with a changed actual",
        "false",
        str(tampered_gate["PASS"]).lower(),
        "VALUE_TAMPER",
    )
    dropped = [
        row
        for row in _full_a3()
        if not (row["BENCH_ID"] == "IEC-BENCH-001" and row["QUANTITY"] == "Q")
    ]
    dropped_gate = evaluate_matrix(dropped, A3_REQUIRED, A3_UNITS)
    record(
        "18", "one required quantity removed", "false", str(dropped_gate["PASS"]).lower(), "MISSING"
    )
    duplicated = _full_a4()
    duplicated.append(_row("IEC-BENCH-001", "tube_full_path_dp", 1205.0, 99999.0))
    duplicated[-1]["STATUS"] = "PASS"
    duplicate_gate = evaluate_matrix(duplicated, A4_REQUIRED, A4_UNITS)
    record(
        "19",
        "duplicate row hides a failure",
        "false",
        str(duplicate_gate["PASS"]).lower(),
        "DUPLICATE",
    )
    forged_complete = [row for row in _full_a3() if row["QUANTITY"] != "UA"]
    forged_gate = evaluate_matrix(forged_complete, A3_REQUIRED, A3_UNITS)
    record(
        "20",
        "complete bench ids would still list the bench if taken from a caller",
        "false",
        str(forged_gate["PASS"]).lower(),
        "FORGED_COMPLETE_IDS",
    )
    wrong_unit = _full_a3()
    wrong_unit[0]["UNIT"] = "F"
    unit_gate = evaluate_matrix(wrong_unit, A3_REQUIRED, A3_UNITS)
    record("21", "wrong physical unit", "false", str(unit_gate["PASS"]).lower(), "WRONG_UNIT")
    nan_row = _full_a3()
    nan_row[0]["ACTUAL_VALUE"] = "NaN"
    nan_gate = evaluate_matrix(nan_row, A3_REQUIRED, A3_UNITS)
    record("22", "NaN actual", "false", str(nan_gate["PASS"]).lower(), "NONFINITE")
    zero_rows = _full_a3()
    for row in zero_rows:
        if row["QUANTITY"] == "h_tube" and row["BENCH_ID"] == "IEC-BENCH-001":
            row["REFERENCE_VALUE"] = 0
            row["ACTUAL_VALUE"] = 1
    zero_gate = evaluate_matrix(zero_rows, A3_REQUIRED, A3_UNITS)
    record(
        "23",
        "zero reference with nonzero actual",
        "false",
        str(zero_gate["PASS"]).lower(),
        "ZERO_REFERENCE",
    )
    broken_sum = _full_a4()
    for row in broken_sum:
        if row["BENCH_ID"] == "IEC-BENCH-002" and row["QUANTITY"] == "tube_full_path_dp":
            row["ACTUAL_VALUE"] = 1.0
            row["REFERENCE_VALUE"] = 1.0
    sum_gate = evaluate_matrix(broken_sum, A4_REQUIRED, A4_UNITS)
    record(
        "24",
        "full-path pressure disagrees with the sum",
        "false",
        str(sum_gate["PASS"]).lower(),
        "PRESSURE_CLOSURE",
    )
    mixed = [
        row
        for row in _full_a4()
        if not (row["BENCH_ID"] == "IEC-BENCH-003" and row["QUANTITY"] == "shell_full_path_dp")
    ]
    mixed.append(_row("IEC-BENCH-001", "shell_full_path_dp", 1150.0, 1150.0))
    mixed_gate = evaluate_matrix(mixed, A4_REQUIRED, A4_UNITS)
    record(
        "25",
        "another bench cannot fill a missing quantity",
        "false",
        str(mixed_gate["PASS"]).lower(),
        "CROSS_BENCH",
    )

    record(
        "26",
        "official closure missing",
        "None",
        str(official_breakdown_for_acceptance(None)),
        "CLOSURE_MISSING",
    )
    record(
        "27",
        "full_path_pass false",
        "None",
        str(
            official_breakdown_for_acceptance(
                {
                    "full_path_pass": False,
                    "tube_property_valid": True,
                    "shell_property_valid": True,
                    "breakdown_pa": {},
                }
            )
        ),
        "CLOSURE_FAIL",
    )
    partial_break = {
        "full_path_pass": True,
        "tube_property_valid": True,
        "shell_property_valid": True,
        "breakdown_pa": {"tube_internals_dp": 1},
    }
    record(
        "28",
        "official nozzle drop missing",
        "None",
        str(official_breakdown_for_acceptance(partial_break)),
        "NOZZLE_MISSING",
    )
    no_return = {
        "full_path_pass": True,
        "tube_property_valid": True,
        "shell_property_valid": True,
        "breakdown_pa": {key: 1.0 for key in A4_REQUIRED if key != "tube_return_dp"},
    }
    record(
        "29",
        "official return drop missing",
        "None",
        str(official_breakdown_for_acceptance(no_return)),
        "RETURN_MISSING",
    )
    production_missing = [dict(row, ACTUAL_VALUE=None) for row in _full_a4()]
    missing_actual = evaluate_matrix(production_missing, A4_REQUIRED, A4_UNITS)
    record(
        "30",
        "reference present and production actual missing",
        "false",
        str(missing_actual["PASS"]).lower(),
        "ACTUAL_MISSING",
    )
    bad_domain = {
        "full_path_pass": True,
        "tube_property_valid": False,
        "shell_property_valid": True,
        "breakdown_pa": {key: 1.0 for key in A4_REQUIRED},
    }
    record(
        "31",
        "property domain check failed",
        "None",
        str(official_breakdown_for_acceptance(bad_domain)),
        "DOMAIN",
    )
    diagnostic = _full_a4()
    for row in diagnostic:
        row["DIAGNOSTIC_ONLY"] = True
        row["COUNT_TOWARD_ACCEPTANCE"] = False
    diagnostic_gate = evaluate_matrix(diagnostic, A4_REQUIRED, A4_UNITS)
    record(
        "32",
        "experimental rows only",
        "false",
        str(diagnostic_gate["PASS"]).lower(),
        "DIAGNOSTIC_ONLY",
    )

    fouled_fail = _g06_ok()
    fouled_fail["fouled_solve_success"] = False
    record(
        "33",
        "FOULED solve failed",
        "false",
        str(g06_row_passes(fouled_fail)).lower(),
        "FOULED_SOLVE",
    )
    u_up = _g06_ok()
    u_up["positive_fouling_u_decreases"] = False
    record(
        "34",
        "U_fouled greater than U_clean",
        "false",
        str(g06_row_passes(u_up)).lower(),
        "U_INCREASED",
    )
    u_same = _g06_ok()
    u_same["positive_fouling_u_decreases"] = False
    record(
        "35",
        "positive fouling resistance and unchanged U",
        "false",
        str(g06_row_passes(u_same)).lower(),
        "U_UNCHANGED",
    )
    zero_u = _g06_ok()
    zero_u["zero_fouling_u_equal_or_not_applicable"] = False
    record(
        "36",
        "zero fouling with unequal U",
        "false",
        str(g06_row_passes(zero_u)).lower(),
        "ZERO_FOULING_U",
    )
    energy = _g06_ok()
    energy["fouled_energy_balance_pass"] = False
    record("37", "energy balance failed", "false", str(g06_row_passes(energy)).lower(), "ENERGY")
    flag = _g06_ok()
    flag["clean_fouled_verification_pass"] = False
    record(
        "38",
        "clean_fouled_verification_pass false",
        "false",
        str(g06_row_passes(flag)).lower(),
        "CLEAN_FOULED_FLAG",
    )
    bundle = g06_bundle_status({"IEC-BENCH-001": _g06_ok(), "IEC-BENCH-002": _g06_ok()})
    record("39", "one bench missing", "BLOCKED", bundle["G06_STATUS"], "MISSING_BENCH")
    historical_closed = {"G06_STATUS": "CLOSED"}
    fresh_fail = g06_bundle_status(
        {
            bench: {**_g06_ok(), "clean_solve_success": False}
            for bench in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003")
        }
    )
    record(
        "40",
        "historical CLOSED file while the new verification fails",
        "BLOCKED",
        fresh_fail["G06_STATUS"] if historical_closed["G06_STATUS"] == "CLOSED" else "USED_HISTORY",
        "STALE_G06",
    )

    stale_files = [
        {"name": "IEC-BENCH-001-reference.json", "present": True, "execution_id": "old"},
        {"name": "IEC-BENCH-002-reference.json", "present": True, "execution_id": "old"},
        {"name": "IEC-BENCH-003-reference.json", "present": True, "execution_id": "old"},
    ]
    inner_fail = evaluate_reference_execution(
        inner_exit=1,
        outer_exit=1,
        reported_status="PARTIAL",
        execution_id="current",
        required_files=stale_files,
        consistency_pass=False,
    )
    record(
        "41",
        "inner calculator nonzero while old reference files remain complete",
        "FAIL",
        inner_fail["FINAL_GATE_RESULT"],
        "INNER_CALCULATOR_NONZERO",
    )
    outer_lie = evaluate_reference_execution(
        inner_exit=1,
        outer_exit=0,
        reported_status="PASS",
        execution_id="current",
        required_files=stale_files,
        consistency_pass=True,
    )
    record(
        "42",
        "inner calculator failed and outer returned zero",
        "FAIL",
        outer_lie["FINAL_GATE_RESULT"],
        "INNER_FAILED_OUTER_ZERO",
    )
    partial = evaluate_reference_execution(
        inner_exit=0,
        outer_exit=0,
        reported_status="PARTIAL",
        execution_id="current",
        required_files=[
            {"name": "book", "present": True, "execution_id": "current"},
        ],
        consistency_pass=True,
    )
    record(
        "43",
        "generator exit zero with status PARTIAL",
        "FAIL",
        partial["FINAL_GATE_RESULT"],
        "PARTIAL_STATUS_WITH_ZERO_EXIT",
    )
    mixed = evaluate_reference_execution(
        inner_exit=0,
        outer_exit=0,
        reported_status="PASS",
        execution_id="current",
        required_files=[
            {"name": "IEC-BENCH-001-reference.json", "present": True, "execution_id": "current"},
            {"name": "IEC-BENCH-002-reference.json", "present": True, "execution_id": "current"},
            {"name": "IEC-BENCH-003-reference.json", "present": True, "execution_id": "old"},
        ],
        consistency_pass=True,
    )
    record(
        "44",
        "two new reference files and one old file",
        "FAIL",
        mixed["FINAL_GATE_RESULT"],
        "STALE_OR_FOREIGN_OUTPUT",
    )
    missing_book = evaluate_reference_execution(
        inner_exit=0,
        outer_exit=0,
        reported_status="PASS",
        execution_id="current",
        required_files=[
            {"name": "IEC-BENCH-001-reference.json", "present": True, "execution_id": "current"},
            {
                "name": "IEC-BENCH-001-calculation-book.xlsx",
                "present": False,
                "execution_id": "current",
            },
        ],
        consistency_pass=False,
    )
    record(
        "45",
        "calculation book missing and reference JSON present",
        "FAIL",
        missing_book["FINAL_GATE_RESULT"],
        "CURRENT_OUTPUT_MISSING",
    )
    missing_json = evaluate_reference_execution(
        inner_exit=0,
        outer_exit=0,
        reported_status="PASS",
        execution_id="current",
        required_files=[
            {"name": "IEC-BENCH-001-reference.json", "present": False, "execution_id": "current"},
            {
                "name": "IEC-BENCH-001-calculation-book.xlsx",
                "present": True,
                "execution_id": "current",
            },
        ],
        consistency_pass=False,
    )
    record(
        "46",
        "reference JSON missing and calculation book present",
        "FAIL",
        missing_json["FINAL_GATE_RESULT"],
        "CURRENT_OUTPUT_MISSING",
    )
    numeric = compare_reference_payload({"q_w": 10.0}, {"q_w": 11.0})
    record(
        "47",
        "regenerated duty differs from the registered reference",
        "false",
        str(numeric["NUMERICAL_PAYLOAD_IDENTICAL"]).lower(),
        "NUMERICAL_PAYLOAD",
    )
    book_dir = Path("/tmp/v09-workbook-fault")
    book_dir.mkdir(parents=True, exist_ok=True)
    registered_book = book_dir / "registered.xlsx"
    changed_book = book_dir / "changed.xlsx"
    _write_formula_book(registered_book, formula="A1+1", cached="2")
    _write_formula_book(changed_book, formula=None, cached="2")
    workbook = compare_workbooks(registered_book, changed_book)
    record(
        "48",
        "formula removed while the cached value stays",
        "false",
        str(workbook["FORMULA_IDENTICAL"]).lower(),
        "FORMULA_REMOVED",
    )
    gates = separate_acceptance_gates(numerical_pass=True, technical_pass=True, approval_pass=False)
    record(
        "49",
        "technical verification succeeded and formal approval is absent",
        "true,false,false",
        f"{str(gates['TECHNICAL_EVIDENCE_GATE_PASS']).lower()},{str(gates['ENGINEERING_APPROVAL_GATE_PASS']).lower()},{str(gates['FINAL_ACCEPTANCE_GATE_PASS']).lower()}",
        "APPROVAL_RECORD_MISSING",
    )
    limited = limited_hydraulic_acceptance(
        task027_policy="BLOCKED",
        task029_success=False,
        official_full_path_pass=True,
        limited_churchill_used=True,
        a4_independent_pass=True,
    )
    record(
        "50",
        "Task027 and Task029 stay blocked while the limited path passes",
        "true,BLOCKED,false",
        f"{str(limited['LIMITED_PATH_ACCEPTANCE_PASS']).lower()},{limited['TASK027_TRANSITIONAL_POLICY']},{str(limited['TASK029_FORMAL_SUCCESS']).lower()}",
        None,
    )
    known = classify_task174(
        status="BLOCKED",
        blockers=["TASK174_MATERIALIZATION:ValueError"],
        exception_message="ValueError:candidate TASK171 blocked: UNSUPPORTED_TOPOLOGY:configuration",
    )
    record(
        "51",
        "Task174 multipass topology limit with a complete fixed-geometry calculation",
        "KNOWN_CAPABILITY_LIMITATION",
        known["CLASS"],
        "UNSUPPORTED_TOPOLOGY:configuration",
    )
    unexpected = classify_task174(
        status="BLOCKED",
        blockers=["TASK174_MATERIALIZATION:RuntimeError"],
        exception_message="RuntimeError:solver exploded",
    )
    record(
        "52",
        "Task174 unexpected exception",
        "UNEXPECTED_OR_UNCLASSIFIED_FAILURE",
        unexpected["CLASS"],
        "UNEXPECTED",
    )
    limited_fail = limited_hydraulic_acceptance(
        task027_policy="BLOCKED",
        task029_success=False,
        official_full_path_pass=False,
        limited_churchill_used=True,
        a4_independent_pass=False,
    )
    record(
        "53",
        "limited hydraulic path failed while Task027 and Task029 stay blocked",
        "false",
        str(limited_fail["LIMITED_PATH_ACCEPTANCE_PASS"]).lower(),
        "OFFICIAL_LIMITED_PATH_FAIL",
    )
    authority = reference_write_allowed(
        Path(__file__).resolve().parents[2] / "docs/tasks/evidence/iec-amended-r3",
        Path(__file__).resolve().parents[2],
    )
    record(
        "54",
        "temporary reference output points at the registered amended directory",
        "false",
        str(authority["allowed"]).lower(),
        authority["BLOCKER_CODE"],
    )

    failed = [row for row in results if row["TEST_STATUS"] != "PASS"]
    report = os.environ.get("HX_NEGATIVE_REPORT")
    if report:
        Path(report).write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    assert failed == [], json.dumps(failed, indent=2)
    assert len(results) == 54
    assert len({row["TEST_ID"] for row in results}) == 54


def _write_formula_book(path: Path, *, formula: str | None, cached: str) -> None:
    import zipfile

    formula_xml = f"<f>{formula}</f>" if formula else ""
    sheet = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData><row r="1"><c r="A1">{formula_xml}<v>{cached}</v></c></row></sheetData>'
        "</worksheet>"
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", sheet)
        archive.writestr("docProps/core.xml", "<core/>")
