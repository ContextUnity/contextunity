"""Typer app for contextunity-forge operational commands."""

from __future__ import annotations

import typer

from .conversations import register as register_conversations
from .debug_case import register as register_debug_case
from .fault_spool import register as register_fault_spool
from .memory import register as register_memory
from .status import register as register_status
from .traces import register as register_traces

app = typer.Typer(
    name="contextunity-forge",
    help="ContextForge — HTTP server (default) or operational admin commands.",
    no_args_is_help=True,
    add_completion=False,
)

_FORGE_COMMANDS = (
    register_status(app),
    register_traces(app),
    register_debug_case(app),
    register_fault_spool(app),
    register_memory(app),
    register_conversations(app),
)

__all__ = ["app"]
