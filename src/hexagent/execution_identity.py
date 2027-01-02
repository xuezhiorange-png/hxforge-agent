"""Independent execution identities for official V09 and frozen R0-V08 replay.

Official V09 is the default. It uses the current geometry audit, admitted Bell
crossflow area, and the strict nozzle-velocity band. Frozen R0-V08 replay is
selected only by ``frozen_r0_v08_execution()`` or by the historical replay
environment variable when no identity is bound. Historical tests must enter
that identity explicitly. They do not change the official algorithms.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from enum import StrEnum

FROZEN_R0_V08_REPLAY_ENV = "V09_R0_V08_REPLAY_ACTIVE"


class ExecutionIdentity(StrEnum):
    OFFICIAL_V09 = "OFFICIAL_V09"
    FROZEN_R0_V08 = "FROZEN_R0_V08"


_bound: ContextVar[ExecutionIdentity | None] = ContextVar(
    "hxforge_execution_identity",
    default=None,
)


def current_execution_identity() -> ExecutionIdentity:
    selected = _bound.get()
    if selected is not None:
        return selected
    if os.environ.get(FROZEN_R0_V08_REPLAY_ENV, "").strip() == "1":
        return ExecutionIdentity.FROZEN_R0_V08
    return ExecutionIdentity.OFFICIAL_V09


def bind_execution_identity(identity: ExecutionIdentity) -> Token[ExecutionIdentity | None]:
    return _bound.set(identity)


def reset_execution_identity(token: Token[ExecutionIdentity | None]) -> None:
    _bound.reset(token)


@contextmanager
def official_v09_execution() -> Iterator[ExecutionIdentity]:
    """Bind the official V09 identity, including inside a frozen caller."""
    token = bind_execution_identity(ExecutionIdentity.OFFICIAL_V09)
    try:
        yield ExecutionIdentity.OFFICIAL_V09
    finally:
        reset_execution_identity(token)


@contextmanager
def frozen_r0_v08_execution() -> Iterator[ExecutionIdentity]:
    """Bind the sealed R0-V08 replay identity."""
    token = bind_execution_identity(ExecutionIdentity.FROZEN_R0_V08)
    try:
        yield ExecutionIdentity.FROZEN_R0_V08
    finally:
        reset_execution_identity(token)


def official_v09_active() -> bool:
    return current_execution_identity() is ExecutionIdentity.OFFICIAL_V09


__all__ = [
    "FROZEN_R0_V08_REPLAY_ENV",
    "ExecutionIdentity",
    "bind_execution_identity",
    "current_execution_identity",
    "frozen_r0_v08_execution",
    "official_v09_active",
    "official_v09_execution",
    "reset_execution_identity",
]
