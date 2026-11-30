"""Official compute input protocol defaults and validation (V09-01)."""

from __future__ import annotations

import json
from typing import Any

from hexagent.engineering_compute.constants import (
    EXPERIMENTAL_PRESCREEN_ENGINE_KEY,
    OFFICIAL_RATING_ENGINE_KEY,
    V08_LEGACY_RATING_ENGINE_KEY,
)

# Shared across CLI, sync API, and stream API (historical web default: 32).
DEFAULT_MAX_CANDIDATES = 32
MIN_MAX_CANDIDATES = 4
MAX_MAX_CANDIDATES = 64

ALLOWED_RATING_ENGINES: frozenset[str] = frozenset(
    {
        OFFICIAL_RATING_ENGINE_KEY,
        V08_LEGACY_RATING_ENGINE_KEY,
        EXPERIMENTAL_PRESCREEN_ENGINE_KEY,
        "kernel_v09_fakheri",
        "kernel_v1",
        "prescreen",
    }
)

OFFICIAL_RATING_ENGINE_ALIASES: frozenset[str] = frozenset(
    {OFFICIAL_RATING_ENGINE_KEY, "kernel_v09_fakheri"}
)

V08_RATING_ENGINE_ALIASES: frozenset[str] = frozenset({V08_LEGACY_RATING_ENGINE_KEY, "kernel_v1"})


def normalize_max_candidates(value: int | None) -> int:
    if value is None:
        return DEFAULT_MAX_CANDIDATES
    if value < MIN_MAX_CANDIDATES or value > MAX_MAX_CANDIDATES:
        raise ValueError(
            f"max_candidates must be in [{MIN_MAX_CANDIDATES}, {MAX_MAX_CANDIDATES}], got {value}"
        )
    return value


def resolve_case_json(*, case_json: str | None, form_fields: dict[str, Any]) -> str:
    """``case_json`` wins when present; otherwise build from web form fields."""
    if case_json is not None and str(case_json).strip():
        return str(case_json)
    from hexagent.engineering_compute.prototype_adapter import form_fields_to_case_json

    return form_fields_to_case_json(form_fields)


def validate_rating_engine(rating_engine: str) -> str:
    key = str(rating_engine or "").strip()
    if key not in ALLOWED_RATING_ENGINES:
        raise ValueError(
            f"unsupported rating_engine {key!r}; allowed={sorted(ALLOWED_RATING_ENGINES)}"
        )
    if key in OFFICIAL_RATING_ENGINE_ALIASES:
        return OFFICIAL_RATING_ENGINE_KEY
    if key in V08_RATING_ENGINE_ALIASES:
        return V08_LEGACY_RATING_ENGINE_KEY
    return EXPERIMENTAL_PRESCREEN_ENGINE_KEY


def parse_case_json_for_errors(case_json: str) -> list[dict[str, Any]]:
    """Return structured issues for non-engineering JSON failures (before kernel)."""
    try:
        json.loads(case_json)
    except json.JSONDecodeError as exc:
        return [
            {
                "code": "INVALID_JSON",
                "field": "case_json",
                "message": str(exc),
                "context": {},
            }
        ]
    return []


__all__ = [
    "ALLOWED_RATING_ENGINES",
    "DEFAULT_MAX_CANDIDATES",
    "MAX_MAX_CANDIDATES",
    "MIN_MAX_CANDIDATES",
    "normalize_max_candidates",
    "parse_case_json_for_errors",
    "resolve_case_json",
    "validate_rating_engine",
]
