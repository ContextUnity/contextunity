"""DEV_MODE gate for CLI hot-reload and dev-only subprocess behavior."""

from __future__ import annotations

from contextunity.core.config.env import get_bool_env


def dev_mode_enabled() -> bool:
    """Return True when ``DEV_MODE`` env or loaded config enables developer mode."""
    from contextunity.cli.config import get_cli_config

    env_flag = get_bool_env("DEV_MODE")
    if env_flag is not None:
        return env_flag
    return get_cli_config().dev_mode


__all__ = ["dev_mode_enabled"]
