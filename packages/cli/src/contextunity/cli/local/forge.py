"""ContextForge dashboard + optional MCP subprocess lifecycle."""

from __future__ import annotations

import asyncio
import json
import os
import selectors
import signal
import subprocess
import time
from collections.abc import Awaitable, Callable
from typing import Literal, cast

from contextunity.cli.local.env import (
    FORGE_JOBS_WORKER_COMMAND,
    FORGE_JOBS_WORKER_NAME,
    FORGE_PORT,
    build_service_command,
)
from contextunity.core.exceptions import ConfigurationError
from rich.console import Console

console = Console()

_FORGE_JOBS_READINESS_FD_ENV = "CU_FORGE_JOBS_READINESS_FD"
_FORGE_JOBS_READINESS_LIMIT = 512
_FORGE_JOBS_READINESS_TIMEOUT_SECONDS = 10.0
ForgeJobsReadiness = Literal["active", "standby"]


def credential_restart_delay(bearer: str) -> float:
    """Return the fail-closed restart delay before a managed credential expires."""
    from contextunity.core.token_utils import parse_token_string

    token = parse_token_string(bearer)
    if token is None or token.exp_unix is None:
        raise RuntimeError("Local MCP documentation credential has no bounded expiry")
    return max(1.0, token.exp_unix - time.time() - 300.0)


_LOCAL_MCP_PROCESS_ENV = frozenset(
    {
        "BRAIN_PORT",
        "CU_BRAIN_GRPC_URL",
        "CU_BRAIN_SQLITE_PATH",
        "CU_CONFIG_DIR",
        "CU_CONTEXTUNITY_CONFIG_FILE",
        "CU_FORGE_CONFIG_FILE",
        "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS",
        "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS",
        "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED",
        "CU_FORGE_JOBS_IDLE_POLL_MS",
        "CU_FORGE_MCP_CAPACITY_GLOBAL",
        "CU_FORGE_MCP_CAPACITY_HEAVY",
        "CU_FORGE_MCP_CAPACITY_LONG_POLL",
        "CU_FORGE_MCP_RUNTIME_DIR",
        "CU_WORKER_CONFIG_FILE",
        "CONTEXTUNITY_CONFIG_DIR",
        "FORGE_DATA_DIR",
        "FORGE_DOC_ROOTS",
        "FORGE_LIBRARIAN_MAX_FILE_BYTES",
        "FORGE_LOCAL_EVIDENCE_CACHE_ROOT",
        "FORGE_LOCAL_EVIDENCE_ENABLED",
        "FORGE_WORKSPACE_CACHE_ROOT",
        "FORGE_WORKSPACE_ROOT",
        "FORGE_WORKSPACE_TOOLS_ENABLED",
        "HOME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "MONOREPO_ROOT",
        "PATH",
        "PYTHONUNBUFFERED",
        "REDIS_ENABLED",
        "TMPDIR",
        "TZ",
        "XDG_CACHE_HOME",
        "XDG_CONFIG_HOME",
        "XDG_RUNTIME_DIR",
    }
)

_FORGE_DOCS_WORKER_PROCESS_ENV = _LOCAL_MCP_PROCESS_ENV | frozenset(
    {
        "CU_BRAIN_URL",
        "CU_EMBEDDED",
        "CU_FORGE_LOCAL_MCP_LEASE_ID",
        "CU_FORGE_LOCAL_MCP_RUNTIME_STATE",
        "CU_FORGE_LOCAL_MCP_WRITE_ENABLED",
        "CU_SHIELD_GRPC_URL",
        "DEV_MODE",
        "FORGE_BRAIN_TENANT",
        "FORGE_DOCS_SERVICE_BEARER",
        "FORGE_PROJECT_ID",
        "MCP_PORT",
        "REDIS_ENABLED",
        "REDIS_URL",
    }
)

_ISOLATED_DOCS_WORKER_PROCESS_ENV = _LOCAL_MCP_PROCESS_ENV | frozenset(
    {
        "CU_BRAIN_GRPC_URL",
        "CU_FORGE_LOCAL_MCP_LEASE_ID",
        "CU_FORGE_LOCAL_MCP_RUNTIME_STATE",
        "CU_FORGE_LOCAL_MCP_WRITE_ENABLED",
        "FORGE_DOCS_SERVICE_BEARER",
    }
)


