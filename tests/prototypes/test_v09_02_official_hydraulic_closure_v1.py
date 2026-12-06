"""Official full-path hydraulic closure, independent of the A4 comparison script."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v09_thermal_rating.official_full_path_hydraulic_closure_v1 import (
    authorized_nozzle_geometry,
    compute_official_full_path_hydraulics,
)
from prototypes.v09_thermal_rating.v09_02_fixed_full_rating_v1 import run_bench_full_rating

ROOT = Path(__file__).resolve().parents[2]
AMENDED = ROOT / "docs/tasks/evidence/iec-amended-r3/IEC-BENCH-002-reference.json"
PINNED = ROOT / "tests/fixtures/v09_iec_bench_002_pinned_case.json"


def _within_hydraulic_tolerance(actual: Decimal, reference: Decimal) -> bool:
    return abs(actual - reference) <= max(Decimal(50), Decimal("0.05") * abs(reference))


def test_nozzle_geometry_authority_excludes_stored_pressure_drop() -> None:
    geometry = authorized_nozzle_geometry("IEC-BENCH-002")
    assert geometry is not None
    assert geometry["tube_inlet"].k_source == "IEC-ASSUMED-TEMA-INLET"
    assert geometry["tube_outlet"].k_source == "IEC-ASSUMED-TEMA-OUTLET"
    assert not hasattr(geometry["tube_inlet"], "dp_pa")


def test_bench_002_official_closure_emits_full_path_from_live_properties() -> None:
    amended = json.loads(AMENDED.read_text(encoding="utf-8"))
    pinned = json.loads(PINNED.read_text(encoding="utf-8"))
    hydraulic = amended["hydraulic_results"]
    thermal = amended["thermal_results"]
    shell = hydraulic["shell_bell_delaware_dp_pa"]
    tube = hydraulic["tube_internals"]
    provider = CoolPropProvider()
    closure = compute_official_full_path_hydraulics(
        iec_id="IEC-BENCH-002",
        provider=provider,
        tube_inlet_temperature_k=Decimal(pinned["tube_side"]["inlet_temperature_k"]),
        tube_inlet_pressure_pa=Decimal(pinned["tube_side"]["inlet_pressure_pa"]),
        shell_inlet_temperature_k=Decimal(pinned["shell_side"]["inlet_temperature_k"]),
        shell_inlet_pressure_pa=Decimal(pinned["shell_side"]["inlet_pressure_pa"]),
        tube_mass_flow_kg_s=Decimal(pinned["tube_side"]["mass_flow_kg_s"]),
        shell_mass_flow_kg_s=Decimal(pinned["shell_side"]["mass_flow_kg_s"]),
        tube_pass_count=2,
        tube_velocity_m_s=Decimal(str(hydraulic["tube_return"]["tube_velocity_m_s"])),
        tube_friction_dp_pa=Decimal(str(tube["dp_friction_pa"])),
        tube_entrance_dp_pa=Decimal(str(tube["dp_local_pa"])),
        tube_modeled_internals_dp_pa=None,
        shell_internals_dp_pa=Decimal(str(shell["dp_total_internals_pa"])),
        shell_entrance_zone_dp_pa=Decimal(str(shell["dp_entrance_zone_pa"])),
        shell_exit_zone_dp_pa=Decimal(str(shell["dp_exit_zone_pa"])),
        tube_outlet_temperature_k=Decimal(str(thermal["t_out_tube_k"])),
        shell_outlet_temperature_k=Decimal(str(thermal["t_out_shell_k"])),
    )
    assert closure.full_path_pass
    assert closure.limited_churchill_friction_used
    assert closure.task029_modeled_internals_used is False
    assert closure.friction_source == "LIMITED_CHURCHILL_1977_PLUS_ADMITTED_ENTRANCE"
    assert closure.tube_property_valid
    assert closure.shell_property_valid
    breakdown = closure.breakdown_pa
    assert Decimal(breakdown["shell_exit_zone_dp"]) > 0
    assert Decimal(breakdown["tube_entrance_dp"]) > 0
    assert Decimal(breakdown["tube_return_dp"]) > 0
    parts = (
        Decimal(breakdown["tube_internals_dp"])
        + Decimal(breakdown["tube_return_dp"])
        + Decimal(breakdown["nozzle_tube_inlet_dp"])
        + Decimal(breakdown["nozzle_tube_outlet_dp"])
    )
    assert abs(parts - Decimal(closure.tube_total_dp_pa or "0")) <= Decimal("0.01")
    tube_outlet = Decimal(closure.tube_outlet_absolute_pressure_pa or "0")
    shell_outlet = Decimal(closure.shell_outlet_absolute_pressure_pa or "0")
    assert tube_outlet < Decimal(pinned["tube_side"]["inlet_pressure_pa"])
    assert shell_outlet < Decimal(pinned["shell_side"]["inlet_pressure_pa"])
    compared = {
        "tube_internals_dp": Decimal(str(tube["dp_internals_pa"])),
        "tube_return_dp": Decimal(str(hydraulic["tube_return"]["dp_return_pa"])),
        "nozzle_tube_inlet_dp": Decimal(str(hydraulic["four_nozzles"]["tube_inlet"]["dp_pa"])),
        "nozzle_tube_outlet_dp": Decimal(str(hydraulic["four_nozzles"]["tube_outlet"]["dp_pa"])),
        "nozzle_shell_inlet_dp": Decimal(str(hydraulic["four_nozzles"]["shell_inlet"]["dp_pa"])),
        "nozzle_shell_outlet_dp": Decimal(str(hydraulic["four_nozzles"]["shell_outlet"]["dp_pa"])),
        "tube_full_path_dp": Decimal(str(hydraulic["dp_tube_full_path_pa"])),
        "shell_full_path_dp": Decimal(str(hydraulic["dp_shell_full_path_pa"])),
    }
    for key, reference in compared.items():
        assert _within_hydraulic_tolerance(Decimal(breakdown[key]), reference), key


def test_bench_002_production_rating_closes_the_official_hydraulic_path() -> None:
    outcome = run_bench_full_rating("IEC-BENCH-002", emit_accuracy_artifact=False)
    closure = outcome.hydraulic_closure
    assert closure is not None
    assert closure.full_path_pass
    assert closure.limited_churchill_friction_used
    assert closure.friction_source == "LIMITED_CHURCHILL_1977_PLUS_ADMITTED_ENTRANCE"
    assert outcome.gates is not None
    assert outcome.gates.hydraulic_full_path_pass
    assert outcome.gates.pressure_property_domain_pass
    assert outcome.provenance.get("official_full_path_hydraulic_pass") == "true"
    amended = json.loads(AMENDED.read_text(encoding="utf-8"))
    reference_total = Decimal(str(amended["hydraulic_results"]["dp_tube_full_path_pa"]))
    produced_total = Decimal(closure.tube_total_dp_pa or "0")
    assert _within_hydraulic_tolerance(produced_total, reference_total)
    outlet = Decimal(closure.tube_outlet_absolute_pressure_pa or "0")
    assert outlet > 0
    assert closure.tube_property_valid and closure.shell_property_valid
