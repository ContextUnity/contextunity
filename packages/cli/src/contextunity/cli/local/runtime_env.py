"""Runtime environment overrides for local CLI and subprocess launches."""

from __future__ import annotations

import os


def build_runtime_env_overrides() -> dict[str, str]:
    """Build canonical runtime env overrides from CliConfig."""
    from contextunity.cli.config import get_cli_config

    cli_config = get_cli_config()
    shield_url = cli_config.shield.url.strip() if cli_config.shield.enabled else ""
    return {
        "CU_LOCAL_MODE": "1",
        "PYTHONUNBUFFERED": "1",
        "REDIS_ENABLED": "1" if cli_config.redis.enabled else "0",
        "REDIS_URL": cli_config.redis.url if cli_config.redis.enabled else "",
        "CU_SHIELD_GRPC_URL": shield_url,
    }


def apply_runtime_env_overrides() -> None:
    """Apply runtime overrides to the current process environment."""
    os.environ.update(build_runtime_env_overrides())
