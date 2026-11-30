"""Fakheri (2003) LMTD correction — V09 formal engineering model."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

FAKHERI_V09_FORMULA_VERSION = "V09-FAKHERI-2003-N1-EVEN-TUBE-V1"
F_MIN_ENGINEERING_HINT = 0.75

FakheriStatus = Literal[
    "OK",
    "OK_R_UNITY_ANALYTIC",
    "UNITY_COUNTERFLOW_1S1P",
    "MODEL_BLOCKED_ODD_TUBE_PASSES",
    "MODEL_BLOCKED_MULTI_SHELL",
    "MODEL_BLOCKED_UNSUPPORTED_ARRANGEMENT",
    "INVALID_COLD_DRIVING",
    "TEMPERATURE_CROSS",
    "INVALID_HOT_MONOTONIC",
    "P_OUT_OF_OPEN_UNIT_INTERVAL",
    "R_NON_POSITIVE",
    "P_ABOVE_PMAX_EVEN_MULTIPASS",
    "F_R1_LIMIT_INVALID",
    "F_LOG_ARGUMENT_INVALID",
    "F_OUT_OF_PHYSICAL_RANGE",
]


@dataclass(frozen=True)
class FakheriV09Result:
    status: FakheriStatus
    f_factor: float | None
    p: float | None
    r: float | None
    p_max: float | None
    engineering_hint_low_f: bool
    formula_version: str = FAKHERI_V09_FORMULA_VERSION


def p_max_even_multipass(r: float) -> float:
    if r <= 0.0:
        return 0.0
    return 2.0 / (1.0 + r + math.sqrt(1.0 + r * r))


def pr_from_outlet_temperatures(
    t_hot_in_k: float,
    t_hot_out_k: float,
    t_cold_in_k: float,
    t_cold_out_k: float,
) -> tuple[float | None, float | None]:
    dt_c = t_cold_out_k - t_cold_in_k
    span = t_hot_in_k - t_cold_in_k
    if span <= 0.0 or dt_c <= 0.0:
        return None, None
    dt_h = t_hot_in_k - t_hot_out_k
    if dt_h <= 0.0:
        return None, None
    return dt_c / span, dt_h / dt_c


def _fakheri_r1(p: float, *, n_shell: int) -> float:
    sqrt2 = math.sqrt(2.0)
    num = 2 * n_shell * p - 2 * n_shell + sqrt2 * p
    den = 2 * n_shell * p - 2 * n_shell - sqrt2 * p
    inner = num / den
    if inner <= 0.0:
        raise ValueError("R=1 limit log argument non-positive")
    return sqrt2 * p / ((n_shell * p - n_shell) * math.log(inner))


def _fakheri_general(p: float, r: float, *, n_shell: int) -> float:
    w = ((1.0 - p * r) / (1.0 - p)) ** (1.0 / n_shell)
    s = math.sqrt(r * r + 1.0) / (r - 1.0)
    k = (1.0 + w - s + s * w) / (1.0 + w + s - s * w)
    if k <= 0.0:
        raise ValueError("invalid log bracket")
    if abs(k - 1.0) < 1e-12:
        # Indeterminate log ratio — use symmetric limit (R→1 branch).
        return _fakheri_r1(p, n_shell=n_shell)
    return s * math.log(w) / math.log(k)


def fakheri_v09_correction_factor(
    *,
    t_hot_in_k: float,
    t_hot_out_k: float,
    t_cold_in_k: float,
    t_cold_out_k: float,
    shell_pass_count: int = 1,
    tube_pass_count: int,
    swap_hot_cold: bool = False,
) -> FakheriV09Result:
    """
    Compute F for 1 shell pass; 1 tube pass counterflow uses F=1.
    Even tube passes use Fakheri with P/R domain gate.
    """
    if shell_pass_count != 1:
        return FakheriV09Result(
            status="MODEL_BLOCKED_MULTI_SHELL",
            f_factor=None,
            p=None,
            r=None,
            p_max=None,
            engineering_hint_low_f=False,
        )
    if tube_pass_count <= 0:
        return FakheriV09Result(
            status="MODEL_BLOCKED_UNSUPPORTED_ARRANGEMENT",
            f_factor=None,
            p=None,
            r=None,
            p_max=None,
            engineering_hint_low_f=False,
        )
    if tube_pass_count == 1:
        return FakheriV09Result(
            status="UNITY_COUNTERFLOW_1S1P",
            f_factor=1.0,
            p=None,
            r=None,
            p_max=None,
            engineering_hint_low_f=False,
        )
    if tube_pass_count % 2 != 0:
        return FakheriV09Result(
            status="MODEL_BLOCKED_ODD_TUBE_PASSES",
            f_factor=None,
            p=None,
            r=None,
            p_max=None,
            engineering_hint_low_f=False,
        )
    thi, tho, tci, tco = t_hot_in_k, t_hot_out_k, t_cold_in_k, t_cold_out_k
    if swap_hot_cold:
        thi, tho, tci, tco = tci, tco, thi, tho
    if tco <= tci:
        return FakheriV09Result("INVALID_COLD_DRIVING", None, None, None, None, False)
    if thi <= tci:
        return FakheriV09Result("TEMPERATURE_CROSS", None, None, None, None, False)
    if tho >= thi:
        return FakheriV09Result("INVALID_HOT_MONOTONIC", None, None, None, None, False)
    p, r = pr_from_outlet_temperatures(thi, tho, tci, tco)
    if p is None or r is None:
        return FakheriV09Result("TEMPERATURE_CROSS", None, p, r, None, False)
    if p <= 0.0 or p >= 1.0:
        return FakheriV09Result("P_OUT_OF_OPEN_UNIT_INTERVAL", None, p, r, None, False)
    if r <= 0.0:
        return FakheriV09Result("R_NON_POSITIVE", None, p, r, None, False)
    pmax = p_max_even_multipass(r)
    if p >= pmax - 1e-12:
        return FakheriV09Result("P_ABOVE_PMAX_EVEN_MULTIPASS", None, p, r, pmax, False)
    try:
        if abs(r - 1.0) < 1e-8:
            ft = _fakheri_r1(p, n_shell=shell_pass_count)
            st: FakheriStatus = "OK_R_UNITY_ANALYTIC"
        else:
            ft = _fakheri_general(p, r, n_shell=shell_pass_count)
            st = "OK"
    except ValueError:
        return FakheriV09Result("F_LOG_ARGUMENT_INVALID", None, p, r, pmax, False)
    if not (0.0 < ft <= 1.0 + 1e-9):
        return FakheriV09Result("F_OUT_OF_PHYSICAL_RANGE", None, p, r, pmax, False)
    return FakheriV09Result(
        status=st,
        f_factor=ft,
        p=p,
        r=r,
        p_max=pmax,
        engineering_hint_low_f=ft < F_MIN_ENGINEERING_HINT,
    )
