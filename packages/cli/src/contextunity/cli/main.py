"""ContextUnity CLI — unified entry point.
Provides `contextunity` command for local development:
  contextunity up        — start all services (Brain, Router, Worker)
  contextunity status    — check running services
  contextunity stop      — stop all services
"""

from __future__ import annotations

import os
from pathlib import Path

import typer
from contextunity.cli.command_contracts import list_command_contracts, render_contracts_markdown
from contextunity.cli.commands.config import config_app
from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from rich.console import Console

app = typer.Typer(
    name="contextunity",
    help="ContextUnity CLI for local services and external integrations.",
    no_args_is_help=True,
    context_settings={"help_option_names": ["-h", "--help"]},
)
console = Console()


@app.command()
def version() -> None:
    """Show ContextUnity version."""
    from contextunity.cli import __version__

    console.print(f"ContextUnity CLI v{__version__}")


@app.callback()
def main_callback(
    ctx: typer.Context,
    config_dir: str | None = typer.Option(
        None,
        "--config-dir",
        help="Path to the directory containing configuration files.",
    ),
) -> None:
    """Global callback — passes CLI-level options to subcommands via context.

    Args:
        ctx (typer.Context): The ctx parameter.
        config_dir (str | None): The config dir parameter.
    """
    ctx.ensure_object(dict)
    if config_dir:
        ctx.obj["config_dir"] = config_dir


logger = get_contextunit_logger(__name__)


