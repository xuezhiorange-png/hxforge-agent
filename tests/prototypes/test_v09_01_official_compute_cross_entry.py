"""V09-01 I1–I3 cross-entry official engineering compute acceptance."""

# ruff: noqa: E501

from __future__ import annotations

import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hexagent.engineering_compute.constants import OFFICIAL_RATING_ENGINE_KEY
from hexagent.engineering_compute.input_protocol import DEFAULT_MAX_CANDIDATES
from hexagent.engineering_compute.service import parity_engineering_subset
from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
from prototypes.v08_general_user_case.pipeline import (
    V08UserCaseValidationError,
    validate_and_build_solver_handoff,
)
from prototypes.v08_thermal_rating.case_identity_v08 import FIXTURE_250, FIXTURE_330
from prototypes.v08_thermal_rating.v08_06_kernel_version_acceptance import _N1_JSON
from prototypes.v08_thermal_rating.web.server import app
from tests.prototypes.v09_01_acceptance_closure_support import (
    assert_negative_engineering,
    assert_positive_engineering,
    engineering_summary,
    minimal_case_json_form,
)

REPO = Path(__file__).resolve().parents[2]
FIX220 = REPO / "tests/fixtures/v08_user_case_no_geometry_task174_admissible_alt.json"
FIX275 = REPO / "tests/fixtures/v08_user_case_p3_kernel_acceptance_v1.json"
FIX_N2 = REPO / "tests/fixtures/v08_user_case_infeasible_duty_5mw.json"
MAX_CANDIDATES = DEFAULT_MAX_CANDIDATES

CASE_MATRIX: tuple[tuple[str, str | Path], ...] = (
    ("P220", FIX220),
    ("P250", FIXTURE_250),
    ("P275", FIX275),
    ("P330", FIXTURE_330),
    ("N1", "INLINE_N1"),
    ("N2", FIX_N2),
)


def _fixture_text(slot: str, ref: str | Path) -> str:
    if ref == "INLINE_N1":
        return _N1_JSON
    return Path(ref).read_text(encoding="utf-8")


def _c_to_k(celsius: float) -> str:
    return str(Decimal(str(celsius)) + Decimal("273.15"))


def _kpa_to_pa(kpa: float) -> str:
    return str(Decimal(str(kpa)) * Decimal(1000))


def _fixture_to_design_form(case_json: str, *, max_candidates: int) -> dict[str, Any]:
    case = load_general_user_design_case_json(case_json)
    try:
        pipeline = validate_and_build_solver_handoff(case, provider=CoolPropProvider())
        n = pipeline.normalized
        return {
            "engineering_case_id": n.engineering_case_id,
            "tube_fluid": "PURE_ORDINARY_WATER",
            "shell_fluid": "PURE_ORDINARY_WATER",
            "tube_inlet_temperature_k": str(n.tube_side.inlet_temperature_k),
            "shell_inlet_temperature_k": str(n.shell_side.inlet_temperature_k),
            "tube_inlet_pressure_pa": str(n.tube_side.inlet_pressure_pa),
            "shell_inlet_pressure_pa": str(n.shell_side.inlet_pressure_pa),
            "tube_mass_flow_kg_s": str(n.tube_side.mass_flow_kg_s),
            "shell_mass_flow_kg_s": str(n.shell_side.mass_flow_kg_s),
            "target_duty_kw": str(n.target_duty_w / Decimal(1000)),
            "max_tube_side_pressure_drop_pa": str(n.max_tube_side_pressure_drop_pa),
            "max_shell_side_pressure_drop_pa": str(n.max_shell_side_pressure_drop_pa),
            "max_shell_inside_diameter_m": str(n.design_envelope.max_shell_inside_diameter_m),
            "max_tube_length_m": str(n.design_envelope.max_tube_length_m),
            "design_envelope_provenance_note": n.design_envelope.provenance_note,
            "notes": n.notes,
            "max_candidates": max_candidates,
            "run_mdot_verification": True,
            "rating_engine": OFFICIAL_RATING_ENGINE_KEY,
        }
    except V08UserCaseValidationError:
        doc = json.loads(case_json)
        env = doc.get("design_envelope") or {}
        return {
            "engineering_case_id": doc["engineering_case_id"],
            "tube_fluid": doc["tube_side"]["fluid"],
            "shell_fluid": doc["shell_side"]["fluid"],
            "tube_inlet_temperature_k": _c_to_k(doc["tube_side"]["inlet_temperature"]["value"]),
            "shell_inlet_temperature_k": _c_to_k(doc["shell_side"]["inlet_temperature"]["value"]),
            "tube_inlet_pressure_pa": _kpa_to_pa(doc["tube_side"]["inlet_pressure"]["value"]),
            "shell_inlet_pressure_pa": _kpa_to_pa(doc["shell_side"]["inlet_pressure"]["value"]),
            "tube_mass_flow_kg_s": str(doc["tube_side"]["mass_flow"]["value"]),
            "shell_mass_flow_kg_s": str(doc["shell_side"]["mass_flow"]["value"]),
            "target_duty_kw": str(doc["target_heat_duty"]["value"]),
            "max_tube_side_pressure_drop_pa": _kpa_to_pa(
                doc["max_tube_side_pressure_drop"]["value"]
            ),
            "max_shell_side_pressure_drop_pa": _kpa_to_pa(
                doc["max_shell_side_pressure_drop"]["value"]
            ),
            "max_shell_inside_diameter_m": env.get("max_shell_inside_diameter_m"),
            "max_tube_length_m": env.get("max_tube_length_m"),
            "design_envelope_provenance_note": env.get("provenance_note", ""),
            "notes": doc.get("notes", ""),
            "max_candidates": max_candidates,
            "run_mdot_verification": True,
            "rating_engine": OFFICIAL_RATING_ENGINE_KEY,
        }


