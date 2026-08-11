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
from contextunity.cli.local.mcp_brain_runtime import BrainLease, acquire_brain_lease, runtime_state_path
from contextunity.cli.local.runtime_env import build_mcp_runtime_env_overrides
from contextunity.forge.mcp.write_contract import (
    LOCAL_MCP_LEASE_ID_ENV,
    LOCAL_MCP_RUNTIME_STATE_ENV,
    LOCAL_MCP_WRITE_ENABLED_ENV,
    LocalMcpWriteContractContext,
)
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

    def start_forge_mcp(
        self,
        mode: str,
        *,
        write_contract_context: LocalMcpWriteContractContext,
        write_enabled: bool,
    ) -> None: ...

    def ensure_mcp_brain(self) -> Awaitable[bool]: ...

    def shutdown(self) -> Awaitable[None]: ...


def start_forge_mcp(
    owner: McpRuntimeOwner,
    mode: str,
    *,
    write_contract_context: LocalMcpWriteContractContext | None = None,
    write_enabled: bool = True,
) -> None:
    """Start Forge MCP with the local lease authority inherited by its children."""
    if not is_forge_available():
        raise RuntimeError("contextunity-forge is required for local MCP mode")
    env_overrides = build_mcp_runtime_env_overrides()
    if write_contract_context is not None:
        env_overrides.update(
            {
                LOCAL_MCP_RUNTIME_STATE_ENV: str(write_contract_context.runtime_state_path),
                LOCAL_MCP_LEASE_ID_ENV: write_contract_context.lease_id,
                LOCAL_MCP_WRITE_ENABLED_ENV: "1" if write_enabled else "0",
            }
        )
    start_forge_mcp_service(
        mode=mode,
        env_overrides=env_overrides,
        subprocesses=owner.subprocesses,
        reader_tasks=owner.reader_tasks,
        stream_output_fn=owner.stream_output,
        start_worker=write_enabled,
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
        except asyncio.CancelledError as cancellation:
            interruptions: list[BaseException] = [cancellation]
            while not future.done():
                try:
                    await asyncio.shield(future)
                except asyncio.CancelledError as error:
                    interruptions.append(error)
                except BaseException:
                    break
            try:
                lease = future.result()
            except BaseException as error:
                raise BaseExceptionGroup(
                    "Local MCP Brain acquisition was cancelled and failed",
                    [*interruptions, error],
                )
            release = asyncio.get_running_loop().run_in_executor(executor, lease.release)
            while not release.done():
                try:
                    await asyncio.shield(release)
                except asyncio.CancelledError as error:
                    interruptions.append(error)
                except BaseException:
                    break
            try:
                release.result()
            except BaseException as error:
                interruptions.append(error)
            if len(interruptions) == 1:
                raise cancellation
            raise BaseExceptionGroup(
                "Local MCP Brain acquisition cancellation cleanup failed",
                interruptions,
            )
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
    try:
        done, _pending = await asyncio.wait(
            {embedding_task, ready_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        if embedding_task in done:
            await embedding_task
            raise RuntimeError("Local MCP document embedding consumer stopped during startup")
    finally:
        if not ready_task.done():
            ready_task.cancel()
        await asyncio.gather(ready_task, return_exceptions=True)


async def _wait_for_shutdown(owner: McpRuntimeOwner) -> None:
    await owner.shutdown_event.wait()


async def _wait_for_owned_process_exit(
    processes: dict[str, subprocess.Popen[bytes]],
) -> None:
    """Fail the MCP lifecycle when any owned child process exits."""
    while True:
        for name, proc in tuple(processes.items()):
            if proc.poll() is not None:
                raise RuntimeError(f"Local MCP child process exited unexpectedly: {name}")
        await asyncio.sleep(0.1)


async def _wait_for_brain_exit(lease: BrainLease) -> None:
    """Fail the MCP lifecycle when its leased Brain becomes unavailable."""
    while await asyncio.to_thread(lease.runtime_alive):
        await asyncio.sleep(0.1)
    raise RuntimeError("Local MCP Brain process exited unexpectedly")


async def _wait_for_shutdown_or_embedding_failure(
    owner: McpRuntimeOwner,
    embedding_task: asyncio.Task[None] | None,
) -> None:
    shutdown_task = asyncio.create_task(_wait_for_shutdown(owner))
    owned_processes = {
        name: proc
        for name, proc in getattr(owner, "subprocesses", {}).items()
        if name in {"forge-mcp", "forge-jobs-worker"}
    }
    process_task = (
        asyncio.create_task(_wait_for_owned_process_exit(owned_processes))
        if owned_processes
        else None
    )
    brain_lease = getattr(owner, "mcp_brain_lease", None)
    runtime_alive = getattr(brain_lease, "runtime_alive", None)
    brain_task = (
        asyncio.create_task(_wait_for_brain_exit(brain_lease))
        if brain_lease is not None and callable(runtime_alive)
        else None
    )
    tasks = {shutdown_task}
    if process_task is not None:
        tasks.add(process_task)
    if brain_task is not None:
        tasks.add(brain_task)
    if embedding_task is not None:
        tasks.add(embedding_task)
    done: set[asyncio.Task[None]] = set()
    try:
        done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        await asyncio.sleep(0)
        done.update(task for task in tasks if task.done())
        if shutdown_task in done:
            if process_task is not None and process_task not in done:
                for name, proc in owned_processes.items():
                    if proc.poll() is not None:
                        boundary_task = asyncio.create_task(
                            _raise_runtime_error(
                                f"Local MCP child process exited unexpectedly: {name}"
                            )
                        )
                        tasks.add(boundary_task)
                        done.add(boundary_task)
                        break
            if brain_task is not None and brain_task not in done and callable(runtime_alive):
                if not await asyncio.to_thread(runtime_alive):
                    boundary_task = asyncio.create_task(
                        _raise_runtime_error("Local MCP Brain process exited unexpectedly")
                    )
                    tasks.add(boundary_task)
                    done.add(boundary_task)
    finally:
        pending = tasks - done
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    errors: list[BaseException] = []
    done_tasks = tuple(done)
    outcomes = await asyncio.gather(*done_tasks, return_exceptions=True)
    for task, outcome in zip(done_tasks, outcomes, strict=True):
        if isinstance(outcome, BaseException):
            errors.append(outcome)
        elif task is embedding_task:
            errors.append(RuntimeError("Local MCP document embedding consumer stopped unexpectedly"))
        elif task is not shutdown_task:
            errors.append(RuntimeError("Local MCP mandatory lifecycle observer stopped unexpectedly"))
    if len(errors) == 1:
        raise errors[0]
    if errors:
        raise BaseExceptionGroup("Local MCP shutdown and runtime failure occurred concurrently", errors)


async def _raise_runtime_error(message: str) -> None:
    raise RuntimeError(message)


async def _cleanup_mcp_lifecycle(
    owner: McpRuntimeOwner,
    embedding_task: asyncio.Task[None] | None,
    *,
    embedding_result_observed: bool = False,
) -> list[BaseException]:
    errors: list[BaseException] = []
    if embedding_task is not None:
        if not embedding_task.done():
            embedding_task.cancel()
        embedding_results = await asyncio.gather(embedding_task, return_exceptions=True)
        if not embedding_result_observed:
            errors.extend(
                result
                for result in embedding_results
                if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError)
            )
    try:
        await owner.shutdown()
    except BaseException as error:
        errors.append(error)

    brain_lease = getattr(owner, "mcp_brain_lease", None)
    surviving_writers: list[str] = []
    for name, proc in tuple(getattr(owner, "subprocesses", {}).items()):
        if name not in {"forge-mcp", "forge-jobs-worker"}:
            continue
        try:
            if proc.poll() is None:
                surviving_writers.append(name)
        except BaseException as error:
            errors.append(error)
            surviving_writers.append(name)
    if brain_lease is not None and not surviving_writers:
        try:
            await asyncio.to_thread(brain_lease.release)
        except BaseException as error:
            errors.append(error)
        else:
            owner.mcp_brain_lease = None
    elif brain_lease is not None:
        errors.append(
            RuntimeError(
                "Local MCP Brain lease retained while background writers remain active: "
                + ", ".join(surviving_writers)
            )
        )
    return errors


async def run_mcp_lifecycle(owner: McpRuntimeOwner) -> None:
    """Run one lease-authorized local MCP reader/writer lifecycle."""
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local.doc_embeddings import run_doc_embedding_loop
    from contextunity.cli.local.runtime_env import local_mcp_brain_url

    loop = asyncio.get_running_loop()
    installed_signals: list[signal.Signals] = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, owner.shutdown_event.set)
        installed_signals.append(sig)

    embedding_task: asyncio.Task[None] | None = None
    embedding_result_observed = False
    failure: BaseException | None = None
    try:
        await owner.ensure_mcp_brain()
        brain_lease = owner.mcp_brain_lease
        if brain_lease is None or not brain_lease.lease_id:
            raise RuntimeError("Local MCP Brain lease is unavailable")
        config = get_cli_config()
        write_enabled = brain_lease.write_enabled
        write_contract_context = LocalMcpWriteContractContext(
            runtime_state_path=runtime_state_path(
                local_mcp_brain_url(),
                runtime_dir=config.forge.mcp_brain_runtime_dir,
            ),
            lease_id=brain_lease.lease_id,
        )
        if config.forge.mcp_doc_embeddings_enabled and write_enabled:
            ready = asyncio.Event()
            embedding_task = asyncio.create_task(
                run_doc_embedding_loop(
                    brain_url=local_mcp_brain_url(),
                    on_ready=ready.set,
                    write_contract_context=write_contract_context,
                )
            )
            try:
                await _wait_for_embedding_readiness(embedding_task, ready)
            except BaseException:
                embedding_result_observed = embedding_task.done()
                raise

        owner.start_forge_mcp(
            mode="subprocess" if owner.dev_mode else "embedded",
            write_contract_context=write_contract_context,
            write_enabled=write_enabled,
        )
        console.print("[bold green]ContextUnity Brain + Forge MCP is running.[/bold green]")
        try:
            await _wait_for_shutdown_or_embedding_failure(owner, embedding_task)
        finally:
            embedding_result_observed = embedding_task is not None and embedding_task.done()
    except BaseException as error:
        failure = error
    cleanup_errors = await _cleanup_mcp_lifecycle(
        owner,
        embedding_task,
        embedding_result_observed=embedding_result_observed,
    )
    for sig in installed_signals:
        loop.remove_signal_handler(sig)
    failures = ([failure] if failure is not None else []) + cleanup_errors
    if len(failures) == 1:
        raise failures[0]
    if failures:
        raise BaseExceptionGroup("Local MCP lifecycle and cleanup failed", failures)


__all__ = [
    "ensure_mcp_brain",
    "run_mcp_lifecycle",
    "start_forge_mcp",
]
