"""Explicit command-line writer/checker for Phase 4 fixtures."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

if __package__:
    from . import FIXTURE_DIR
    from .generate_phase4_fixtures import (
        check_phase4_fixture_files,
        write_phase4_fixture_files,
    )
else:
    from generate_phase4_fixtures import (
        FIXTURE_DIR,
        check_phase4_fixture_files,
        write_phase4_fixture_files,
    )


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--write", action="store_true", help="write canonical fixture files")
    action.add_argument("--check", action="store_true", help="check committed fixture bytes")
    parser.add_argument("--output-dir", type=Path, default=FIXTURE_DIR)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the explicit writer or byte-for-byte check command."""
    args = _parse_args(argv)
    if args.write:
        write_phase4_fixture_files(args.output_dir)
        return 0
    stale = check_phase4_fixture_files(args.output_dir)
    if stale:
        print("stale Phase 4 fixture files: " + ", ".join(stale))
        return 1
    return 0
