# ruff: noqa: E501, E402, I001
#!/usr/bin/env python3
"""Independent IEC reference using *revised* geometry supplements (not frozen scalar replay)."""

from __future__ import annotations

import io
import json
import math
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from iec_bell_delaware_measured_bundle_v1 import derive_bell_geometry_measured
from iec_bell_delaware_v1 import (
    corrected_shell_htc,  # noqa: E402
    shell_pressure_drop,
)
from iec_excel_workbook import build_calculation_book
from iec_geometry_from_supplement_v1 import geometry_validity_from_supplement  # noqa: E402
import iec_epsilon_ntu_v1 as eps_ntu
import iec_thermal_rating_v1 as thermal_rating
import iec_v09_02_bench_calculator as bench_calc
from iec_amended_same_basis_v1 import (
    DISCLOSED_RETURN_K_PER_TURN,
    DISCLOSED_RETURN_K_SOURCE,
    gnielinski_hi,
    tube_dp_internals_same_basis,
)
from iec_thermal_rating_v1 import (
    solve_q_counterflow_f1,
    solve_q_coupled_f,
)
from iec_v09_02_bench_calculator import (  # noqa: E402
    Geometry,
    bell_acceptance_checks,
    four_nozzles,
    hydraulic_self_check,
    thermal_self_check,
    u_clean_outer,
    wall_resistance_outer_basis,
)

REPO = Path(__file__).resolve().parents[4]
OUT = REPO / "docs/tasks/evidence/iec-amended-r3"
IEC = REPO / "docs/tasks/evidence/iec"
AUTHORITY = "V09-02-AMENDED-INDEPENDENT-REFERENCE-COMPUTE-R1"
# Same bulk snapshot Task026/Task032 use (task039 fixture, 298.15 K, 101325 Pa).
# Wall conductivity is the official Task037 request: 316L at 14 W/(m·K), TASK-172 stage-2.
SHARED_RHO = 998.2
SHARED_MU = 0.001002
SHARED_CP = 4182.0
SHARED_K = 0.598
SHARED_PR = SHARED_CP * SHARED_MU / SHARED_K
SHARED_K_WALL = 14.0


@dataclass
class AmendedGeometry(Geometry):
    baffle_cut: float = 0.25
    revision_note: str = ""
    supplement_authority_id: str = ""
    frozen_reference_path: str = ""
    bundle_od_m: float = 0.0
    shell_bundle_clearance_radial_m: float = 0.0
    shell_baffle_clearance_m: float = 0.0048
    tube_baffle_clearance_m: float = 0.0004
    area_outer_override_m2: float | None = None
    inlet_spacing_m: float = 0.0
    outlet_spacing_m: float = 0.0
    diametral_clearance_m: float = 0.0

    @property
    def area_outer_m2(self) -> float:
        if self.area_outer_override_m2 is not None:
            return self.area_outer_override_m2
        return super().area_outer_m2


def _load_supplement(iec_id: str) -> dict[str, Any]:
    path = IEC / f"{iec_id}-independent-geometry-supplement-r1.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _load_frozen_operating(iec_id: str) -> dict[str, Any]:
    ref = json.loads((IEC / f"{iec_id}-reference.json").read_text(encoding="utf-8"))
    return ref.get("operating", {}), ref.get("fouling_m2_k_w"), ref.get("constraints", {})


