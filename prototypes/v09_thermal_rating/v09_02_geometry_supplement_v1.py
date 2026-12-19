"""Load V09-02 independent IEC geometry supplements (design-time artifacts)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
_SUPPLEMENT_SUFFIX = "-independent-geometry-supplement-r1.json"


def supplement_path(iec_id: str) -> Path:
    return _REPO / "docs/tasks/evidence/iec" / f"{iec_id}{_SUPPLEMENT_SUFFIX}"


def load_geometry_supplement(iec_id: str) -> dict[str, Any]:
    path = supplement_path(iec_id)
    if not path.is_file():
        raise FileNotFoundError(path)
    return json.loads(path.read_text(encoding="utf-8"))


__all__ = ("load_geometry_supplement", "supplement_path")
