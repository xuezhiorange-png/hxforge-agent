"""V09-02 fixed geometry direct binding (no Task168 structural generation)."""

from __future__ import annotations

from pathlib import Path

import pytest

from prototypes.v09_thermal_rating.v09_02_exact_geometry_binding_v1 import (
    build_v09_02_iec_exact_bindings,
)
from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import (
    bind_v09_02_fixed_geometry_direct,
    load_iec_fixed_geometry_spec,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests/fixtures"


@pytest.mark.parametrize(
    ("iec_id", "fixture", "tube_count", "passes"),
    [
        ("IEC-BENCH-001", "v09_iec_bench_001_pinned_case.json", 87, 1),
        ("IEC-BENCH-002", "v09_iec_bench_002_pinned_case.json", 892, 2),
        ("IEC-BENCH-003", "v09_iec_bench_003_pinned_case.json", 400, 4),
    ],
)
def test_fixed_geometry_spec_matches_iec_reference(
    iec_id: str, fixture: str, tube_count: int, passes: int
) -> None:
    spec = load_iec_fixed_geometry_spec(iec_id)
    assert spec.tube_count == tube_count
    assert spec.tube_passes == passes
    assert spec.tubes_per_pass == tube_count // passes


@pytest.mark.parametrize(
    ("iec_id", "fixture"),
    [
        ("IEC-BENCH-001", "v09_iec_bench_001_pinned_case.json"),
        ("IEC-BENCH-002", "v09_iec_bench_002_pinned_case.json"),
        ("IEC-BENCH-003", "v09_iec_bench_003_pinned_case.json"),
    ],
)
def test_structural_generation_forbidden_and_task166_runs(iec_id: str, fixture: str) -> None:
    outcome = bind_v09_02_fixed_geometry_direct(
        iec_id, case_json_path=FIXTURES / fixture
    )
    assert outcome.identity.fields.get("structural_generation") == "FORBIDDEN"
    assert outcome.bindings is None
    assert "TASK168" not in " ".join(outcome.identity.blockers)
    assert outcome.task166_result is not None
    assert outcome.task166_result.corrected_shell_side_heat_transfer_coefficient > 0
    assert "TASK021_LAYOUT_EVIDENCE_MISSING" in outcome.identity.blockers
    stage_ids = {s.stage for s in outcome.producer_stages}
    assert "TASK166_SHELL" in stage_ids
    skipped = [s for s in outcome.producer_stages if s.status == "SKIPPED"]
    assert skipped and all(s.stage != "TASK166_SHELL" for s in skipped)


def test_exact_bindings_api_is_direct_path_only() -> None:
    bindings, report = build_v09_02_iec_exact_bindings(
        "IEC-BENCH-001",
        case_json_path=FIXTURES / "v09_iec_bench_001_pinned_case.json",
    )
    assert bindings is None
    assert report.fields["tube_count_ref"] == 87
    assert "TUBE_COUNT_DISCRETE_LAYOUT_GAP" not in report.blockers
    assert "TASK021_LAYOUT_EVIDENCE_MISSING" in report.blockers


def test_legacy_structural_binding_smoke_rejected() -> None:
    """Ensure deprecated placement / Task168 helpers are not exposed on the acceptance API."""
    import prototypes.v09_thermal_rating.v09_02_exact_geometry_binding_v1 as mod

    assert mod.V09_02_IEC_PLACEMENT_ENVELOPE_AUTHORITY.startswith("DEPRECATED")
    assert not hasattr(mod, "_calibrate_placement_envelope")