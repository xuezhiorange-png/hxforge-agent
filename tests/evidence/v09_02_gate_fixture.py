# ruff: noqa: E501
"""Isolated evidence fixtures for the V09-02 end-to-end gate tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "docs/tasks/evidence/scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from v09_02_acceptance_integrity import (  # noqa: E402
    A3_ACTUAL_FIELDS,
    A3_REFERENCE_FIELDS,
    A3_REQUIRED,
    A3_UNITS,
    A4_REFERENCE_FIELDS,
    A4_REQUIRED,
    A4_UNITS,
    R0_PINNED_MATRIX_HASH,
    nested_get,
    sha256_file,
)

BENCHES = ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003")


def _fixture_r0_coverage() -> dict[str, Any]:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-o",
            "addopts=",
            "tests/exchangers/shell_tube/test_task169_selection_release.py",
        ],
        cwd=REPO,
        env={**os.environ, "PYTHONPATH": ".", "HX_R0_V08_REPLAY_ACTIVE": "1"},
        capture_output=True,
        text=True,
    )
    nodes = [
        line.strip().split()[0]
        for line in proc.stdout.splitlines()
        if line.strip().startswith(
            "tests/exchangers/shell_tube/test_task169_selection_release.py::"
        )
    ]
    return {
        "r0_v08_exact_replay_collected_node_count": len(nodes),
        "r0_v08_exact_replay_collected_nodes": nodes,
        "r0_v08_exact_replay_executed_nodes": list(nodes),
        "r0_v08_exact_replay_passed_nodes": list(nodes),
        "r0_v08_exact_replay_failed_nodes": [],
        "r0_v08_exact_replay_skipped_nodes": [],
        "r0_v08_exact_replay_passed_count": len(nodes),
        "r0_v08_exact_replay_failed_count": 0,
        "r0_v08_exact_replay_skipped_count": 0,
        "r0_v08_exact_replay_collected_nodes_sample": nodes[:20],
        "pytest_targets_executed": [
            "tests/exchangers/shell_tube/test_task169_selection_release.py"
        ],
    }


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
        return
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _case(bench: str) -> dict[str, Any]:
    names = {
        "IEC-BENCH-001": "tests/fixtures/v09_iec_bench_001_pinned_case.json",
        "IEC-BENCH-002": "tests/fixtures/v09_iec_bench_002_pinned_case.json",
        "IEC-BENCH-003": "tests/fixtures/v09_iec_bench_003_pinned_case.json",
    }
    return json.loads((REPO / names[bench]).read_text(encoding="utf-8"))


def write_valid_evidence(output_dir: Path, execution_id: str) -> None:
    production: dict[str, Any] = {
        "EXECUTION_ID": execution_id,
        "producer": "run_bench_full_rating",
        "benches": {},
    }
    a3_rows: list[dict[str, Any]] = []
    a4_rows: list[dict[str, Any]] = []
    g06_rows: list[dict[str, Any]] = []
    for bench in BENCHES:
        ref_path = REPO / "docs/tasks/evidence/iec-amended-r3" / f"{bench}-reference.json"
        ref = json.loads(ref_path.read_text(encoding="utf-8"))
        digest = sha256_file(ref_path)
        kernel = {"resistance": {}}
        breakdown = {}
        for quantity in A3_REQUIRED:
            value = nested_get(ref, A3_REFERENCE_FIELDS[quantity])
            field = A3_ACTUAL_FIELDS[quantity]
            parts = field.split(".")
            if len(parts) == 2:
                kernel[parts[1]] = value
            else:
                kernel["resistance"][parts[2]] = value
            a3_rows.append(
                {
                    "BENCH_ID": bench,
                    "QUANTITY": quantity,
                    "UNIT": A3_UNITS[quantity],
                    "REFERENCE_VALUE": value,
                    "REFERENCE_SOURCE": f"iec-amended-r3/{bench}-reference.json",
                    "REFERENCE_SOURCE_FIELD": A3_REFERENCE_FIELDS[quantity],
                    "REFERENCE_DIGEST": digest,
                    "ACTUAL_VALUE": value,
                    "ACTUAL_PRODUCER": "run_bench_full_rating",
                    "ACTUAL_SOURCE_FIELD": field,
                    "ACTUAL_EXECUTION_ID": execution_id,
                    "STATUS": "PASS",
                    "COUNT_TOWARD_ACCEPTANCE": True,
                }
            )
        for quantity in A4_REQUIRED:
            value = nested_get(ref, A4_REFERENCE_FIELDS[quantity])
            breakdown[quantity] = value
            a4_rows.append(
                {
                    "BENCH_ID": bench,
                    "QUANTITY": quantity,
                    "UNIT": A4_UNITS[quantity],
                    "REFERENCE_VALUE": value,
                    "REFERENCE_SOURCE": f"iec-amended-r3/{bench}-reference.json",
                    "REFERENCE_SOURCE_FIELD": A4_REFERENCE_FIELDS[quantity],
                    "REFERENCE_DIGEST": digest,
                    "ACTUAL_VALUE": value,
                    "ACTUAL_PRODUCER": "run_bench_full_rating",
                    "ACTUAL_SOURCE_FIELD": f"official_hydraulic_closure.breakdown_pa.{quantity}",
                    "ACTUAL_EXECUTION_ID": execution_id,
                    "STATUS": "PASS",
                    "COUNT_TOWARD_ACCEPTANCE": True,
                }
            )
        production["benches"][bench] = {
            "kernel_clean": kernel,
            "official_hydraulic_closure": {"breakdown_pa": breakdown},
        }
        case = _case(bench)
        from v09_02_acceptance_integrity import extract_effective_production_geometry

        live_geometry = extract_effective_production_geometry(bench, REPO)
        identity = {
            "geometry_identity": f"geom-{bench}",
            "area_outer_m2": str(ref["geometry"]["area_outer_m2"]),
            "physical_tube_count": live_geometry["physical_tube_count"],
            "tube_pass_count": live_geometry["tube_pass_count"],
            "tube_od_m": live_geometry["tube_od_m"],
            "tube_id_m": live_geometry["tube_id_m"],
            "tube_length_m": live_geometry["tube_length_m"],
            "shell_id_m": live_geometry["shell_id_m"],
            "baffle_count": live_geometry["baffle_count"],
            "baffle_spacing_m": live_geometry["baffle_spacing_m"],
            "baffle_cut_fraction": live_geometry["baffle_cut_fraction"],
            "baffle_cut_height_m": live_geometry["baffle_cut_height_m"],
            "layout": live_geometry["layout"],
            "KERNEL_STATUS": "RATING_SUCCESS",
            "SOLVE_STATUS": "RATING_COMPUTATION_VALID",
            "arrangement": ref.get("arrangement"),
            "tube_inlet_temperature_k": case["tube_side"]["inlet_temperature_k"],
            "shell_inlet_temperature_k": case["shell_side"]["inlet_temperature_k"],
            "tube_inlet_pressure_pa": case["tube_side"]["inlet_pressure_pa"],
            "shell_inlet_pressure_pa": case["shell_side"]["inlet_pressure_pa"],
            "tube_mass_flow_kg_s": case["tube_side"]["mass_flow_kg_s"],
            "shell_mass_flow_kg_s": case["shell_side"]["mass_flow_kg_s"],
            "tube_fluid": case["tube_side"]["fluid"],
            "shell_fluid": case["shell_side"]["fluid"],
            "property_provider": "CoolPropProvider",
        }
        u_clean = 1000.0
        r_fi = 0.0001
        r_fo = 0.0002
        u_foul = 1.0 / (1.0 / u_clean + r_fi + r_fo)
        area = float(ref["geometry"]["area_outer_m2"])
        ua_clean = u_clean * area
        ua_foul = u_foul * area
        clean_identity = {"FOULING_SCENARIO": "CLEAN", **identity}
        fouled_identity = {"FOULING_SCENARIO": "FOULED", **identity}
        effective_geometry = {
            "shell_id_m": identity["shell_id_m"],
            "tube_od_m": identity["tube_od_m"],
            "tube_id_m": identity["tube_id_m"],
            "tube_length_m": identity["tube_length_m"],
            "physical_tube_count": identity["physical_tube_count"],
            "tube_pass_count": identity["tube_pass_count"],
            "baffle_count": identity["baffle_count"],
            "baffle_spacing_m": identity["baffle_spacing_m"],
            "baffle_cut_fraction": identity["baffle_cut_fraction"],
            "baffle_cut_height_m": identity["baffle_cut_height_m"],
            "layout": identity["layout"],
            "area_outer_m2": identity["area_outer_m2"],
            "provenance": "SAME_EXECUTION_PRODUCER_OBJECT",
            "source": "same_execution_task022_geometry",
        }
        tube_in = float(identity["tube_inlet_temperature_k"])
        shell_in = float(identity["shell_inlet_temperature_k"])
        tube_is_hot = tube_in > shell_in
        clean_q = "200000.01" if tube_is_hot else "-200000.01"
        clean_shell_q = "200000" if tube_is_hot else "-200000"
        fouled_q = "190000.01" if tube_is_hot else "-190000.01"
        fouled_shell_q = "190000" if tube_is_hot else "-190000"
        clean_tube_out = "310.15" if tube_is_hot else str(tube_in + 8.0)
        clean_shell_out = str(shell_in + 8.0) if tube_is_hot else str(shell_in - 8.0)
        fouled_tube_out = "309.15" if tube_is_hot else str(tube_in + 7.0)
        fouled_shell_out = str(shell_in + 7.0) if tube_is_hot else str(shell_in - 7.0)
        if tube_is_hot:
            clean_tube_out = str(tube_in - 4.0)
            fouled_tube_out = str(tube_in - 3.0)
        g06_rows.append(
            {
                "iec_id": bench,
                "status": "RATING_COMPUTATION_VALID",
                "u_clean_outer_w_m2_k": str(u_clean),
                "u_fouled_outer_w_m2_k": str(u_foul),
                "q_clean_w": "200000",
                "q_fouled_w": "190000",
                "clean_identity": clean_identity,
                "fouled_identity": fouled_identity,
                "EFFECTIVE_SOLVE_GEOMETRY": effective_geometry,
                "EFFECTIVE_CLEAN_SOLVE_GEOMETRY": {**effective_geometry, "scenario": "CLEAN"},
                "EFFECTIVE_FOULED_SOLVE_GEOMETRY": {**effective_geometry, "scenario": "FOULED"},
                "EFFECTIVE_GEOMETRY_DIGEST": __import__(
                    "v09_02_acceptance_integrity"
                ).effective_geometry_digest(
                    {**effective_geometry, "scenario": "CLEAN"},
                    {**effective_geometry, "scenario": "FOULED"},
                ),
                "checks": {
                    "clean_solve_success": True,
                    "fouled_solve_success": True,
                    "clean_energy_balance_pass": True,
                    "fouled_energy_balance_pass": True,
                    "clean_converged": True,
                    "fouled_converged": True,
                    "same_geometry_and_boundary": True,
                    "scenario_identity_correct": True,
                    "u_positive_finite": True,
                    "zero_fouling_u_equal_or_not_applicable": True,
                    "positive_fouling_u_decreases": True,
                    "fouled_q_le_clean_q": True,
                    "fouling_area_basis_consistent": True,
                    "clean_fouled_verification_pass": True,
                },
                "scenario_records": [
                    {
                        "BENCH_ID": bench,
                        "FOULING_SCENARIO": "CLEAN",
                        "R_FOULING_INSIDE": 0,
                        "R_FOULING_OUTSIDE": 0,
                        "U_CLEAN": u_clean,
                        "U_FOULED": u_clean,
                        "UA_CLEAN": ua_clean,
                        "UA_FOULED": ua_clean,
                        "Q_CLEAN": 200000,
                        "Q_FOULED": 200000,
                        "ENERGY_RESIDUAL": "0.01",
                        "Q_TUBE_W": clean_q,
                        "Q_SHELL_W": clean_shell_q,
                        "KERNEL_Q_W": 200000,
                        "T_TUBE_OUT": clean_tube_out,
                        "T_SHELL_OUT": clean_shell_out,
                        "ENERGY_BALANCE_PASS": True,
                        "CONVERGENCE_STATUS": True,
                        "SOLVE_STATUS": "RATING_COMPUTATION_VALID",
                        "identity": clean_identity,
                    },
                    {
                        "BENCH_ID": bench,
                        "FOULING_SCENARIO": "FOULED",
                        "R_FOULING_INSIDE": r_fi,
                        "R_FOULING_OUTSIDE": r_fo,
                        "U_CLEAN": u_clean,
                        "U_FOULED": u_foul,
                        "UA_CLEAN": ua_clean,
                        "UA_FOULED": ua_foul,
                        "Q_CLEAN": 200000,
                        "Q_FOULED": 190000,
                        "ENERGY_RESIDUAL": "0.01",
                        "Q_TUBE_W": fouled_q,
                        "Q_SHELL_W": fouled_shell_q,
                        "KERNEL_Q_W": 190000,
                        "T_TUBE_OUT": fouled_tube_out,
                        "T_SHELL_OUT": fouled_shell_out,
                        "ENERGY_BALANCE_PASS": True,
                        "CONVERGENCE_STATUS": True,
                        "SOLVE_STATUS": "RATING_COMPUTATION_VALID",
                        "identity": fouled_identity,
                    },
                ],
            }
        )

    _write(
        output_dir / "V09-02-a3-production-comparison-matrix-r1.json",
        {
            "EXECUTION_ID": execution_id,
            "rows": a3_rows,
            "INDEPENDENT_GATE": {"PASS": True, "COMPLETE_BENCH_IDS": list(BENCHES)},
        },
    )
    _write(
        output_dir / "V09-02-a4-production-comparison-matrix-r1.json",
        {
            "EXECUTION_ID": execution_id,
            "rows": a4_rows,
            "INDEPENDENT_GATE": {"PASS": True, "COMPLETE_BENCH_IDS": list(BENCHES)},
        },
    )
    _write(output_dir / "V09-02-iec-production-actual-results-r1.json", production)
    _write(
        output_dir / "V09-02-g06-fouling-actual-solve.json",
        {
            "EXECUTION_ID": execution_id,
            "G06_STATUS": "CLOSED",
            "G06_THERMAL_VERIFICATION_PASS": True,
            "GEOMETRY_SOURCE": "LIVE_PRODUCER",
            "bench_rows": g06_rows,
        },
    )
    _write(
        output_dir / "V09-02-r0-v08-exact-replay-witness-r1.json",
        {
            "EXECUTION_ID": execution_id,
            "R0_V08_ACTUAL_RECOMPUTED_HASH": R0_PINNED_MATRIX_HASH,
            "R0_V08_PINNED_EXPECTED_HASH": R0_PINNED_MATRIX_HASH,
            "R0_V08_MATRIX_HASH_MATCH": True,
            "pytest_r0_track_status": "PASS",
            "pytest_exit_code": 0,
            "pytest_execution_mode": "executed_in_worktree",
            "baseline_commit": "cdd48e361205dd3df1f24007aca36ca3ee048488",
            "pytest_command": [
                "python",
                "-m",
                "pytest",
                "tests/exchangers/shell_tube/test_task169_selection_release.py",
            ],
            "LEGACY_REPLAY_EXECUTED": True,
            "LEGACY_REPLAY_COVERAGE": _fixture_r0_coverage(),
        },
    )
    _write(
        output_dir / "V09-02-frozen-iec-manifest-verify-r1.json",
        {
            "EXECUTION_ID": execution_id,
            "FROZEN_IEC_MANIFEST_MATCH": True,
            "A1_A2_FROZEN_EVIDENCE_UNCHANGED": True,
        },
    )
    _write(
        output_dir / "V09-02-independent-reference-execution-r1.json",
        {
            "EXECUTION_ID": execution_id,
            "INNER_CALCULATOR_EXIT_CODE": 0,
            "INDEPENDENT_REFERENCE_COMPLETE_COUNT": 3,
            "AMENDED_INDEPENDENT_REFERENCE_COMPLETE_COUNT": 3,
            "NESTED_GATE": {"FINAL_GATE_RESULT": "PASS"},
            "REFERENCE_CONSISTENCY": [
                {
                    "iec_id": bench,
                    "consistent": True,
                    "numerical": {"NUMERICAL_PAYLOAD_IDENTICAL": True},
                    "workbook": {
                        "FORMULA_IDENTICAL": True,
                        "WORKSHEET_CONTENT_IDENTICAL": True,
                    },
                }
                for bench in BENCHES
            ],
            "status": "PASS",
        },
    )
    regen = output_dir / "reference-regen"
    regen.mkdir(parents=True, exist_ok=True)
    for bench in BENCHES:
        for suffix in ("reference.json", "calculation-book.xlsx"):
            source = REPO / "docs/tasks/evidence/iec-amended-r3" / f"{bench}-{suffix}"
            (regen / f"{bench}-{suffix}").write_bytes(source.read_bytes())
    manifest = json.loads(
        (REPO / "docs/tasks/evidence/iec-amended-r3/IEC-BENCH-AMENDED-MANIFEST.json").read_text(
            encoding="utf-8"
        )
    )
    manifest["EXECUTION_ID"] = execution_id
    manifest["output_dir"] = str(regen)
    for row in manifest["benches"]:
        row["path"] = str(regen / f"{row['iec_id']}-reference.json")
    _write(regen / "IEC-BENCH-AMENDED-MANIFEST.json", manifest)
    _write(
        output_dir / "V09-02-bench-002-churchill-actual-results-r1.json",
        {
            "EXECUTION_ID": execution_id,
            "status": "PASS",
            "formal_task027_transitional_policy": "BLOCKED",
            "TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED": False,
            "limited_domain_admission": {"LIMITED_DOMAIN_ADMITTED": True},
            "full_path_device_tube_hydraulics": {
                "task029_success": False,
                "rating_hydraulic_full_path_pass": True,
                "task174_status": "BLOCKED",
                "task174_blockers": ["TASK174_MATERIALIZATION:ValueError"],
                "official_hydraulic_closure": {
                    "full_path_pass": True,
                    "tube_property_valid": True,
                    "shell_property_valid": True,
                    "limited_churchill_friction_used": True,
                },
                "task174_exception_message": (
                    "ValueError: candidate TASK171 blocked: UNSUPPORTED_TOPOLOGY:configuration"
                ),
                "TASK174_EXCEPTION_PROVENANCE": "ACTUAL_EXECUTION_EXCEPTION",
                "ACTUAL_EXECUTION_EXCEPTION": {
                    "type": "ValueError",
                    "message": (
                        "ValueError: candidate TASK171 blocked: UNSUPPORTED_TOPOLOGY:configuration"
                    ),
                    "provenance": "ACTUAL_EXECUTION_EXCEPTION",
                },
                "REPLAY_EXCEPTION": {
                    "message": (
                        "ValueError: candidate TASK171 blocked: UNSUPPORTED_TOPOLOGY:configuration"
                    ),
                    "provenance": "REPLAY_EXCEPTION",
                },
            },
        },
    )
    slots = {}
    for slot in ("P220", "P250", "P275", "P330", "N1", "N2"):
        slots[slot] = {}
        for entry in ("I1_CLI", "I2_SYNC_API", "I3_STREAM_API"):
            if slot == "N1":
                klass = "THERMODYNAMICALLY_INFEASIBLE"
            elif slot == "N2":
                klass = "NO_FEASIBLE_OFFICIAL_CANDIDATE"
            elif slot == "P330":
                klass = "HAS_OFFICIAL_QUALIFIED_CANDIDATE"
            else:
                klass = "HAS_OFFICIAL_QUALIFIED_CANDIDATE"
            hash_input = {
                "schema_version": "fixture",
                "engineering_case_id": f"{slot}-case",
                "slot": slot,
            }
            from hexagent.engineering_compute.canonical_hash import (
                canonical_engineering_result_hash,
            )

            slots[slot][entry] = {
                "slot": slot,
                "entry": entry,
                "engineering_feasibility_class": klass,
                "CANONICAL_HASH_INPUT": hash_input,
                "CANONICAL_HASH_VERSION": "canonical_engineering_result_hash",
                "canonical_result_hash": canonical_engineering_result_hash(hash_input),
                "CANONICAL_HASH_RECOMPUTED": canonical_engineering_result_hash(hash_input),
                "rating_engine": "kernel_v09_fakheri",
                "thermal_authority_id": "V09-INDEPENDENT-ENGINEERING-RATING-KERNEL-FAKHERI-V1",
                "compute_status": "INPUT_BLOCKED" if slot == "N1" else "COMPUTE_COMPLETE",
                "input_validation_ok": slot != "N1",
                "engineering_case_id": f"{slot}-case",
                "candidate_count": 0 if slot in {"N1", "N2"} else 1,
                "qualified_official_candidate_count": 0 if slot in {"N1", "N2"} else 1,
                "qualified_official_candidate_ids": [] if slot in {"N1", "N2"} else ["C1"],
                "thermal_duty_pass_count": 0 if slot in {"N1", "N2"} else 1,
                "successful_e2e_count": 0 if slot in {"N1", "N2"} else 1,
                "normalized_input_hash": f"{slot}-input",
                "kernel_report_hash": f"{slot}-kernel",
            }
    _write(
        output_dir / "V09-02-cross-entry-acceptance-matrix-r1.json",
        {
            "EXECUTION_ID": execution_id,
            "cross_entry_execution_count": 18,
            "rows_by_slot": slots,
        },
    )
    candidate = {
        "candidate_id": "C1",
        "actual_q_w": "1",
        "final_qualification": "KERNEL_JOINT_E2E_SUCCESS",
        "energy_balance_pass": True,
    }
    cases = {}
    for name in ("P1_250kW", "P2", "P3", "R0_V09_330kW"):
        cases[name] = {
            engine: {"candidate_count": 1, "candidates": [candidate]}
            for engine in ("kernel_v1", "kernel_v09_fakheri")
        }
    cases["N2_infeasible"] = {
        engine: {"message": "discrete space empty after envelope filtering"}
        for engine in ("kernel_v1", "kernel_v09_fakheri")
    }
    _write(
        output_dir / "V09-02-engineering-regression-v08-vs-v09-r1.json",
        {
            "EXECUTION_ID": execution_id,
            "engines": ["kernel_v1", "kernel_v09_fakheri"],
            "cases": cases,
        },
    )


def known_task174() -> dict[str, Any]:
    return {
        "TASK174_STATUS": "BLOCKED",
        "CLASS": "KNOWN_CAPABILITY_LIMITATION",
        "KNOWN_CAPABILITY_LIMITATION": True,
        "exception_message": "ValueError: candidate TASK171 blocked: UNSUPPORTED_TOPOLOGY:configuration",
    }


class FixtureRunner:
    def __init__(self, fault: str | None = None) -> None:
        self.fault = fault
        self._written = False

    def __call__(
        self, cmd: list[str], *, cwd: Path, timeout: int
    ) -> subprocess.CompletedProcess[str]:
        del cwd, timeout
        output_dir = Path(os.environ["HX_EVIDENCE_OUTPUT_DIR"])
        execution_id = os.environ["HX_EVIDENCE_EXECUTION_ID"]
        joined = " ".join(cmd)
        if not self._written:
            write_valid_evidence(output_dir, execution_id)
            self._written = True
        if "v09_02_consolidated_engineering_approval_package.py" in joined:
            self._apply_fault(output_dir)
            return self._package(cmd, output_dir)
        self._apply_fault(output_dir)
        code = 0
        if self.fault == "r0_nonzero" and "v09_02_r0_v08_exact_replay.py" in joined:
            code = 1
        return subprocess.CompletedProcess(cmd, code, stdout="{}", stderr="")

    def _package(self, cmd: list[str], output_dir: Path) -> subprocess.CompletedProcess[str]:
        path = output_dir / "V09-02-consolidated-engineering-approval-package-r1.json"
        if self.fault == "package_missing":
            return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")
        if self.fault == "package_corrupt":
            _write(path, "{not-json")
            return subprocess.CompletedProcess(cmd, 0, stdout="{}", stderr="")
        receipt_path = os.environ.get("HX_APPROVAL_RECEIPT_PATH")
        if receipt_path and Path(receipt_path).is_file():
            from v09_02_acceptance_integrity import bind_engineering_evidence

            receipt = json.loads(Path(receipt_path).read_text(encoding="utf-8"))
            if receipt.get("APPROVED_EVIDENCE_DIGEST") == "pending":
                binding = bind_engineering_evidence(
                    repo=REPO,
                    output_dir=output_dir,
                    execution_id=os.environ["HX_EVIDENCE_EXECUTION_ID"],
                )
                receipt["APPROVED_EVIDENCE_DIGEST"] = binding["APPROVED_EVIDENCE_DIGEST"]
                Path(receipt_path).write_text(
                    json.dumps(receipt, indent=2) + "\n", encoding="utf-8"
                )
        proc = subprocess.run(
            cmd,
            cwd=REPO,
            env={**os.environ, "PYTHONPATH": str(REPO)},
            capture_output=True,
            text=True,
            timeout=120,
        )
        return proc

    def _apply_fault(self, output_dir: Path) -> None:
        if self.fault is None:
            return
        if self.fault == "a3_foreign_execution":
            path = output_dir / "V09-02-a3-production-comparison-matrix-r1.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["EXECUTION_ID"] = "other-batch"
            for row in payload["rows"]:
                row["ACTUAL_EXECUTION_ID"] = "other-batch"
            _write(path, payload)
        elif self.fault == "a3_q_zero":
            path = output_dir / "V09-02-a3-production-comparison-matrix-r1.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            for row in payload["rows"]:
                if row["BENCH_ID"] == "IEC-BENCH-001" and row["QUANTITY"] == "Q":
                    row["ACTUAL_VALUE"] = 0
                    row["STATUS"] = "PASS"
            payload["INDEPENDENT_GATE"] = {"PASS": True, "COMPLETE_BENCH_IDS": list(BENCHES)}
            _write(path, payload)
        elif self.fault == "a4_bad_digest":
            path = output_dir / "V09-02-a4-production-comparison-matrix-r1.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            for row in payload["rows"]:
                row["REFERENCE_DIGEST"] = "0" * 64
            payload["INDEPENDENT_GATE"] = {"PASS": True}
            _write(path, payload)
        elif self.fault == "regression_empty":
            path = output_dir / "V09-02-engineering-regression-v08-vs-v09-r1.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["cases"] = {}
            _write(path, payload)
        elif self.fault == "regression_missing_p1":
            path = output_dir / "V09-02-engineering-regression-v08-vs-v09-r1.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["cases"].pop("P1_250kW", None)
            _write(path, payload)
        elif self.fault == "cross_entry_nine":
            path = output_dir / "V09-02-cross-entry-acceptance-matrix-r1.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["rows_by_slot"] = {
                slot: payload["rows_by_slot"][slot] for slot in ("P330", "N1", "N2")
            }
            payload["cross_entry_execution_count"] = 9
            _write(path, payload)
        elif self.fault == "g06_empty_rows":
            path = output_dir / "V09-02-g06-fouling-actual-solve.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["bench_rows"] = []
            payload["G06_STATUS"] = "CLOSED"
            _write(path, payload)
        elif self.fault == "task029_false_success":
            path = output_dir / "V09-02-bench-002-churchill-actual-results-r1.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["formal_task027_transitional_policy"] = "BLOCKED"
            payload["full_path_device_tube_hydraulics"]["task029_success"] = True
            _write(path, payload)
        elif self.fault == "task174_runtime":
            path = output_dir / "V09-02-bench-002-churchill-actual-results-r1.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["full_path_device_tube_hydraulics"]["task174_status"] = "BLOCKED"
            payload["full_path_device_tube_hydraulics"]["task174_blockers"] = [
                "TASK174_MATERIALIZATION:RuntimeError"
            ]
            payload["full_path_device_tube_hydraulics"]["task174_exception_message"] = (
                "RuntimeError: solver exploded"
            )
            _write(path, payload)
        elif self.fault == "a4_replaced":
            path = output_dir / "V09-02-a4-production-comparison-matrix-r1.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["rows"][0]["ACTUAL_VALUE"] = 0
            _write(path, payload)
        elif self.fault == "g06_replaced":
            path = output_dir / "V09-02-g06-fouling-actual-solve.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["bench_rows"][0]["q_fouled_w"] = "210000"
            payload["bench_rows"][0]["scenario_records"][1]["Q_FOULED"] = 210000
            _write(path, payload)
        elif self.fault == "g06_geometry":
            path = output_dir / "V09-02-g06-fouling-actual-solve.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["bench_rows"][0]["fouled_identity"]["shell_id_m"] = "9.9"
            payload["bench_rows"][0]["scenario_records"][1]["identity"]["shell_id_m"] = "9.9"
            payload["G06_STATUS"] = "CLOSED"
            _write(path, payload)
        elif self.fault == "g06_boundary":
            path = output_dir / "V09-02-g06-fouling-actual-solve.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["bench_rows"][0]["fouled_identity"]["tube_mass_flow_kg_s"] = "99"
            payload["bench_rows"][0]["scenario_records"][1]["identity"]["tube_mass_flow_kg_s"] = (
                "99"
            )
            payload["G06_STATUS"] = "CLOSED"
            _write(path, payload)
