"""Forge credential minting and child-environment composition."""

from __future__ import annotations

import os
import time
from pathlib import Path

from contextunity.core.exceptions import ConfigurationError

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


def credential_restart_delay(bearer: str) -> float:
    """Return the fail-closed restart delay before a managed credential expires."""
    from contextunity.core.token_utils import parse_token_string

    token = parse_token_string(bearer)
    if token is None or token.exp_unix is None:
        raise RuntimeError("Local MCP documentation credential has no bounded expiry")
    return max(1.0, token.exp_unix - time.time() - 300.0)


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


def mint_local_forge_docs_service_bearer(*, platform_secret: str) -> str:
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


def mint_local_forge_docs_read_bearer(*, platform_secret: str) -> str:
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
    workspace_root: Path | None = None,
) -> dict[str, str]:
    """Public env builder for Forge HTTP + MCP subprocesses (incl. hot-reload restarts)."""
    from contextunity.cli.local.runtime_env import (
        build_mcp_runtime_env_overrides,
        build_runtime_env_overrides,
    )

    if env_overrides is None:
        if include_operator_credentials:
            env_overrides = build_runtime_env_overrides()
        else:
            if workspace_root is None:
                raise RuntimeError("Local MCP Forge environment requires a validated Git worktree")
            env_overrides = build_mcp_runtime_env_overrides(workspace_root=workspace_root)
    return build_forge_env(
        mode=mode,
        env_overrides=env_overrides,
        include_operator_credentials=include_operator_credentials,
    )


def build_forge_env(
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


def build_forge_jobs_worker_env(
    *,
    mode: str,
    env_overrides: dict[str, str],
    base_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Build the least-privilege environment for the bounded document writer."""
    env = base_env or build_forge_env(mode=mode, env_overrides=env_overrides)
    env = {name: value for name, value in env.items() if name in _FORGE_DOCS_WORKER_PROCESS_ENV}
    require_forge_docs_service_bearer(env)
    return env


def build_isolated_docs_worker_env(
    *,
    env_overrides: dict[str, str],
    service_bearer: str,
) -> dict[str, str]:
    """Build a worker env without consulting ambient process credentials."""
    env = {name: value for name, value in env_overrides.items() if name in _ISOLATED_DOCS_WORKER_PROCESS_ENV}
    env["FORGE_DOCS_SERVICE_BEARER"] = service_bearer.strip()
    require_forge_docs_service_bearer(env)
    return env
