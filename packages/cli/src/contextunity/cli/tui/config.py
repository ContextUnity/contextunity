"""TUI Config tab renderer — extracted from tui.py for modularity."""

from __future__ import annotations

from pathlib import Path

from contextunity.cli.local import redact_endpoint_for_display
from contextunity.core.logging import safe_log_value
from pydantic import BaseModel
from rich.markup import escape
from textual.widgets import RichLog

_SECRET_PATTERNS = ("secret", "key", "password", "token", "credential", "hmac")


def _dynamic_fragment(value: object) -> str:
    """Bound and redact untrusted display data before Rich can parse it."""
    return escape(safe_log_value(value, limit=240))


def _mask_secret_value(_value: str) -> str:
    """Render every security value with one non-value-derived constant."""
    return "[redacted]"


def _redact(field_name: str, value: str) -> str:
    if field_name.endswith("_url") or field_name == "url":
        return _dynamic_fragment(redact_endpoint_for_display(value))
    if any(pattern in field_name.lower() for pattern in _SECRET_PATTERNS):
        return _dynamic_fragment(_mask_secret_value(value))
    return _dynamic_fragment(value)


def _write(log: RichLog, message: str) -> None:
    _ = log.write(message)


def render_config_tab(log: RichLog) -> None:
    """Render bounded, escaped, presentation-only configuration details."""
    from contextunity.cli.config import CLI_FALLBACK_DIRS, get_cli_config
    from contextunity.core.config import ServiceConfig, get_env
    from contextunity.core.config.loader import SYSTEM_CONFIG_DIR
    from contextunity.core.config.models import SharedSecurityConfig
    from contextunity.core.exceptions import ConfigurationError

    try:
        config = get_cli_config()

        # ── Environment & Paths ──
        cwd = Path.cwd()
        cu_config_dir = get_env("CU_CONFIG_DIR")

        _write(log, "[bold]Working Directory & Config Resolution[/bold]")
        _write(log, "─" * 50)
        _write(log, f"  [cyan]CWD[/cyan] = {_dynamic_fragment(cwd)}")
        config_dir_display = _dynamic_fragment(cu_config_dir) if cu_config_dir else "[dim]not set[/dim]"
        _write(log, f"  [cyan]CU_CONFIG_DIR[/cyan] = {config_dir_display}")

        # Show effective search chain.
        if cu_config_dir:
            search_dirs = [Path(cu_config_dir)]
        else:
            search_dirs = list(CLI_FALLBACK_DIRS())
        search_dirs.append(SYSTEM_CONFIG_DIR)

        _write(log, "")
        _write(log, "[bold]Config Search Chain[/bold] (CLI)")
        _write(log, "─" * 50)
        for index, directory in enumerate(search_dirs, 1):
            marker = "[green]✓[/green]" if directory.exists() else "[dim]✗[/dim]"
            _write(log, f"  {index}. {marker} {_dynamic_fragment(directory)}")

        # Show found config files.
        _write(log, "")
        _write(log, "[bold]Discovered Config Files[/bold]")
        _write(log, "─" * 50)
        found_any = False
        for directory in search_dirs:
            if not directory.exists():
                continue
            for extension in (".yml", ".toml"):
                for config_file in sorted(directory.glob(f"*{extension}")):
                    found_any = True
                    _write(log, f"  [green]●[/green] {_dynamic_fragment(config_file)}")
        if not found_any:
            _write(log, "  [dim]No config files found[/dim]")

        # ── .env ──
        env_file = cwd / ".env"
        _write(log, "")
        _write(log, "[bold].env[/bold]")
        _write(log, "─" * 50)
        if env_file.exists():
            _write(
                log,
                f"  [green]●[/green] {_dynamic_fragment(env_file)} ({_dynamic_fragment(env_file.stat().st_size)} bytes)",
            )
        else:
            _write(log, f"  [dim]✗[/dim] {_dynamic_fragment(env_file)} [dim](not found)[/dim]")

        # ── Resolved Values ──
        _write(log, "")
        _write(log, "[bold]Resolved Configuration[/bold]")
        _write(log, "─" * 50)
        for field_name in ServiceConfig.model_fields:
            value = getattr(config, field_name, None)
            if isinstance(value, BaseModel):
                continue
            _write(log, f"  [cyan]{_dynamic_fragment(field_name)}[/cyan] = {_redact(field_name, str(value))}")

        from contextunity.cli.local.env import FORGE_PORT, is_forge_available

        forge_available = is_forge_available()
        _write(log, f"  [cyan]forge.available[/cyan] = {_dynamic_fragment(str(forge_available).lower())}")
        _write(log, f"  [cyan]forge.http_port[/cyan] = {_dynamic_fragment(FORGE_PORT)}")
        _write(log, f"  [cyan]forge.mcp_enabled[/cyan] = {_dynamic_fragment(str(config.forge.mcp_enabled).lower())}")
        _write(log, f"  [cyan]forge.mcp_port[/cyan] = {_dynamic_fragment(config.forge.mcp_port)}")
        if not forge_available:
            _write(log, "  [cyan]forge.reason[/cyan] = not available: install contextunity-forge")

        _write(log, "")
        _write(log, "[bold]Security[/bold]")
        _write(log, "─" * 50)
        for field_name in SharedSecurityConfig.model_fields:
            _write(log, f"  [cyan]{_dynamic_fragment(field_name)}[/cyan] = {_dynamic_fragment('[redacted]')}")

    except ConfigurationError as error:
        _write(log, f"[red]Failed to load config: {_dynamic_fragment(error)}[/red]")
