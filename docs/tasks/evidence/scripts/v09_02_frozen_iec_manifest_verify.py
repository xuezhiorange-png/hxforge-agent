# ruff: noqa: E501
#!/usr/bin/env python3
"""Verify R4 frozen IEC manifest without rewriting sealed artifacts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
MANIFEST = REPO / "docs/tasks/evidence/V09-02-iec-review-and-sha256-manifest-r4.json"
FROZEN_XLSX = {
    "IEC-BENCH-001": "55e6bcb30626b7e6f1c24d86bfa105fc32bf06fdbb8d11da69f17b70fb598296",
    "IEC-BENCH-002": "a72c50233214064c7979a8ad5d85f86b81c88f24255f911b8a284410594d2300",
    "IEC-BENCH-003": "216255a1ce32bd9ab6c1cb8ae5266a33935b5f802e37a77e521105b879dd63ed",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    m = json.loads(MANIFEST.read_text(encoding="utf-8"))
    mismatches: list[dict] = []
    for row in m.get("files", []):
        rel = row["path"]
        p = REPO / rel
        if not p.is_file():
            mismatches.append({"path": rel, "reason": "MISSING", "expected": row["sha256"]})
            continue
        actual = _sha256(p)
        if actual != row["sha256"]:
            mismatches.append(
                {
                    "path": rel,
                    "reason": "HASH_MISMATCH",
                    "expected": row["sha256"],
                    "actual": actual,
                }
            )
    import sys
    from pathlib import Path as _Path

    _scripts = _Path(__file__).resolve().parent
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))
    from v09_02_acceptance_integrity import verify_a1_a2_frozen, verify_iec_manifest_set

    a1_a2 = verify_a1_a2_frozen(REPO)
    manifest_set = verify_iec_manifest_set(REPO)
    payload = {
        "FROZEN_IEC_MANIFEST_MATCH": len(mismatches) == 0
        and manifest_set["FROZEN_IEC_MANIFEST_MATCH"],
        "FROZEN_IEC_FILE_COUNT": len(m.get("files", [])),
        "FROZEN_IEC_MISMATCH_COUNT": len(mismatches),
        "FROZEN_IEC_MISMATCHES": mismatches,
        "FROZEN_XLSX_EXPECTED_SHA256": FROZEN_XLSX,
        "A1_A2_FROZEN_EVIDENCE_UNCHANGED": a1_a2["A1_A2_FROZEN_EVIDENCE_UNCHANGED"],
        "A1_ACTUAL_HASH_VERIFIED": a1_a2["A1_ACTUAL_HASH_VERIFIED"],
        "A2_ACTUAL_HASH_VERIFIED": a1_a2["A2_ACTUAL_HASH_VERIFIED"],
        "A1_A2_HASH_ROWS": a1_a2["rows"],
        "IEC_MANIFEST_SET": manifest_set,
    }
    from v09_02_acceptance_integrity import evidence_output_path, execution_id_from_env

    payload["EXECUTION_ID"] = execution_id_from_env()
    out = evidence_output_path(
        "V09-02-frozen-iec-manifest-verify-r1.json", REPO / "docs/tasks/evidence"
    )
    out.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    if not payload["FROZEN_IEC_MANIFEST_MATCH"] or not payload["A1_A2_FROZEN_EVIDENCE_UNCHANGED"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
