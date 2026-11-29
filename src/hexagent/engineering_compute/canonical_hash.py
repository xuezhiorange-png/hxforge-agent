"""Canonical engineering result hashing (excludes transport metadata)."""

from __future__ import annotations

from typing import Any

from hexagent.canonical_json import canonical_sha256

# Fields that MUST NOT affect engineering result identity (V09-01 §6).
_TRANSPORT_EXCLUDED: frozenset[str] = frozenset(
    {
        "elapsed_s",
        "request_id",
        "sse_sequence",
        "http_entry",
        "entry_type",
        "case_json_submitted",
        "markdown_report",
        "legacy_markdown",
        "diagrams",
        "log_timestamp",
        "artifact_paths",
        "rating_engine",
        "kernel_matrix_source",
        "source_label",
    }
)


def strip_transport_fields(value: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in value.items() if k not in _TRANSPORT_EXCLUDED}


def canonical_engineering_result_hash(engineering_body: dict[str, Any]) -> str:
    """Hash the official engineering payload only."""
    return canonical_sha256(engineering_body)


__all__ = ["canonical_engineering_result_hash", "strip_transport_fields"]
