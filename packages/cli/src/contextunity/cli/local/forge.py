"""ContextForge dashboard subprocess lifecycle."""

from __future__ import annotations

import asyncio
import subprocess
from collections.abc import Awaitable, Callable

from contextunity.cli.local.env import FORGE_PORT, build_service_command
from contextunity.cli.local.forge_credentials import build_forge_env
from rich.console import Console

console = Console()


def start_forge_service(
    *,
    mode: str,
    env_overrides: dict[str, str],
    subprocesses: dict[str, subprocess.Popen[bytes]],
    reader_tasks: dict[str, asyncio.Task[None]],
    stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
) -> None:
    """Spawn the ContextForge HTTP dashboard as a subprocess."""
    command, cwd = build_service_command("forge")
    proc = subprocess.Popen(
        command,
        cwd=cwd,
        env=build_forge_env(mode=mode, env_overrides=env_overrides),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    subprocesses["forge"] = proc
    reader_tasks["forge"] = asyncio.ensure_future(stream_output_fn("forge", proc))
    console.print(f"[green]✓ Local ContextForge HTTP started on port {FORGE_PORT}[/green]")


__all__ = ["start_forge_service"]