def _i1_cli_public(case_path: Path | None, text: str | None) -> dict[str, Any]:
    if text is not None:
        tmp = REPO / "tests/.tmp_v09_01_case.json"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(text, encoding="utf-8")
        case_path = tmp
    assert case_path is not None
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "hexagent.engineering_compute.cli",
            "--case-file",
            str(case_path),
            "--max-candidates",
            str(MAX_CANDIDATES),
            "--emit",
            "public",
        ],
        cwd=str(REPO),
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(proc.stdout)


def _i2_sync_api(form: dict[str, Any]) -> dict[str, Any]:
    client = TestClient(app)
    res = client.post("/api/design/run", json=form)
    assert res.status_code == 200, res.text
    return res.json()


def _i3_stream_api(form: dict[str, Any]) -> dict[str, Any]:
    client = TestClient(app)
    with client.stream("POST", "/api/design/run-stream", json=form) as res:
        assert res.status_code == 200
        buf = ""
        report: dict[str, Any] | None = None
        for chunk in res.iter_text():
            buf += chunk
            while "\n\n" in buf:
                part, buf = buf.split("\n\n", 1)
                event = "message"
                data = ""
                for line in part.splitlines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    if line.startswith("data:"):
                        data = line[5:].strip()
                if event == "result" and data:
                    report = json.loads(data)["report"]
        assert report is not None
        return report


def _engineering_from_entry(entry: dict[str, Any]) -> dict[str, Any]:
    if "schema_version" in entry and entry.get("schema_version", "").startswith("hxforge.official"):
        return parity_engineering_subset(entry)
    official = entry.get("official_engineering_result")
    assert isinstance(official, dict), entry.keys()
    return parity_engineering_subset(official)


@pytest.mark.coolprop
@pytest.mark.slow
@pytest.mark.parametrize("slot,ref", CASE_MATRIX)
def test_v09_01_i1_i2_i3_engineering_parity(slot: str, ref: str | Path) -> None:
    text = _fixture_text(slot, ref)
    i1 = _i1_cli_public(
        None if ref == "INLINE_N1" else Path(ref), text if ref == "INLINE_N1" else None
    )
    eng_i1 = _engineering_from_entry(i1)

    form = minimal_case_json_form(text, max_candidates=MAX_CANDIDATES)
    i2 = _i2_sync_api(form)
    i3 = _i3_stream_api(form)
    eng_i2 = _engineering_from_entry(i2)
    eng_i3 = _engineering_from_entry(i3)

    assert (
        eng_i1["canonical_result_hash"]
        == eng_i2["canonical_result_hash"]
        == eng_i3["canonical_result_hash"]
    )
    assert eng_i1 == eng_i2 == eng_i3


@pytest.mark.coolprop
def test_v09_01_n1_cli_blocked_consistent() -> None:
    i1 = _i1_cli_public(None, _N1_JSON)
    assert i1["compute_status"] == "INPUT_BLOCKED"
    assert i1["input_validation_ok"] is False
    assert i1["qualified_official_candidate_ids"] == []


