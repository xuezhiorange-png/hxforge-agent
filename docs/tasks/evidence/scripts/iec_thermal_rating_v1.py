# ruff: noqa: E501, E402, I001, F401
"""Shared Fakheri F and Q–F–LMTD rating (IEC only, no hexagent)."""

from __future__ import annotations

import math

CP = 4180.0
THERMAL_RESIDUAL_MAX_W = 0.01


def p_max_even_multipass(r: float) -> float:
    if r <= 0.0:
        return 0.0
    return 2.0 / (1.0 + r + math.sqrt(1.0 + r * r))


def energy_balance_ok(
    thi: float, tho: float, tci: float, tco: float, m_hot: float, m_cold: float, *, cp: float = CP
) -> bool:
    q_h = m_hot * cp * (thi - tho)
    q_c = m_cold * cp * (tco - tci)
    if q_h <= 0 or q_c <= 0:
        return False
    return abs(q_h - q_c) / max(q_h, 1.0) < 1e-9


def fakheri_f_r1_analytic(p: float, n_shell: int = 1) -> float:
    if not (0.0 < p < 1.0):
        raise ValueError("P out of range for R=1 limit")
    sqrt2 = math.sqrt(2.0)
    inner = (2 * n_shell * p - 2 * n_shell + sqrt2 * p) / (
        2 * n_shell * p - 2 * n_shell - sqrt2 * p
    )
    if inner <= 0:
        raise ValueError("R=1 limit log argument non-positive")
    return sqrt2 * p / ((n_shell * p - n_shell) * math.log(inner))


def fakheri_f(
    thi: float,
    tho: float,
    tci: float,
    tco: float,
    *,
    n_shell: int = 1,
    enforce_even_multipass_domain: bool = False,
) -> tuple[str, float | None, float | None, float | None]:
    if tco <= tci:
        return "INVALID_COLD_DRIVING", None, None, None
    if thi <= tci:
        return "TEMPERATURE_CROSS", None, None, None
    if tho >= thi:
        return "INVALID_HOT_MONOTONIC", None, None, None
    dt_c = tco - tci
    dt_h = thi - tho
    p = dt_c / (thi - tci)
    if p <= 0 or p >= 1:
        return "P_OUT_OF_OPEN_UNIT_INTERVAL", None, p, None
    r = dt_h / dt_c
    if r <= 0:
        return "R_NON_POSITIVE", None, p, r
    if enforce_even_multipass_domain and p >= p_max_even_multipass(r) - 1e-12:
        return "P_ABOVE_PMAX_EVEN_MULTIPASS", None, p, r
    if abs(r - 1.0) < 1e-12:
        try:
            ft = fakheri_f_r1_analytic(p, n_shell)
        except ValueError:
            return "F_R1_LIMIT_INVALID", None, p, r
        if not (0.0 < ft <= 1.0 + 1e-9):
            return "F_OUT_OF_PHYSICAL_RANGE", None, p, r
        return "OK_R_UNITY_ANALYTIC", ft, p, r
    w = ((1.0 - p * r) / (1.0 - p)) ** (1.0 / n_shell)
    s = math.sqrt(r * r + 1.0) / (r - 1.0)
    k = (1.0 + w - s + s * w) / (1.0 + w + s - s * w)
    if k <= 1e-6 or abs(k - 1.0) < 1e-6:
        return "F_LOG_ARGUMENT_INVALID", None, p, r
    ft = s * math.log(w) / math.log(k)
    if not (0.0 < ft <= 1.0 + 1e-9):
        return "F_OUT_OF_PHYSICAL_RANGE", None, p, r
    return "OK", ft, p, r


def lmtd_counterflow(thi: float, tho: float, tci: float, tco: float) -> float:
    d1, d2 = thi - tco, tho - tci
    if d1 <= 1e-12 or d2 <= 1e-12:
        return 0.0
    if abs(d1 - d2) < 1e-12:
        return d1
    return (d1 - d2) / math.log(d1 / d2)


def solve_q_coupled_f(
    u: float,
    area: float,
    thi: float,
    tci: float,
    m_hot: float,
    m_cold: float,
    *,
    n_shell: int = 1,
    cp: float = CP,
) -> tuple[float, float, float, float, str, float, float | None, float]:
    qmax = min(m_hot, m_cold) * cp * (thi - tci) * 0.999
    lo, hi = 0.0, qmax
    for _ in range(200):
        q = (lo + hi) / 2.0
        tho = thi - q / (m_hot * cp)
        tco = tci + q / (m_cold * cp)
        fst, f, p, r = fakheri_f(
            thi, tho, tci, tco, n_shell=n_shell, enforce_even_multipass_domain=True
        )
        if f is None:
            hi = q
            continue
        lm = lmtd_counterflow(thi, tho, tci, tco)
        q_model = u * area * f * lm
        if abs(q_model - q) < THERMAL_RESIDUAL_MAX_W:
            return q, tho, tco, f, fst, p if p is not None else 0.0, r, lm
        if q_model > q:
            lo = q
        else:
            hi = q
    q = (lo + hi) / 2.0
    tho = thi - q / (m_hot * cp)
    tco = tci + q / (m_cold * cp)
    fst, f, p, r = fakheri_f(
        thi, tho, tci, tco, n_shell=n_shell, enforce_even_multipass_domain=True
    )
    if f is None:
        raise RuntimeError("thermal solve failed")
    lm = lmtd_counterflow(thi, tho, tci, tco)
    return q, tho, tco, f, fst, p if p is not None else 0.0, r, lm


def solve_q_counterflow_f1(
    u: float,
    area: float,
    thi: float,
    tci: float,
    m_hot: float,
    m_cold: float,
    *,
    cp: float = CP,
) -> tuple[float, float, float, float]:
    qmax = min(m_hot, m_cold) * cp * (thi - tci) * 0.999
    lo, hi = 0.0, qmax
    for _ in range(200):
        q = (lo + hi) / 2.0
        tho = thi - q / (m_hot * cp)
        tco = tci + q / (m_cold * cp)
        lm = lmtd_counterflow(thi, tho, tci, tco)
        q_model = u * area * lm
        if abs(q_model - q) < THERMAL_RESIDUAL_MAX_W:
            break
        if q_model > q:
            lo = q
        else:
            hi = q
    q = (lo + hi) / 2.0
    tho = thi - q / (m_hot * cp)
    tco = tci + q / (m_cold * cp)
    return q, tho, tco, lmtd_counterflow(thi, tho, tci, tco)
