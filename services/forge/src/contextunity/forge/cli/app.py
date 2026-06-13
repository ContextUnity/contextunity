"""Typer app for contextunity-forge operational commands."""

from __future__ import annotations

import typer

from . import events, memory, status, traces

app = typer.Typer(
    name="contextunity-forge",
    help="ContextForge — HTTP server (default) or operational admin commands.",
    no_args_is_help=True,
    add_completion=False,
)

_FORGE_COMMANDS = (
    status.register(app),
    traces.register(app),
    memory.register(app),
    events.register(app),
)

__all__ = ["app"]
