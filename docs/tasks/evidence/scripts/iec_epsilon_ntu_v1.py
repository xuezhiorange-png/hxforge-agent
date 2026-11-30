# ruff: noqa: E501, E402, I001, F401
"""Arrangement-consistent ε–NTU (IEC V09-02)."""

from __future__ import annotations

import math

CP = 4180.0
Q_EPS_MATCH_W = 0.01


def eps_counterflow(ntu: float, cr: float) -> float:
    if ntu <= 0.0:
        return 0.0
    if cr < 1.0 - 1e-12:
        den = 1.0 - cr * math.exp(-ntu * (1.0 - cr))
        if abs(den) < 1e-30:
            return 0.0
        return (1.0 - math.exp(-ntu * (1.0 - cr))) / den
    return ntu / (1.0 + ntu)


def eps_1s_even_multipass(ntu: float, cr: float) -> float:
    """
    1 shell pass, even tube passes — unified closed form.
    s = sqrt(1 + Cr²); z = exp(-NTU·s); ε = 2 / (1 + Cr + s·(1+z)/(1-z)).
    """
    if ntu <= 0.0:
        return 0.0
    s = math.sqrt(1.0 + cr * cr)
    z = math.exp(-ntu * s)
    if abs(1.0 - z) < 1e-30:
        return 0.0
    return 2.0 / (1.0 + cr + s * (1.0 + z) / (1.0 - z))


def q_counterflow_epsilon_ntu(
    ua: float, thi: float, tci: float, m_hot: float, m_cold: float, cp: float = CP
) -> float:
    ch, cc = m_hot * cp, m_cold * cp
    cmin, cmax = min(ch, cc), max(ch, cc)
    cr = cmin / cmax
    ntu = ua / cmin
    return eps_counterflow(ntu, cr) * cmin * (thi - tci)


def q_1s_even_multipass_epsilon_ntu(
    ua: float, thi: float, tci: float, m_hot: float, m_cold: float, *, cp: float = CP
) -> float:
    ch, cc = m_hot * cp, m_cold * cp
    cmin, cmax = min(ch, cc), max(ch, cc)
    cr = cmin / cmax
    ntu = ua / cmin
    return eps_1s_even_multipass(ntu, cr) * cmin * (thi - tci)


def accept_arrangement_epsilon_ntu(
    *,
    q_rating_w: float,
    ua: float,
    thi: float,
    tci: float,
    m_hot: float,
    m_cold: float,
    tube_passes: int,
) -> tuple[bool, float, str]:
    """Independent ε–NTU reference only (no LMTD–F fallback, no frozen Q)."""
    if tube_passes == 1:
        q_eps = q_counterflow_epsilon_ntu(ua, thi, tci, m_hot, m_cold)
        ok = abs(q_eps - q_rating_w) <= Q_EPS_MATCH_W
        return ok, q_eps, "1S1P_COUNTERFLOW_EPSILON_NTU"
    if tube_passes < 2 or tube_passes % 2 != 0:
        return False, 0.0, "ODD_OR_UNSUPPORTED_TUBE_PASSES"
    q_eps = q_1s_even_multipass_epsilon_ntu(ua, thi, tci, m_hot, m_cold)
    ok = abs(q_eps - q_rating_w) <= Q_EPS_MATCH_W
    return ok, q_eps, "1S_EVEN_NP_UNIFIED_EPSILON_NTU"
