"""CLI entry for official engineering compute (I1)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from hexagent.engineering_compute.input_protocol import DEFAULT_MAX_CANDIDATES
from hexagent.engineering_compute.service import run_official_engineering_compute_from_json
from hexagent.properties.coolprop_provider import CoolPropProvider


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="HXForge official engineering compute (default kernel_v09_fakheri)"
    )
    parser.add_argument("--case-file", type=Path, required=True)
    parser.add_argument("--max-candidates", type=int, default=DEFAULT_MAX_CANDIDATES)
    parser.add_argument(
        "--emit",
        choices=["public", "hash-only"],
        default="public",
        help="public JSON DTO or canonical_result_hash only",
    )
    args = parser.parse_args(argv)
    text = args.case_file.read_text(encoding="utf-8")
    provider = CoolPropProvider()
    response = run_official_engineering_compute_from_json(
        text,
        provider=provider,
        max_candidates=args.max_candidates,
        source_label=str(args.case_file),
    )
    result = response.result
    if args.emit == "hash-only":
        print(result.canonical_result_hash)
        return 0
    print(json.dumps(result.to_public_dict(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
