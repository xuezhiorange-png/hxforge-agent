"""Official unified engineering compute application service."""

from hexagent.engineering_compute.constants import (
    OFFICIAL_CALCULATION_AUTHORITY_ID,
    OFFICIAL_RATING_ENGINE_KEY,
    OFFICIAL_RESULT_SCHEMA,
)
from hexagent.engineering_compute.service import (
    run_official_engineering_compute,
    run_official_engineering_compute_from_json,
)

__all__ = [
    "OFFICIAL_CALCULATION_AUTHORITY_ID",
    "OFFICIAL_RATING_ENGINE_KEY",
    "OFFICIAL_RESULT_SCHEMA",
    "run_official_engineering_compute",
    "run_official_engineering_compute_from_json",
]
