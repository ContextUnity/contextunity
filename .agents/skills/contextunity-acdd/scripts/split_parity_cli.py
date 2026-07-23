"""Command-line contract for the split parity verifier."""

from __future__ import annotations

import argparse
from pathlib import Path


def parse_arguments(description: str) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--before", required=True, help="Git revision containing the source file")
    parser.add_argument("--source", type=Path, required=True, help="Repository-relative old file")
    parser.add_argument(
        "--target",
        type=Path,
        action="append",
        required=True,
        help="Repository-relative new file or directory; repeat as needed",
    )
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="Git repository root")
    parser.add_argument(
        "--target-revision",
        help=(
            "Read every split target from this git revision instead of the working tree; "
            "use this to prove the split commit independently from later changes"
        ),
    )
    parser.add_argument(
        "--composition-wrapper",
        action="append",
        default=[],
        metavar="FUNCTION",
        help=(
            "Allow only the named top-level composition function body to change while "
            "preserving its callable contract and all nested source evidence; repeat as needed"
        ),
    )
    parser.add_argument(
        "--nested-composition-wrapper",
        action="append",
        default=[],
        metavar="QUALIFIED_FUNCTION",
        help=(
            "Allow one explicitly qualified nested function body to become composition-only "
            "while preserving its callable contract and all evidence outside that seam; "
            "repeat as needed"
        ),
    )
    parser.add_argument(
        "--approved-rewrite",
        action="append",
        default=[],
        metavar="KIND:QUALIFIED_NAME",
        help=(
            "Exempt one exact pre-approved function body or assignment value rewrite. "
            "KIND is 'function' or 'assignment'; names are lexical dotted paths; "
            "repeat as needed"
        ),
    )
    parser.add_argument(
        "--approved-signature",
        action="append",
        default=[],
        metavar="QUALIFIED_FUNCTION",
        help=(
            "Approve parameter annotation/default typing changes for one exact function. "
            "Function kind/name, parameter names/order/kinds, decorators, return annotation, "
            "docstring, and body remain pinned; repeat as needed"
        ),
    )
    parser.add_argument(
        "--approved-rename",
        action="append",
        default=[],
        metavar="assignment:OLD=NEW",
        help=(
            "Approve one exact assignment symbol rename. The old name must exist only "
            "before and the new name only after; repeat as needed"
        ),
    )
    parser.add_argument(
        "--approved-decorator-literal",
        action="append",
        default=[],
        metavar="FUNCTION:OLD=NEW",
        help=("Approve one exact string-literal substitution inside one function's decorators; repeat as needed"),
    )
    return parser.parse_args()
