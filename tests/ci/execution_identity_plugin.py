"""Run sealed historical suites under the frozen R0-V08 identity.

Official V09 tests stay on the default identity. The official compute entry
binds that identity itself, so a frozen caller cannot pull it backward.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from hexagent.execution_identity import frozen_r0_v08_execution

_FROZEN_CONTEXT: pytest.StashKey[object] = pytest.StashKey()

_FROZEN_RELATIVE_PREFIXES = (
    "tests/exchangers/shell_tube/baffle_geometry/",
    # Task168 candidate tests assert the official symmetric cut. The sealed
    # result hash is replayed by the Task024 closure test under an explicit
    # frozen context, not by freezing this file.
    "tests/exchangers/shell_tube/test_task169_selection_release.py",
    "tests/prototypes/test_r",
    "tests/prototypes/test_v07",
    "tests/prototypes/test_v08",
)


def _tests_relative(path: Path) -> str:
    parts = path.parts
    if "tests" not in parts:
        return path.as_posix()
    index = len(parts) - 1 - list(reversed(parts)).index("tests")
    return "/".join(parts[index:])


def historical_frozen_suite(item: pytest.Item) -> bool:
    if item.get_closest_marker("r0_v08_exact_replay") is not None:
        return True
    relative = _tests_relative(Path(str(item.path)))
    return any(relative.startswith(prefix) for prefix in _FROZEN_RELATIVE_PREFIXES)


def pytest_runtest_setup(item: pytest.Item) -> None:
    if not historical_frozen_suite(item):
        return
    context = frozen_r0_v08_execution()
    context.__enter__()
    item.stash[_FROZEN_CONTEXT] = context


def pytest_runtest_teardown(item: pytest.Item) -> None:
    context = item.stash.get(_FROZEN_CONTEXT, None)
    if context is not None:
        context.__exit__(None, None, None)
