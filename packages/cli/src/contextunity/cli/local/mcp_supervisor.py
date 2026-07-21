"""Lifecycle helpers for the dedicated local Forge MCP runtime."""

from __future__ import annotations

import asyncio
import signal
import subprocess
from collections.abc import Awaitable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Protocol

from contextunity.cli.local.env import (
    is_forge_available,
    redact_endpoint_for_display,
)
from contextunity.cli.local.forge import start_forge_mcp_service
from contextunity.cli.local.mcp_brain_runtime import BrainLease, acquire_brain_lease
from contextunity.cli.local.runtime_env import build_runtime_env_overrides
from rich.console import Console

console = Console()


class McpRuntimeOwner(Protocol):
    """Supervisor surface required by the MCP-only lifecycle."""

    dev_mode: bool
    subprocesses: dict[str, subprocess.Popen[bytes]]
    reader_tasks: dict[str, asyncio.Task[None]]
    shutdown_event: asyncio.Event
    mcp_brain_lease: BrainLease | None

    def start_service_subprocess(
        self,
        name: str,
        cmd: list[str],
        cwd: str | None = None,
    ) -> subprocess.Popen[bytes]: ...

    def stream_output(
        self,
        name: str,
        proc: subprocess.Popen[bytes],
    ) -> Awaitable[None]: ...

    def start_forge_mcp(self, mode: str) -> None: ...

    def ensure_mcp_brain(self) -> Awaitable[bool]: ...

    def shutdown(self) -> Awaitable[None]: ...


def start_forge_mcp(owner: McpRuntimeOwner, mode: str) -> None:
    """Start only Forge MCP for the dedicated local MCP mode."""
    if not is_forge_available():
        raise RuntimeError("contextunity-forge is required for local MCP mode")
    start_forge_mcp_service(
        mode=mode,
        env_overrides=build_runtime_env_overrides(),
        subprocesses=owner.subprocesses,
        reader_tasks=owner.reader_tasks,
        stream_output_fn=owner.stream_output,
        enabled_override=True,
    )


async def ensure_mcp_brain(owner: McpRuntimeOwner) -> bool:
    """Acquire one borrower lease for the shared local MCP Brain."""
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local.runtime_env import local_mcp_brain_url

    endpoint = local_mcp_brain_url()
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="contextunity-mcp-brain")
    future = asyncio.get_running_loop().run_in_executor(
        executor,
        partial(
            acquire_brain_lease,
            endpoint,
            runtime_dir=get_cli_config().forge.mcp_brain_runtime_dir,
        ),
    )
    try:
        try:
            lease = await asyncio.shield(future)
        except asyncio.CancelledError:
            lease = await future
            release = asyncio.get_running_loop().run_in_executor(executor, lease.release)
            await asyncio.shield(release)
            raise
    finally:
        executor.shutdown(wait=False)
    owner.mcp_brain_lease = lease
    if not lease.started:
        console.print(f"[dim]Reusing Brain at {redact_endpoint_for_display(endpoint)}[/dim]")
        return False
    console.print("[green]✓ Local Brain started for Forge MCP[/green]")
    return True


async def _wait_for_embedding_readiness(
    embedding_task: asyncio.Task[None],
    ready: asyncio.Event,
) -> None:
    ready_task = asyncio.create_task(ready.wait())
    done, _pending = await asyncio.wait(
        {embedding_task, ready_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
    if embedding_task in done:
        await embedding_task
        raise RuntimeError("Local MCP document embedding consumer stopped during startup")
    ready_task.cancel()
    try:
        await ready_task
    except asyncio.CancelledError:
        pass


async def _wait_for_shutdown_or_embedding_failure(
    owner: McpRuntimeOwner,
    embedding_task: asyncio.Task[None] | None,
) -> None:
    if embedding_task is None:
        await owner.shutdown_event.wait()
        return

    shutdown_task = asyncio.create_task(owner.shutdown_event.wait())
    done, _pending = await asyncio.wait(
        {embedding_task, shutdown_task},
        return_when=asyncio.FIRST_COMPLETED,
    )
    if embedding_task in done:
        shutdown_task.cancel()
        await embedding_task
        raise RuntimeError("Local MCP document embedding consumer stopped unexpectedly")
    shutdown_task.cancel()
    try:
        await shutdown_task
    except asyncio.CancelledError:
        pass


async def run_mcp_lifecycle(owner: McpRuntimeOwner) -> None:
    """Run Brain, the gated document consumer, and Forge MCP as one failure domain."""
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local.doc_embeddings import run_doc_embedding_loop
    from contextunity.cli.local.runtime_env import local_mcp_brain_url

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, owner.shutdown_event.set)

    embedding_task: asyncio.Task[None] | None = None
    try:
        await owner.ensure_mcp_brain()
        if get_cli_config().forge.mcp_doc_embeddings_enabled:
            ready = asyncio.Event()
            embedding_task = asyncio.create_task(
                run_doc_embedding_loop(
                    brain_url=local_mcp_brain_url(),
                    on_ready=ready.set,
                )
            )
            await _wait_for_embedding_readiness(embedding_task, ready)

        owner.start_forge_mcp(mode="subprocess" if owner.dev_mode else "embedded")
        console.print("[bold green]ContextUnity Brain + Forge MCP is running.[/bold green]")
        await _wait_for_shutdown_or_embedding_failure(owner, embedding_task)
    finally:
        if embedding_task is not None:
            if not embedding_task.done():
                embedding_task.cancel()
            await asyncio.gather(embedding_task, return_exceptions=True)
        brain_lease = getattr(owner, "mcp_brain_lease", None)
        if brain_lease is not None:
            await asyncio.to_thread(brain_lease.release)
            owner.mcp_brain_lease = None
        await owner.shutdown()


__all__ = [
    "ensure_mcp_brain",
    "run_mcp_lifecycle",
    "start_forge_mcp",
]
