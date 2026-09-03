"""Dedicated local MCP command handlers."""

from __future__ import annotations

from typing import Annotated

import typer
from rich.console import Console

local_mcp_app = typer.Typer()
console = Console()


@local_mcp_app.command("mcp")
def local_mcp_command(
    http: Annotated[
        bool,
        typer.Option("--http", help="Expose Forge MCP over loopback HTTP instead of stdio."),
    ] = False,
) -> None:
    """Run the dedicated local Brain + Forge MCP runtime."""
    from contextunity.cli.local.runtime_env import resolve_local_mcp_workspace_root

    workspace_root = resolve_local_mcp_workspace_root()
    if http:
        import asyncio

        from contextunity.cli.local import LocalSupervisor
        from contextunity.cli.local.credentials_gate import ensure_local_auth_ready
        from contextunity.cli.local.dev_mode import dev_mode_enabled

        ensure_local_auth_ready()
        supervisor = LocalSupervisor(dev_mode=dev_mode_enabled(), mcp_mode=True, workspace_root=workspace_root)
        try:
            asyncio.run(supervisor.run_mcp_forever())
        except KeyboardInterrupt:
            pass
        return

    from contextunity.cli.local.mcp import run_local_mcp_stdio

    raise typer.Exit(run_local_mcp_stdio())


@local_mcp_app.command("mcp-reset")
def local_mcp_reset_command(
    yes: Annotated[
        bool,
        typer.Option("--yes", "-y", help="Delete the resolved disposable MCP state."),
    ] = False,
) -> None:
    """Dry-run or reset stopped dedicated MCP admission state only."""
    from contextunity.cli.local.mcp_reset import reset_local_mcp_state

    try:
        for line in reset_local_mcp_state(confirmed=yes):
            console.print(line)
    except RuntimeError as error:
        console.print(f"[red]MCP reset refused:[/red] {error}")
        raise typer.Exit(1) from error
