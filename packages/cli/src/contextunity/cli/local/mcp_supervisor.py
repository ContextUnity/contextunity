"""Lifecycle helpers for the dedicated local Forge MCP runtime."""

from __future__ import annotations

import asyncio
import signal
import subprocess
from collections.abc import Awaitable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import Protocol

from contextunity.cli.local.env import (
    build_service_command,
    is_forge_available,
    redact_endpoint_for_display,
)
from contextunity.cli.local.forge import (
    build_stdio_mcp_read_env,
    credential_restart_delay,
    mint_local_forge_docs_read_bearer,
    mint_local_forge_docs_service_bearer,
    start_forge_jobs_worker_service,
)
from contextunity.cli.local.mcp_brain_runtime import (
    BrainLease,
    acquire_brain_lease,
    local_mcp_platform_secret,
    runtime_state_path,
)
from contextunity.cli.local.runtime_env import build_mcp_runtime_env_overrides
from contextunity.forge.mcp.write_contract import (
    LOCAL_MCP_EXPECTED_ENDPOINT_ENV,
    LOCAL_MCP_LEASE_ID_ENV,
    LOCAL_MCP_RUNTIME_DIR_ENV,
    LOCAL_MCP_RUNTIME_STATE_ENV,
    LOCAL_MCP_WORKER_CONTRACT_ENV,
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

    @property
    def workspace_root(self) -> Path: ...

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
    ) -> str: ...

    def ensure_mcp_brain(self) -> Awaitable[bool]: ...

    def shutdown(self) -> Awaitable[None]: ...


