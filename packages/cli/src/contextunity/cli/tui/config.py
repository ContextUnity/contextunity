"""TUI Config tab renderer — extracted from tui.py for modularity."""

from __future__ import annotations

from pathlib import Path

from contextunity.core.logging import safe_log_value
from rich.markup import escape
from textual.widgets import RichLog

_SUMMARY_VALUE_LIMIT = 85


def _dynamic_fragment(value: object) -> str:
    """Bound and redact untrusted display data before Rich can parse it."""
    return escape(safe_log_value(value, limit=240))


def _summary_value(value: object) -> str:
    """Escape a non-secret summary value within its fixed display budget."""
    return _dynamic_fragment(value)[:_SUMMARY_VALUE_LIMIT]


def _write(log: RichLog, message: str) -> None:
    _ = log.write(message)


def render_config_tab(log: RichLog) -> None:
    """Render bounded, escaped, presentation-only configuration details."""
    from contextunity.cli.config import CLI_FALLBACK_DIRS, get_cli_config
    from contextunity.core.config import get_env
    from contextunity.core.config.loader import SYSTEM_CONFIG_DIR
    from contextunity.core.exceptions import ConfigurationError

    try:
        get_cli_config()
        cu_config_dir = get_env("CU_CONFIG_DIR")
        if cu_config_dir:
            search_dirs = [Path(cu_config_dir)]
        else:
            search_dirs = list(CLI_FALLBACK_DIRS())
        search_dirs.append(SYSTEM_CONFIG_DIR)
        config_file = next(
            (
                candidate
                for directory in search_dirs
                if directory.exists()
                for extension in (".yml", ".toml")
                for candidate in sorted(directory.glob(f"*{extension}"))
            ),
            None,
        )
        config_dir = config_file.parent if config_file else search_dirs[0]
        config_file_display = _summary_value(config_file.name) if config_file else "[dim]none[/dim]"
        _write(
            log,
            "\n".join(
                (
                    "[bold]Config Summary[/bold]",
                    f"config_dir = {_summary_value(config_dir)}",
                    f"config_file = {config_file_display}",
                    f"secrets = {_summary_value('[redacted]')}",
                )
            ),
        )

    except ConfigurationError:
        _write(log, "[red]Failed to load configuration.[/red]")
