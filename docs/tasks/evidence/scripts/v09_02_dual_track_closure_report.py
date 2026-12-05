#!/usr/bin/env python3
"""Legacy entrypoint — delegates to actual evidence gate (no hardcoded metrics)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]


def main() -> int:
    script = REPO / "docs/tasks/evidence/scripts/v09_02_actual_evidence_closure.py"
    proc = subprocess.run([sys.executable, str(script), *sys.argv[1:]], cwd=REPO)
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
