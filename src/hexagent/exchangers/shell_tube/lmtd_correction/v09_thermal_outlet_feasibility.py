"""V09 outlet temperature feasibility — not V08 bulk cross shortcut."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from hexagent.exchangers.shell_tube.lmtd_correction.fakheri_v09 import (
    fakheri_v09_correction_factor,
)

OutletFeasibilityStatus = Literal[
    "OK",
    "NO_THERMODYNAMIC_DRIVING_FORCE",
    "INVALID_HOT_MONOTONIC",
    "INVALID_COLD_MONOTONIC",
    "COUNTERFLOW_TERMINAL_NON_POSITIVE",
    "MODEL_BLOCKED_INVALID_TUBE_PASS_COUNT",
    "MODEL_BLOCKED_ODD_TUBE_PASSES",
    "F_DOMAIN_BLOCKED",
]


@dataclass(frozen=True)
class OutletFeasibilityResult:
    blocked: bool
    status: OutletFeasibilityStatus
    f_status: str | None = None


def v09_bisection_outlet_infeasible(
    *,
    t_hot_in_k: float,
    t_hot_out_k: float,
    t_cold_in_k: float,
    t_cold_out_k: float,
    tube_pass_count: int,
    shell_pass_count: int = 1,
) -> OutletFeasibilityResult:
    """
    Tube side is hot, shell side is cold (rating kernel convention).
    Even multipass may show cold outlet above hot outlet while P/R remain valid.
    """
    if tube_pass_count <= 0 or shell_pass_count <= 0:
        return OutletFeasibilityResult(True, "MODEL_BLOCKED_INVALID_TUBE_PASS_COUNT", None)
    if shell_pass_count != 1:
        return OutletFeasibilityResult(True, "F_DOMAIN_BLOCKED", "MODEL_BLOCKED_MULTI_SHELL")
    if t_hot_in_k <= t_cold_in_k:
        return OutletFeasibilityResult(True, "NO_THERMODYNAMIC_DRIVING_FORCE", None)
    if t_hot_out_k >= t_hot_in_k:
        return OutletFeasibilityResult(True, "INVALID_HOT_MONOTONIC", None)
    if t_cold_out_k <= t_cold_in_k:
        return OutletFeasibilityResult(True, "INVALID_COLD_MONOTONIC", None)
    if tube_pass_count == 1:
        d1 = t_hot_in_k - t_cold_out_k
        d2 = t_hot_out_k - t_cold_in_k
        if d1 <= 0.0 or d2 <= 0.0:
            return OutletFeasibilityResult(True, "COUNTERFLOW_TERMINAL_NON_POSITIVE", None)
        return OutletFeasibilityResult(False, "OK", "UNITY_COUNTERFLOW_1S1P")
    if tube_pass_count % 2 != 0:
        return OutletFeasibilityResult(
            True, "MODEL_BLOCKED_ODD_TUBE_PASSES", "MODEL_BLOCKED_ODD_TUBE_PASSES"
        )
    f_res = fakheri_v09_correction_factor(
        t_hot_in_k=t_hot_in_k,
        t_hot_out_k=t_hot_out_k,
        t_cold_in_k=t_cold_in_k,
        t_cold_out_k=t_cold_out_k,
        shell_pass_count=shell_pass_count,
        tube_pass_count=tube_pass_count,
    )
    if f_res.f_factor is None:
        return OutletFeasibilityResult(True, "F_DOMAIN_BLOCKED", f_res.status)
    return OutletFeasibilityResult(False, "OK", f_res.status)
