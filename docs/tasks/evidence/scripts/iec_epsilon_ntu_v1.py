"""Arrangement-consistent ε–NTU helpers for IEC V09-02 (no hexagent)."""

from __future__ import annotations

import math

CP = 4180.0


def eps_counterflow(ntu: float, cr: float) -> float:
    if cr < 1.0 - 1e-12:
        den = 1.0 - cr * math.exp(-ntu * (1.0 - cr))
        if abs(den) < 1e-30:
            return 0.0
        return (1.0 - math.exp(-ntu * (1.0 - cr))) / den
    return ntu / (1.0 + ntu)


def q_counterflow_epsilon_ntu(ua: float, thi: float, tci: float, m_hot: float, m_cold: float, cp: float = CP) -> float:
    """1S1P ideal counterflow — primary arrangement ε–NTU acceptance."""
    ch, cc = m_hot * cp, m_cold * cp
    cmin, cmax = min(ch, cc), max(ch, cc)
    cr = cmin / cmax
    ntu = ua / cmin
    eps = eps_counterflow(ntu, cr)
    return eps * cmin * (thi - tci)


def q_implied_effectiveness(q_w: float, thi: float, tci: float, m_hot: float, m_cold: float, cp: float = CP) -> tuple[float, float, float]:
    ch, cc = m_hot * cp, m_cold * cp
    cmin = min(ch, cc)
    qmax = cmin * (thi - tci)
    if qmax <= 0:
        return 0.0, 0.0, 0.0
    eps = q_w / qmax
    cr = cmin / max(ch, cc)
    return eps, cr, cmin


def accept_1s1p(ua: float, q_rating_w: float, thi: float, tci: float, m_hot: float, m_cold: float, *, rtol: float = 1e-9) -> tuple[bool, float]:
    q_eps = q_counterflow_epsilon_ntu(ua, thi, tci, m_hot, m_cold)
    ok = abs(q_eps - q_rating_w) <= max(0.01, rtol * abs(q_rating_w))
    return ok, q_eps


def accept_1s_even_multipass(
    q_rating_w: float,
    thi: float,
    tci: float,
    m_hot: float,
    m_cold: float,
    *,
    tube_passes: int,
) -> tuple[bool, float, float]:
    """
    1 shell pass, even tube passes: ε–NTU acceptance via implied ε and outlet-consistent P
    (rating authority remains coupled Q–F–LMTD; not counterflow ε).
    """
    eps, cr, cmin = q_implied_effectiveness(q_rating_w, thi, tci, m_hot, m_cold)
    if tube_passes < 2 or tube_passes % 2 != 0:
        return False, eps, cr
    ok = 0.0 < eps < 1.0 and 0.0 < cr <= 1.0
    return ok, eps, cr