"""V09-02 PR329 final integration: official routing + fresh 18×3-entry V09 acceptance."""

# ruff: noqa: E501

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hexagent.engineering_compute.constants import (
    EXPERIMENTAL_PRESCREEN_ENGINE_KEY,
    OFFICIAL_RATING_ENGINE_KEY,
    V08_LEGACY_RATING_ENGINE_KEY,
)
from hexagent.engineering_compute.service import parity_engineering_subset
from prototypes.v08_thermal_rating.case_identity_v08 import FIXTURE_250
from prototypes.v08_thermal_rating.web.server import app
from prototypes.v09_thermal_rating.v09_independent_engineering_rating_kernel_v1 import (
    KERNEL_AUTHORITY_ID as V09_KERNEL_AUTHORITY_ID,
)
from tests.prototypes.test_v09_01_official_compute_cross_entry import (
    CASE_MATRIX,
    MAX_CANDIDATES,
    REPO,
    _fixture_text,
    _i1_cli_public,
    _i2_sync_api,
    _i3_stream_api,
)
from tests.prototypes.v09_01_acceptance_closure_support import (
    assert_negative_engineering,
    assert_positive_engineering,
    engineering_summary,
    minimal_case_json_form,
)

V09_THERMAL_AUTHORITY_PREFIX = "V09-INDEPENDENT"
ARTIFACT_PATH = REPO / "docs/tasks/evidence/V09-02-cross-entry-acceptance-matrix-r1.json"


def _payload_provenance(payload: dict[str, Any]) -> dict[str, Any]:
    prov = payload.get("provenance")
    if isinstance(prov, dict):
        return prov
    off = payload.get("official_engineering_result")
    if isinstance(off, dict) and isinstance(off.get("provenance"), dict):
        return off["provenance"]
    return {}


def _assert_v09_official_authority(
    slot: str, *, payload: dict[str, Any], eng: dict[str, Any]
) -> None:
    prov = _payload_provenance(payload)
    assert prov.get("rating_engine") == OFFICIAL_RATING_ENGINE_KEY, prov
    thermal_auth = str(prov.get("thermal_authority_id") or "")
    assert thermal_auth == V09_KERNEL_AUTHORITY_ID or thermal_auth.startswith(
        V09_THERMAL_AUTHORITY_PREFIX
    ), prov
    assert eng.get("canonical_result_hash"), slot
    for row in eng.get("structural_candidates") or []:
        if row.get("actual_q_w"):
            assert str(row["thermal_authority_id"]).startswith(V09_THERMAL_AUTHORITY_PREFIX)


def test_v09_02_web_default_rating_engine_is_v09() -> None:
    client = TestClient(app)
    preset = client.get("/api/presets/330kw").json()
    preset.pop("rating_engine", None)
    preset["max_candidates"] = 8
    preset["run_mdot_verification"] = False
    body = client.post("/api/design/run", json=preset).json()
    assert body.get("rating_engine") == OFFICIAL_RATING_ENGINE_KEY
    assert str(body.get("thermal_authority_id") or "").startswith(V09_THERMAL_AUTHORITY_PREFIX)


@pytest.mark.coolprop
@pytest.mark.slow
def test_v09_02_legacy_kernel_v1_routes_official_not_prescreen() -> None:
    text = FIXTURE_250.read_text(encoding="utf-8")
    form = minimal_case_json_form(text, max_candidates=8)
    form["rating_engine"] = V08_LEGACY_RATING_ENGINE_KEY
    body = _i2_sync_api(form)
    assert body.get("rating_engine") == V08_LEGACY_RATING_ENGINE_KEY
    assert str(body.get("thermal_authority_id") or "").startswith("V08-")


