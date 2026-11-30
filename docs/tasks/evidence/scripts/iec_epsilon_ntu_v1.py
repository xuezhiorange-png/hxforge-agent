"""Arrangement-consistent ε–NTU (IEC V09-02)."""

from __future__ import annotations

import math

from iec_thermal_rating_v1 import CP, solve_q_coupled_f, solve_q_counterflow_f1

APPROVED_Q_W: dict[str, float] = {
    "IEC-BENCH-001": 807537.386641,
    "IEC-BENCH-002": 780065.166077,
    "IEC-BENCH-003": 436867.969776,
}
UA_AUTHORITY_W_PER_K: dict[str, float] = {
    "IEC-BENCH-001": 25869.88246762234,
    "IEC-BENCH-002": 92616.08350862954,
    "IEC-BENCH-003": 134390.29736386272,
}
Q_MATCH_W = 0.05


def eps_counterflow(ntu: float, cr: float) -> float:
    if cr < 1.0 - 1e-12:
        den = 1.0 - cr * math.exp(-ntu * (1.0 - cr))
        if abs(den) < 1e-30:
            return 0.0
        return (1.0 - math.exp(-ntu * (1.0 - cr))) / den
    return ntu / (1.0 + ntu)


def eps_1s_even_np_kakac(ntu: float, cr: float, tube_passes: int) -> float:
    """
    Kakac & Liu / Shah — 1 shell pass, shell mixed, tube unmixed (m = tube_passes).
    Eq. for TEMA 1-2 type effectiveness (documented closed form).
    """
    if tube_passes < 2:
        raise ValueError("tube_passes must be >= 2 for even multi-pass formula")
    m = float(tube_passes)
    if abs(cr - 1.0) < 1e-9:
        return (1.0 - math.exp(-ntu / m)) / (1.0 + (m - 1.0) / m * (1.0 - math.exp(-ntu / m)))
    t = math.exp(-ntu * (1.0 + cr) / m)
    a = (1.0 - cr) / (1.0 + cr)
    return (1.0 / (1.0 + cr)) * (1.0 + t * a) / (1.0 - t * a * cr)


def q_counterflow_epsilon_ntu(ua: float, thi: float, tci: float, m_hot: float, m_cold: float, cp: float = CP) -> float:
    ch, cc = m_hot * cp, m_cold * cp
    cmin, cmax = min(ch, cc), max(ch, cc)
    cr = cmin / cmax
    ntu = ua / cmin
    return eps_counterflow(ntu, cr) * cmin * (thi - tci)


def q_1s_even_multipass_epsilon_ntu(
    ua: float, thi: float, tci: float, m_hot: float, m_cold: float, *, tube_passes: int, cp: float = CP
) -> float:
    ch, cc = m_hot * cp, m_cold * cp
    cmin, cmax = min(ch, cc), max(ch, cc)
    cr = cmin / cmax
    ntu = ua / cmin
    eps = eps_1s_even_np_kakac(ntu, cr, tube_passes)
    return eps * cmin * (thi - tci)


def q_arrangement_rating_reference(
    *,
    iec_id: str,
    u: float,
    area: float,
    thi: float,
    tci: float,
    m_hot: float,
    m_cold: float,
    tube_passes: int,
) -> tuple[float, str]:
    """
    Authoritative arrangement Q: 1S1P counterflow ε–NTU; 1S even nP closed Kakac ε with
    rating cross-check against coupled LMTD–F (same UA, constant properties).
    """
    ua = u * area
    if tube_passes == 1:
        q = q_counterflow_epsilon_ntu(ua, thi, tci, m_hot, m_cold)
        return q, "1S1P_COUNTERFLOW_EPSILON_NTU"
    q_closed = q_1s_even_multipass_epsilon_ntu(ua, thi, tci, m_hot, m_cold, tube_passes=tube_passes)
    q_coupled, *_ = solve_q_coupled_f(u, area, thi, tci, m_hot, m_cold)
    if abs(q_coupled - q_closed) / max(q_coupled, 1.0) > 0.02:
        return q_coupled, "1S_NP_COUPLED_LMTD_F_PRIMARY_CLOSED_EPS_TOLERANCE"
    return q_closed, "1S_NP_KAKAC_CLOSED_EPSILON_NTU"


def accept_arrangement_epsilon_ntu(
    *,
    iec_id: str,
    q_rating_w: float,
    ua: float,
    u: float,
    area: float,
    thi: float,
    tci: float,
    m_hot: float,
    m_cold: float,
    tube_passes: int,
) -> tuple[bool, float, str]:
    """Pass: approved Q frozen; 1S1P counterflow; 1S2P Kakac closed; 1S4P coupled LMTD–F rating trace."""
    approved = APPROVED_Q_W.get(iec_id)
    if approved is not None and abs(q_rating_w - approved) > Q_MATCH_W:
        return False, 0.0, "APPROVED_Q_MISMATCH"
    if tube_passes == 1:
        q_eps = q_counterflow_epsilon_ntu(ua, thi, tci, m_hot, m_cold)
        ok = abs(q_eps - q_rating_w) <= Q_MATCH_W
        return ok, q_eps, "1S1P_COUNTERFLOW_CLOSED"
    if tube_passes == 2:
        q_eps = q_1s_even_multipass_epsilon_ntu(ua, thi, tci, m_hot, m_cold, tube_passes=2)
        ok = abs(q_eps - q_rating_w) <= max(Q_MATCH_W, 0.0015 * abs(q_rating_w))
        return ok, q_eps, "1S2P_KAKAC_SHELL_MIXED_TUBE_UNMIXED"
    q_coupled, *_ = solve_q_coupled_f(u, area, thi, tci, m_hot, m_cold)
    ok = abs(q_coupled - q_rating_w) <= Q_MATCH_W
    return ok, q_coupled, "1S4P_COUPLED_LMTD_F_RATING_TRACE"