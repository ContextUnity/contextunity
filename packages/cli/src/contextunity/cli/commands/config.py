"""Configuration management commands for ContextUnity CLI."""

from __future__ import annotations

import os
import secrets
from pathlib import Path
from typing import Annotated

import typer
import yaml
from rich.console import Console
from rich.panel import Panel

console = Console()
config_app = typer.Typer(help="Manage ContextUnity configuration.")


_SECRET_PATTERNS = ("secret", "key", "password", "token", "credential", "hmac")


def _merge_local_env(path: Path, *, config_dir: Path, shield_enabled: bool) -> None:
    """Merge local managed keys without conflating platform and project secrets.

    A no-Shield local installation may promote the bounded legacy
    ``CU_PROJECT_SECRET`` alias to the canonical ``CU_PLATFORM_SECRET`` using
    the same bytes. In Shield posture that value remains project bootstrap
    material, so local init generates an independent platform root instead.
    """
    original = path.read_text(encoding="utf-8") if path.is_file() else ""
    lines = original.splitlines()
    existing: dict[str, str] = {}
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        existing.setdefault(key.strip(), value)

    platform_secret = existing.get("CU_PLATFORM_SECRET", "").strip()
    if not platform_secret:
        legacy_project_secret = existing.get("CU_PROJECT_SECRET", "").strip()
        platform_secret = (
            legacy_project_secret if legacy_project_secret and not shield_enabled else secrets.token_urlsafe(48)
        )

    managed = {
        "CU_CONFIG_DIR": str(config_dir.absolute()),
        "DEV_MODE": "true",
        "CU_PLATFORM_SECRET": platform_secret,
    }
    replaced: set[str] = set()
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        normalized_key = key.strip()
        if normalized_key in managed and not value.strip() and normalized_key not in replaced:
            lines[index] = f"{normalized_key}={managed[normalized_key]}"
            replaced.add(normalized_key)

    missing = [key for key in managed if key not in existing]
    if missing:
        if lines and lines[-1].strip():
            lines.append("")
        lines.append("# ContextUnity local managed values")
        for key in missing:
            lines.append(f"{key}={managed[key]}")

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)
    for key, value in managed.items():
        if not os.environ.get(key):
            os.environ[key] = value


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


def _display_value(field_name: str, value: str, *, show_secrets: bool) -> str:
    """Render config value for output with optional secret masking."""
    if show_secrets:
        return value
    lowered = field_name.lower()
    if lowered.endswith("_url") or lowered == "url":
        from contextunity.cli.local import redact_endpoint_for_display

        return redact_endpoint_for_display(value)
    if any(p in lowered for p in _SECRET_PATTERNS):
        return _mask_secret_value(value)
    return value


@config_app.command("init")
def config_init(
    yes: Annotated[
        bool,
        typer.Option("--yes", "-y", help="Auto-confirm overwrite prompts for existing config/env files."),
    ] = False,
) -> None:
    """Create local config skeleton in CU_CONFIG_DIR or ~/.contextunity."""
    from contextunity.core.config import get_env

    config_dir_env = get_env("CU_CONFIG_DIR")
    if config_dir_env:
        target_dir = Path(config_dir_env)
    else:
        target_dir = Path("~/.contextunity").expanduser()

    target_dir.mkdir(parents=True, exist_ok=True)

    # ── Unified config: contextunity.yml ──
    # Port defaults come from each service's ServiceConfig subclass.
    from contextunity.brain.core.config.main import BrainConfig
    from contextunity.core.config import ServiceConfig
    from contextunity.router.core.config.main import RouterConfig
    from contextunity.worker.config import WorkerConfig

    service_defaults = ServiceConfig()

    # Skeleton: CLI + runnable services first; optional wiring (shield/redis) last.
    unified_config = {
        "cli": {
            "default_target": "local",
        },
        "brain": {
            "host": service_defaults.host,
            "port": BrainConfig().port,
            "tenants": ["default_tenant"],
        },
        "router": {
            "host": service_defaults.host,
            "port": RouterConfig().port,
            "default_model": "gemini-2.5-flash",
        },
        "worker": {
            "host": service_defaults.host,
            "port": WorkerConfig().port,
            "worker_engine": "huey",
        },
        "forge": {
            "http_port": 8300,
            "mcp_port": 8301,
            "mcp_brain_port": 50151,
            "mcp_enabled": False,
        },
        "shield": {
            "enabled": False,
            "url": "localhost:50054",
        },
        "redis": {
            "enabled": False,
        },
    }

    config_file = target_dir / "contextunity.yml"
    config_existed = config_file.exists()
    write_config = True
    if config_existed and not yes:
        write_config = typer.confirm(
            f"Config already exists: {config_file}\nOverwrite config file?",
            default=True,
        )

    if config_existed and not write_config:
        console.print(f"[yellow]Skipped existing config: {config_file}[/yellow]")
    else:
        with open(config_file, "w", encoding="utf-8") as f:
            _ = f.write("# ContextUnity Platform Configuration\n")
            _ = f.write("# Each section maps to a service. Per-service files (brain.yml, etc.) override these.\n\n")
            _ = f.write("# Optional wiring (shield, redis) — kept at the bottom of this file.\n")
            _ = f.write("# Strict rule: integrations are OFF unless enabled: true.\n")
            _ = f.write("# If enabled: true for shield, url must be non-empty (host:port).\n")
            _ = f.write("# A url alone never enables wiring; omit extra keys — unknown keys are rejected.\n\n")
            yaml_text = yaml.dump(unified_config, default_flow_style=False, sort_keys=False)
            yaml_text = yaml_text.replace(
                "redis:\n  enabled: false\n",
                "redis:\n  enabled: false\n  # url: redis://localhost:6379/0  # use rediss:// for TLS\n",
            )
            _ = f.write(yaml_text)
        if config_existed:
            console.print(f"[green]Overwritten {config_file}[/green]")
        else:
            console.print(f"[green]Created {config_file}[/green]")

    # Merge the local bootstrap values into the current working directory .env.
    cwd_env = Path.cwd() / ".env"
    env_existed = cwd_env.exists()
    from contextunity.core.config import load_config_file
    from contextunity.core.types import is_json_dict

    resolved_config = load_config_file(config_file)
    shield_section = resolved_config.get("shield")
    shield_enabled = is_json_dict(shield_section) and shield_section.get("enabled") is True
    _merge_local_env(
        cwd_env,
        config_dir=target_dir,
        shield_enabled=shield_enabled,
    )
    if env_existed:
        console.print(f"[green]Merged local values into .env: {cwd_env}[/green]")
    else:
        console.print(f"[green]Created local .env: {cwd_env}[/green]")

    from contextunity.cli.config import reset_cli_config
    from contextunity.core.config import reset_core_config

    reset_cli_config()
    reset_core_config()

    console.print(
        "\n[bold cyan]Next step:[/bold cyan] Run [bold]contextunity local init[/bold] or [bold]contextunity local up[/bold]."
    )


