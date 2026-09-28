"""Runtime environment overrides for local CLI and subprocess launches."""

from __future__ import annotations

import os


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


def apply_runtime_env_overrides() -> None:
    """Apply runtime overrides to the current process environment."""
    os.environ.update(build_runtime_env_overrides())