@app.command()
def up(
    ctx: typer.Context,
    reload: bool = typer.Option(
        False,
        "--reload",
        "-r",
        help="Auto-reload services on code changes (dev mode).",
    ),
    tui: bool = typer.Option(
        False,
        "--tui",
        help="Launch TUI with per-service log tabs.",
    ),
) -> None:
    """Start local platform with config-driven Redis/Shield wiring.

    Args:
        ctx (typer.Context): The ctx parameter.
        reload (bool): The reload parameter.
        tui (bool): The tui parameter.
    """
    config_dir = (ctx.obj or {}).get("config_dir")
    target = "local"

    try:
        from contextunity.cli.config import get_cli_config, reset_cli_config

        # If explicit config_dir provided, reset singleton so factory re-reads
        if config_dir:
            os.environ["CU_CONFIG_DIR"] = config_dir  # nosec — CLI bootstrap override
            reset_cli_config()

        config = get_cli_config()
        target = config.cli.default_target
    except ConfigurationError as exc:
        logger.error_exc("Configuration error while loading CLI config", exc=exc)
        console.print(f"[red]Configuration Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    except Exception as exc:
        logger.error_exc("Failed to load cli configuration during up command", exc=exc)
        console.print("[yellow]Warning: Could not load cli configuration. Falling back to default target.[/yellow]")

    if target == "local":
        console.print("[cyan]Resolved target: local up[/cyan]")
        _local_up(reload=reload, tui=tui)
    elif target.startswith("stack:"):
        console.print(
            f"[red]Error: Target '{target}' requires stack deployment, which is not "
            "supported by plain 'contextunity up'.[/red]"
        )
        raise typer.Exit(1)
    else:
        console.print(f"[red]Error: Unknown target: {target}. Valid targets are 'local' or 'stack:*'.[/red]")
        raise typer.Exit(1)


# --- Local Sub-commands ---
local_app = typer.Typer(help="Manage the local zero-infra platform.")
app.add_typer(local_app, name="local")


@local_app.command("up")
def local_up_command(
    reload: bool = typer.Option(
        False,
        "--reload",
        "-r",
        help="Auto-reload services on code changes (dev mode).",
    ),
    tui: bool = typer.Option(
        False,
        "--tui",
        help="Launch TUI with per-service log tabs.",
    ),
) -> None:
    """Start the fully local, gracefully degraded platform.

    Args:
        reload (bool): The reload parameter.
        tui (bool): The tui parameter.
    """
    _local_up(reload=reload, tui=tui)


def _local_up(*, reload: bool = False, tui: bool = False) -> None:
    """local up."""
    if tui:
        from contextunity.cli.tui import run_tui

        # TUI always watches for changes — it's a dev dashboard
        run_tui(reload=True)
        return

    import asyncio

    from contextunity.cli.local import LocalSupervisor

    supervisor = LocalSupervisor(reload=reload)
    try:
        asyncio.run(supervisor.run_forever())
    except KeyboardInterrupt:
        pass  # Handled inside supervisor


@local_app.command("brain-export")
def local_brain_export(
    output: str = typer.Option(
        "./brain-export-v1",
        "--output",
        "-o",
        help="Output directory for the portable archive.",
    ),
    tenant: list[str] = typer.Option(
        ["default"],
        "--tenant",
        "-t",
        help="Tenant IDs to export (repeatable).",
    ),
    db_path: str = typer.Option(
        "~/.contextunity/brain_local.sqlite3",
        "--db-path",
        help="Path to local SQLite brain database.",
    ),
) -> None:
    """Export local Brain data to a portable archive (v1).

    Args:
        output (str): The output parameter.
        tenant (list[str]): The tenant parameter.
        db_path (str): The db path parameter.
    """
    import asyncio
    from pathlib import Path

    from contextunity.brain.storage.portable import (
        BrainPortableArchiveWriter,
    )
    from contextunity.brain.storage.sqlite import SqliteVecStorageBackend

    db = Path(db_path).expanduser()
    if not db.exists():
        console.print(f"[red]Database not found: {db}[/red]")
        raise typer.Exit(1)

    store = SqliteVecStorageBackend(db_path=str(db))
    writer = BrainPortableArchiveWriter(Path(output))

    manifest = asyncio.run(writer.export(store, tenant_ids=tenant))

    console.print(f"[green]✓ Archive exported to {output}[/green]")
    console.print(f"  Tenants: {manifest.tenants}")
    for rtype, count in sorted(manifest.record_counts.items()):
        console.print(f"  {rtype}: {count}")


@local_app.command("brain-validate")
def local_brain_validate(
    archive: str = typer.Argument(
        ...,
        help="Path to the portable archive directory.",
    ),
) -> None:
    """Validate a portable Brain archive before import.

    Args:
        archive (str): The archive parameter.
    """
    from pathlib import Path

    from contextunity.brain.storage.portable import (
        BrainPortableArchiveReader,
    )

    reader = BrainPortableArchiveReader(Path(archive))
    errors = reader.validate()

    if errors:
        console.print(f"[red]✗ Archive invalid ({len(errors)} errors):[/red]")
        for err in errors:
            console.print(f"  • {err}")
        raise typer.Exit(1)

    console.print("[green]✓ Archive is valid[/green]")
    if reader.manifest:
        console.print(f"  Format: {reader.manifest.format}")
        console.print(f"  Tenants: {reader.manifest.tenants}")
        console.print(f"  Records: {reader.manifest.record_counts}")


@local_app.command("create-view-admin")
def local_create_view_admin() -> None:
    """Create a Django superuser for the local View admin panel."""
    import subprocess
    import sys
    from pathlib import Path

    env = os.environ.copy()
    env["CU_LOCAL_MODE"] = "1"

    view_cwd = Path.cwd() / "services" / "view"
    cwd = str(view_cwd) if view_cwd.exists() else None

    cmd = (
        "import os; "
        "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings'); "
        "from django.core.management import execute_from_command_line; "
        "execute_from_command_line(['django-admin', 'createsuperuser'])"
    )
    result = subprocess.run(
        [sys.executable, "-c", cmd],
        cwd=cwd,
        env=env,
    )
    raise typer.Exit(result.returncode)


@app.command()
def status() -> None:
    """Check running services and external integrations."""
    from contextunity.cli.local import LocalSupervisor, redact_endpoint_for_display
    from contextunity.core.discovery import discover_services

    services = discover_services()
    external = LocalSupervisor.get_external_services_status()

    if not services:
        console.print("No services currently registered in Redis.")
    else:
        console.print("[bold green]Running Services:[/bold green]")
        for s in services:
            console.print(f"- [bold cyan]{s.service}[/bold cyan] ({s.instance}) at {s.endpoint}")

    if external:
        console.print("\n[bold]External Services[/bold]")
        for name, endpoint, ok, detail in external:
            display_endpoint = redact_endpoint_for_display(endpoint)
            if ok:
                console.print(f"- [green]{name}[/green] {display_endpoint} ({detail})")
            else:
                console.print(f"- [yellow]{name}[/yellow] {display_endpoint} ({detail})")


@app.command("contracts")
def contracts(
    json: bool = typer.Option(
        False,
        "--json",
        help="Output contracts in JSON format.",
    ),
    out: str | None = typer.Option(
        None,
        "--out",
        "-o",
        help="Write contracts export to a manual file path.",
    ),
    format: str = typer.Option(
        "markdown",
        "--format",
        help="Export format for --out: markdown or json.",
    ),
) -> None:
    """Show typed command behavior contracts for implemented CLI commands.

    Args:
        json (bool): The json parameter.
        out (str | None): The out parameter.
        format (str): The format parameter.
    """
    command_contracts = list_command_contracts()
    if out:
        output_path = Path(out).expanduser()
        output_path.parent.mkdir(parents=True, exist_ok=True)

        fmt = format.strip().lower()
        if fmt not in {"markdown", "json"}:
            console.print("[red]Invalid --format. Use 'markdown' or 'json'.[/red]")
            raise typer.Exit(1)

        if fmt == "json":
            import json as json_lib

            payload = [contract.model_dump(mode="json") for contract in command_contracts]
            output_path.write_text(json_lib.dumps(payload, indent=2) + "\n", encoding="utf-8")
        else:
            output_path.write_text(render_contracts_markdown(command_contracts), encoding="utf-8")

        console.print(f"[green]✓ Contracts exported to {output_path} ({fmt})[/green]")
        return

    if json:
        import json as json_lib

        payload = [contract.model_dump(mode="json") for contract in command_contracts]
        console.print(json_lib.dumps(payload, indent=2))
        return

    console.print("[bold green]CLI Command Contracts[/bold green]")
    for contract in command_contracts:
        console.print(f"\n[bold cyan]{contract.command}[/bold cyan]")
        console.print(f"  capability: {contract.capability}")
        console.print(f"  owner: {contract.service_owner}")
        console.print(f"  api: {contract.api_path}")
        console.print(f"  tenant: {contract.tenant_behavior}")
        console.print(f"  output: {', '.join(contract.output_modes)}")
        console.print(f"  events: {contract.event_behavior}")
        console.print(f"  local parity: {'yes' if contract.local_parity else 'no'}")
        console.print(f"  failure: {contract.failure_behavior}")
        console.print(f"  phase: {contract.phase}")


# --- Config Sub-commands ---
app.add_typer(config_app, name="config")

if __name__ == "__main__":
    app()
