"""Runtime environment overrides for local CLI and subprocess launches."""

from __future__ import annotations

import os
from collections.abc import Generator
from contextlib import contextmanager


def build_runtime_env_overrides() -> dict[str, str]:
    """Build canonical runtime env overrides from CliConfig."""
    from contextunity.cli.config import get_cli_config

    cli_config = get_cli_config()
    shield_url = cli_config.shield.url.strip() if cli_config.shield.enabled else ""
    from contextunity.cli.local.dev_mode import dev_mode_enabled

    overrides: dict[str, str] = {
        "PYTHONUNBUFFERED": "1",
        "REDIS_ENABLED": "1" if cli_config.redis.enabled else "0",
        "REDIS_URL": cli_config.redis.url if cli_config.redis.enabled else "",
        "CU_SHIELD_GRPC_URL": shield_url,
    }
    platform_secret = cli_config.security.platform_secret.strip()
    overrides["CU_PLATFORM_SECRET"] = platform_secret
    project_secret = cli_config.security.project_secret.strip()
    overrides["CU_PROJECT_SECRET"] = project_secret if cli_config.shield.enabled else ""
    if dev_mode_enabled():
        overrides["DEV_MODE"] = "1"
    return overrides


def build_mcp_runtime_env_overrides() -> dict[str, str]:
    """Resolve environment gates required by the dedicated local MCP slice."""
    from contextunity.cli.config import get_cli_config

    overrides = build_runtime_env_overrides()
    overrides["REDIS_ENABLED"] = "0"
    overrides["REDIS_URL"] = ""
    forge = get_cli_config().forge
    brain_port = forge.mcp_brain_port
    overrides["BRAIN_PORT"] = str(brain_port)
    overrides["CU_BRAIN_GRPC_URL"] = f"127.0.0.1:{brain_port}"
    overrides["CU_FORGE_MCP_CAPACITY_GLOBAL"] = str(forge.mcp_capacity_global)
    overrides["CU_FORGE_MCP_CAPACITY_HEAVY"] = str(forge.mcp_capacity_heavy)
    overrides["CU_FORGE_MCP_CAPACITY_LONG_POLL"] = str(forge.mcp_capacity_long_poll)
    overrides["CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS"] = str(forge.code_map_refresh_quiet_delay_ms)
    overrides["CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS"] = str(forge.code_map_refresh_max_delay_ms)
    overrides["CU_FORGE_JOBS_IDLE_POLL_MS"] = str(forge.jobs_idle_poll_ms)
    overrides["CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED"] = "1" if forge.code_map_cache_reuse_enabled else "0"
    overrides["CU_FORGE_MCP_RUNTIME_DIR"] = str(forge.mcp_brain_runtime_dir)
    brain_sqlite_path = getattr(forge, "mcp_brain_sqlite_path", None)
    if brain_sqlite_path is not None:
        overrides["CU_BRAIN_SQLITE_PATH"] = str(brain_sqlite_path)
    return overrides


def local_mcp_brain_url() -> str:
    """Return the dedicated loopback Brain endpoint used by MCP launchers."""
    from contextunity.cli.config import get_cli_config

    return f"127.0.0.1:{get_cli_config().forge.mcp_brain_port}"


def apply_mcp_runtime_env_overrides() -> None:
    """Apply dedicated MCP gates before Brain and Worker config resolution."""
    os.environ.update(build_mcp_runtime_env_overrides())


@contextmanager
def mcp_runtime_environment() -> Generator[None, None, None]:
    """Apply MCP subprocess overrides for one blocking launcher lifecycle."""
    overrides = build_mcp_runtime_env_overrides()
    previous = {key: os.environ.get(key) for key in overrides}
    os.environ.update(overrides)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                _ = os.environ.pop(key, None)
            else:
                os.environ[key] = value


def apply_runtime_env_overrides() -> None:
    """Apply runtime overrides to the current process environment."""
    os.environ.update(build_runtime_env_overrides())