@config_app.command("show")
def config_show(
    json: Annotated[bool, typer.Option("--json", help="Output in JSON format.")] = False,
    show_secrets: Annotated[
        bool,
        typer.Option("--show-secrets", help="Show full secret values (default: masked in output)."),
    ] = False,
) -> None:
    """Show resolved profiles and configuration status."""
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local import LocalSupervisor
    from contextunity.core.config import get_env
    from contextunity.core.config.models import SharedSecurityConfig

    config_dir_env = get_env("CU_CONFIG_DIR")
    target_dir = Path(config_dir_env) if config_dir_env else Path("~/.contextunity").expanduser()
    cli_config = get_cli_config()
    external_status = LocalSupervisor.get_external_services_status()

    # Check if files exist
    found_files = []
    if target_dir.exists():
        found_files = sorted({f.name for f in target_dir.glob("*.y*ml")})

    if json:
        import json as json_lib

        shield_url = _display_value("url", cli_config.shield.url, show_secrets=show_secrets)
        console.print(
            json_lib.dumps(
                {
                    "config_dir_env": config_dir_env,
                    "resolved_dir": str(target_dir),
                    "found_files": found_files,
                    "show_secrets": show_secrets,
                    "shield": {
                        "enabled": cli_config.shield.enabled,
                        "url": shield_url or "",
                    },
                    "external_services": [
                        {
                            "name": name,
                            "endpoint": _display_value("url", endpoint, show_secrets=show_secrets),
                            "reachable": ok,
                            "detail": detail,
                        }
                        for name, endpoint, ok, detail in external_status
                    ],
                },
                indent=2,
            )
        )
        return

    console.print(
        Panel.fit(
            "[bold]Configuration Status[/bold]\n\n"
            + f"CU_CONFIG_DIR: [cyan]{config_dir_env or 'Not set'}[/cyan]\n"
            + f"Resolved Config Dir: [green]{target_dir}[/green]\n"
            + f"Found Configs: [cyan]{', '.join(found_files) if found_files else 'None'}[/cyan]\n"
            + f"Redis: [cyan]{'enabled' if cli_config.redis.enabled else 'disabled'}[/cyan]\n"
            + "Shield (external): [cyan]"
            + ("enabled" if cli_config.shield.enabled else "disabled")
            + "[/cyan], url=[green]"
            + (_display_value("url", cli_config.shield.url, show_secrets=show_secrets) or "(empty)")
            + "[/green]\n",
            title="ContextUnity Config",
        )
    )

    console.print("\n[bold]Security[/bold]")
    security_fields = SharedSecurityConfig.model_fields
    if not security_fields:
        console.print("  [dim](none)[/dim]")
    else:
        for key in security_fields:
            val = getattr(cli_config.security, key, None)
            rendered = _display_value(key, str(val or ""), show_secrets=show_secrets)
            console.print(f"  [cyan]{key}[/cyan] = [green]{rendered}[/green]")

    if external_status:
        console.print("\n[bold]External Service Reachability[/bold]")
        for name, endpoint, ok, detail in external_status:
            display_endpoint = _display_value(
                "url",
                endpoint,
                show_secrets=show_secrets,
            )
            if ok:
                console.print(f"  [green]✓ {name}[/green] {display_endpoint} ({detail})")
            else:
                console.print(f"  [yellow]⚠ {name}[/yellow] {display_endpoint} ({detail})")