def require_forge_operator_bearer(env: dict[str, str], *, purpose: str) -> None:
    """Fail before spawning a Forge process that must authenticate to Brain."""
    if any(env.get(key, "").strip() for key in ("CU_FORGE_BOOTSTRAP_BEARER", "CU_FORGE_MCP_BEARER")):
        return
    raise ConfigurationError(
        f"{purpose} requires local operator credentials; run `contextunity local auth login` first"
    )


def require_forge_docs_service_bearer(env: dict[str, str]) -> None:
    """Fail before spawning the document writer without its bounded service credential."""
    if env.get("FORGE_DOCS_SERVICE_BEARER", "").strip():
        return
    raise ConfigurationError("Forge jobs worker requires FORGE_DOCS_SERVICE_BEARER")


def mint_local_forge_docs_service_bearer(
    *,
    platform_secret: str,
) -> str:
    """Mint the bounded service credential owned by one local Forge runtime."""
    from contextunity.core.operator_auth import LOCAL_PLATFORM_ADMIN_TTL_S
    from contextunity.core.permissions import FORGE_DOCS_WRITER_AGENT_ID, brain_caller_permissions
    from contextunity.core.signing import HmacBackend
    from contextunity.core.tenant_policy import DOC_TENANT_ID
    from contextunity.core.token_utils import serialize_token
    from contextunity.core.tokens import PlatformBound, TokenBuilder

    secret = platform_secret.strip()
    if not secret:
        raise ConfigurationError("Local Forge docs worker requires CU_PLATFORM_SECRET")
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=brain_caller_permissions("forge_docs_writer"),
        project_binding=PlatformBound(),
        allowed_tenants=(DOC_TENANT_ID,),
        ttl_s=LOCAL_PLATFORM_ADMIN_TTL_S,
        agent_id=FORGE_DOCS_WRITER_AGENT_ID,
    )
    return serialize_token(token, backend=HmacBackend("platform", secret))


def mint_local_forge_docs_read_bearer(
    *,
    platform_secret: str,
) -> str:
    """Mint the read-only credential owned by one local stdio Forge MCP."""
    from contextunity.core.operator_auth import LOCAL_PLATFORM_ADMIN_TTL_S
    from contextunity.core.permissions import FORGE_DOCS_READER_AGENT_ID, brain_caller_permissions
    from contextunity.core.signing import HmacBackend
    from contextunity.core.tenant_policy import DOC_TENANT_ID
    from contextunity.core.token_utils import serialize_token
    from contextunity.core.tokens import PlatformBound, TokenBuilder

    secret = platform_secret.strip()
    if not secret:
        raise ConfigurationError("Local Forge docs reader requires CU_PLATFORM_SECRET")
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=brain_caller_permissions("forge_docs_reader"),
        project_binding=PlatformBound(),
        allowed_tenants=(DOC_TENANT_ID,),
        ttl_s=LOCAL_PLATFORM_ADMIN_TTL_S,
        agent_id=FORGE_DOCS_READER_AGENT_ID,
    )
    return serialize_token(token, backend=HmacBackend("platform", secret))


def build_stdio_mcp_read_env(env: dict[str, str]) -> dict[str, str]:
    """Return the fixed non-secret runtime environment for local MCP children."""
    return {name: value for name, value in env.items() if name in _LOCAL_MCP_PROCESS_ENV}


def build_forge_subprocess_env(
    *,
    mode: str = "subprocess",
    env_overrides: dict[str, str] | None = None,
    include_operator_credentials: bool = True,
) -> dict[str, str]:
    """Public env builder for Forge HTTP + MCP subprocesses (incl. hot-reload restarts)."""
    from contextunity.cli.local.runtime_env import (
        build_mcp_runtime_env_overrides,
        build_runtime_env_overrides,
    )

    if env_overrides is None:
        env_overrides = (
            build_runtime_env_overrides() if include_operator_credentials else build_mcp_runtime_env_overrides()
        )

    return _build_forge_env(
        mode=mode,
        env_overrides=env_overrides,
        include_operator_credentials=include_operator_credentials,
    )


