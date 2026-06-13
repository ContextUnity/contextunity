"""TUI Config tab renderer — extracted from tui.py for modularity."""

from __future__ import annotations

from pathlib import Path

from contextunity.cli.local import redact_endpoint_for_display
from contextunity.core.logging import safe_log_value
from textual.widgets import RichLog

_SECRET_PATTERNS = ("secret", "key", "password", "token", "credential", "hmac")


def _mask_secret_value(value: str) -> str:
    """Mask secret value while preserving minimal prefix/suffix context."""
    if not value:
        return "(empty)"
    text = str(value)
    n = len(text)
    if n <= 4:
        return "*" * n
    suffix_len = 6 if n > 10 else 2
    return f"{text[:2]}***{text[-suffix_len:]}"


def _redact(field_name: str, value: str) -> str:
    if field_name.endswith("_url") or field_name == "url":
        return safe_log_value(redact_endpoint_for_display(value), redact=False)
    if any(p in field_name.lower() for p in _SECRET_PATTERNS):
        return _mask_secret_value(value)
    return safe_log_value(value, redact=False)


def _write(log: RichLog, message: str) -> None:
    _ = log.write(message)


def render_config_tab(log: RichLog) -> None:
    """Render configuration details into the Config tab RichLog widget."""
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
        _write(log, f"  [cyan]CWD[/cyan] = {cwd}")
        _write(log, f"  [cyan]CU_CONFIG_DIR[/cyan] = {cu_config_dir or '[dim]not set[/dim]'}")

        # Show effective search chain
        if cu_config_dir:
            search_dirs = [Path(cu_config_dir)]
        else:
            search_dirs = list(CLI_FALLBACK_DIRS())
        search_dirs.append(SYSTEM_CONFIG_DIR)

        _write(log, "")
        _write(log, "[bold]Config Search Chain[/bold] (CLI)")
        _write(log, "─" * 50)
        for i, d in enumerate(search_dirs, 1):
            exists = d.exists()
            marker = "[green]✓[/green]" if exists else "[dim]✗[/dim]"
            _write(log, f"  {i}. {marker} {d}")

        # Show found config files
        _write(log, "")
        _write(log, "[bold]Discovered Config Files[/bold]")
        _write(log, "─" * 50)
        found_any = False
        for d in search_dirs:
            if not d.exists():
                continue
            for ext in (".yml", ".toml"):
                for f in sorted(d.glob(f"*{ext}")):
                    found_any = True
                    _write(log, f"  [green]●[/green] {f}")
        if not found_any:
            _write(log, "  [dim]No config files found[/dim]")

        # ── .env ──
        env_file = cwd / ".env"
        _write(log, "")
        _write(log, "[bold].env[/bold]")
        _write(log, "─" * 50)
        if env_file.exists():
            _write(log, f"  [green]●[/green] {env_file} ({env_file.stat().st_size} bytes)")
        else:
            _write(log, f"  [dim]✗[/dim] {env_file} [dim](not found)[/dim]")

        # ── Resolved Values ──
        _write(log, "")
        _write(log, "[bold]Resolved Configuration[/bold]")
        _write(log, "─" * 50)

        for field_name in ServiceConfig.model_fields:
            value = getattr(config, field_name, None)
            if hasattr(value, "model_fields"):
                continue
            display = _redact(field_name, str(value))
            _write(log, f"  [cyan]{field_name}[/cyan] = {display}")

        from contextunity.cli.local.env import FORGE_PORT, is_forge_available

        forge_available = is_forge_available()
        _write(log, f"  [cyan]forge.available[/cyan] = {str(forge_available).lower()}")
        _write(log, f"  [cyan]forge.http_port[/cyan] = {FORGE_PORT}")
        _write(log, f"  [cyan]forge.mcp_enabled[/cyan] = {str(config.forge.mcp_enabled).lower()}")
        _write(log, f"  [cyan]forge.mcp_port[/cyan] = {config.forge.mcp_port}")
        if not forge_available:
            _write(log, "  [cyan]forge.reason[/cyan] = not available: install contextunity-forge")

        _write(log, "")
        _write(log, "[bold]Security[/bold]")
        _write(log, "─" * 50)

        for field_name in SharedSecurityConfig.model_fields:
            value = getattr(config.security, field_name, None)
            display = _redact(field_name, str(value))
            _write(log, f"  [cyan]{field_name}[/cyan] = {display}")

    except ConfigurationError as e:
        _write(log, f"[red]Failed to load config: {e}[/red]")
