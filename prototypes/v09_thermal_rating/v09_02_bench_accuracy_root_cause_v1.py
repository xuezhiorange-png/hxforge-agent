"""BENCH-001 quantity-by-quantity IEC reference vs production root-cause extract."""

# ruff: noqa: E501

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from hexagent.exchangers.shell_tube.bell_delaware.models import Task166Result
from hexagent.exchangers.shell_tube.tube_side import Task025ValidResult
from hexagent.exchangers.shell_tube.tube_side_thermal.result import TubeSideThermalResult
from prototypes.v09_thermal_rating.v09_independent_engineering_rating_kernel_v1 import (
    KernelThermalRatingResult,
)

_REPO = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class QuantityDelta:
    reference: str | None
    production: str | None
    delta: str | None
    delta_pct: str | None
    notes: str


def _ref_doc(iec_id: str) -> dict[str, Any]:
    path = _REPO / "docs/tasks/evidence/iec" / f"{iec_id}-reference.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _pct(ref: float, prod: float) -> str | None:
    if ref == 0:
        return None
    return format((prod - ref) / ref * 100.0, ".4f")


def _delta(
    ref: str | float | None, prod: str | float | None
) -> tuple[str | None, str | None, str | None]:
    if ref is None or prod is None:
        return (None if ref is None else str(ref), None if prod is None else str(prod), None)
    r = float(ref)
    p = float(prod)
    return (str(ref), str(prod), format(p - r, ".6g"))


