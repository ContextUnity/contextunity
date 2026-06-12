"""ContextForge dashboard + optional MCP subprocess lifecycle."""

from __future__ import annotations

import asyncio
import os
import subprocess
from collections.abc import Awaitable, Callable

from contextunity.cli.local.env import FORGE_PORT, build_service_command
from rich.console import Console

console = Console()


def _build_forge_env(*, mode: str, env_overrides: dict[str, str]) -> dict[str, str]:
    """Shared env for Forge HTTP and MCP subprocesses."""
    env = os.environ.copy()
    env.update(env_overrides)

    from contextunity.cli.config import get_cli_config

    cli_config = get_cli_config()
    project_secret = cli_config.security.project_secret.strip()
    if project_secret:
        env["CU_PROJECT_SECRET"] = project_secret
        try:
            from contextunity.forge.auth.hmac_identity import (
                mint_dashboard_hmac_bearer_for_project,
            )
            from contextunity.forge.config import FORGE_PROJECT_ID

            bearer = mint_dashboard_hmac_bearer_for_project(
                FORGE_PROJECT_ID,
                project_secret,
            )
            env["CU_FORGE_BOOTSTRAP_BEARER"] = bearer
            env["CU_FORGE_MCP_BEARER"] = bearer
        except Exception as exc:
            console.print(
                f"[yellow]Forge bootstrap token not minted ({exc}); "
                "set CU_PROJECT_SECRET or use /login/[/yellow]"
            )

    env["CU_EMBEDDED"] = "0" if mode == "subprocess" else "1"
    env["MCP_PORT"] = str(cli_config.forge.mcp_port)
    return env


def _spawn_forge_subprocess(
    *,
    name: str,
    cmd: list[str],
    cwd: str | None,
    env: dict[str, str],
    subprocesses: dict[str, subprocess.Popen[bytes]],
    reader_tasks: dict[str, asyncio.Task[None]],
    stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
) -> None:
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    subprocesses[name] = proc
    reader_tasks[name] = asyncio.ensure_future(stream_output_fn(name, proc))


def start_forge_service(
    *,
    mode: str,
    env_overrides: dict[str, str],
    subprocesses: dict[str, subprocess.Popen[bytes]],
    reader_tasks: dict[str, asyncio.Task[None]],
    stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
) -> None:
    """Spawn the ContextForge HTTP dashboard (uvicorn) as a subprocess."""
    env = _build_forge_env(mode=mode, env_overrides=env_overrides)
    console.print("[cyan]Starting local ContextForge dashboard...[/cyan]")
    cmd, cwd = build_service_command("forge")
    _spawn_forge_subprocess(
        name="forge",
        cmd=cmd,
        cwd=cwd,
        env=env,
        subprocesses=subprocesses,
        reader_tasks=reader_tasks,
        stream_output_fn=stream_output_fn,
    )
    console.print(f"[green]✓ Local ContextForge HTTP started on port {FORGE_PORT}[/green]")


def start_forge_mcp_service(
    *,
    mode: str,
    env_overrides: dict[str, str],
    subprocesses: dict[str, subprocess.Popen[bytes]],
    reader_tasks: dict[str, asyncio.Task[None]],
    stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
) -> None:
    """Spawn Forge MCP (HTTP on loopback) when ``forge.mcp_enabled`` is true."""
    from contextunity.cli.config import get_cli_config

    cli_config = get_cli_config()
    if not cli_config.forge.mcp_enabled:
        return

    env = _build_forge_env(mode=mode, env_overrides=env_overrides)
    if not env.get("CU_FORGE_MCP_BEARER", "").strip():
        console.print(
            "[yellow]Forge MCP skipped: set CU_PROJECT_SECRET so CLI can mint CU_FORGE_MCP_BEARER[/yellow]"
        )
        return

    console.print(
        f"[cyan]Starting ContextForge MCP (HTTP) on 127.0.0.1:{cli_config.forge.mcp_port}...[/cyan]"
    )
    cmd, cwd = build_service_command("forge-mcp")
    _spawn_forge_subprocess(
        name="forge-mcp",
        cmd=cmd,
        cwd=cwd,
        env=env,
        subprocesses=subprocesses,
        reader_tasks=reader_tasks,
        stream_output_fn=stream_output_fn,
    )
    console.print(f"[green]✓ ContextForge MCP started on port {cli_config.forge.mcp_port}[/green]")
