"""Historical CLI tests must inherit the frozen R0-V08 identity."""

from __future__ import annotations

import os
import subprocess
import sys

from hexagent.execution_identity import FROZEN_R0_V08_REPLAY_ENV


def test_r0_frozen_identity_env_reaches_subprocess() -> None:
    assert os.environ.get(FROZEN_R0_V08_REPLAY_ENV) == "1"
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import os; "
                "from hexagent.execution_identity import current_execution_identity; "
                "print(os.environ.get('V09_R0_V08_REPLAY_ACTIVE', '')); "
                "print(current_execution_identity().value)"
            ),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    env_value, identity = proc.stdout.splitlines()
    assert env_value == "1"
    assert identity == "FROZEN_R0_V08"
