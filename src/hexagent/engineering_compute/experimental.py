"""Experimental prescreen compute path (non-official engineering authority)."""

# ruff: noqa: E501

from __future__ import annotations

from typing import Any

from hexagent.engineering_compute.constants import (
    EXPERIMENTAL_PRESCREEN_AUTHORITY_ID,
    EXPERIMENTAL_PRESCREEN_ENGINE_KEY,
)
from hexagent.engineering_compute.prototype_adapter import run_experimental_prescreen_payload
from hexagent.properties.coolprop_provider import CoolPropProvider


def run_experimental_prescreen_compute(
    case_json_text: str,
    *,
    provider: CoolPropProvider | None = None,
    max_candidates: int = 64,
    run_mdot_on_recommendation: bool = True,
) -> dict[str, Any]:
    """Legacy prescreen chain — not authoritative for V09 official engineering results."""
    active = provider or CoolPropProvider()
    payload = run_experimental_prescreen_payload(
        case_json_text,
        provider=active,
        max_candidates=max_candidates,
        run_mdot_on_recommendation=run_mdot_on_recommendation,
    )
    payload["rating_engine"] = EXPERIMENTAL_PRESCREEN_ENGINE_KEY
    payload["result_tier"] = "EXPERIMENTAL_PRESCREEN"
    payload["calculation_authority_id"] = EXPERIMENTAL_PRESCREEN_AUTHORITY_ID
    payload["official_engineering_authority"] = False
    return payload


__all__ = ["run_experimental_prescreen_compute"]
