"""Per-invocation CLI configuration lifecycle."""

from __future__ import annotations

import typer
from contextunity.core.config import override_env


def begin_cli_invocation(context: typer.Context, config_dir: str | None) -> None:
    """Apply one invocation's config override and restore the process environment on close."""
    restore_config_dir = override_env("CU_CONFIG_DIR", config_dir)

    from contextunity.cli.config import reset_cli_config
    from contextunity.core.config import reset_core_config

    reset_cli_config()
    reset_core_config()

    def restore_config() -> None:
        restore_config_dir()
        reset_cli_config()
        reset_core_config()

    context.call_on_close(restore_config)
