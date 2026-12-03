"""Resolve a Task024-valid baffle cut fraction from actual layout geometry (Stage-14 audit)."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

from hexagent.exchangers.shell_tube.baffle_geometry import validate_request as validate_task024
from hexagent.exchangers.shell_tube.baffle_geometry.models import ValidationStatus


def resolve_task024_valid_baffle_cut(
    build_payload: Callable[[Decimal], dict[str, object]],
    *,
    lo: Decimal = Decimal("0.20"),
    hi: Decimal = Decimal("0.95"),
    max_steps: int = 12,
) -> Decimal | None:
    """Binary search the smallest cut in [lo, hi] that passes Task024 validation.

    ``build_payload(cut)`` must return a complete Task024 request dict for the fixed layout.
    """
    low = lo
    high = hi
    best: Decimal | None = None
    for _ in range(max_steps):
        if high - low <= Decimal("0.00001"):
            break
        mid = (low + high) / 2
        outcome = validate_task024(build_payload(mid))
        if outcome.status == ValidationStatus.VALID and outcome.geometry is not None:
            best = mid
            high = mid
        else:
            low = mid
    if best is None:
        # Fallback grid for coarse pass when binary search misses a narrow feasible band.
        for cut in (
            Decimal("0.88"),
            Decimal("0.89"),
            Decimal("0.90"),
            Decimal("0.91"),
            Decimal("0.92"),
            Decimal("0.93"),
        ):
            if lo <= cut <= hi:
                outcome = validate_task024(build_payload(cut))
                if outcome.status == ValidationStatus.VALID and outcome.geometry is not None:
                    return cut
    return best


__all__ = ("resolve_task024_valid_baffle_cut",)