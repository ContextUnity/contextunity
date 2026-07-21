"""Typer app for contextunity-forge operational commands."""

from __future__ import annotations

import typer

from . import conversations, debug_case, docs, fault_spool, jobs, memory, status, traces

app = typer.Typer(
    name="contextunity-forge",
    help="ContextForge — HTTP server (default) or operational admin commands.",
    no_args_is_help=True,
    add_completion=False,
)

_FORGE_COMMANDS = (
    status.register(app),
    traces.register(app),
    debug_case.register(app),
    fault_spool.register(app),
    memory.register(app),
    conversations.register(app),
    jobs.register(app),
    docs.register(app),
)

__all__ = ["app"]
