"""V09 charter §0.3 dual-track regression contract (R0-V08 vs R0-V09).

Track A (historical exact replay): frozen `v0.8.0-rc.1` behavior; Golden files immutable.
Track B/C: current engineering acceptance on HEAD; real fixes required (no Golden backfill).
"""

from __future__ import annotations

import os
from enum import StrEnum
from typing import Final

R0_V08_BASELINE_TAG: Final[str] = "v0.8.0-rc.1"
R0_V08_BASELINE_SHA: Final[str] = "cdd48e361205dd3df1f24007aca36ca3ee048488"

MARKER_R0_V08_EXACT_REPLAY: Final[str] = "r0_v08_exact_replay"
ENV_R0_V08_REPLAY_ACTIVE: Final[str] = "V09_R0_V08_REPLAY_ACTIVE"

_FORMAL_CI_TRACKS: Final[frozenset[str]] = frozenset({"pr-head", "merge-ref", "main"})


class RegressionClass(StrEnum):
    HISTORICAL_EXACT_REPLAY = "A"
    COMMON_MODULE_REGRESSION = "B"
    V09_FORMAL_ENGINEERING = "C"


def dual_track_replay_active() -> bool:
    return os.environ.get(ENV_R0_V08_REPLAY_ACTIVE, "").strip() == "1"


def formal_engineering_ci_track() -> bool:
    return os.environ.get("HX_TRACK", "pr-head").strip() in _FORMAL_CI_TRACKS


def should_deselect_r0_v08_exact_replay() -> bool:
    """On formal CI tracks, A-class tests run only in the R0-V08 replay job."""
    return formal_engineering_ci_track() and not dual_track_replay_active()
