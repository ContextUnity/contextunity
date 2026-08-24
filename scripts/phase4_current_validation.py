#!/usr/bin/env python3
"""Capture the current CP-4 validation bundle without reviving legacy owners."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT / "docs/audit/phase4-current-validation.json"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--seed", type=int, default=44)
    parser.add_argument("--warmup", type=int, default=50)
    parser.add_argument("--samples", type=int, default=500)
    args = parser.parse_args()
    if args.warmup < 1 or args.samples < 2:
        parser.error("require --warmup >= 1 and --samples >= 2")
    return args


def main() -> None:
    args = _parse_args()
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from scripts.phase4_validation_capture import capture

    output = args.output if args.output.is_absolute() else ROOT / args.output
    payload = asyncio.run(capture(seed=args.seed, warmup=args.warmup, samples=args.samples))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(output if args.output.is_absolute() else output.relative_to(ROOT))


if __name__ == "__main__":
    main()
