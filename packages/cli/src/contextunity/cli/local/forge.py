"""ContextForge dashboard + optional MCP subprocess lifecycle."""

from __future__ import annotations

import asyncio
import json
import os
import re
import selectors
import subprocess
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal, cast

from contextunity.cli.local.env import (
    FORGE_JOBS_WORKER_COMMAND,
    FORGE_JOBS_WORKER_NAME,
    FORGE_PORT,
    build_service_command,
)
from contextunity.cli.local.forge_credentials import (
    build_forge_env,
    build_forge_jobs_worker_env,
    build_forge_subprocess_env,
    build_isolated_docs_worker_env,
    build_stdio_mcp_read_env,
    credential_restart_delay,
    mint_local_forge_docs_read_bearer,
    mint_local_forge_docs_service_bearer,
    require_forge_docs_service_bearer,
    require_forge_operator_bearer,
)
from contextunity.cli.local.supervisor_process import terminate_process
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.logging import redact_secrets
from rich.console import Console

console = Console()

# Preserve the existing private test seam while process startup stays here.
_build_forge_env = build_forge_env

_FORGE_JOBS_READINESS_FD_ENV = "CU_FORGE_JOBS_READINESS_FD"
_FORGE_JOBS_READINESS_LIMIT = 512
_FORGE_JOBS_READINESS_TIMEOUT_SECONDS = 10.0
_FORGE_JOBS_FAILURE_CODE_LIMIT = 80
_FORGE_JOBS_FAILURE_MESSAGE_LIMIT = 240
_SAFE_FORGE_JOBS_FAILURE_CODE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,79}\Z")
_SAFE_FORGE_JOBS_FAILURE_MESSAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ,.()'/-]{0,239}\Z")
_SENSITIVE_FORGE_JOBS_FAILURE_MESSAGE = re.compile(
    r"\b(?:bearer|secret|token|password|key|credential|authorization|environment)\b",
    re.IGNORECASE,
)
_COMPACT_JWT_SHAPED_CREDENTIAL = re.compile(
    r"(?<![A-Za-z0-9_-])[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+(?![A-Za-z0-9_-])"
)
ForgeJobsReadiness = Literal["active", "standby"]


def _spawn_forge_subprocess(
    *,
    name: str,
    cmd: list[str],
    cwd: str | None,
    env: dict[str, str],
    subprocesses: dict[str, subprocess.Popen[bytes]],
    reader_tasks: dict[str, asyncio.Task[None]],
    stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
    pass_fds: tuple[int, ...] = (),
) -> None:
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        pass_fds=pass_fds,
    )
    subprocesses[name] = proc
    reader_tasks[name] = asyncio.ensure_future(stream_output_fn(name, proc))


def _stop_failed_worker(proc: subprocess.Popen[bytes]) -> None:
    """Boundedly reap a worker that failed its pre-Forge readiness contract."""
    terminate_process("Forge jobs worker", proc)


def _is_safe_forge_jobs_failure_code(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= _FORGE_JOBS_FAILURE_CODE_LIMIT
        and _SAFE_FORGE_JOBS_FAILURE_CODE.fullmatch(value) is not None
    )


def _is_safe_forge_jobs_failure_message(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= _FORGE_JOBS_FAILURE_MESSAGE_LIMIT
        and _SAFE_FORGE_JOBS_FAILURE_MESSAGE.fullmatch(value) is not None
        and _SENSITIVE_FORGE_JOBS_FAILURE_MESSAGE.search(value) is None
        and _COMPACT_JWT_SHAPED_CREDENTIAL.search(value) is None
        and redact_secrets(value) == value
    )