def start_forge_mcp(
    owner: McpRuntimeOwner,
    mode: str,
    *,
    write_contract_context: LocalMcpWriteContractContext,
    write_enabled: bool,
) -> str:
    """Start isolated Forge MCP and return its bounded reader bearer."""
    if not is_forge_available():
        raise RuntimeError("contextunity-forge is required for local MCP mode")
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local.mcp_brain_runtime import runtime_operational_env
    from contextunity.cli.local.runtime_env import local_mcp_brain_url

    config = get_cli_config()
    endpoint = local_mcp_brain_url()
    runtime_secret = local_mcp_platform_secret(
        endpoint,
        runtime_dir=config.forge.mcp_brain_runtime_dir,
    )
    docs_read_bearer = mint_local_forge_docs_read_bearer(platform_secret=runtime_secret)
    reader_env = build_stdio_mcp_read_env(build_mcp_runtime_env_overrides(workspace_root=owner.workspace_root))
    reader_env.update(runtime_operational_env(endpoint, runtime_dir=config.forge.mcp_brain_runtime_dir))
    write_contract_env = {
        LOCAL_MCP_RUNTIME_STATE_ENV: str(write_contract_context.runtime_state_path),
        LOCAL_MCP_RUNTIME_DIR_ENV: str(write_contract_context.runtime_dir),
        LOCAL_MCP_LEASE_ID_ENV: write_contract_context.lease_id,
        LOCAL_MCP_EXPECTED_ENDPOINT_ENV: write_contract_context.expected_endpoint,
        LOCAL_MCP_WRITE_ENABLED_ENV: "1" if write_enabled else "0",
    }
    reader_env.update(write_contract_env)
    if write_enabled:
        brain_lease = owner.mcp_brain_lease
        worker_contract = getattr(brain_lease, "worker_contract", "")
        if not isinstance(worker_contract, str) or not worker_contract.startswith("sha256:"):
            raise RuntimeError("Local MCP Forge worker contract is unavailable")
        worker_bearer = mint_local_forge_docs_service_bearer(platform_secret=runtime_secret)
        worker_env = build_mcp_runtime_env_overrides(workspace_root=owner.workspace_root)
        worker_env.update(runtime_operational_env(endpoint, runtime_dir=config.forge.mcp_brain_runtime_dir))
        worker_env.update(write_contract_env)
        worker_env.update(
            {
                "CU_BRAIN_GRPC_URL": endpoint,
                LOCAL_MCP_WORKER_CONTRACT_ENV: worker_contract,
            }
        )
        start_forge_jobs_worker_service(
            mode="subprocess",
            env_overrides=worker_env,
            subprocesses=owner.subprocesses,
            reader_tasks=owner.reader_tasks,
            stream_output_fn=owner.stream_output,
            isolated_local_mcp=True,
            service_bearer=worker_bearer,
            workspace_root=owner.workspace_root,
        )
    reader_env["FORGE_DOCS_READ_BEARER"] = docs_read_bearer
    reader_env["CU_FORGE_MCP_BEARER"] = docs_read_bearer
    command, _ = build_service_command("forge-mcp")
    forge_mcp = subprocess.Popen(
        command,
        cwd=str(owner.workspace_root),
        env=reader_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    owner.subprocesses["forge-mcp"] = forge_mcp
    owner.reader_tasks["forge-mcp"] = asyncio.ensure_future(owner.stream_output("forge-mcp", forge_mcp))
    return docs_read_bearer


async def ensure_mcp_brain(owner: McpRuntimeOwner) -> bool:
    """Acquire one borrower lease with the secret confined to Brain env."""
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local.runtime_env import local_mcp_brain_url

    config = get_cli_config()
    endpoint = local_mcp_brain_url()
    runtime_dir = config.forge.mcp_brain_runtime_dir
    runtime_secret = local_mcp_platform_secret(endpoint, runtime_dir=runtime_dir)
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="contextunity-mcp-brain")
    future = asyncio.get_running_loop().run_in_executor(
        executor,
        partial(
            acquire_brain_lease,
            endpoint,
            runtime_dir=runtime_dir,
            workspace_root=owner.workspace_root,
            brain_env_overrides={
                "CU_PLATFORM_SECRET": runtime_secret,
                "CU_BRAIN_READ_BULKHEAD_DEADLINE_MS": str(config.forge.mcp_brain_read_deadline_ms),
            },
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


async def _wait_for_owned_process_exit(
    processes: dict[str, subprocess.Popen[bytes]],
) -> None:
    """Fail the MCP lifecycle when an owned Forge child exits."""
    while True:
        for name, proc in tuple(processes.items()):
            if proc.poll() is not None:
                raise RuntimeError(f"Local MCP child process exited unexpectedly: {name}")
        await asyncio.sleep(0.1)


async def _wait_for_brain_exit(lease: BrainLease) -> None:
    """Fail when the leased Brain or its source contract becomes unavailable."""
    while await asyncio.to_thread(lease.runtime_alive):
        await asyncio.sleep(0.1)
    raise RuntimeError("Local MCP managed runtime exited or its source contract changed")


async def _raise_runtime_error(message: str) -> None:
    raise RuntimeError(message)


async def _wait_for_shutdown_or_runtime_failure(owner: McpRuntimeOwner) -> None:
    """Wait for shutdown, a Forge child exit, or the leased Brain to die."""
    shutdown_task = asyncio.create_task(owner.shutdown_event.wait())
    owned_processes = {
        name: proc
        for name, proc in getattr(owner, "subprocesses", {}).items()
        if name in {"forge-mcp", "forge-jobs-worker"}
    }
    process_task = asyncio.create_task(_wait_for_owned_process_exit(owned_processes)) if owned_processes else None
    brain_lease = getattr(owner, "mcp_brain_lease", None)
    runtime_alive = getattr(brain_lease, "runtime_alive", None)
    brain_task = (
        asyncio.create_task(_wait_for_brain_exit(brain_lease))
        if brain_lease is not None and callable(runtime_alive)
        else None
    )
    tasks: set[asyncio.Task[object]] = {shutdown_task}
    if process_task is not None:
        tasks.add(process_task)
    if brain_task is not None:
        tasks.add(brain_task)
    done: set[asyncio.Task[object]] = set()
    try:
        done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        await asyncio.sleep(0)
        done.update(task for task in tasks if task.done())
        if shutdown_task in done:
            for name, proc in owned_processes.items():
                if proc.poll() is not None:
                    done.add(
                        asyncio.create_task(
                            _raise_runtime_error(f"Local MCP child process exited unexpectedly: {name}")
                        )
                    )
                    break
            if brain_task is not None and brain_task not in done and callable(runtime_alive):
                if not await asyncio.to_thread(runtime_alive):
                    done.add(asyncio.create_task(_raise_runtime_error("Local MCP Brain process exited unexpectedly")))
    finally:
        pending = tasks - done
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    errors: list[BaseException] = []
    outcomes = await asyncio.gather(*done, return_exceptions=True)
    for task, outcome in zip(done, outcomes, strict=True):
        if isinstance(outcome, BaseException):
            errors.append(outcome)
        elif task is not shutdown_task:
            errors.append(RuntimeError("Local MCP mandatory lifecycle observer stopped unexpectedly"))
    if len(errors) == 1:
        raise errors[0]
    if errors:
        raise BaseExceptionGroup("Local MCP shutdown and runtime failure occurred concurrently", errors)


async def _cleanup_mcp_lifecycle(owner: McpRuntimeOwner) -> list[BaseException]:
    """Stop children before releasing the lease they require for document writes."""
    errors: list[BaseException] = []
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
                "Local MCP Brain lease retained while background writers remain active: " + ", ".join(surviving_writers)
            )
        )
    return errors


