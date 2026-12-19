# ruff: noqa: E501
#!/usr/bin/env python3
"""Experimental multipass return-loss evaluation and admission proposal.

The K values are the IEC-ASSUMED labels already fixed in the frozen bench
calculator. Task028 does not admit RETURN_BEND, RETURN_HEADER, or U_BEND.
This script evaluates the existing labels and does not authorize them.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
EVIDENCE = REPO / "docs/tasks/evidence"
AMENDED = EVIDENCE / "iec-amended-r3"

# Identities copied from the frozen calculator calls. Not a new coefficient.
_RETURN_IDENTITY = {
    "IEC-BENCH-001": {
        "tube_passes": 1,
        "k": 4.0,
        "k_source": "IEC-ASSUMED-TEMA-RETURN-HEAD-K4",
        "member": "LUMPED_1P_HEAD",
    },
    "IEC-BENCH-002": {
        "tube_passes": 2,
        "k": 6.0,
        "k_source": "IEC-ASSUMED-2P-RETURN-K6",
        "member": "LUMPED_2P_RETURN",
    },
    "IEC-BENCH-003": {
        "tube_passes": 4,
        "k": 8.0,
        "k_source": "IEC-ASSUMED-4P-RETURN-K8",
        "member": "LUMPED_4P_RETURN",
    },
}


def _evaluate(iec_id: str) -> dict:
    ref = json.loads((AMENDED / f"{iec_id}-reference.json").read_text(encoding="utf-8"))
    identity = _RETURN_IDENTITY[iec_id]
    hyd = ref["hydraulic_results"]
    tube = hyd["tube_internals"]
    props = ref["thermal_results"]["property_snapshot"]
    rho = float(props["density_kg_m3"])
    mu = float(props["dynamic_viscosity_pa_s"])
    di = float(ref["geometry"]["tube_id_m"])
    re = float(tube["re_tube"])
    velocity = re * mu / (rho * di)
    dp_return = identity["k"] * 0.5 * rho * velocity * velocity
    admitted_tube = float(hyd["dp_tube_full_path_pa"])
    admitted_shell = float(hyd["dp_shell_full_path_pa"])
    return {
        "iec_id": iec_id,
        "tube_passes": identity["tube_passes"],
        "return_member": identity["member"],
        "k": identity["k"],
        "k_source": identity["k_source"],
        "velocity_basis": "tube_velocity_from_amended_re",
        "tube_velocity_m_s": velocity,
        "dp_return_experimental_pa": dp_return,
        "admitted_tube_full_path_pa": admitted_tube,
        "admitted_shell_full_path_pa": admitted_shell,
        "experimental_tube_path_including_return_pa": admitted_tube + dp_return,
        "counted_as_a4_pass": False,
        "production_task028_status": "UNSUPPORTED_COMPONENT",
    }


def main() -> int:
    rows = [_evaluate(iec_id) for iec_id in _RETURN_IDENTITY]
    payload = {
        "task_id": "V09-02-THERMAL_HYDRAULIC_ACCURACY_AND_G06_CLOSURE",
        "correlation_id": "IEC-ASSUMED-LUMPED-RETURN-K",
        "formula": "dp_pa = K * 0.5 * rho * v_tube^2",
        "formula_source": "docs/tasks/evidence/scripts/iec_v09_02_bench_calculator.py tube_dp_internals",
        "production_authorized": False,
        "count_toward_a4_pass": False,
        "task028_supported_types": [
            "ENTRANCE",
            "EXIT",
            "CHANNEL_HEAD",
            "NOZZLE",
            "CONTRACTION",
            "EXPANSION",
        ],
        "task028_unsupported_tokens": ["PASS_PARTITION", "RETURN_HEADER", "RETURN_BEND", "U_BEND"],
        "task029_required_exclusion_reason": "V0_2_OUT_OF_SCOPE",
        "admitted_equipment_path": "tube_internals_plus_four_nozzles_and_shell_internals_plus_four_nozzles",
        "return_term_in_admitted_path": False,
        "uncertainty_disclosure": "The lumped K values are IEC-ASSUMED labels in the frozen calculator. They are not a Task028 admitted loss coefficient and have no separate validity envelope beyond that label.",
        "formal_admission_proposal": {
            "status": "PROPOSAL_PENDING_OWNER_APPROVAL",
            "promote_to_production": False,
            "count_toward_a4_pass": False,
            "decision_requested": "Admit or reject the frozen IEC-ASSUMED lumped return K values as a Task028 component.",
        },
        "rows": rows,
    }
    out = EVIDENCE / "V09-02-multipass-return-loss-admission-r1.json"
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"written": str(out), "rows": len(rows)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
