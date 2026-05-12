"""Configuration management commands for ContextUnity CLI."""

from pathlib import Path

import typer
import yaml
from rich.console import Console
from rich.panel import Panel

console = Console()
config_app = typer.Typer(help="Manage ContextUnity configuration.")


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


def _display_value(field_name: str, value: str, *, show_secrets: bool) -> str:
    """Render config value for output with optional secret masking."""
    if show_secrets:
        return value
    lowered = field_name.lower()
    if lowered.endswith("_url") or lowered == "url":
        from contextunity.cli.local_supervisor import redact_endpoint_for_display

        return redact_endpoint_for_display(value)
    if any(p in lowered for p in _SECRET_PATTERNS):
        return _mask_secret_value(value)
    return value


@config_app.command("init")
def config_init(
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help="Auto-confirm overwrite prompts for existing config/env files.",
    ),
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
    from contextunity.core.config import ServiceConfig

    def _port(module_path: str, config_cls: str) -> int:
        """Import a ServiceConfig subclass and return its default port."""
        try:
            import importlib

            mod = importlib.import_module(module_path)
            cls = getattr(mod, config_cls)
            if issubclass(cls, ServiceConfig):
                return cls.model_fields["port"].default
        except (ImportError, AttributeError, KeyError):
            pass
        return 0

    # Skeleton: CLI + runnable services first; optional wiring (shield/zero/redis) last.
    unified_config = {
        "cli": {
            "default_target": "local",
        },
        "brain": {
            "host": ServiceConfig.model_fields["host"].default,
            "port": _port("contextunity.brain.core.config.main", "BrainConfig"),
            "tenants": ["default_tenant"],
        },
        "router": {
            "host": ServiceConfig.model_fields["host"].default,
            "port": _port("contextunity.router.core.config.main", "RouterConfig"),
            "default_model": "gemini-2.5-flash",
        },
        "worker": {
            "host": ServiceConfig.model_fields["host"].default,
            "port": _port("contextunity.worker.config", "WorkerConfig"),
            "worker_engine": "huey",
        },
        "view": {
            "port": 8300,
        },
        "shield": {
            "enabled": False,
            "url": "localhost:50054",
        },
        "zero": {
            "enabled": False,
            "url": "localhost:50053",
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
            f.write("# ContextUnity Platform Configuration\n")
            f.write("# Each section maps to a service. Per-service files (brain.yml, etc.) override these.\n\n")
            f.write("# Optional wiring (shield, zero, redis) — kept at the bottom of this file.\n")
            f.write("# Strict rule: integrations are OFF unless enabled: true.\n")
            f.write("# If enabled: true for shield/zero, url must be non-empty (host:port).\n")
            f.write("# A url alone never enables wiring; omit extra keys — unknown keys are rejected.\n\n")
            yaml_text = yaml.dump(unified_config, default_flow_style=False, sort_keys=False)
            yaml_text = yaml_text.replace(
                "redis:\n  enabled: false\n",
                "redis:\n  enabled: false\n  # url: redis://localhost:6379/0  # use rediss:// for TLS\n",
            )
            f.write(yaml_text)
        if config_existed:
            console.print(f"[green]Overwritten {config_file}[/green]")
        else:
            console.print(f"[green]Created {config_file}[/green]")

    # Also create a default .env in the current working directory (where the command is run)
    cwd_env = Path.cwd() / ".env"
    env_existed = cwd_env.exists()
    write_env = True
    if env_existed and not yes:
        write_env = typer.confirm(
            f"Env file already exists: {cwd_env}\nOverwrite .env file?",
            default=True,
        )

    if not env_existed or write_env:
        with open(cwd_env, "w", encoding="utf-8") as f:
            f.write("# ContextUnity Local Environment Variables\n")
            f.write("# Automatically loaded by tools and services\n")
            f.write(f"CU_CONFIG_DIR={target_dir.absolute()}\n")
            f.write("CU_LOCAL_MODE=1\n")
            f.write("\n")
            f.write("# Redis encryption key for project secrets stored in Redis.\n")
            f.write(
                '# Generate with: python -c "import secrets,base64; print(base64.b64encode(secrets.token_bytes(32)).decode())"\n'
            )
            f.write("# REDIS_SECRET_KEY=\n")
        if env_existed:
            console.print(f"[green]Overwritten default .env: {cwd_env}[/green]")
        else:
            console.print(f"[green]Created default .env: {cwd_env}[/green]")
    else:
        console.print(f"[yellow]Skipped existing .env: {cwd_env}[/yellow]")

    console.print("\n[bold cyan]Next step:[/bold cyan] Run [bold]contextunity up[/bold] to start the local platform.")


@config_app.command("show")
def config_show(
    json: bool = typer.Option(False, "--json", help="Output in JSON format."),
    show_secrets: bool = typer.Option(
        False,
        "--show-secrets",
        help="Show full secret values (default: masked in output).",
    ),
) -> None:
    """Show resolved profiles and configuration status."""
    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local_supervisor import LocalSupervisor
    from contextunity.core.config import get_env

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
        zero_url = _display_value("url", cli_config.zero.url, show_secrets=show_secrets)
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
                    "zero": {
                        "enabled": cli_config.zero.enabled,
                        "url": zero_url or "",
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
            f"[bold]Configuration Status[/bold]\n\n"
            f"CU_CONFIG_DIR: [cyan]{config_dir_env or 'Not set'}[/cyan]\n"
            f"Resolved Config Dir: [green]{target_dir}[/green]\n"
            f"Found Configs: [cyan]{', '.join(found_files) if found_files else 'None'}[/cyan]\n"
            f"Redis: [cyan]{'enabled' if cli_config.redis.enabled else 'disabled'}[/cyan]\n"
            f"Shield (external): [cyan]{'enabled' if cli_config.shield.enabled else 'disabled'}[/cyan], "
            f"url=[green]{_display_value('url', cli_config.shield.url, show_secrets=show_secrets) or '(empty)'}[/green]\n"
            f"Zero (external): [cyan]{'enabled' if cli_config.zero.enabled else 'disabled'}[/cyan], "
            f"url=[green]{_display_value('url', cli_config.zero.url, show_secrets=show_secrets) or '(empty)'}[/green]\n",
            title="ContextUnity Config",
        )
    )

    console.print("\n[bold]Security[/bold]")
    security = cli_config.security.model_dump()
    if not security:
        console.print("  [dim](none)[/dim]")
    else:
        for key, val in security.items():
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
