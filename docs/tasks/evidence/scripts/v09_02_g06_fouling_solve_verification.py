#!/usr/bin/env python3
"""G06: actual CLEAN/FOULED thermal solve on fixed bench geometry (v09 full rating path)."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from hexagent.properties.coolprop_provider import CoolPropProvider
from prototypes.v09_thermal_rating.v09_02_fixed_full_rating_v1 import run_bench_full_rating

REPO = Path(__file__).resolve().parents[4]
EVIDENCE = REPO / "docs/tasks/evidence"
BENCHES = ("IEC-BENCH-001", "IEC-BENCH-002", "IEC-BENCH-003")


def _q_decimal(v) -> Decimal | None:
    if v is None:
        return None
    return Decimal(str(v))


def main() -> int:
    provider = CoolPropProvider()
    rows: list[dict] = []
    all_verified = True
    for iec_id in BENCHES:
        outcome = run_bench_full_rating(iec_id, provider=provider, emit_accuracy_artifact=False)
        clean = outcome.kernel_clean
        foul = outcome.kernel_fouled
        u_clean = (
            Decimal(str(clean.resistance.u_clean_outer_w_m2_k))
            if clean and clean.resistance
            else None
        )
        u_foul = (
            Decimal(str(foul.resistance.u_fouled_outer_w_m2_k or foul.resistance.u_clean_outer_w_m2_k))
            if foul and foul.resistance
            else None
        )
        q_clean = _q_decimal(clean.q_w if clean else None)
        q_foul = _q_decimal(foul.q_w if foul else None)
        checks = {
            "clean_kernel_converged": bool(clean and clean.converged and clean.energy_balance_pass),
            "fouled_kernel_converged": bool(foul and foul.converged and foul.energy_balance_pass),
            "zero_fouling_matches_clean_u": (
                u_clean is not None and u_foul is not None and u_clean == u_foul
            )
            if outcome.fouling_scenarios == ("CLEAN",)
            else (
                u_clean is not None
                and u_foul is not None
                and u_foul < u_clean
            ),
            "fouled_q_le_clean_q": q_clean is not None
            and q_foul is not None
            and q_foul <= q_clean,
            "clean_fouled_verification_pass": (
                outcome.gates.clean_fouled_verification_pass if outcome.gates else False
            ),
        }
        row_ok = checks["clean_kernel_converged"] and checks["fouled_kernel_converged"] and (
            checks["fouled_q_le_clean_q"] or False
        )
        all_verified = all_verified and row_ok
        rows.append(
            {
                "iec_id": iec_id,
                "status": outcome.status,
                "fouling_scenarios_solved": list(outcome.fouling_scenarios),
                "u_clean_outer_w_m2_k": str(u_clean) if u_clean is not None else None,
                "u_fouled_outer_w_m2_k": str(u_foul) if u_foul is not None else None,
                "q_clean_w": str(q_clean) if q_clean is not None else None,
                "q_fouled_w": str(q_foul) if q_foul is not None else None,
                "checks": checks,
                "g06_row_verified": row_ok,
                "blockers": list(outcome.blockers),
            }
        )
    status = "CLOSED" if all_verified and rows else "PARTIAL"
    payload = {
        "audit_id": "V09-02-G06-FOULING-ACTUAL-SOLVE-R1",
        "G06_STATUS": status,
        "G06_ACTUAL_SOLVE_VERIFICATION": all_verified,
        "kernel_path": "run_bench_full_rating CLEAN+FOULED bisection",
        "bench_rows": rows,
    }
    out = EVIDENCE / "V09-02-g06-fouling-semantic-audit-r1.json"
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"G06_STATUS": status, "verified": all_verified}))
    return 0 if status == "CLOSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())