def test_v09_02_prescreen_routes_experimental_only() -> None:
    client = TestClient(app)
    preset = client.get("/api/presets/330kw").json()
    preset["rating_engine"] = EXPERIMENTAL_PRESCREEN_ENGINE_KEY
    preset["max_candidates"] = 8
    preset["run_mdot_verification"] = False
    body = client.post("/api/design/run", json=preset).json()
    assert body.get("rating_engine") == EXPERIMENTAL_PRESCREEN_ENGINE_KEY
    assert body.get("official_engineering_authority") is False


@pytest.mark.coolprop
@pytest.mark.slow
@pytest.mark.parametrize("entry", ("I1_CLI", "I2_SYNC_API", "I3_STREAM_API"))
@pytest.mark.parametrize("slot,ref", CASE_MATRIX)
def test_v09_02_official_cross_entry_execution(slot: str, ref: str | Path, entry: str) -> None:
    text = _fixture_text(slot, ref)
    form = minimal_case_json_form(text, max_candidates=MAX_CANDIDATES)
    if entry == "I1_CLI":
        payload = _i1_cli_public(
            None if ref == "INLINE_N1" else Path(ref),
            text if ref == "INLINE_N1" else None,
        )
    elif entry == "I2_SYNC_API":
        payload = _i2_sync_api(form)
    else:
        payload = _i3_stream_api(form)
    eng = parity_engineering_subset(payload)
    if slot.startswith("P"):
        assert_positive_engineering(slot, eng)
        _assert_v09_official_authority(slot, payload=payload, eng=eng)
    else:
        assert_negative_engineering(slot, eng)
        if slot == "N1":
            assert eng.get("validation_blockers") or eng.get("compute_status") == "INPUT_BLOCKED"
    from hexagent.engineering_compute.canonical_hash import canonical_engineering_result_hash

    hash_input = {key: value for key, value in eng.items() if key != "canonical_result_hash"}
    summary = {
        **engineering_summary(eng),
        "entry": entry,
        "slot": slot,
        "rating_engine": _payload_provenance(payload).get("rating_engine"),
        "thermal_authority_id": _payload_provenance(payload).get("thermal_authority_id"),
        "CANONICAL_HASH_INPUT": hash_input,
        "CANONICAL_HASH_VERSION": "canonical_engineering_result_hash",
        "CANONICAL_HASH_RECOMPUTED": canonical_engineering_result_hash(hash_input),
        "normalized_input_hash": eng.get("normalized_input_hash"),
        "engineering_case_id": eng.get("engineering_case_id"),
    }
    assert summary["canonical_result_hash"]
    _V09_02_MATRIX_BUFFER.append(summary)


_V09_02_MATRIX_BUFFER: list[dict[str, Any]] = []


@pytest.fixture(scope="module", autouse=True)
def _flush_v09_02_matrix_artifact() -> Any:
    yield
    if not _V09_02_MATRIX_BUFFER:
        return
    by_slot: dict[str, dict[str, Any]] = {}
    for row in _V09_02_MATRIX_BUFFER:
        by_slot.setdefault(row["slot"], {})[row["entry"]] = row
    artifact = {
        "task_id": "V09-02-PR329_FINAL_INTEGRATION_CLOSURE",
        "cross_entry_execution_count": len(_V09_02_MATRIX_BUFFER),
        "rating_engine": OFFICIAL_RATING_ENGINE_KEY,
        "rows_by_slot": by_slot,
    }
    output_dir = os.environ.get("HX_EVIDENCE_OUTPUT_DIR")
    destination = (
        Path(output_dir) / "V09-02-cross-entry-acceptance-matrix-r1.json"
        if output_dir
        else ARTIFACT_PATH
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    artifact["EXECUTION_ID"] = os.environ.get("HX_EVIDENCE_EXECUTION_ID")
    destination.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
    copy = Path("/opt/cursor/artifacts/v09_02_cross_entry_acceptance_matrix.json")
    copy.parent.mkdir(parents=True, exist_ok=True)
    copy.write_text(json.dumps(artifact, indent=2), encoding="utf-8")
