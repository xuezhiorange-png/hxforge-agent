"""V09-02 validated fixed layout import (read-only coordinates)."""

from __future__ import annotations

from decimal import Decimal
from math import pi
from pathlib import Path
from unittest.mock import patch

import pytest

from hexagent.exchangers.shell_tube.manufacturable_candidates import service as task168_svc
from hexagent.exchangers.shell_tube.producer_orchestration.fixed_candidate import (
    execute_shell_tube_producer_chain_for_fixed_candidate,
    import_tube_layout_for_fixed_rating,
)
from prototypes.v08_general_user_case.loader import load_general_user_design_case_json
from prototypes.v08_general_user_case.pipeline import validate_and_build_solver_handoff
from prototypes.v08_geometry_candidate_generation.discrete_space import load_v08_discrete_space
from prototypes.v08_geometry_candidate_generation.task168_builder import build_v08_task168_request
from prototypes.v09_thermal_rating.v09_02_fixed_geometry_direct_binding_v1 import (
    load_iec_fixed_geometry_spec,
)
from hexagent.properties.coolprop_provider import CoolPropProvider

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture()
def bench_001_chain_inputs() -> tuple[object, object, object]:
    case = load_general_user_design_case_json(
        (ROOT / "tests/fixtures/v09_iec_bench_001_pinned_case.json").read_text(encoding="utf-8")
    )
    pipe = validate_and_build_solver_handoff(case, provider=CoolPropProvider())
    space = load_v08_discrete_space(
        ROOT / "docs/tasks/evidence/V09-02-iec-bench-001-discrete-space-r1.json"
    )
    t168 = build_v08_task168_request(pipe.normalized, pipe.handoff, space)
    record = t168.shell_geometry_catalog.records[0]
    auth = task168_svc._authority_map(t168)
    from hexagent.exchangers.shell_tube.manufacturable_candidates.models import DIMENSION_ORDER

    combo = tuple(
        task168_svc._sort_values(auth[role].values)[0]
        for role in DIMENSION_ORDER
        if role != "SHELL_GEOMETRY_ID"
    )
    candidate = task168_svc._candidate(t168, auth, record, combo)
    return t168, candidate, record


def test_bench_001_imported_layout_has_87_tubes(
    bench_001_chain_inputs: tuple[object, object, object],
) -> None:
    t168, candidate, _record = bench_001_chain_inputs
    layout = import_tube_layout_for_fixed_rating(
        t168, candidate, iec_id="IEC-BENCH-001", expected_tube_count=87
    )
    assert layout.physical_tube_count == 87
    assert layout.layout_hash and layout.layout_id


def test_bench_001_outer_area_closure(bench_001_chain_inputs: tuple[object, object, object]) -> None:
    _t168, candidate, _record = bench_001_chain_inputs
    d_o = candidate.tube_outer_diameter_m
    length = candidate.tube_length_m
    expected = Decimal(str(pi)) * d_o * length * Decimal(87)
    assert abs(float(expected) - 15.8700782453) < 1e-6


def test_fixed_producer_path_skips_task168_candidate_chain() -> None:
    from prototypes.v09_thermal_rating.v09_02_fixed_producer_orchestration_v1 import (
        execute_fixed_geometry_producers,
    )

    case = load_general_user_design_case_json(
        (ROOT / "tests/fixtures/v09_iec_bench_001_pinned_case.json").read_text(encoding="utf-8")
    )
    pipe = validate_and_build_solver_handoff(case, provider=CoolPropProvider())
    spec = load_iec_fixed_geometry_spec("IEC-BENCH-001")
    with patch.object(
        task168_svc,
        "_execute_candidate_chain",
        side_effect=AssertionError("_execute_candidate_chain must not run on fixed import path"),
    ):
        out = execute_fixed_geometry_producers(
            "IEC-BENCH-001",
            spec,
            normalized=pipe.normalized,
            handoff=pipe.handoff,
            provider=CoolPropProvider(),
        )
    assert out.producer.failure is None
    assert out.physical_tube_count == 87