@pytest.mark.coolprop
def test_v09_01_r0_v08_exact_kernel_byte_replay() -> None:
    witness = json.loads(
        (REPO / "docs/tasks/evidence/V09-01-r0-v08-replay-witness-r1.json").read_text(
            encoding="utf-8"
        )
    )
    from prototypes.v08_thermal_rating.case_identity_v08 import FIXTURE_330
    from prototypes.v08_thermal_rating.v08_06_kernel_version_acceptance import (
        run_v08_06_kernel_version_acceptance,
    )
    from prototypes.v08_thermal_rating.v08_kernel_engineering_report_v1 import (
        run_kernel_case_engineering_matrix,
    )

    from hexagent.execution_identity import frozen_r0_v08_execution

    with frozen_r0_v08_execution():
        payload = run_v08_06_kernel_version_acceptance()
        assert payload["R0_STATUS"] == "REGRESSION_PASS"
        current = run_kernel_case_engineering_matrix(FIXTURE_330, max_candidates=64).report_hash
    assert current == witness["historical_kernel_matrix_report_hash_at_baseline_commit"]
    from hexagent.engineering_compute.service import run_official_engineering_compute_from_json

    dto_v08 = run_official_engineering_compute_from_json(
        FIXTURE_330.read_text(encoding="utf-8"),
        max_candidates=64,
    ).result
    # Official default is V09 Fakheri; R0-V08 byte replay stays on kernel_v1 alias.
    assert dto_v08.provenance.get("rating_engine") == "kernel_v09_fakheri"
    assert dto_v08.provenance.get("thermal_authority_id", "").startswith("V09-")
    assert dto_v08.kernel_report_hash != current


def test_v09_01_unknown_rating_engine_rejected() -> None:
    client = TestClient(app)
    res = client.post(
        "/api/design/run",
        json={"case_json": "{}", "rating_engine": "magic_engine", "max_candidates": 32},
    )
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "UNSUPPORTED_RATING_ENGINE"


def test_v09_01_invalid_case_json_rejected() -> None:
    client = TestClient(app)
    res = client.post(
        "/api/design/run",
        json={"case_json": "{not-json", "rating_engine": "kernel_v1", "max_candidates": 32},
    )
    assert res.status_code == 422
    assert res.json()["detail"]["issues"][0]["code"] == "INVALID_JSON"


@pytest.mark.coolprop
@pytest.mark.slow
def test_v09_01_form_equivalence_p250() -> None:
    text = FIXTURE_250.read_text(encoding="utf-8")
    eng_json = _engineering_from_entry(
        _i2_sync_api(minimal_case_json_form(text, max_candidates=MAX_CANDIDATES))
    )
    eng_form = _engineering_from_entry(
        _i2_sync_api(
            {k: v for k, v in _fixture_to_design_form(text, max_candidates=MAX_CANDIDATES).items()}
        )
    )
    assert eng_json["canonical_result_hash"] == eng_form["canonical_result_hash"]


@pytest.mark.coolprop
@pytest.mark.slow
def test_v09_01_p1_full_acceptance_matrix_18_executions() -> None:
    matrix_rows: list[dict[str, Any]] = []
    for slot, ref in CASE_MATRIX:
        text = _fixture_text(slot, ref)
        form = minimal_case_json_form(text, max_candidates=MAX_CANDIDATES)
        executions = {
            "I1_CLI": _i1_cli_public(
                None if ref == "INLINE_N1" else Path(ref),
                text if ref == "INLINE_N1" else None,
            ),
            "I2_SYNC_API": _i2_sync_api(form),
            "I3_STREAM_API": _i3_stream_api(form),
        }
        eng_by_entry: dict[str, dict[str, Any]] = {}
        for entry_name, payload in executions.items():
            eng = _engineering_from_entry(payload)
            eng_by_entry[entry_name] = eng
            if slot.startswith("P"):
                assert_positive_engineering(slot, eng)
            else:
                assert_negative_engineering(slot, eng)
        hashes = {k: v["canonical_result_hash"] for k, v in eng_by_entry.items()}
        assert len(set(hashes.values())) == 1
        matrix_rows.append(
            {
                "slot": slot,
                "engineering_judgment": eng_by_entry["I1_CLI"]["engineering_feasibility_class"],
                "entries": {
                    name: {
                        **engineering_summary(eng),
                        "hash_matches_i1": eng["canonical_result_hash"]
                        == eng_by_entry["I1_CLI"]["canonical_result_hash"],
                    }
                    for name, eng in eng_by_entry.items()
                },
            }
        )
    artifact = {
        "task_id": "V09-01-PR327_FINAL_ACCEPTANCE_CLOSURE",
        "cross_entry_execution_count": 18,
        "max_candidates": MAX_CANDIDATES,
        "rows": matrix_rows,
    }
    out_repo = REPO / "docs/tasks/evidence/V09-01-cross-entry-acceptance-matrix-r1.json"
    out_repo.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    artifact_copy = Path("/opt/cursor/artifacts/v09_01_cross_entry_acceptance_matrix.json")
    artifact_copy.parent.mkdir(parents=True, exist_ok=True)
    artifact_copy.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
