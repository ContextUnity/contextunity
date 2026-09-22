"""Brain command namespace."""

from __future__ import annotations

import typer

brain_app = typer.Typer(
    name="brain",
    help="Brain command namespace.",
    no_args_is_help=True,
)


__all__ = ("brain_app",)
