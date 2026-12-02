"""V09-02 IEC exact geometry binding (no catalog search)."""

from __future__ import annotations

from pathlib import Path

import pytest

from prototypes.v09_thermal_rating.v09_02_exact_geometry_binding_v1 import (
    build_v09_02_iec_exact_bindings,
)
from prototypes.v09_thermal_rating.v09_independent_engineering_rating_kernel_v1 import (
    rate_candidate_engineering_kernel_v09,
)
from hexagent.properties.coolprop_provider import CoolPropProvider

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures"


def test_v09_02_iec_bench_001_exact_binding_produces_rating_bindings() -> None:
    bindings, report = build_v09_02_iec_exact_bindings(
        "IEC-BENCH-001",
        case_json_path=FIXTURES / "v09_iec_bench_001_pinned_case.json",
    )
    assert bindings is not None
    assert report.operating_condition_match is True
    assert report.fields["shell_id_m_actual"] == "0.438"
    assert report.fields["tube_count_ref"] == 87
    # Task-021 discrete layout: 85 tubes is current best closure at IEC pitch (gap disclosed).
    assert report.fields["tube_count_actual"] in (85, 87)
    if report.fields["tube_count_actual"] != 87:
        assert "TUBE_COUNT_DISCRETE_LAYOUT_GAP" in report.blockers

    clean = rate_candidate_engineering_kernel_v09(
        bindings,
        bindings.normalized,
        provider=CoolPropProvider(),
        fouling_scenario="CLEAN",
    )
    foul = rate_candidate_engineering_kernel_v09(
        bindings,
        bindings.normalized,
        provider=CoolPropProvider(),
        fouling_scenario="FOULED",
    )
    assert clean.q_w is not None and foul.q_w is not None
    assert float(foul.q_w) < float(clean.q_w)
    assert clean.resistance is not None and foul.resistance is not None
    assert float(foul.resistance.u_fouled_outer_w_m2_k) < float(
        clean.resistance.u_clean_outer_w_m2_k
    )


@pytest.mark.parametrize(
    ("iec_id", "fixture"),
    [
        ("IEC-BENCH-002", "v09_iec_bench_002_pinned_case.json"),
        ("IEC-BENCH-003", "v09_iec_bench_003_pinned_case.json"),
    ],
)
def test_v09_02_iec_multipass_exact_binding_reports_chain_blockers(
    iec_id: str, fixture: str
) -> None:
    _, report = build_v09_02_iec_exact_bindings(
        iec_id,
        case_json_path=FIXTURES / fixture,
    )
    # Multi-pass IEC benches: Task-168 full chain not yet closed on exact discrete spaces (V09-02).
    assert report.geometry_match is False
    assert report.blockers