async def run_mcp_lifecycle(owner: McpRuntimeOwner) -> None:
    """Run one lease-authorized lifecycle until shutdown or bearer rotation."""
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local.runtime_env import local_mcp_brain_url

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, owner.shutdown_event.set)

    expiry_task: asyncio.Task[None] | None = None
    runtime_task: asyncio.Task[None] | None = None
    failure: BaseException | None = None
    try:
        await owner.ensure_mcp_brain()
        brain_lease = owner.mcp_brain_lease
        if brain_lease is None or not brain_lease.lease_id:
            raise RuntimeError("Local MCP Brain lease is unavailable")
        if not brain_lease.write_enabled:
            raise RuntimeError("Local MCP write contract is incompatible with the active managed runtime")
        config = get_cli_config()
        write_contract_context = LocalMcpWriteContractContext(
            runtime_state_path=runtime_state_path(
                local_mcp_brain_url(),
                runtime_dir=config.forge.mcp_brain_runtime_dir,
            ),
            runtime_dir=config.forge.mcp_brain_runtime_dir,
            lease_id=brain_lease.lease_id,
            expected_endpoint=local_mcp_brain_url(),
        )
        docs_read_bearer = owner.start_forge_mcp(
            mode="subprocess" if owner.dev_mode else "embedded",
            write_contract_context=write_contract_context,
            write_enabled=brain_lease.write_enabled,
        )
        console.print("[bold green]ContextUnity Brain + Forge MCP is running.[/bold green]")
        expiry_task = asyncio.create_task(asyncio.sleep(credential_restart_delay(docs_read_bearer)))
        runtime_task = asyncio.create_task(_wait_for_shutdown_or_runtime_failure(owner))
        done, pending = await asyncio.wait(
            {runtime_task, expiry_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            await task
    except BaseException as error:
        failure = error
    finally:
        if expiry_task is not None and not expiry_task.done():
            expiry_task.cancel()
            await asyncio.gather(expiry_task, return_exceptions=True)
        if runtime_task is not None and not runtime_task.done():
            runtime_task.cancel()
            await asyncio.gather(runtime_task, return_exceptions=True)
        cleanup_errors = await _cleanup_mcp_lifecycle(owner)
        for sig in (signal.SIGINT, signal.SIGTERM):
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