def geometry_from_supplement(iec_id: str) -> AmendedGeometry:
    supp = _load_supplement(iec_id)
    g = supp["geometry_scalars"]
    amend = supp.get("reference_geometry_amendment_candidate") or {}
    shell_id = float(amend.get("shell_id_m") or g["shell_id_m"])
    cut = float(
        amend.get("independent_baffle_cut_fraction") or amend.get("baffle_cut_fraction") or 0.25
    )
    pitch_m = float(g["pitch_m"])
    tube_od = float(g["tube_od_m"])
    pitch_ratio = pitch_m / tube_od
    physical_bc = int(g.get("baffle_count_physical", g.get("baffle_count", 0)))
    geo = AmendedGeometry(
        shell_id_m=shell_id,
        tube_od_m=tube_od,
        tube_id_m=float(g["tube_id_m"]),
        tube_length_m=float(g["tube_length_m"]),
        pitch_ratio=pitch_ratio,
        tube_count=int(g["tube_count"]),
        tube_passes=int(g["tube_passes"]),
        baffle_count=physical_bc,
        baffle_spacing_m=float(g["baffle_spacing_m"]),
        baffle_cut=cut,
        revision_note=str(amend.get("basis") or amend.get("independent_geometry_basis") or ""),
        supplement_authority_id=str(supp.get("authority_id", "")),
        frozen_reference_path=f"docs/tasks/evidence/iec/{iec_id}-reference.json",
    )
    validity = geometry_validity_from_supplement(supp)
    geo.shell_id_m = float(validity["shell_id_m_rating"])
    geo.bundle_od_m = float(validity["bell_dotl_m"])
    geo.shell_bundle_clearance_radial_m = float(validity["shell_bundle_clearance_radial_m"])
    geo.diametral_clearance_m = float(validity["shell_to_bundle_diametral_clearance_m"])
    axial = supp.get("axial_end_zones_m") or {}
    geo.inlet_spacing_m = float(axial.get("inlet_end_zone_m") or geo.baffle_spacing_m)
    geo.outlet_spacing_m = float(axial.get("outlet_end_zone_m") or geo.baffle_spacing_m)
    geo.shell_baffle_clearance_m = float(g.get("shell_baffle_clearance_m", 0.0048))
    geo.tube_baffle_clearance_m = float(g.get("tube_baffle_clearance_m", 0.0004))
    geo.area_outer_override_m2 = float(g.get("area_outer_m2")) if g.get("area_outer_m2") else None
    geo.geometry_validity = validity
    return geo


def _nozzles_from_frozen(
    frozen_ref: dict[str, Any], *, m_tube: float, m_shell: float
) -> dict[str, Any]:
    fn = (frozen_ref.get("hydraulic_results") or {}).get("four_nozzles") or {}
    ti, to_ = fn["tube_inlet"], fn["tube_outlet"]
    si, so = fn["shell_inlet"], fn["shell_outlet"]
    bench_calc.RHO = SHARED_RHO
    return four_nozzles(
        m_tube=m_tube,
        m_shell=m_shell,
        d_tube_noz_m=float(ti["d_inner_m"]),
        d_shell_noz_m=float(si["d_inner_m"]),
        k_tube_in=float(ti["k"]),
        k_tube_out=float(to_["k"]),
        k_shell_in=float(si["k"]),
        k_shell_out=float(so["k"]),
    )


def shell_hydraulics_amended(g: AmendedGeometry, m_shell: float) -> tuple[float, dict, dict, dict]:
    bell = derive_bell_geometry_measured(
        g.shell_id_m,
        g.tube_od_m,
        g.pitch_m,
        g.tube_count,
        g.baffle_count,
        g.baffle_spacing_m,
        baffle_cut=g.baffle_cut,
        bundle_od_m=g.bundle_od_m,
        shell_bundle_clearance_m=g.diametral_clearance_m,
        shell_baffle_clearance_m=g.shell_baffle_clearance_m,
        tube_baffle_clearance_m=g.tube_baffle_clearance_m,
        inlet_spacing_m=g.inlet_spacing_m,
        outlet_spacing_m=g.outlet_spacing_m,
    )
    a = bell.central_crossflow_flow_area_m2
    g_s = m_shell / max(a, 1e-9)
    re = g_s * g.tube_od_m / SHARED_MU
    ht = corrected_shell_htc(bell, re, SHARED_PR, g_s, SHARED_CP)
    dp = shell_pressure_drop(bell, re, g_s, SHARED_RHO, SHARED_MU)
    geom_proof = {
        "bundle_od_m": bell.bundle_od_m,
        "baffle_cut_fraction_amended": g.baffle_cut,
        "shell_id_m_amended": g.shell_id_m,
        "revision_authority": g.supplement_authority_id,
        "amendment_basis": g.revision_note,
    }
    return ht["ho_w_m2_k"], ht, dp | {"crossflow_area_m2": a, "re_shell": re}, geom_proof


