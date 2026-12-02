"""Validated read-only import of precomputed tube layouts (Task021 fixed path).

Callers supply exact tube-center coordinates; this module validates geometry,
uniqueness, envelope, and exclusions, then produces a real :class:`TubeLayout`
without ``enumerate_candidates`` or placement-envelope reverse search.
"""

from __future__ import annotations

from contextvars import ContextVar, Token
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from .canonical import parse_decimal
from .enumeration import Candidate
from .models import TubeLayoutValidationResult
from .validation import validate_request

FIXED_LAYOUT_IMPORT_EVIDENCE_REF = "V09_02_VALIDATED_FIXED_LAYOUT_IMPORT_R1"

_import_positions: ContextVar[tuple[ImportedTubePosition, ...] | None] = ContextVar(
    "_v09_fixed_layout_import_positions",
    default=None,
)
_expected_tube_count: ContextVar[int | None] = ContextVar(
    "_v09_fixed_layout_expected_tube_count",
    default=None,
)


@dataclass(frozen=True, slots=True)
class ImportedTubePosition:
    position_id: str
    x_m: str
    y_m: str
    pass_index: int | None = None


def candidates_from_imported_positions(
    positions: tuple[ImportedTubePosition, ...],
) -> tuple[Candidate, ...]:
    """Build lattice-ordered :class:`Candidate` rows from caller coordinates."""
    records: list[tuple[int, int, Decimal, Decimal, str]] = []
    for index, item in enumerate(positions):
        x = parse_decimal(item.x_m)
        y = parse_decimal(item.y_m)
        records.append((index, index, x, y, item.position_id))
    records.sort(key=lambda row: (row[2], row[3], row[0], row[1]))
    return tuple(
        Candidate(u=u, v=v, x=x, y=y) for u, v, x, y, _pid in records
    )


def _active_import_positions() -> tuple[ImportedTubePosition, ...] | None:
    return _import_positions.get()


def import_positions_token() -> tuple[ImportedTubePosition, ...] | None:
    """Read positions during :func:`validate_request` (internal)."""
    return _active_import_positions()


def expected_import_tube_count() -> int | None:
    return _expected_tube_count.get()


def validate_pass_partition(
    positions: tuple[ImportedTubePosition, ...],
    *,
    tube_pass_count: int,
    expected_per_pass: tuple[int, ...] | None = None,
) -> None:
    """Verify pass_index histogram matches declared multi-pass design."""
    if tube_pass_count < 1:
        raise ValueError("tube_pass_count must be positive")
    if any(item.pass_index is None for item in positions):
        if tube_pass_count > 1:
            raise ValueError("pass_index required for multi-pass fixed import")
        return
    counts = [0] * tube_pass_count
    for item in positions:
        if item.pass_index is None or item.pass_index < 0 or item.pass_index >= tube_pass_count:
            raise ValueError("pass_index out of range for tube_pass_count")
        counts[item.pass_index] += 1
    if expected_per_pass is not None:
        if len(expected_per_pass) != tube_pass_count:
            raise ValueError("expected_per_pass length must match tube_pass_count")
        if tuple(counts) != tuple(expected_per_pass):
            raise ValueError(
                f"pass partition mismatch: expected={expected_per_pass} actual={tuple(counts)}"
            )


def import_validated_fixed_layout(
    payload: object,
    positions: tuple[ImportedTubePosition, ...],
    *,
    expected_physical_tube_count: int,
    software_version: str,
    git_commit: str,
    import_evidence_refs: tuple[str, ...] = (FIXED_LAYOUT_IMPORT_EVIDENCE_REF,),
    tube_pass_count: int | None = None,
    expected_per_pass: tuple[int, ...] | None = None,
) -> TubeLayoutValidationResult:
    """Validate and import fixed coordinates into a production :class:`TubeLayout`."""
    if expected_physical_tube_count < 1:
        raise ValueError("expected_physical_tube_count must be positive")
    if len(positions) != expected_physical_tube_count:
        raise ValueError(
            "imported position count does not match expected_physical_tube_count"
        )
    position_ids = [item.position_id for item in positions]
    if len(set(position_ids)) != len(position_ids):
        raise ValueError("imported position_id values must be unique")
    coord_keys = {(item.x_m, item.y_m) for item in positions}
    if len(coord_keys) != len(positions):
        raise ValueError("imported tube coordinates must be unique")
    if tube_pass_count is not None:
        validate_pass_partition(
            positions,
            tube_pass_count=tube_pass_count,
            expected_per_pass=expected_per_pass,
        )

    merged_refs: list[str] = []
    if isinstance(payload, dict):
        raw_refs = payload.get("evidence_refs")
        if isinstance(raw_refs, list):
            merged_refs.extend(str(ref) for ref in raw_refs)
    for ref in import_evidence_refs:
        if ref not in merged_refs:
            merged_refs.append(ref)
    if isinstance(payload, dict):
        payload = {**payload, "evidence_refs": merged_refs}
    else:
        raise TypeError("payload must be a dict for fixed layout import")

    pos_token: Token[tuple[ImportedTubePosition, ...] | None] | None = None
    count_token: Token[int | None] | None = None
    try:
        pos_token = _import_positions.set(positions)
        count_token = _expected_tube_count.set(expected_physical_tube_count)
        result = validate_request(
            payload,
            software_version=software_version,
            git_commit=git_commit,
        )
    finally:
        if count_token is not None:
            _expected_tube_count.reset(count_token)
        if pos_token is not None:
            _import_positions.reset(pos_token)

    if (
        result.layout is not None
        and result.layout.physical_tube_count != expected_physical_tube_count
    ):
        raise AssertionError(
            "imported layout physical_tube_count mismatch: "
            f"expected={expected_physical_tube_count} "
            f"actual={result.layout.physical_tube_count}"
        )
    return result


def load_positions_from_iec_evidence(document: dict[str, Any]) -> tuple[ImportedTubePosition, ...]:
    """Load positions from ``hxforge.v09-iec-layout-evidence.v1`` JSON."""
    rows = document.get("positions")
    if not isinstance(rows, list):
        raise ValueError("layout evidence missing positions array")
    out: list[ImportedTubePosition] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("invalid position row")
        if row.get("active") is False:
            continue
        pid = str(row.get("position_id", ""))
        x_m = str(row.get("x_m", ""))
        y_m = str(row.get("y_m", ""))
        pass_index = row.get("pass_index")
        pi = (
            int(pass_index)
            if isinstance(pass_index, int) and not isinstance(pass_index, bool)
            else None
        )
        out.append(ImportedTubePosition(position_id=pid, x_m=x_m, y_m=y_m, pass_index=pi))
    return tuple(out)


__all__ = (
    "FIXED_LAYOUT_IMPORT_EVIDENCE_REF",
    "ImportedTubePosition",
    "candidates_from_imported_positions",
    "expected_import_tube_count",
    "import_positions_token",
    "import_validated_fixed_layout",
    "validate_pass_partition",
    "load_positions_from_iec_evidence",
)