def _build_forge_env(
    *,
    mode: str,
    env_overrides: dict[str, str],
    include_operator_credentials: bool = True,
) -> dict[str, str]:
    """Shared env for Forge HTTP and MCP subprocesses."""
    env = os.environ.copy()
    env.update(env_overrides)
    if not include_operator_credentials:
        env = build_stdio_mcp_read_env(env)

    from contextunity.core.operator_credentials import load_profile_token

    bearer = (load_profile_token() or "").strip() if include_operator_credentials else ""
    if bearer:
        env["CU_FORGE_BOOTSTRAP_BEARER"] = bearer
        env["CU_FORGE_MCP_BEARER"] = bearer

    from contextunity.cli.config import get_cli_config

    cli_config = get_cli_config()
    if bearer and not env.get("FORGE_DOCS_SERVICE_BEARER", "").strip():
        env["FORGE_DOCS_SERVICE_BEARER"] = mint_local_forge_docs_service_bearer(
            platform_secret=cli_config.security.platform_secret,
        )
    env["CU_EMBEDDED"] = "0" if mode == "subprocess" else "1"
    env["MCP_PORT"] = str(cli_config.forge.mcp_port)
    return env


def _build_forge_jobs_worker_env(*, mode: str, env_overrides: dict[str, str]) -> dict[str, str]:
    """Build the least-privilege environment for the bounded document writer."""
    env = _build_forge_env(mode=mode, env_overrides=env_overrides)
    env = {name: value for name, value in env.items() if name in _FORGE_DOCS_WORKER_PROCESS_ENV}
    require_forge_docs_service_bearer(env)
    return env


def _build_isolated_docs_worker_env(
    *,
    env_overrides: dict[str, str],
    service_bearer: str,
) -> dict[str, str]:
    """Build a worker env without consulting ambient process credentials."""
    env = {name: value for name, value in env_overrides.items() if name in _ISOLATED_DOCS_WORKER_PROCESS_ENV}
    env["FORGE_DOCS_SERVICE_BEARER"] = service_bearer.strip()
    require_forge_docs_service_bearer(env)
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
    if proc.poll() is not None:
        return
    pid = getattr(proc, "pid", None)
    process_group = pid if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 else None
    if process_group is not None:
        try:
            os.killpg(process_group, signal.SIGTERM)
        except ProcessLookupError:
            pass
    else:
        proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if process_group is not None:
            try:
                os.killpg(process_group, signal.SIGKILL)
            except ProcessLookupError:
                pass
        else:
            proc.kill()
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            raise RuntimeError("Forge jobs worker did not stop after kill") from None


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
        decoded: object = json.loads(frame)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError("Forge jobs worker emitted malformed readiness") from error
    if not isinstance(decoded, dict):
        raise RuntimeError("Forge jobs worker emitted malformed readiness")
    raw_result = cast(dict[object, object], decoded)
    if any(not isinstance(key, str) for key in raw_result):
        raise RuntimeError("Forge jobs worker emitted malformed readiness")
    result = cast(dict[str, object], raw_result)
    if result.get("schema") != 1:
        raise RuntimeError("Forge jobs worker emitted malformed readiness")
    state = result.get("state")
    if state == "failure":
        code = result.get("code")
        detail = code if isinstance(code, str) and code else "unknown_failure"
        raise RuntimeError(f"Forge jobs worker startup failed: {detail}")
    if state not in {"active", "standby"} or set(result) != {"schema", "state"}:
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
        # Forge's HTTP MCP runtime resolves this bearer for both its startup
        # guard and request-scoped Brain client fallback.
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
) -> ForgeJobsReadiness:
    """Spawn the queue consumer owned by this local MCP supervisor."""
    if isolated_local_mcp:
        env = _build_isolated_docs_worker_env(
            env_overrides=env_overrides,
            service_bearer=service_bearer or "",
        )
    else:
        env = _build_forge_jobs_worker_env(mode=mode, env_overrides=env_overrides)
    read_fd, write_fd = os.pipe()
    env[_FORGE_JOBS_READINESS_FD_ENV] = str(write_fd)
    console.print("[cyan]Starting ContextForge maintenance jobs worker...[/cyan]")
    try:
        _spawn_forge_subprocess(
            name=FORGE_JOBS_WORKER_NAME,
            cmd=list(FORGE_JOBS_WORKER_COMMAND),
            cwd=None,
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