def _reject_duplicate_json_object_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Build one JSON object only when every property name is unique."""
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def read_forge_jobs_worker_readiness(
    fd: int,
    proc: subprocess.Popen[bytes],
) -> ForgeJobsReadiness:
    """Read and validate the worker's sole bounded startup frame."""
    deadline = time.monotonic() + _FORGE_JOBS_READINESS_TIMEOUT_SECONDS
    payload = bytearray()
    with selectors.DefaultSelector() as selector:
        selector.register(fd, selectors.EVENT_READ)
        while b"\n" not in payload:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not selector.select(remaining):
                raise RuntimeError("Forge jobs worker readiness timed out")
            chunk = os.read(fd, _FORGE_JOBS_READINESS_LIMIT + 1 - len(payload))
            if not chunk:
                status = proc.poll()
                raise RuntimeError(f"Forge jobs worker readiness ended before a result (status {status})")
            payload.extend(chunk)
            if len(payload) > _FORGE_JOBS_READINESS_LIMIT:
                raise RuntimeError("Forge jobs worker readiness exceeded its size limit")
    frame, trailing = bytes(payload).split(b"\n", 1)
    if trailing:
        raise RuntimeError("Forge jobs worker emitted multiple readiness results")
    try:
        decoded: object = json.loads(frame, object_pairs_hook=_reject_duplicate_json_object_pairs)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        raise RuntimeError("Forge jobs worker emitted malformed readiness") from error
    if not isinstance(decoded, dict):
        raise RuntimeError("Forge jobs worker emitted malformed readiness")
    raw_result = cast(dict[object, object], decoded)
    if any(not isinstance(key, str) for key in raw_result):
        raise RuntimeError("Forge jobs worker emitted malformed readiness")
    result = cast(dict[str, object], raw_result)
    if type(result.get("schema")) is not int or result.get("schema") != 1:
        raise RuntimeError("Forge jobs worker emitted malformed readiness")
    state = result.get("state")
    if state == "failure":
        code = result.get("code")
        if not _is_safe_forge_jobs_failure_code(code):
            raise RuntimeError("Forge jobs worker emitted malformed readiness")
        if set(result) == {"schema", "state", "code"}:
            raise RuntimeError(f"Forge jobs worker startup failed: {code}")
        if set(result) != {"schema", "state", "code", "diagnostic"}:
            raise RuntimeError("Forge jobs worker emitted malformed readiness")
        diagnostic = result.get("diagnostic")
        if not isinstance(diagnostic, dict):
            raise RuntimeError("Forge jobs worker emitted malformed readiness")
        raw_diagnostic = cast(dict[object, object], diagnostic)
        if any(not isinstance(key, str) for key in raw_diagnostic):
            raise RuntimeError("Forge jobs worker emitted malformed readiness")
        safe_diagnostic = cast(dict[str, object], raw_diagnostic)
        diagnostic_code = safe_diagnostic.get("code")
        diagnostic_message = safe_diagnostic.get("message")
        if (
            set(safe_diagnostic) != {"code", "message"}
            or diagnostic_code != code
            or not _is_safe_forge_jobs_failure_code(diagnostic_code)
            or not _is_safe_forge_jobs_failure_message(diagnostic_message)
        ):
            raise RuntimeError("Forge jobs worker emitted malformed readiness")
        raise RuntimeError(f"Forge jobs worker startup failed: {code}: {diagnostic_message}")
    if not isinstance(state, str) or state not in {"active", "standby"} or set(result) != {"schema", "state"}:
        raise RuntimeError("Forge jobs worker emitted malformed readiness")
    return cast(ForgeJobsReadiness, state)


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
    start_worker: bool = True,
    isolated_local_mcp: bool = False,
    docs_read_bearer: str | None = None,
    docs_worker_bearer: str | None = None,
    docs_worker_env_overrides: dict[str, str] | None = None,
) -> None:
    """Spawn Forge MCP, optionally with isolated local-MCP child environments."""
    from contextunity.cli.config import get_cli_config

    cli_config = get_cli_config()
    if isolated_local_mcp:
        reader_bearer = (docs_read_bearer or "").strip()
        if not reader_bearer:
            raise ConfigurationError("Isolated Forge MCP requires FORGE_DOCS_READ_BEARER")
        env = build_stdio_mcp_read_env(env_overrides)
        env["FORGE_DOCS_READ_BEARER"] = reader_bearer
        env["CU_FORGE_MCP_BEARER"] = reader_bearer
        if start_worker:
            start_forge_jobs_worker_service(
                mode="subprocess",
                env_overrides=docs_worker_env_overrides or {},
                subprocesses=subprocesses,
                reader_tasks=reader_tasks,
                stream_output_fn=stream_output_fn,
                isolated_local_mcp=True,
                service_bearer=docs_worker_bearer,
            )
    else:
        env = _build_forge_env(mode=mode, env_overrides=env_overrides)
        require_forge_operator_bearer(env, purpose="Forge MCP")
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
    isolated_local_mcp: bool = False,
    service_bearer: str | None = None,
    workspace_root: Path | None = None,
) -> ForgeJobsReadiness:
    """Spawn the queue consumer owned by this local MCP supervisor."""
    if isolated_local_mcp:
        env = build_isolated_docs_worker_env(
            env_overrides=env_overrides,
            service_bearer=service_bearer or "",
        )
    else:
        env = build_forge_jobs_worker_env(
            mode=mode,
            env_overrides=env_overrides,
            base_env=_build_forge_env(mode=mode, env_overrides=env_overrides),
        )
    read_fd, write_fd = os.pipe()
    env[_FORGE_JOBS_READINESS_FD_ENV] = str(write_fd)
    console.print("[cyan]Starting ContextForge maintenance jobs worker...[/cyan]")
    try:
        _spawn_forge_subprocess(
            name=FORGE_JOBS_WORKER_NAME,
            cmd=list(FORGE_JOBS_WORKER_COMMAND),
            cwd=str(workspace_root) if workspace_root is not None else None,
            env=env,
            subprocesses=subprocesses,
            reader_tasks=reader_tasks,
            stream_output_fn=stream_output_fn,
            pass_fds=(write_fd,),
        )
    except BaseException:
        os.close(read_fd)
        raise
    finally:
        os.close(write_fd)
    proc = subprocesses[FORGE_JOBS_WORKER_NAME]
    try:
        readiness = read_forge_jobs_worker_readiness(read_fd, proc)
    except BaseException:
        try:
            _stop_failed_worker(proc)
        finally:
            subprocesses.pop(FORGE_JOBS_WORKER_NAME, None)
            reader_task = reader_tasks.pop(FORGE_JOBS_WORKER_NAME, None)
            if reader_task is not None:
                reader_task.cancel()
        raise
    finally:
        os.close(read_fd)
    console.print(f"[green]✓ ContextForge maintenance jobs worker {readiness}[/green]")
    return readiness


__all__ = [
    "ForgeJobsReadiness",
    "build_forge_subprocess_env",
    "build_stdio_mcp_read_env",
    "credential_restart_delay",
    "mint_local_forge_docs_read_bearer",
    "mint_local_forge_docs_service_bearer",
    "read_forge_jobs_worker_readiness",
    "require_forge_docs_service_bearer",
    "require_forge_operator_bearer",
    "start_forge_jobs_worker_service",
    "start_forge_mcp_service",
    "start_forge_service",
]
