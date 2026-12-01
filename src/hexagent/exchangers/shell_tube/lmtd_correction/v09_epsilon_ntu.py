"""Production ε–NTU references for V09 A1 acceptance (not IEC witness runtime)."""

from __future__ import annotations

import math


def epsilon_counterflow_ntu(ntu: float, cr: float) -> float:
    if ntu <= 0.0:
        return 0.0
    if cr < 1.0 - 1e-12:
        num = 1.0 - math.exp(-ntu * (1.0 - cr))
        den = 1.0 - cr * math.exp(-ntu * (1.0 - cr))
        return num / den
    return ntu / (1.0 + ntu)


def epsilon_parallel_flow_ntu(ntu: float, cr: float) -> float:
    if ntu <= 0.0:
        return 0.0
    return (1.0 - math.exp(-ntu * (1.0 + cr))) / (1.0 + cr)


def epsilon_shell_one_even_tube_ntu(ntu: float, cr: float) -> float:
    if ntu <= 0.0:
        return 0.0
    s = math.sqrt(1.0 + cr * cr)
    z = math.exp(-ntu * s)
    denom = 1.0 - z
    if abs(denom) < 1e-15:
        return 0.0
    return 2.0 / (1.0 + cr + s * (1.0 + z) / denom)
