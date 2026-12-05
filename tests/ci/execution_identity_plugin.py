"""Run sealed historical suites under the frozen R0-V08 identity.

Official V09 tests stay on the default identity. The official compute entry
binds that identity itself, so a frozen caller cannot pull it backward.

Historical CLI tests start a new process. Context variables do not cross that
boundary, so the frozen suite also exports ``V09_R0_V08_REPLAY_ACTIVE``. A
nested ``official_v09_execution()`` still wins inside the parent process.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from hexagent.execution_identity import FROZEN_R0_V08_REPLAY_ENV, frozen_r0_v08_execution

_FROZEN_CONTEXT: pytest.StashKey[object] = pytest.StashKey()
_PREVIOUS_REPLAY_ENV: pytest.StashKey[str | None] = pytest.StashKey()
_REPLAY_ENV_SET: pytest.StashKey[bool] = pytest.StashKey()

_OFFICIAL_PROTOTYPE_PREFIX = "tests/prototypes/test_v09"

_FROZEN_RELATIVE_PREFIXES = (
    "tests/exchangers/shell_tube/baffle_geometry/",
    # Task168 candidate tests assert the official symmetric cut. The sealed
    # result hash is replayed by the Task024 closure test under an explicit
    # frozen context, not by freezing this file.
    "tests/exchangers/shell_tube/test_task169_selection_release.py",
    "tests/prototypes/",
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
    if relative.startswith(_OFFICIAL_PROTOTYPE_PREFIX):
        return False
    return any(relative.startswith(prefix) for prefix in _FROZEN_RELATIVE_PREFIXES)


def pytest_runtest_setup(item: pytest.Item) -> None:
    if not historical_frozen_suite(item):
        return
    context = frozen_r0_v08_execution()
    context.__enter__()
    item.stash[_FROZEN_CONTEXT] = context
    item.stash[_PREVIOUS_REPLAY_ENV] = os.environ.get(FROZEN_R0_V08_REPLAY_ENV)
    os.environ[FROZEN_R0_V08_REPLAY_ENV] = "1"
    item.stash[_REPLAY_ENV_SET] = True


def pytest_runtest_teardown(item: pytest.Item) -> None:
    context = item.stash.get(_FROZEN_CONTEXT, None)
    if context is not None:
        context.__exit__(None, None, None)
    if not item.stash.get(_REPLAY_ENV_SET, False):
        return
    previous = item.stash.get(_PREVIOUS_REPLAY_ENV, None)
    if previous is None:
        os.environ.pop(FROZEN_R0_V08_REPLAY_ENV, None)
    else:
        os.environ[FROZEN_R0_V08_REPLAY_ENV] = previous
