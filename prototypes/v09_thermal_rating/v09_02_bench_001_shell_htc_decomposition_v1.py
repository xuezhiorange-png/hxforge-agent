"""BENCH-001 shell-side HTC and area decomposition (production vs independent amendment)."""

# ruff: noqa: E501, E402

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
_SCRIPT = _REPO / "docs/tasks/evidence/scripts"
if str(_SCRIPT) not in sys.path:
    sys.path.insert(0, str(_SCRIPT))

from iec_bell_delaware_v1 import (  # type: ignore[import-not-found]
    corrected_shell_htc,
    derive_bell_geometry,
    derive_bundle_od_triangular,
)

_ARTIFACT = _REPO / "docs/tasks/evidence/V09-02-iec-bench-001-shell-htc-decomposition-r1.json"


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _independent_amendment_bell(
    *,
    shell_id_m: float,
    tube_od_m: float,
    pitch_m: float,
    tube_count: int,
    baffle_count: int,
    baffle_spacing_m: float,
    bare_bundle_od_m: float,
) -> dict[str, Any]:
    radial = max((shell_id_m - bare_bundle_od_m) / 2.0, tube_od_m * 0.05)
    geom = derive_bell_geometry(
        shell_id_m,
        tube_od_m,
        pitch_m,
        tube_count,
        baffle_count,
        baffle_spacing_m,
        shell_bundle_clearance_m=radial,
    )
    return {
        "bundle_od_basis_m": format(bare_bundle_od_m, ".12g"),
        "shell_bundle_clearance_radial_m": format(radial, ".12g"),
        "central_crossflow_flow_area_m2": format(geom.central_crossflow_flow_area_m2, ".12g"),
        "window_flow_area_m2": format(geom.window_flow_area_m2, ".12g"),
        "bundle_bypass_area_m2": format(
            geom.bypass_area_ratio * geom.central_crossflow_flow_area_m2, ".12g"
        ),
        "bypass_area_ratio": format(geom.bypass_area_ratio, ".12g"),
        "leakage_area_ratio": format(geom.leakage_area_ratio, ".12g"),
        "pure_crossflow_fraction": format(geom.pure_crossflow_fraction, ".12g"),
    }