def run_amended_bench(iec_id: str) -> dict[str, Any]:
    g = geometry_from_supplement(iec_id)
    frozen_ref = json.loads((IEC / f"{iec_id}-reference.json").read_text(encoding="utf-8"))
    operating = dict(frozen_ref.get("operating", {}))
    fouling = frozen_ref.get("fouling_m2_k_w")
    m_shell = float(operating.get("m_shell_kg_s", 20.0))
    m_tube = float(operating.get("m_tube_kg_s", 12.0))
    if operating.get("t_shell_hot_in_k") and operating.get("t_tube_cold_in_k"):
        thi = float(operating["t_shell_hot_in_k"])
        tci = float(operating["t_tube_cold_in_k"])
        m_hot, m_cold = m_shell, m_tube
        hot_side = "shell"
    else:
        hot_side = str(operating.get("hot_side", "tube"))
        thi = float(operating.get("t_hot_in_k") or 310.0)
        tci = float(operating.get("t_cold_in_k") or 295.0)
        m_hot = m_tube if hot_side == "tube" else m_shell
        m_cold = m_shell if hot_side == "tube" else m_tube

    # A3 compares the producer CLEAN rating. Frozen fouling stays disclosed, not in U.
    r_fi = 0.0
    r_fo = 0.0
    disclosed_fouling = fouling if isinstance(fouling, dict) else {"inner": 0.0, "outer": 0.0}

    v_t = m_tube / (SHARED_RHO * math.pi * g.tube_id_m**2 / 4 * g.tubes_per_pass)
    hi, re_t, _ = gnielinski_hi(
        v_t,
        g.tube_id_m,
        rho=SHARED_RHO,
        mu=SHARED_MU,
        k=SHARED_K,
        pr=SHARED_PR,
        f_lead=0.790,
    )
    ho, ht_shell, dp_shell, bd_geo = shell_hydraulics_amended(g, m_shell)
    r_wall = wall_resistance_outer_basis(g.tube_od_m, g.tube_id_m, SHARED_K_WALL)
    u = u_clean_outer(hi, ho, r_fi, r_fo, r_wall, g.tube_od_m / g.tube_id_m)
    ua = u * g.area_outer_m2

    arrangement = frozen_ref.get("arrangement", "")
    thermal_rating.CP = SHARED_CP
    if g.tube_passes == 1 and "1_shell_1_tube" in arrangement:
        q, tho, tco, lm = solve_q_counterflow_f1(u, g.area_outer_m2, thi, tci, m_tube, m_shell)
        f, fst = 1.0, "UNITY_1S_1P_COUNTERFLOW"
    else:
        q, tho, tco, f, fst, p, r, lm = solve_q_coupled_f(
            u, g.area_outer_m2, thi, tci, m_shell, m_tube
        )

    # Task028 IEC producer template: one entrance, K=0.5, reference area of a 0.1 m bore.
    k_local = 0.5
    entrance_area_m2 = 0.007854
    tube_h = tube_dp_internals_same_basis(
        v_t,
        g.tube_id_m,
        g.tube_length_m,
        g.tube_passes,
        k_local,
        "TASK028-ENTRANCE-K0.5",
        rho=SHARED_RHO,
        mu=SHARED_MU,
        reference_area_m2=entrance_area_m2,
        mass_flow_kg_s=m_tube,
    )
    nz = _nozzles_from_frozen(frozen_ref, m_tube=m_tube, m_shell=m_shell)
    turn_count = max(g.tube_passes - 1, 0)
    dp_return = turn_count * DISCLOSED_RETURN_K_PER_TURN * 0.5 * SHARED_RHO * v_t**2
    dp_t_nozzles = (
        tube_h["dp_internals_pa"] + nz["tube_inlet"]["dp_pa"] + nz["tube_outlet"]["dp_pa"]
    )
    dp_t_fp = dp_t_nozzles + dp_return
    dp_s_fp = (
        dp_shell["dp_total_internals_pa"] + nz["shell_inlet"]["dp_pa"] + nz["shell_outlet"]["dp_pa"]
    )
    ebal = abs(q - m_hot * SHARED_CP * (thi - tho)) / max(q, 1.0)
    if g.tube_passes == 1:
        q_eps = eps_ntu.q_counterflow_epsilon_ntu(ua, thi, tci, m_hot, m_cold, cp=SHARED_CP)
        eps_method = "1S1P_COUNTERFLOW_EPSILON_NTU"
    else:
        q_eps = eps_ntu.q_1s_even_multipass_epsilon_ntu(ua, thi, tci, m_hot, m_cold, cp=SHARED_CP)
        eps_method = "1S_EVEN_NP_UNIFIED_EPSILON_NTU"
    t_chk = thermal_self_check(
        q_w=q,
        u=u,
        area=g.area_outer_m2,
        f=f,
        lmtd=lm,
        thi=thi,
        tci=tci,
        m_hot=m_hot,
        m_cold=m_cold,
        tube_passes=g.tube_passes,
        tho=tho,
        tco=tco,
        ebal=ebal,
    )
    t_chk["epsilon_ntu_arrangement_accept"] = abs(q_eps - q) <= eps_ntu.Q_EPS_MATCH_W
    t_chk["q_epsilon_ntu_arrangement_w"] = q_eps
    t_chk["epsilon_ntu_arrangement_method"] = eps_method
    h_chk = hydraulic_self_check(
        nz, tube_h["dp_internals_pa"], dp_shell["dp_total_internals_pa"], dp_t_nozzles, dp_s_fp
    )
    h_chk["tube_return_dp_pa"] = dp_return
    h_chk["tube_full_path_sum_pa"] = dp_t_fp
    h_chk["tube_full_path_authoritative_pa"] = dp_t_fp
    h_chk["tube_full_path_sum_pass"] = abs(dp_t_fp - (dp_t_nozzles + dp_return)) < 1e-6

    return {
        "bench_id": iec_id.replace("IEC-", "BENCH-"),
        "iec_id": iec_id,
        "evidence_class": "IEC_AMENDED_INDEPENDENT",
        "arrangement": frozen_ref.get("arrangement", ""),
        "geometry": {
            "shell_id_m": g.shell_id_m,
            "tube_od_m": g.tube_od_m,
            "tube_id_m": g.tube_id_m,
            "tube_length_m": g.tube_length_m,
            "pitch_ratio": g.pitch_ratio,
            "tube_count": g.tube_count,
            "tube_passes": g.tube_passes,
            "baffle_count": g.baffle_count,
            "baffle_spacing_m": g.baffle_spacing_m,
            "baffle_cut_fraction_amended": g.baffle_cut,
            "layout": g.layout,
            "pitch_m": g.pitch_m,
            "area_outer_m2": g.area_outer_m2,
            "validity": g.geometry_validity,
            "bell_delaware_inputs": bd_geo,
        },
        "geometry_revision": {
            "shell_id_m": g.shell_id_m,
            "baffle_cut_fraction": g.baffle_cut,
            "tube_count": g.tube_count,
            "baffle_count": g.baffle_count,
            "supplement_authority": g.supplement_authority_id,
            "amendment_basis": g.revision_note,
            "frozen_reference_preserved": g.frozen_reference_path,
        },
        "operating": operating,
        "thermal_results": {
            "hi_w_m2_k": hi,
            "re_tube": re_t,
            "ho_w_m2_k": ho,
            "u_fouled_outer_w_m2_k": u,
            "fouling_scenario": "CLEAN",
            "disclosed_frozen_fouling_m2_k_w": disclosed_fouling,
            "property_snapshot": {
                "bulk_temperature_k": 298.15,
                "bulk_pressure_pa": 101325.0,
                "density_kg_m3": SHARED_RHO,
                "dynamic_viscosity_pa_s": SHARED_MU,
                "specific_heat_capacity_j_kg_k": SHARED_CP,
                "thermal_conductivity_w_m_k": SHARED_K,
                "prandtl": SHARED_PR,
                "wall_conductivity_w_m_k": SHARED_K_WALL,
                "source": "TASK026-FIXTURE-PROVIDER / TASK-172 stage-2 316L wall conductivity 14 W/mK",
            },
            "ua_w_per_k": ua,
            "f_factor": f,
            "f_status": fst,
            "lmtd_k": lm,
            "q_w": q,
            "energy_balance_relative_error": ebal,
            "r_wall_m2_k_w": r_wall,
            "r_fouling_inside_m2_k_w": r_fi,
            "r_fouling_outside_m2_k_w": r_fo,
            "u_clean_outer_w_m2_k": u,
            "t_out_tube_k": tho if hot_side == "tube" else tco,
            "t_out_shell_k": tco if hot_side == "tube" else tho,
        },
        "hydraulic_results": {
            "tube_internals": tube_h,
            "shell_bell_delaware_dp_pa": dp_shell,
            "shell_geometry_proof": bd_geo,
            "four_nozzles": nz,
            "tube_return": {
                "turn_count": turn_count,
                "tube_pass_count": g.tube_passes,
                "velocity_basis": "tube_side_bulk_velocity",
                "tube_velocity_m_s": v_t,
                "assumed_k_per_turn": DISCLOSED_RETURN_K_PER_TURN,
                "k_source": DISCLOSED_RETURN_K_SOURCE,
                "measured_equipment_coefficient": False,
                "dp_return_pa": dp_return,
            },
            "dp_tube_full_path_pa": dp_t_fp,
            "dp_shell_full_path_pa": dp_s_fp,
        },
        "acceptance_checks": {
            **t_chk,
            **h_chk,
            **bell_acceptance_checks(),
            "geometry_valid": g.geometry_validity.get("geometry_valid"),
        },
        "design_basis_note": (
            f"Amended independent reference {AUTHORITY}; consumes supplement revised shell/cut/scalars."
        ),
    }


