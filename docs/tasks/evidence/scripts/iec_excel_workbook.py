# ruff: noqa: E501, E402, I001, F401
"""Structured IEC calculation workbooks with traceable formulas."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    import openpyxl
    from openpyxl.styles import Font
except ImportError as exc:
    raise RuntimeError("openpyxl is required for IEC Excel generation") from exc


def _header(ws, row: int, title: str) -> int:
    ws.cell(row, 1, title).font = Font(bold=True)
    return row + 1


def build_calculation_book(path: Path, bench: dict[str, Any]) -> int:
    """Return count of cells containing Excel formula strings (=...)."""
    wb = openpyxl.Workbook()
    ws_in = wb.active
    ws_in.title = "Inputs"
    row = 1
    row = _header(ws_in, row, bench["iec_id"])
    geo = bench["geometry"]
    op = bench["operating"]
    tr = bench["thermal_results"]
    keys = [
        ("shell_id_m", geo["shell_id_m"]),
        ("tube_od_m", geo["tube_od_m"]),
        ("tube_id_m", geo["tube_id_m"]),
        ("tube_length_m", geo["tube_length_m"]),
        ("tube_count", geo["tube_count"]),
        ("tube_passes", geo["tube_passes"]),
        ("area_outer_m2", geo["area_outer_m2"]),
    ]
    for k, v in keys:
        ws_in.cell(row, 1, k)
        ws_in.cell(row, 2, v)
        row += 1
    row = _header(ws_in, row, "Operating")
    for k, v in op.items():
        ws_in.cell(row, 1, k)
        ws_in.cell(row, 2, v)
        row += 1

    ws_th = wb.create_sheet("Thermal")
    row = _header(ws_th, 1, "Thermal (formulas where marked)")
    ws_th.cell(2, 1, "ua_w_per_k")
    ws_th.cell(2, 2, tr.get("ua_w_per_k", tr.get("u_clean_outer_w_m2_k", 0) * geo["area_outer_m2"]))
    ws_th.cell(2, 3, "PYTHON_RATING_KERNEL")
    ws_th.cell(3, 1, "f_factor")
    ws_th.cell(3, 2, tr["f_factor"])
    ws_th.cell(3, 3, "PYTHON_RATING_KERNEL")
    ws_th.cell(4, 1, "lmtd_k")
    ws_th.cell(4, 2, tr["lmtd_k"])
    ws_th.cell(4, 3, "PYTHON_RATING_KERNEL")
    ws_th.cell(5, 1, "q_rating_check_w")
    ws_th.cell(5, 2, "=B2*B3*B4")
    ws_th.cell(6, 1, "q_w_authoritative")
    ws_th.cell(6, 2, tr["q_w"])
    ws_th.cell(6, 3, "PYTHON_RATING_KERNEL")
    ws_th.cell(7, 1, "q_epsilon_ntu_arrangement_w")
    ws_th.cell(7, 2, tr.get("q_epsilon_ntu_arrangement_w", 0))
    ws_th.cell(8, 1, "thermal_residual_w")
    ws_th.cell(8, 2, "=B6-B5")
    formula_count = 2

    ws_hy = wb.create_sheet("Hydraulic")
    row = _header(ws_hy, 1, "Hydraulics")
    hyd = bench["hydraulic_results"]
    ti = hyd.get("tube_internals", hyd.get("tube", {}))
    ws_hy.cell(2, 1, "dp_tube_internals_pa")
    ws_hy.cell(2, 2, ti.get("dp_internals_pa", 0))
    nz = hyd.get("four_nozzles", {})
    if nz:
        row = 4
        for role in ("tube_inlet", "tube_outlet", "shell_inlet", "shell_outlet"):
            n = nz.get(role, {})
            ws_hy.cell(row, 1, f"{role}_dp_pa")
            ws_hy.cell(row, 2, n.get("dp_pa", 0))
            row += 1
        ws_hy.cell(row, 1, "dp_tube_full_path_pa")
        ws_hy.cell(row, 2, "=B2+B4+B5")
        ws_hy.cell(row + 1, 1, "dp_tube_full_path_authoritative")
        ws_hy.cell(row + 1, 2, hyd.get("dp_tube_full_path_pa", 0))
        ws_hy.cell(row + 2, 1, "dp_shell_full_path_pa")
        ws_hy.cell(row + 2, 2, hyd.get("dp_shell_full_path_pa", 0))
        formula_count += 1

    ws_bd = wb.create_sheet("BellDelaware")
    row = _header(ws_bd, 1, "Bell–Delaware factors")
    for k, v in tr.get("bell_delaware_factors", {}).items():
        ws_bd.cell(row, 1, k)
        ws_bd.cell(row, 2, v)
        row += 1
    sh_dp = hyd.get("shell_bell_delaware_dp_pa", {})
    for k, v in sh_dp.items():
        ws_bd.cell(row, 1, k)
        ws_bd.cell(row, 2, v)
        row += 1

    ws_geo = wb.create_sheet("Geometry_proof")
    row = _header(ws_geo, 1, "Layout partition")
    val = geo.get("validity", {})
    for k, v in val.items():
        ws_geo.cell(row, 1, k)
        ws_geo.cell(row, 2, json.dumps(v) if isinstance(v, dict) else v)
        row += 1

    wb.save(path)
    return formula_count
