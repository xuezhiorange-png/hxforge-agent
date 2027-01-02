"""Official full-path hydraulic closure for a fixed IEC bench.

Task027 stays fail-closed in the transitional gap. When that gap is the
limited Churchill domain, friction comes from the already admitted Churchill
evaluation and the entrance loss stays the admitted Task028 entrance term.
Return, tube exit nozzle, and the four nozzle losses are the existing
disclosed calculations. Shell entrance and exit zones stay inside the Task166
total and are reported separately so they are not added twice.

The closure returns the pressure breakdown, both full-path totals, both
outlet absolute pressures, and the CoolProp phase check at those outlets.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Literal

from hexagent.properties.base import FluidIdentifier, PhaseRegion, PropertyProvider
from prototypes.v09_thermal_rating.official_multipass_return_loss_v1 import (
    disclosed_return_loss_pa,
    nozzle_local_loss_pa,
)

_IEC = Path(__file__).resolve().parents[2] / "docs" / "tasks" / "evidence" / "iec"
_NOZZLE_ROLES = ("tube_inlet", "tube_outlet", "shell_inlet", "shell_outlet")
_LIQUID_PHASES = frozenset(
    {
        PhaseRegion.LIQUID,
        PhaseRegion.SATURATED_LIQUID,
        PhaseRegion.SUPERCRITICAL_LIQUID,
    }
)
_SUM_TOLERANCE_PA = Decimal("0.01")


@dataclass(frozen=True)
class OfficialHydraulicClosure:
    status: Literal["COMPLETE", "BLOCKED"]
    blockers: tuple[str, ...]
    breakdown_pa: dict[str, str]
    tube_total_dp_pa: str | None
    shell_total_dp_pa: str | None
    tube_outlet_absolute_pressure_pa: str | None
    shell_outlet_absolute_pressure_pa: str | None
    tube_property_valid: bool
    shell_property_valid: bool
    friction_source: str
    limited_churchill_friction_used: bool
    task029_modeled_internals_used: bool
    full_path_pass: bool


def _fmt(value: Decimal) -> str:
    return format(value, "f")


@dataclass(frozen=True)
class NozzleGeometry:
    d_inner_m: Decimal
    k: Decimal
    k_source: str


def authorized_nozzle_geometry(iec_id: str) -> dict[str, NozzleGeometry] | None:
    """Read nozzle bore and loss coefficient from the frozen IEC geometry.

    The stored pressure drops are not read. This function only accepts the
    bore, coefficient, and coefficient source.
    """
    path = _IEC / f"{iec_id}-reference.json"
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    nozzles = (payload.get("hydraulic_results") or {}).get("four_nozzles") or {}
    if any(role not in nozzles for role in _NOZZLE_ROLES):
        return None
    geometry: dict[str, NozzleGeometry] = {}
    for role in _NOZZLE_ROLES:
        row = nozzles[role]
        try:
            geometry[role] = NozzleGeometry(
                d_inner_m=Decimal(str(row["d_inner_m"])),
                k=Decimal(str(row["k"])),
                k_source=str(row["k_source"]),
            )
        except (KeyError, ArithmeticError, ValueError):
            return None
    return geometry


def _density_kg_m3(
    provider: PropertyProvider,
    temperature_k: Decimal,
    pressure_pa: Decimal,
) -> tuple[Decimal | None, bool]:
    try:
        state = provider.state_tp(
            FluidIdentifier(name="Water"),
            float(temperature_k),
            float(pressure_pa),
        )
    except Exception:
        return None, False
    density = getattr(state, "density_kg_m3", None)
    phase = getattr(state, "phase", None)
    if density is None or not isinstance(phase, PhaseRegion):
        return None, False
    try:
        parsed = Decimal(str(density))
    except (ArithmeticError, ValueError):
        return None, False
    valid = parsed > 0 and phase in _LIQUID_PHASES
    return parsed, valid


def compute_official_full_path_hydraulics(
    *,
    iec_id: str,
    provider: PropertyProvider,
    tube_inlet_temperature_k: Decimal,
    tube_inlet_pressure_pa: Decimal,
    shell_inlet_temperature_k: Decimal,
    shell_inlet_pressure_pa: Decimal,
    tube_mass_flow_kg_s: Decimal,
    shell_mass_flow_kg_s: Decimal,
    tube_pass_count: int,
    tube_velocity_m_s: Decimal,
    tube_friction_dp_pa: Decimal | None,
    tube_entrance_dp_pa: Decimal | None,
    tube_modeled_internals_dp_pa: Decimal | None,
    shell_internals_dp_pa: Decimal | None,
    shell_entrance_zone_dp_pa: Decimal | None,
    shell_exit_zone_dp_pa: Decimal | None,
    tube_outlet_temperature_k: Decimal | None,
    shell_outlet_temperature_k: Decimal | None,
) -> OfficialHydraulicClosure:
    """Assemble one equipment pressure path from verified terms and live properties."""
    blockers: list[str] = []
    limited = tube_friction_dp_pa is not None and tube_entrance_dp_pa is not None
    modeled = tube_modeled_internals_dp_pa is not None
    if limited:
        tube_internals = tube_friction_dp_pa + tube_entrance_dp_pa
        friction_source = "LIMITED_CHURCHILL_1977_PLUS_ADMITTED_ENTRANCE"
    elif modeled:
        tube_internals = tube_modeled_internals_dp_pa
        friction_source = "TASK029_MODELED_INTERNALS"
    else:
        tube_internals = None
        friction_source = "UNAVAILABLE"
        blockers.append("TUBE_INTERNALS_UNAVAILABLE")
    if shell_internals_dp_pa is None:
        blockers.append("SHELL_INTERNALS_UNAVAILABLE")
    if shell_entrance_zone_dp_pa is None or shell_exit_zone_dp_pa is None:
        blockers.append("SHELL_END_ZONE_UNAVAILABLE")

    tube_density, tube_inlet_liquid = _density_kg_m3(
        provider, tube_inlet_temperature_k, tube_inlet_pressure_pa
    )
    shell_density, shell_inlet_liquid = _density_kg_m3(
        provider, shell_inlet_temperature_k, shell_inlet_pressure_pa
    )
    if tube_density is None or not tube_inlet_liquid:
        blockers.append("TUBE_INLET_PROPERTY_INVALID")
    if shell_density is None or not shell_inlet_liquid:
        blockers.append("SHELL_INLET_PROPERTY_INVALID")

    nozzles = authorized_nozzle_geometry(iec_id)
    if nozzles is None:
        blockers.append("NOZZLE_GEOMETRY_UNAUTHORIZED")

    empty = OfficialHydraulicClosure(
        status="BLOCKED",
        blockers=tuple(blockers),
        breakdown_pa={},
        tube_total_dp_pa=None,
        shell_total_dp_pa=None,
        tube_outlet_absolute_pressure_pa=None,
        shell_outlet_absolute_pressure_pa=None,
        tube_property_valid=False,
        shell_property_valid=False,
        friction_source=friction_source,
        limited_churchill_friction_used=limited,
        task029_modeled_internals_used=modeled and not limited,
        full_path_pass=False,
    )
    if blockers or tube_internals is None or shell_internals_dp_pa is None:
        return empty
    if tube_density is None or shell_density is None or nozzles is None:
        return empty
    if shell_entrance_zone_dp_pa is None or shell_exit_zone_dp_pa is None:
        return empty

    produced_return = disclosed_return_loss_pa(
        tube_pass_count=tube_pass_count,
        density_kg_m3=tube_density,
        tube_velocity_m_s=tube_velocity_m_s,
    )
    return_dp = produced_return["dp_return_pa"]
    nozzle_dp: dict[str, Decimal] = {}
    for role in _NOZZLE_ROLES:
        spec = nozzles[role]
        mass = tube_mass_flow_kg_s if role.startswith("tube_") else shell_mass_flow_kg_s
        density = tube_density if role.startswith("tube_") else shell_density
        nozzle_dp[role] = nozzle_local_loss_pa(
            diameter_m=spec.d_inner_m,
            mass_flow_kg_s=mass,
            density_kg_m3=density,
            loss_coefficient=spec.k,
        )

    tube_total = tube_internals + return_dp + nozzle_dp["tube_inlet"] + nozzle_dp["tube_outlet"]
    shell_total = shell_internals_dp_pa + nozzle_dp["shell_inlet"] + nozzle_dp["shell_outlet"]
    tube_outlet_p = tube_inlet_pressure_pa - tube_total
    shell_outlet_p = shell_inlet_pressure_pa - shell_total
    if tube_outlet_p <= 0 or shell_outlet_p <= 0:
        blockers.append("OUTLET_PRESSURE_NON_POSITIVE")

    tube_property_valid = False
    shell_property_valid = False
    if tube_outlet_temperature_k is not None and tube_outlet_p > 0:
        _, tube_property_valid = _density_kg_m3(provider, tube_outlet_temperature_k, tube_outlet_p)
        if not tube_property_valid:
            blockers.append("TUBE_OUTLET_PROPERTY_INVALID")
    else:
        blockers.append("TUBE_OUTLET_PROPERTY_UNAVAILABLE")
    if shell_outlet_temperature_k is not None and shell_outlet_p > 0:
        _, shell_property_valid = _density_kg_m3(
            provider, shell_outlet_temperature_k, shell_outlet_p
        )
        if not shell_property_valid:
            blockers.append("SHELL_OUTLET_PROPERTY_INVALID")
    else:
        blockers.append("SHELL_OUTLET_PROPERTY_UNAVAILABLE")

    reconstructed_tube = (
        tube_internals + return_dp + nozzle_dp["tube_inlet"] + nozzle_dp["tube_outlet"]
    )
    reconstructed_shell = (
        shell_internals_dp_pa + nozzle_dp["shell_inlet"] + nozzle_dp["shell_outlet"]
    )
    if abs(reconstructed_tube - tube_total) > _SUM_TOLERANCE_PA:
        blockers.append("TUBE_SUM_MISMATCH")
    if abs(reconstructed_shell - shell_total) > _SUM_TOLERANCE_PA:
        blockers.append("SHELL_SUM_MISMATCH")

    friction_value = tube_friction_dp_pa if limited else tube_internals
    entrance_value = tube_entrance_dp_pa if limited else Decimal(0)
    breakdown = {
        "tube_friction_dp": _fmt(friction_value),
        "tube_entrance_dp": _fmt(entrance_value),
        "tube_internals_dp": _fmt(tube_internals),
        "tube_return_dp": _fmt(return_dp),
        "nozzle_tube_inlet_dp": _fmt(nozzle_dp["tube_inlet"]),
        "nozzle_tube_outlet_dp": _fmt(nozzle_dp["tube_outlet"]),
        "tube_full_path_dp": _fmt(tube_total),
        "shell_internals_dp": _fmt(shell_internals_dp_pa),
        "shell_entrance_zone_dp": _fmt(shell_entrance_zone_dp_pa),
        "shell_exit_zone_dp": _fmt(shell_exit_zone_dp_pa),
        "nozzle_shell_inlet_dp": _fmt(nozzle_dp["shell_inlet"]),
        "nozzle_shell_outlet_dp": _fmt(nozzle_dp["shell_outlet"]),
        "shell_full_path_dp": _fmt(shell_total),
        "tube_inlet_density_kg_m3": _fmt(tube_density),
        "shell_inlet_density_kg_m3": _fmt(shell_density),
    }
    passed = not blockers
    return OfficialHydraulicClosure(
        status="COMPLETE" if passed else "BLOCKED",
        blockers=tuple(blockers),
        breakdown_pa=breakdown,
        tube_total_dp_pa=_fmt(tube_total),
        shell_total_dp_pa=_fmt(shell_total),
        tube_outlet_absolute_pressure_pa=_fmt(tube_outlet_p),
        shell_outlet_absolute_pressure_pa=_fmt(shell_outlet_p),
        tube_property_valid=tube_property_valid,
        shell_property_valid=shell_property_valid,
        friction_source=friction_source,
        limited_churchill_friction_used=limited,
        task029_modeled_internals_used=modeled and not limited,
        full_path_pass=passed,
    )