def build_bench_001_shell_htc_decomposition(
    *,
    t166: Any,
    t026_shell_props: dict[str, float],
    bare_bundle_od_m: float,
    coordinate_outer_bundle_od_m: float,
) -> dict[str, Any]:
    ref = json.loads(
        (_REPO / "docs/tasks/evidence/iec/IEC-BENCH-001-reference.json").read_text(encoding="utf-8")
    )
    g = ref["geometry"]
    shell_id = float(g["shell_id_m"])
    bell = t166.bell_geometry
    assert bell is not None

    prod = {
        "Sm_m2": str(bell.central_crossflow_flow_area_m2),
        "Sw_m2": str(bell.window_flow_area_m2),
        "Sb_m2": str(bell.bundle_bypass_area_m2),
        "Ssb_m2": str(bell.shell_to_baffle_leakage_area_m2),
        "Stb_m2": str(bell.tube_to_baffle_leakage_area_m2),
        "bypass_area_ratio": str(bell.bypass_area_ratio),
        "re_shell": t026_shell_props.get("re_shell"),
        "pr_shell": t026_shell_props.get("pr_shell"),
        "mass_velocity_kg_m2_s": t026_shell_props.get("g_s"),
        "ideal_crossflow_h_w_m2_k": str(t166.ideal_crossflow_heat_transfer_coefficient),
        "j_c": str(t166.j_c),
        "j_l": str(t166.j_l),
        "j_b": str(t166.j_b),
        "j_s": str(t166.j_s),
        "j_r": str(t166.j_r),
        "ho_w_m2_k": str(t166.corrected_shell_side_heat_transfer_coefficient),
        "shell_property_eval_t_k": t026_shell_props.get("t_eval_k"),
        "shell_property_eval_p_pa": t026_shell_props.get("p_eval_pa"),
    }

    ref_hyd = ref.get("thermal_results", {})
    ref_bundle = float(
        g.get(
            "bundle_od_m",
            derive_bundle_od_triangular(
                shell_id, float(g["pitch_m"]), float(g["tube_od_m"]), int(g["tube_count"])
            ),
        )
    )
    ref_bell = derive_bell_geometry(
        shell_id,
        float(g["tube_od_m"]),
        float(g["pitch_m"]),
        int(g["tube_count"]),
        int(g["baffle_count"]),
        float(g["baffle_spacing_m"]),
        shell_bundle_clearance_m=(shell_id - ref_bundle) / 2.0,
    )
    re = _float_or_none(t026_shell_props.get("re_shell")) or 1000.0
    pr = _float_or_none(t026_shell_props.get("pr_shell")) or 7.0
    gs = _float_or_none(t026_shell_props.get("g_s")) or 1.0
    cp = _float_or_none(t026_shell_props.get("cp_j_kg_k")) or 4180.0

    if re is None or pr is None or gs is None:
        raise ValueError("production shell Re/Pr/mass velocity required for decomposition")
    ref_htc = corrected_shell_htc(ref_bell, float(re), float(pr), float(gs), cp)
    amend_bare = _independent_amendment_bell(
        shell_id_m=shell_id,
        tube_od_m=float(g["tube_od_m"]),
        pitch_m=float(g["pitch_m"]),
        tube_count=int(g["tube_count"]),
        baffle_count=int(g["baffle_count"]),
        baffle_spacing_m=float(g["baffle_spacing_m"]),
        bare_bundle_od_m=bare_bundle_od_m,
    )
    amend_outer = _independent_amendment_bell(
        shell_id_m=shell_id,
        tube_od_m=float(g["tube_od_m"]),
        pitch_m=float(g["pitch_m"]),
        tube_count=int(g["tube_count"]),
        baffle_count=int(g["baffle_count"]),
        baffle_spacing_m=float(g["baffle_spacing_m"]),
        bare_bundle_od_m=coordinate_outer_bundle_od_m,
    )

    return {
        "iec_id": "IEC-BENCH-001",
        "approval_status": "UNAPPROVED_ENGINEERING_SUPPLEMENT_PENDING_REVIEW",
        "production_task166_decomposition": prod,
        "iec_frozen_reference_scalars": {
            "bundle_od_m_tema_estimate": format(ref_bundle, ".12g"),
            "ho_w_m2_k": ref_hyd.get("ho_w_m2_k"),
            "bypass_area_ratio": format(ref_bell.bypass_area_ratio, ".12g"),
            "central_crossflow_flow_area_m2": format(
                ref_bell.central_crossflow_flow_area_m2, ".12g"
            ),
            "independent_bell_ho_w_m2_k": format(ref_htc["ho_w_m2_k"], ".12g"),
        },
        "amendment_candidate_independent_recalc": {
            "coordinate_bare_bundle_od_m_basis": amend_bare,
            "coordinate_outer_envelope_with_5mm_allowance_basis": amend_outer,
        },
        "bypass_ratio_delta_disclosure": {
            "production_bypass_area_ratio": str(bell.bypass_area_ratio),
            "amendment_bare_basis_bypass_area_ratio": amend_bare["bypass_area_ratio"],
            "iec_frozen_bypass_area_ratio": format(ref_bell.bypass_area_ratio, ".12g"),
            "notes": (
                "Bypass area ratio S_b/S_m uses production Task166 Sm/Sb definitions; "
                "independent script uses Gonçalves-style S_b = baffle_spacing*(shell_id - D_otl). "
                "Do not infer a single root cause from percentage deltas alone."
            ),
        },
        "retains_frozen_iec_reference": True,
    }


def write_shell_htc_decomposition_artifact(doc: dict[str, Any]) -> str:
    _ARTIFACT.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    return str(_ARTIFACT)


__all__ = ("build_bench_001_shell_htc_decomposition", "write_shell_htc_decomposition_artifact")
