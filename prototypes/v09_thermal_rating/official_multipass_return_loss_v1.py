"""Tube-pass return loss for the official full-equipment pressure path.

One tube pass has no turn. Two passes have one turn. Four passes have three
turns. The turn count is ``tube_pass_count - 1``.

No return-bend table is present in this repository. The loss coefficient per
turn is the disclosed R27B mid-band assumption, with that scenario's low and
high values kept as the uncertainty band. It is not K=4, 6, or 8, and it is
not a measured equipment coefficient. Channel-head, entrance, exit, and nozzle
losses stay separate terms and are not added again here.
"""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

from prototypes.v07_general_rating_sizing_mvp.engineering_hydraulic_path_input_v1 import (
    R27B_ASSUMPTION_LOSS_COEFFICIENT_SCENARIOS,
)

_MID = R27B_ASSUMPTION_LOSS_COEFFICIENT_SCENARIOS["mid_band"]
_LOW = R27B_ASSUMPTION_LOSS_COEFFICIENT_SCENARIOS["low_loss_sensitivity"]
_HIGH = R27B_ASSUMPTION_LOSS_COEFFICIENT_SCENARIOS["high_loss_sensitivity"]
ASSUMED_RETURN_K = _MID["tube_channel_head_k"]
ASSUMED_RETURN_K_LOW = _LOW["tube_channel_head_k"]
ASSUMED_RETURN_K_HIGH = _HIGH["tube_channel_head_k"]
ASSUMED_RETURN_K_SOURCE = (
    "R27B_ASSUMPTION_LOSS_COEFFICIENT_SCENARIOS mid_band tube_channel_head_k; "
    "engineering assumption for a missing return-bend table. Not a measured "
    "return coefficient and not the rejected K=4/6/8 values."
)


def tube_pass_turn_count(tube_pass_count: int) -> int:
    if tube_pass_count < 1:
        raise ValueError("tube_pass_count must be at least 1")
    return tube_pass_count - 1


def disclosed_return_loss_pa(
    *,
    tube_pass_count: int,
    density_kg_m3: Decimal,
    tube_velocity_m_s: Decimal,
) -> dict[str, Any]:
    turns = tube_pass_turn_count(tube_pass_count)
    dynamic = Decimal("0.5") * density_kg_m3 * tube_velocity_m_s**2
    dp = Decimal(turns) * ASSUMED_RETURN_K * dynamic
    return {
        "tube_pass_count": tube_pass_count,
        "turn_count": turns,
        "velocity_basis": "tube_side_bulk_velocity",
        "tube_velocity_m_s": tube_velocity_m_s,
        "assumed_k_per_turn": ASSUMED_RETURN_K,
        "assumed_k_low": ASSUMED_RETURN_K_LOW,
        "assumed_k_high": ASSUMED_RETURN_K_HIGH,
        "k_source": ASSUMED_RETURN_K_SOURCE,
        "source_nature": _MID["source_nature"],
        "measured_equipment_coefficient": False,
        "dp_return_pa": dp,
        "dp_return_low_pa": Decimal(turns) * ASSUMED_RETURN_K_LOW * dynamic,
        "dp_return_high_pa": Decimal(turns) * ASSUMED_RETURN_K_HIGH * dynamic,
        "distinct_from": ("CHANNEL_HEAD", "ENTRANCE", "EXIT", "NOZZLE"),
    }


def nozzle_local_loss_pa(
    *,
    diameter_m: Decimal,
    mass_flow_kg_s: Decimal,
    density_kg_m3: Decimal,
    loss_coefficient: Decimal,
) -> Decimal:
    """One nozzle local loss, K * 1/2 * rho * v^2, with v from the nozzle bore."""
    area = Decimal(str(math.pi)) * diameter_m**2 / Decimal(4)
    velocity = mass_flow_kg_s / (density_kg_m3 * area)
    return loss_coefficient * Decimal("0.5") * density_kg_m3 * velocity**2
