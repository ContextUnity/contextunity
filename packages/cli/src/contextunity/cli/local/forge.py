"""ContextForge dashboard + optional MCP subprocess lifecycle."""

from __future__ import annotations

import asyncio
import os
import subprocess
from collections.abc import Awaitable, Callable

from contextunity.cli.local.env import (
    FORGE_JOBS_WORKER_COMMAND,
    FORGE_JOBS_WORKER_NAME,
    FORGE_PORT,
    build_service_command,
)
from contextunity.core.exceptions import ConfigurationError
from rich.console import Console

console = Console()

# Deprecated source-compatibility aliases; values identify the generic worker.
FORGE_DOCS_WORKER_NAME = FORGE_JOBS_WORKER_NAME
FORGE_DOCS_WORKER_COMMAND = FORGE_JOBS_WORKER_COMMAND


def require_forge_operator_bearer(env: dict[str, str], *, purpose: str) -> None:
    """Fail before spawning a Forge process that must authenticate to Brain."""
    if any(env.get(key, "").strip() for key in ("CU_FORGE_BOOTSTRAP_BEARER", "CU_FORGE_MCP_BEARER")):
        return
    raise ConfigurationError(
        f"{purpose} requires local operator credentials; run `contextunity local auth login` first"
    )


def build_forge_subprocess_env(
    *,
    mode: str = "subprocess",
    env_overrides: dict[str, str] | None = None,
) -> dict[str, str]:
    """Public env builder for Forge HTTP + MCP subprocesses (incl. hot-reload restarts)."""
    from contextunity.cli.local.runtime_env import build_runtime_env_overrides

    return _build_forge_env(
        mode=mode,
        env_overrides=env_overrides or build_runtime_env_overrides(),
    )


def _build_forge_env(*, mode: str, env_overrides: dict[str, str]) -> dict[str, str]:
    """Shared env for Forge HTTP and MCP subprocesses."""
    env = os.environ.copy()
    env.update(env_overrides)

    from contextunity.core.operator_credentials import load_profile_token

    bearer = (load_profile_token() or "").strip()
    if bearer:
        env["CU_FORGE_BOOTSTRAP_BEARER"] = bearer
        env["CU_FORGE_MCP_BEARER"] = bearer

    from contextunity.cli.config import get_cli_config

    cli_config = get_cli_config()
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
    enabled_override: bool | None = None,
    start_worker: bool = True,
) -> None:
    """Spawn Forge MCP on loopback when config or the CLI runtime override enables it."""
    from contextunity.cli.config import get_cli_config

    cli_config = get_cli_config()
    enabled = cli_config.forge.mcp_enabled if enabled_override is None else enabled_override
    if not enabled:
        return

    env = _build_forge_env(mode=mode, env_overrides=env_overrides)
    require_forge_operator_bearer(env, purpose="Forge MCP")
    # The CLI owns the already-created local credential and starts MCP only on
    # loopback. Clients need no second bearer exchange; Forge still forwards
    # the CLI bearer to Brain and never mints one itself.
    env["FORGE_MCP_INSECURE"] = "1"

    if start_worker:
        start_forge_jobs_worker_service(
            mode="subprocess",
            env_overrides=env_overrides,
            subprocesses=subprocesses,
            reader_tasks=reader_tasks,
            stream_output_fn=stream_output_fn,
        )
    console.print(f"[cyan]Starting ContextForge MCP (HTTP) on 127.0.0.1:{cli_config.forge.mcp_port}...[/cyan]")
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


def start_forge_jobs_worker_service(
    *,
    mode: str,
    env_overrides: dict[str, str],
    subprocesses: dict[str, subprocess.Popen[bytes]],
    reader_tasks: dict[str, asyncio.Task[None]],
    stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
) -> None:
    """Spawn the queue consumer owned by this local MCP supervisor."""
    env = _build_forge_env(mode=mode, env_overrides=env_overrides)
    require_forge_operator_bearer(env, purpose="Forge jobs worker")
    console.print("[cyan]Starting ContextForge maintenance jobs worker...[/cyan]")
    _spawn_forge_subprocess(
        name=FORGE_JOBS_WORKER_NAME,
        cmd=list(FORGE_JOBS_WORKER_COMMAND),
        cwd=None,
        env=env,
        subprocesses=subprocesses,
        reader_tasks=reader_tasks,
        stream_output_fn=stream_output_fn,
    )
    console.print("[green]✓ ContextForge maintenance jobs worker started[/green]")


# Deprecated source-compatibility alias for older launcher callers.
start_forge_docs_worker_service = start_forge_jobs_worker_service
