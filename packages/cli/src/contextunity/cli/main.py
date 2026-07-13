"""ContextUnity CLI — unified entry point.
Provides `contextunity` command for local development:
  contextunity up        — start all services (Brain, Router, Worker)
  contextunity status    — check running services
  contextunity stop      — stop all services
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import typer
from contextunity.cli.command_contracts import list_command_contracts, render_contracts_markdown
from contextunity.cli.commands.agent import agent_app
from contextunity.cli.commands.auth import auth_app
from contextunity.cli.commands.config import config_app
from contextunity.cli.commands.docs import docs_app
from contextunity.cli.commands.forge import forge_app
from contextunity.cli.commands.local_auth import local_auth_app
from contextunity.cli.commands.memory import memory_app
from contextunity.cli.commands.router import router_app
from contextunity.cli.commands.tenant import tenant_app
from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.narrowing import as_json_dict_list
from rich.console import Console

app = typer.Typer(
    name="contextunity",
    help="ContextUnity CLI for local services and external integrations.",
    no_args_is_help=True,
    context_settings={"help_option_names": ["-h", "--help"]},
)
console = Console()


@dataclass
class CliContext:
    """Mutable state shared across Typer subcommands."""

    config_dir: str | None = None


_CLI_STATE = CliContext()


def _cli_context(_ctx: typer.Context) -> CliContext:
    return _CLI_STATE


@app.command()
def version() -> None:
    """Show ContextUnity version."""
    from contextunity.cli import __version__

    console.print(f"ContextUnity CLI v{__version__}")


@app.callback()
def main_callback(
    _ctx: typer.Context,
    config_dir: Annotated[
        str | None,
        typer.Option("--config-dir", help="Path to the directory containing configuration files."),
    ] = None,
) -> None:
    """Global callback — passes CLI-level options to subcommands via context."""
    if config_dir is not None:
        _CLI_STATE.config_dir = config_dir


logger = get_contextunit_logger(__name__)


@app.command()
def up(
    ctx: typer.Context,
    tui: Annotated[
        bool,
        typer.Option("--tui", help="Launch TUI with per-service log tabs."),
    ] = False,
) -> None:
    """Start local platform with config-driven Redis/Shield wiring."""
    config_dir = _cli_context(ctx).config_dir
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
        _local_up(tui=tui)
    elif target.startswith("stack:"):
        console.print(
            "[red]Error: Target '"
            + target
            + "' requires stack deployment, which is not supported by plain 'contextunity up'.[/red]"
        )
        raise typer.Exit(1)
    else:
        console.print(f"[red]Error: Unknown target: {target}. Valid targets are 'local' or 'stack:*'.[/red]")
        raise typer.Exit(1)


# --- Local Sub-commands ---
local_app = typer.Typer(help="Manage the local zero-infra platform.")
app.add_typer(local_app, name="local")
local_app.add_typer(local_auth_app, name="auth")


@local_app.command("init")
def local_init_command(
    yes: Annotated[
        bool,
        typer.Option("--yes", "-y", help="Auto-confirm config overwrite prompts."),
    ] = False,
    skip_auth: Annotated[
        bool,
        typer.Option("--skip-auth", help="Skip operator login (not recommended)."),
    ] = False,
) -> None:
    """Bootstrap local development: config skeleton and operator login."""
    from contextunity.cli.commands.config import config_init
    from contextunity.cli.commands.local_auth import run_local_auth_login
    from contextunity.core.exceptions import ConfigurationError
    from contextunity.core.operator_credentials import has_active_local_operator_credentials

    config_init(yes=yes)

    if skip_auth:
        console.print("[yellow]Skipped operator login (--skip-auth).[/yellow]")
    elif has_active_local_operator_credentials("local"):
        console.print("[dim]Local operator credentials already present (profile=local).[/dim]")
    else:
        try:
            run_local_auth_login(profile="local")
            console.print("[green]✓ Local operator credentials ready (profile=local)[/green]")
        except ConfigurationError as exc:
            console.print(f"[red]Operator login failed:[/red] {exc}")
            console.print("Fix CU_PROJECT_SECRET, then run [bold]contextunity local auth login[/bold].")
            raise typer.Exit(1) from exc

    console.print("\n[bold cyan]Next:[/bold cyan] [bold]contextunity local up[/bold]")


@local_app.command("up")
def local_up_command(
    tui: Annotated[
        bool,
        typer.Option("--tui", help="Launch TUI with per-service log tabs."),
    ] = False,
) -> None:
    """Start the fully local, gracefully degraded platform."""
    _local_up(tui=tui)


def _local_up(*, tui: bool = False) -> None:
    """local up."""
    from contextunity.cli.local.credentials_gate import ensure_local_operator_credentials

    ensure_local_operator_credentials()

    from contextunity.cli.local.dev_mode import dev_mode_enabled

    dev_mode = dev_mode_enabled()

    if tui:
        from contextunity.cli.tui import run_tui

        run_tui(dev_mode=dev_mode)
        return

    import asyncio

    from contextunity.cli.local import LocalSupervisor

    supervisor = LocalSupervisor(dev_mode=dev_mode)
    try:
        asyncio.run(supervisor.run_forever())
    except KeyboardInterrupt:
        pass  # Handled inside supervisor


@local_app.command("brain-export")
def local_brain_export(
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output directory for the portable archive."),
    ] = "./brain-export",
    tenant: Annotated[
        list[str] | None,
        typer.Option("--tenant", "-t", help="Tenant IDs to export (repeatable)."),
    ] = None,
    db_path: Annotated[
        str,
        typer.Option("--db-path", help="Path to local SQLite brain database."),
    ] = "~/.contextunity/brain_local.sqlite3",
) -> None:
    """Export local Brain data to the current portable archive format."""
    import asyncio
    from pathlib import Path

    from contextunity.brain.storage.portable import (
        BrainPortableArchiveWriter,
    )
    from contextunity.brain.storage.sqlite import SqliteBrainStore

    db = Path(db_path).expanduser()
    if not db.exists():
        console.print(f"[red]Database not found: {db}[/red]")
        raise typer.Exit(1)

    store = SqliteBrainStore(db_path=str(db))
    writer = BrainPortableArchiveWriter(Path(output))

    tenant_ids = tenant if tenant else ["default"]
    manifest = asyncio.run(writer.export(store, tenant_ids=tenant_ids))

    console.print(f"[green]✓ Archive exported to {output}[/green]")
    console.print(f"  Tenants: {manifest.tenants}")
    for rtype, count in sorted(manifest.record_counts.items()):
        console.print(f"  {rtype}: {count}")


@local_app.command("brain-validate")
def local_brain_validate(
    archive: Annotated[str, typer.Argument(help="Path to the portable archive directory.")],
) -> None:
    """Validate a portable Brain archive before import."""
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
        console.print(f"  Tenants: {reader.manifest.tenants}")
        console.print(f"  Records: {reader.manifest.record_counts}")


@local_app.command("blackboard-smoke")
def local_blackboard_smoke(
    tenant: Annotated[
        str,
        typer.Option("--tenant", "-t", help="Tenant to write/read the smoke record under."),
    ] = "local-smoke",
    url: Annotated[
        str | None,
        typer.Option("--url", help="Brain gRPC endpoint (defaults to the configured local backend)."),
    ] = None,
) -> None:
    """Blackboard write/read smoke test.

    Proves the local posture end-to-end through the same SDK/gRPC contract
    service mode uses: no direct storage access, no admin bypass. Requires
    `contextunity local up` (or an equivalent Brain endpoint) to be reachable.

    The stored operator token is normally a platform-admin token
    (``admin:all``, empty ``allowed_tenants`` — universal tenant access is
    intentionally an admin-RPC-only concept, not a Blackboard one). Rather
    than use it directly, this command attenuates it down to exactly
    ``memory:read``/``memory:write`` scoped to ``--tenant`` before making any
    Brain call — least privilege for the one operation being smoke-tested,
    and it also happens to be *required*: ``ReadBlackboard`` resolves its
    tenant purely from ``token.allowed_tenants`` (token-first, no payload
    tenant_id field by design) with no ``admin:all`` bypass, so a bare
    platform-admin token cannot call it at all.
    """
    import asyncio

    from contextunity.cli.client import CLIClient
    from contextunity.core.permissions import Permissions
    from contextunity.core.tokens import TokenBuilder

    async def _run() -> None:
        client = CLIClient(url=url)
        operator_token = client.resolve_token()
        scoped_token = TokenBuilder().attenuate(
            operator_token,
            permissions=(Permissions.MEMORY_READ, Permissions.MEMORY_WRITE),
            allowed_tenants=(tenant,),
        )

        from contextunity.core.sdk import BrainClient

        brain = BrainClient(host=client.resolve_brain_url(), token=scoped_token, tenant_id=tenant)
        try:
            written = await brain.write_blackboard(
                tenant_id=tenant,
                scope_path=f"{tenant.replace('-', '_')}.cli.smoke",
                content={"smoke_test": True},
            )
            read = await brain.read_blackboard(ids=[str(written["id"])], tenant_id=tenant)
            record_count = len(as_json_dict_list(read.get("records")))
            if record_count != 1:
                console.print(f"[red]✗ Blackboard read did not return the written record: {read!r}[/red]")
                raise typer.Exit(1)
            console.print("[green]✓ Blackboard write/read round trip succeeded[/green]")
            console.print(f"  Brain: {client.resolve_brain_url()}")
            console.print(f"  Tenant: {tenant}")
            console.print(f"  Record id: {written['id']}")
        finally:
            await brain.close()

    asyncio.run(_run())


@local_app.command("create-forge-admin")
def local_create_forge_admin() -> None:
    """Deprecated alias — ContextForge uses token auth, not Django superusers."""
    console.print("[yellow]ContextForge does not use Django admin. Use forge token auth instead.[/yellow]")
    raise typer.Exit(0)


@local_app.command("create-view-admin", hidden=True)
def local_create_view_admin() -> None:
    """Deprecated: View was replaced by ContextForge."""
    local_create_forge_admin()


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
    json: Annotated[bool, typer.Option("--json", help="Output contracts in JSON format.")] = False,
    out: Annotated[
        str | None,
        typer.Option("--out", "-o", help="Write contracts export to a manual file path."),
    ] = None,
    format: Annotated[
        str,
        typer.Option("--format", help="Export format for --out: markdown or json."),
    ] = "markdown",
) -> None:
    """Show typed command behavior contracts for implemented CLI commands."""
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
            _ = output_path.write_text(json_lib.dumps(payload, indent=2) + "\n", encoding="utf-8")
        else:
            _ = output_path.write_text(render_contracts_markdown(command_contracts), encoding="utf-8")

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

# --- Auth + Forge (operator surface) ---
app.add_typer(auth_app, name="auth")
app.add_typer(forge_app, name="forge")
app.add_typer(docs_app, name="docs")
app.add_typer(router_app, name="router")

# --- Platform surface: tenant/agent/memory admin commands ---
app.add_typer(tenant_app, name="tenant")
app.add_typer(agent_app, name="agent")
app.add_typer(memory_app, name="memory")

if __name__ == "__main__":
    app()
