"""Smoke: V09-02 IEC bench production harness artifacts and honest execution status."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/tasks/evidence"


def test_v09_02_production_matrices_materialized() -> None:
    a3 = json.loads((EVIDENCE / "V09-02-a3-production-comparison-matrix-r1.json").read_text())
    assert a3["threshold_frozen"] is False
    benches = {b["iec_id"]: b for b in a3["bench_summaries"]}
    for iec_id in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"):
        assert iec_id in benches
        assert "fixed_geometry_identity" in benches[iec_id] or benches[iec_id].get("binding_detail")
    assert benches["IEC-BENCH-002"]["blocker"] != "V09_OFFICIAL_PATH_TUBE_HOT_SHELL_COLD_ONLY"
    assert benches["IEC-BENCH-003"]["blocker"] != "V09_OFFICIAL_PATH_TUBE_HOT_SHELL_COLD_ONLY"


def test_v09_02_g06_audit_present() -> None:
    g06 = json.loads((EVIDENCE / "V09-02-g06-fouling-semantic-audit-r1.json").read_text())
    assert g06["G06_STATUS"] == "CLOSED"
    assert "bench_rows" in g06


def test_v09_02_return_loss_admission_is_not_an_a4_pass() -> None:
    document = json.loads(
        (EVIDENCE / "V09-02-multipass-return-loss-admission-r1.json").read_text()
    )
    assert document["production_authorized"] is False
    assert document["count_toward_a4_pass"] is False
    assert document["return_term_in_admitted_path"] is False
    assert document["formal_admission_proposal"]["status"] == "PROPOSAL_PENDING_OWNER_APPROVAL"
    assert [row["k_source"] for row in document["rows"]] == [
        "IEC-ASSUMED-TEMA-RETURN-HEAD-K4",
        "IEC-ASSUMED-2P-RETURN-K6",
        "IEC-ASSUMED-4P-RETURN-K8",
    ]
    assert all(row["counted_as_a4_pass"] is False for row in document["rows"])


def test_frozen_identity_keeps_the_rejected_baffle_cut() -> None:
    from hexagent.execution_identity import frozen_r0_v08_execution
    from prototypes.v08_geometry_candidate_generation.generator import (
        _official_retry_with_legal_cut,
    )

    class _Candidate:
        baffle_cut_fraction = "0.25"
        tube_pass_count = 1
        tube_pitch_m = "0.0254"

    class _Stage:
        value = "BAFFLE_GEOMETRY"

    class _Failure:
        stage = _Stage()

    candidate = _Candidate()
    with frozen_r0_v08_execution():
        bundle, failure, returned = _official_retry_with_legal_cut(
            None,
            candidate,
            None,
            _Failure(),
            {},
        )
    assert bundle is None
    assert returned is candidate
    assert failure.stage.value == "BAFFLE_GEOMETRY"


def test_v09_acceptance_is_not_a_frozen_historical_suite() -> None:
    from tests.ci.execution_identity_plugin import historical_frozen_suite

    class _Item:
        def __init__(self, path: str) -> None:
            self.path = Path(path)

        def get_closest_marker(self, _name: str) -> None:
            return None

    official = _Item("tests/prototypes/test_v09_02_final_integration_routing_cross_entry.py")
    historical = _Item("tests/prototypes/test_r14_live_thermal_hydraulic_postpass.py")
    recovered = _Item("tests/prototypes/test_recovered_shell_052_pareto_joint_v08.py")
    assert historical_frozen_suite(official) is False  # type: ignore[arg-type]
    assert historical_frozen_suite(historical) is True  # type: ignore[arg-type]
    assert historical_frozen_suite(recovered) is True  # type: ignore[arg-type]


def test_v09_02_churchill_admission_is_not_an_a4_pass() -> None:
    review = json.loads(
        (EVIDENCE / "V09-02-bench-002-churchill-transition-review-r1.json").read_text()
    )
    assert review["correlation_id"] == "CHURCHILL_1977_UNIVERSAL"
    assert review["TRANSITIONAL_MODEL_PRODUCTION_AUTHORIZED"] is False
    proposal = review["formal_admission_proposal"]
    assert proposal["count_toward_a4_pass"] is False
    assert proposal["promote_to_production"] is False
    assert proposal["status"] == "PROPOSAL_PENDING_OWNER_APPROVAL"
