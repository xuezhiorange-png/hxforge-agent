"""Resolve Task024-valid baffle cuts from layout geometry, intersecting Bell–Delaware domain."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from hexagent.exchangers.shell_tube.baffle_geometry import validate_request as validate_task024
from hexagent.exchangers.shell_tube.baffle_geometry.models import ValidationStatus

# Task166 public Bell–Delaware port: 0 < baffle_cut < 0.5
_BELL_MAX_CUT = Decimal("0.499999")
_BELL_MIN_CUT = Decimal("0.01")
_GRID_STEPS = 96


def _grid_cuts(lo: Decimal, hi: Decimal, steps: int) -> list[Decimal]:
    if steps < 2:
        return [lo]
    span = hi - lo
    return [lo + span * Decimal(i) / Decimal(steps - 1) for i in range(steps)]


def enumerate_task024_valid_baffle_cuts(
    build_payload: Callable[[Decimal], dict[str, object]],
    *,
    lo: Decimal = _BELL_MIN_CUT,
    hi: Decimal = _BELL_MAX_CUT,
    grid_steps: int = _GRID_STEPS,
) -> tuple[Decimal, ...]:
    """Sample cuts in [lo, hi] and return those that pass Task024 (no monotonicity assumption)."""
    valid: list[Decimal] = []
    for cut in _grid_cuts(lo, hi, grid_steps):
        outcome = validate_task024(build_payload(cut))
        if outcome.status == ValidationStatus.VALID and outcome.geometry is not None:
            valid.append(cut)
    return tuple(valid)


def resolve_task024_valid_baffle_cut(
    build_payload: Callable[[Decimal], dict[str, object]],
    *,
    lo: Decimal = _BELL_MIN_CUT,
    hi: Decimal = _BELL_MAX_CUT,
    prefer: str = "max_valid_in_domain",
    anchor: Decimal | None = None,
) -> Decimal | None:
    """Pick a cut in the Bell–Delaware-open interval that passes Task024 Stage-14 for this layout."""
    valid = enumerate_task024_valid_baffle_cuts(build_payload, lo=lo, hi=hi)
    if not valid:
        return None
    if prefer == "min_valid_in_domain":
        return min(valid)
    if prefer == "anchor_nearest_valid" and anchor is not None:
        return min(valid, key=lambda cut: abs(cut - anchor))
    return max(valid)


__all__ = (
    "enumerate_task024_valid_baffle_cuts",
    "resolve_task024_valid_baffle_cut",
)