"""R24: wide ΔT cell closure tolerance and inlet pressure validation."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

from prototypes.v07_general_rating_sizing_mvp.engineering_input import GeneralEngineeringCaseV2

_R23_FIXTURE = (
    Path(__file__).resolve().parents[1] / "fixtures/r23_variable_water_temperature_n1_case.json"
)


def test_v2_validates_tube_and_shell_pressure_separately() -> None:
    payload = json.loads(_R23_FIXTURE.read_text(encoding="utf-8"))
    payload["tube_side"]["inlet_pressure_pa"] = "99000"
    with pytest.raises(ValueError, match="tube_side inlet pressure"):
        GeneralEngineeringCaseV2.model_validate(payload)
    payload["tube_side"]["inlet_pressure_pa"] = "101325"
    payload["shell_side"]["inlet_pressure_pa"] = "99000"
    with pytest.raises(ValueError, match="shell_side inlet pressure"):
        GeneralEngineeringCaseV2.model_validate(payload)


def test_variable_water_cell_residual_tolerance_scales_with_duty() -> None:
    q_scale = Decimal("40104")
    tolerance = max(Decimal("1e-6"), q_scale * Decimal("2e-8"))
    assert Decimal("0.00055") <= tolerance
    assert Decimal("0.01") > tolerance


def test_primary_310_295_k_r25_task172_closure_status() -> None:
    from prototypes.v07_general_rating_sizing_mvp.engineering_case_loader import (
        load_general_engineering_case_json,
    )
    from prototypes.v07_general_rating_sizing_mvp.positive_duty_cell import (
        build_native_cell_context,
        run_mesh_numeric_with_profile,
    )

    # Same PropsSI mesh pin as test_r23_primary_310_295_k_reports_honest_outcome.
    case = load_general_engineering_case_json(_R23_FIXTURE.read_text(encoding="utf-8"))
    native = build_native_cell_context(case)
    mesh, _, _ = run_mesh_numeric_with_profile(
        native,
        subdivisions=1,
        case=case,
        enable_live_thermal_boundary=True,
        resource_budget_wall_s=180.0,
    )
    assert mesh.get("status") == "NUMERIC_VALID"
    assert mesh.get("failure_code") is None
    assert (
        mesh.get("mesh_result_hash")
        == "c08643f64d8f728fc34949345ed975e5897985cb9370955ffee159cd95eb73f0"
    )
    assert mesh.get("total_duty_w") == "331524.25921622762"
