"""Deselect R0-V08 historical exact-replay tests from formal CI tracks (charter §0.3)."""

from __future__ import annotations

import pytest

from tests.support.v09_dual_track_regression import (
    MARKER_R0_V08_EXACT_REPLAY,
    should_deselect_r0_v08_exact_replay,
)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        f"{MARKER_R0_V08_EXACT_REPLAY}: V09 §0.3 track A — run at v0.8.0-rc.1 replay only",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if not should_deselect_r0_v08_exact_replay():
        return
    deselected: list[pytest.Item] = []
    keep: list[pytest.Item] = []
    for item in items:
        if item.get_closest_marker(MARKER_R0_V08_EXACT_REPLAY):
            deselected.append(item)
        else:
            keep.append(item)
    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = keep
