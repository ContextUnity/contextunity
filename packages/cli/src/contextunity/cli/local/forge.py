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


def _mint_local_forge_docs_service_bearer(
    *,
    platform_secret: str,
) -> str:
    """Mint the bounded service credential owned by one local Forge runtime."""
    from contextunity.core.operator_auth import LOCAL_PLATFORM_ADMIN_TTL_S
    from contextunity.core.permissions import brain_caller_permissions
    from contextunity.core.signing import HmacBackend
    from contextunity.core.tenant_policy import DOC_TENANT_ID
    from contextunity.core.token_utils import serialize_token
    from contextunity.core.tokens import PlatformBound, TokenBuilder

    secret = platform_secret.strip()
    if not secret:
        raise ConfigurationError("Local Forge docs worker requires CU_PLATFORM_SECRET")
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=brain_caller_permissions("forge"),
        project_binding=PlatformBound(),
        allowed_tenants=(DOC_TENANT_ID,),
        ttl_s=LOCAL_PLATFORM_ADMIN_TTL_S,
        agent_id="local:forge-docs-worker",
    )
    return serialize_token(token, backend=HmacBackend("platform", secret))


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
    if bearer and not env.get("FORGE_DOCS_SERVICE_BEARER", "").strip():
        env["FORGE_DOCS_SERVICE_BEARER"] = _mint_local_forge_docs_service_bearer(
            platform_secret=cli_config.security.platform_secret,
        )
    env["CU_EMBEDDED"] = "0" if mode == "subprocess" else "1"
    env["MCP_PORT"] = str(cli_config.forge.mcp_port)
    return env


def _build_forge_jobs_worker_env(*, mode: str, env_overrides: dict[str, str]) -> dict[str, str]:
    """Build the least-privilege environment for the bounded document writer."""
    env = _build_forge_env(mode=mode, env_overrides=env_overrides)
    require_forge_docs_service_bearer(env)
    for name in (
        "CU_FORGE_BOOTSTRAP_BEARER",
        "CU_FORGE_MCP_BEARER",
        "CU_PLATFORM_SECRET",
        "CU_PROJECT_SECRET",
    ):
        env.pop(name, None)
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
    start_worker: bool = True,
) -> None:
    """Spawn the explicitly requested Forge MCP HTTP runtime on loopback."""
    from contextunity.cli.config import get_cli_config

    cli_config = get_cli_config()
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
    env = _build_forge_jobs_worker_env(mode=mode, env_overrides=env_overrides)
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