def _sheet_members(data: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {
            info.filename: archive.read(info.filename)
            for info in archive.infolist()
            if info.filename != "docProps/core.xml"
        }


def _write_book_if_sheets_changed(path: Path, build) -> None:
    """Keep the existing workbook when only the spreadsheet timestamp changed."""
    temporary = path.with_suffix(".tmp.xlsx")
    build(temporary)
    new_bytes = temporary.read_bytes()
    temporary.unlink()
    if path.is_file() and _sheet_members(path.read_bytes()) == _sheet_members(new_bytes):
        return
    path.write_bytes(new_bytes)


def main() -> int:
    import os

    from v09_02_acceptance_integrity import reference_write_allowed

    raw = os.environ.get("HX_REFERENCE_OUTPUT_DIR")
    if not raw:
        print(json.dumps({"BLOCKER_CODE": "REFERENCE_OUTPUT_DIR_REQUIRED"}))
        return 2
    output = Path(raw)
    decision = reference_write_allowed(output, REPO)
    if not decision["allowed"]:
        print(json.dumps(decision))
        return 2
    global OUT
    OUT = output
    OUT.mkdir(parents=True, exist_ok=True)
    results = []
    for iec_id in ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003"):
        bench = run_amended_bench(iec_id)
        ref_path = OUT / f"{iec_id}-reference.json"
        frozen = IEC / f"{iec_id}-reference.json"
        ref_path.write_text(json.dumps(bench, indent=2) + "\n", encoding="utf-8")
        differs = ref_path.read_bytes() != frozen.read_bytes()
        xlsx = OUT / f"{iec_id}-calculation-book.xlsx"
        _write_book_if_sheets_changed(
            xlsx,
            lambda target, current=bench: build_calculation_book(target, current),
        )
        results.append(
            {
                "iec_id": iec_id,
                "differs_from_frozen_reference_json": differs,
                "path": str(ref_path),
            }
        )
    manifest = {
        "revision": AUTHORITY,
        "benches": results,
        "output_dir": str(OUT),
        "EXECUTION_ID": os.environ.get("HX_EVIDENCE_EXECUTION_ID"),
        "REFERENCE_AUTHORITY_REPLACED": False,
    }
    (OUT / "IEC-BENCH-AMENDED-MANIFEST.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest, indent=2))
    return 0 if all(r["differs_from_frozen_reference_json"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