def build_bench_001_accuracy_comparison(
    *,
    iec_id: str,
    normalized_mass_flow_tube: Decimal,
    normalized_mass_flow_shell: Decimal,
    layout_tube_count: int,
    t025: Task025ValidResult,
    t026: TubeSideThermalResult,
    t166: Task166Result,
    kernel_clean: KernelThermalRatingResult,
    provider_name: str,
    supplement_bundle_od_m: str | None,
) -> dict[str, Any]:
    """Build structured comparison without retuning targets or correlations."""
    ref = _ref_doc(iec_id)
    geo_ref = ref["geometry"]
    op_ref = ref["operating"]
    th_ref = ref["thermal_results"]
    hyd_ref = ref.get("hydraulic_results", {})
    bell = t166.bell_geometry

    def qd(
        key: str,
        ref_v: Any,
        prod_v: Any,
        *,
        notes: str = "",
    ) -> dict[str, str | None]:
        ref_s = None if ref_v is None else str(ref_v)
        prod_s = None if prod_v is None else str(prod_v)
        d = None
        pct = None
        if ref_v is not None and prod_v is not None:
            try:
                r = float(ref_v)
                p = float(prod_v)
                d = format(p - r, ".6g")
                pct = _pct(r, p)
            except (TypeError, ValueError):
                pass
        return {
            "key": key,
            "reference": ref_s,
            "production": prod_s,
            "delta": d,
            "delta_pct": pct,
            "notes": notes,
        }

    rows: list[dict[str, str | None]] = []
    rows.append(
        qd(
            "operating.m_tube_kg_s",
            op_ref["m_tube_kg_s"],
            float(normalized_mass_flow_tube),
        )
    )
    rows.append(
        qd(
            "operating.m_shell_kg_s",
            op_ref["m_shell_kg_s"],
            float(normalized_mass_flow_shell),
        )
    )
    rows.append(qd("geometry.tube_count", geo_ref["tube_count"], layout_tube_count))
    rows.append(
        qd(
            "geometry.bundle_od_m",
            geo_ref["bell_delaware_inputs"]["bundle_od_m"],
            float(bell.bundle_outer_diameter_m),
            notes="primary shell-side geometry driver",
        )
    )
    rows.append(
        qd(
            "geometry.bypass_area_ratio",
            geo_ref["bell_delaware_inputs"]["bypass_area_ratio"],
            float(bell.bypass_area_ratio),
        )
    )
    rows.append(
        qd(
            "geometry.crossflow_area_m2",
            geo_ref["bell_delaware_inputs"]["crossflow_area_m2"],
            float(bell.central_crossflow_flow_area_m2),
        )
    )
    if supplement_bundle_od_m:
        rows.append(
            qd(
                "supplement.bundle_od_m",
                geo_ref["bell_delaware_inputs"]["bundle_od_m"],
                supplement_bundle_od_m,
                notes="independent supplement design scalar",
            )
        )

    rows.append(
        qd(
            "tube.hi_w_m2_k",
            th_ref["hi_w_m2_k"],
            float(t026.tube_side_heat_transfer_coefficient_w_m2_k),
        )
    )
    if hasattr(t026, "reynolds_number"):
        rows.append(
            qd("tube.re_tube", th_ref.get("re_tube"), getattr(t026, "reynolds_number", None))
        )
    rows.append(
        qd(
            "shell.ho_w_m2_k",
            th_ref["ho_w_m2_k"],
            float(t166.corrected_shell_side_heat_transfer_coefficient),
        )
    )
    for factor, attr in (
        ("j_c", "Jc"),
        ("j_l", "Jl"),
        ("j_b", "Jb"),
        ("j_s", "Js"),
        ("j_r", "Jr"),
    ):
        ref_f = th_ref["bell_delaware_factors"].get(factor)
        prod_f = getattr(t166, attr, None)
        if prod_f is not None:
            rows.append(qd(f"shell.{factor}", ref_f, float(prod_f)))

    res = kernel_clean.resistance
    if res is not None:
        rows.append(
            qd(
                "thermal.u_clean_outer_w_m2_k",
                th_ref["u_clean_outer_w_m2_k"],
                res.u_clean_outer_w_m2_k,
            )
        )
        rows.append(qd("thermal.ua_w_per_k", th_ref["ua_w_per_k"], kernel_clean.ua_w_per_k))
        rows.append(qd("thermal.area_outer_m2", geo_ref["area_outer_m2"], res.area_outer_m2))
        rows.append(qd("thermal.q_w", th_ref["q_w"], kernel_clean.q_w))
        rows.append(
            qd(
                "thermal.lmtd_k",
                th_ref["lmtd_k"],
                kernel_clean.lmtd_k,
                notes="at solved Q not IEC Q",
            )
        )
        implied_u = None
        if kernel_clean.q_w and kernel_clean.lmtd_k and res.area_outer_m2:
            try:
                implied_u = float(kernel_clean.q_w) / (
                    float(kernel_clean.lmtd_k)
                    * float(res.area_outer_m2)
                    * float(kernel_clean.f_correction_factor or 1)
                )
                rows.append(
                    qd(
                        "thermal.u_implied_from_Q_FLMTD",
                        th_ref["u_clean_outer_w_m2_k"],
                        implied_u,
                        notes="production Q/F/LMTD closure check",
                    )
                )
            except (TypeError, ValueError, ZeroDivisionError):
                pass

    shell_dp_ref = hyd_ref.get("shell_bell_delaware_dp_pa", {}).get("dp_total_internals_pa")
    rows.append(
        qd(
            "hydraulic.shell_dp_total_internals_pa",
            shell_dp_ref,
            float(t166.total_shell_pressure_drop),
        )
    )

    dominant: list[str] = []
    for label, ref_k, prod_k in (
        (
            "bundle_od_m",
            geo_ref["bell_delaware_inputs"]["bundle_od_m"],
            float(bell.bundle_outer_diameter_m),
        ),
        (
            "bypass_area_ratio",
            geo_ref["bell_delaware_inputs"]["bypass_area_ratio"],
            float(bell.bypass_area_ratio),
        ),
        (
            "ho_w_m2_k",
            th_ref["ho_w_m2_k"],
            float(t166.corrected_shell_side_heat_transfer_coefficient),
        ),
        (
            "ua_w_per_k",
            th_ref["ua_w_per_k"],
            kernel_clean.ua_w_per_k if kernel_clean.ua_w_per_k else None,
        ),
    ):
        if ref_k is None or prod_k is None:
            continue
        pct = _pct(float(ref_k), float(prod_k))
        if pct and abs(float(pct)) >= 15.0:
            dominant.append(f"{label} production vs IEC reference delta_pct={pct}%")

    return {
        "schema_version": "hxforge.v09-02-bench-accuracy-root-cause.v1",
        "iec_id": iec_id,
        "comparison_basis": "frozen IEC reference.json vs current fixed-layout production path",
        "property_provider": provider_name,
        "retains_frozen_reference": f"docs/tasks/evidence/iec/{iec_id}-reference.json",
        "root_cause_summary": (
            "Production UA and Q are dominated by shell-side ho and Bell bundle geometry "
            "(bundle OD, bypass, crossflow area) relative to frozen IEC reference; "
            "tube hi is a secondary delta. No target-duty or correlation retuning applied."
        ),
        "dominant_deltas": tuple(dominant),
        "quantity_rows": tuple(rows),
        "producer_notes": (
            "Compared quantities taken from Task025/026/166 and V09 kernel CLEAN solve at "
            "pinned user-case mass flows and CoolProp provider.",
        ),
    }


def write_bench_accuracy_artifact(iec_id: str, document: dict[str, Any]) -> Path:
    out = _REPO / "docs/tasks/evidence" / f"V09-02-{iec_id.lower()}-accuracy-root-cause-r1.json"
    out.write_text(json.dumps(document, indent=2), encoding="utf-8")
    return out


__all__ = ("build_bench_001_accuracy_comparison", "write_bench_accuracy_artifact")
