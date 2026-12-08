#!/usr/bin/env python3
"""Run IEC calculator into iec-amended-r2 without touching frozen manifest-listed calculator."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
AMENDED = REPO / "docs/tasks/evidence/iec-amended-r2"
SCRIPTS = Path(__file__).resolve().parent

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import iec_v09_02_bench_calculator as calc  # noqa: E402

calc.OUT = AMENDED


def main() -> None:
    calc.main()


if __name__ == "__main__":
    main()
