"""Bell Lbb is the diametral gap, and Sm is the admitted Gonçalves area."""

# ruff: noqa: E402

from __future__ import annotations

import json
import sys
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[2] / "docs/tasks/evidence/scripts"
sys.path.insert(0, str(_SCRIPTS))

from iec_bell_delaware_measured_bundle_v1 import derive_bell_geometry_measured
from iec_geometry_from_supplement_v1 import geometry_validity_from_supplement
from iec_v09_02_bench_calculator import tube_dp_internals


def test_bench_001_lbb_is_diametral_and_sm_is_admitted() -> None:
    root = Path(__file__).resolve().parents[2]
    supp = json.loads(
        (
            root / "docs/tasks/evidence/iec/IEC-BENCH-001-independent-geometry-supplement-r1.json"
        ).read_text(encoding="utf-8")
    )
    validity = geometry_validity_from_supplement(supp)
    shell = float(validity["shell_id_m_rating"])
    dotl = float(validity["bell_dotl_m"])
    lbb = float(validity["shell_to_bundle_diametral_clearance_m"])
    bare = float(validity["bundle_od_measured_from_positions_m"])
    assert abs((bare + 2.0 * 0.005) - dotl) < 1e-12
    assert abs((shell - dotl) - lbb) < 1e-12
    assert lbb > 2.0 * float(validity["shell_bundle_clearance_radial_m"]) - 1e-9

    pitch = 0.0238125
    tube_od = 0.01905
    lbc = 0.3048
    bell = derive_bell_geometry_measured(
        shell,
        tube_od,
        pitch,
        87,
        10,
        lbc,
        baffle_cut=0.23952908587234562,
        bundle_od_m=dotl,
        shell_bundle_clearance_m=lbb,
        inlet_spacing_m=0.1524,
        outlet_spacing_m=0.1524,
    )
    sm = (lbc * (lbb + (shell - lbb - tube_od)) / pitch) * (pitch - tube_od)
    assert abs(bell.central_crossflow_flow_area_m2 - sm) / sm < 1e-12
    assert abs(bell.bypass_area_ratio - (lbb * lbc / sm)) / (lbb * lbc / sm) < 1e-12
    assert bell.bypass_area_ratio > 1.5
    assert abs(bell.l_bi_m - 0.1524) < 1e-12


def test_tube_local_loss_uses_task028_entrance_area_not_lumped_tube_k() -> None:
    bore = 0.007854
    mass = 13.88
    rho = 998.2
    row = tube_dp_internals(
        0.8,
        0.01575,
        3.048,
        1,
        0.5,
        "TASK028-ENTRANCE-K0.5",
        rho=rho,
        mu=0.001002,
        friction_model="colebrook_smooth",
        reference_area_m2=bore,
        mass_flow_kg_s=mass,
    )
    v_ref = mass / (rho * bore)
    expected = 0.5 * 0.5 * rho * v_ref**2
    assert abs(row["dp_local_pa"] - expected) / expected < 1e-12
    lumped = 4.0 * 0.5 * rho * 0.8**2
    assert row["dp_local_pa"] < lumped * 0.7
