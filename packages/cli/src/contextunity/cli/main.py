"""ContextUnity CLI — unified entry point.
Provides `contextunity` command for local development:
  contextunity up        — start all services (Brain, Router, Worker)
  contextunity status    — check running services
  contextunity stop      — stop all services
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from contextunity.cli.command_contracts import list_command_contracts, render_contracts_markdown
from contextunity.cli.commands.agent import agent_app
from contextunity.cli.commands.auth import auth_app
from contextunity.cli.commands.brain import brain_app
from contextunity.cli.commands.config import config_app
from contextunity.cli.commands.debug import debug_app
from contextunity.cli.commands.fault_spool import fault_spool_app
from contextunity.cli.commands.forge import forge_app
from contextunity.cli.commands.local_auth import local_auth_app
from contextunity.cli.commands.local_data import local_data_app
from contextunity.cli.commands.memory import memory_app
from contextunity.cli.commands.router import router_app
from contextunity.cli.commands.tenant import tenant_app
from contextunity.cli.invocation import begin_cli_invocation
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
    config_dir: Annotated[
        str | None,
        typer.Option("--config-dir", help="Path to the directory containing configuration files."),
    ] = None,
) -> None:
    """Global callback — passes CLI-level options to subcommands via context."""
    begin_cli_invocation(ctx, config_dir)


logger = get_contextunit_logger(__name__)


@app.command()
def up() -> None:
    """Start local platform with config-driven Redis/Shield wiring."""
    target = "local"

    try:
        from contextunity.cli.config import get_cli_config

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
        _local_up()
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


local_app = typer.Typer(help="Manage the local zero-infra platform.")
app.add_typer(local_app, name="local")
local_app.add_typer(local_auth_app, name="auth")
local_app.add_typer(local_data_app)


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
    from contextunity.cli.local.credentials_gate import ensure_local_auth_ready
    from contextunity.core.exceptions import ConfigurationError, SecurityError

    config_init(yes=yes)

    if skip_auth:
        console.print("[yellow]Skipped operator login (--skip-auth).[/yellow]")
    else:
        try:
            ensure_local_auth_ready(profile="local")
            console.print("[green]✓ Local operator credentials ready (profile=local)[/green]")
        except (ConfigurationError, SecurityError) as exc:
            console.print(f"[red]Operator login failed:[/red] {exc}")
            console.print("Fix CU_PLATFORM_SECRET, then run [bold]contextunity local auth login[/bold].")
            raise typer.Exit(1) from exc

    console.print("\n[bold cyan]Next:[/bold cyan] [bold]contextunity local up[/bold]")


@local_app.command("up")
def local_up_command(
    profile: Annotated[
        str | None,
        typer.Option("--profile", help="Stored local operator profile used only for credential readiness."),
    ] = None,
) -> None:
    """Start the fully local, foreground platform supervisor."""
    _local_up(profile=profile)


def _local_up(*, profile: str | None = None) -> None:
    """Run the foreground supervisor after preparing only its selected credential profile."""
    from contextunity.cli.local.credentials_gate import ensure_local_auth_ready
    from contextunity.cli.local.systemd import validate_local_profile_name

    if profile is not None:
        validate_local_profile_name(profile)
    ensure_local_auth_ready(profile=profile)

    from contextunity.cli.local.dev_mode import dev_mode_enabled

    dev_mode = dev_mode_enabled()

    import asyncio

    from contextunity.cli.local import LocalSupervisor

    supervisor = LocalSupervisor(dev_mode=dev_mode)
    try:
        asyncio.run(supervisor.run_forever())
    except KeyboardInterrupt:
        pass  # Handled inside supervisor


def _local_systemd_profile(profile: str | None) -> str:
    from contextunity.core.config import resolve_operator_profile

    return profile or resolve_operator_profile(default="local")


@local_app.command("start")
def local_start_command(
    profile: Annotated[str | None, typer.Option("--profile", help="Local operator profile instance.")] = None,
) -> None:
    """Install and start one validated current-user local unit."""
    from contextunity.cli.local.systemd import UserSystemdManager

    try:
        unit = UserSystemdManager().start(_local_systemd_profile(profile))
    except ConfigurationError as exc:
        console.print(f"[red]Local start rejected:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(f"[green]Started {unit}[/green]")


@local_app.command("status")
def local_status_command(
    profile: Annotated[str | None, typer.Option("--profile", help="Local operator profile instance.")] = None,
) -> None:
    """Show one validated current-user local unit's state."""
    from contextunity.cli.local.systemd import UserSystemdManager

    try:
        state = UserSystemdManager().status(_local_systemd_profile(profile))
    except ConfigurationError as exc:
        console.print(f"[red]Local status rejected:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(state)


@local_app.command("stop")
def local_stop_command(
    profile: Annotated[str | None, typer.Option("--profile", help="Local operator profile instance.")] = None,
) -> None:
    """Stop one validated current-user local unit."""
    from contextunity.cli.local.systemd import UserSystemdManager

    try:
        unit_profile = _local_systemd_profile(profile)
        UserSystemdManager().stop(unit_profile)
    except ConfigurationError as exc:
        console.print(f"[red]Local stop rejected:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(f"[green]Stopped local profile {unit_profile}[/green]")


@app.command()
def tui(
    profile: Annotated[
        str | None,
        typer.Option("--profile", help="Stored local platform-admin operator profile."),
    ] = None,
    endpoint: Annotated[
        str | None,
        typer.Option("--endpoint", help="Explicit loopback Router host:port override."),
    ] = None,
) -> None:
    """Attach a read-only TUI to one verified local platform target."""
    from contextunity.cli.local.tui_target import LocalTuiTargetResolver
    from contextunity.cli.tui import run_tui

    try:
        target = LocalTuiTargetResolver().resolve(profile=profile, endpoint=endpoint)
    except ConfigurationError as exc:
        console.print(f"[red]TUI target rejected:[/red] {exc}")
        raise typer.Exit(1) from exc
    run_tui(target)


@app.command()
def status(
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Emit the typed service-health view as JSON."),
    ] = False,
    watch: Annotated[
        bool,
        typer.Option("--watch", help="Continuously reconcile full service-health state."),
    ] = False,
) -> None:
    """Report service liveness and degradation; exit 1 when undetermined or a local service is not serving.

    ``--watch`` repeats until interrupted and exits with the result of its last reading.
    """
    import asyncio
    import json

    from contextunity.cli.config import get_cli_config
    from contextunity.cli.local import LocalSupervisor, redact_endpoint_for_display
    from contextunity.cli.service_health import (
        HEALTH_UNAVAILABLE_MESSAGE,
        describe_health_row,
        health_is_determined_and_serving,
        read_service_health,
    )
    from contextunity.core.service_health.models import ServiceHealthView
    from contextunity.core.service_health.reader import ServiceHealthReader

    healthy = False

    async def _run() -> None:
        nonlocal healthy
        config = get_cli_config()
        reader = ServiceHealthReader(config)
        try:
            while True:
                rows = await read_service_health(reader, config)
                if json_output:
                    typer.echo(json.dumps([row.model_dump(mode="json") for row in rows], sort_keys=True))
                elif not rows:
                    console.print(HEALTH_UNAVAILABLE_MESSAGE)
                else:
                    console.print("[bold green]Service Health:[/bold green]")
                    for row in rows:
                        console.print(f"- {describe_health_row(row)}", markup=False, soft_wrap=True)
                        if isinstance(row, ServiceHealthView):
                            for signal in row.signals:
                                console.print(f"  - {signal.severity}: {signal.code.value} x{signal.count}")
                healthy = health_is_determined_and_serving(rows)
                if not watch:
                    return
                await asyncio.sleep(2)
        finally:
            await reader.aclose()

    try:
        asyncio.run(_run())
    except KeyboardInterrupt:
        pass  # --watch ends on interrupt; the exit code reflects the last reading.

    if not json_output and not watch:
        external = LocalSupervisor.get_external_services_status()
        if external:
            console.print("\n[bold]External Services[/bold]")
            for name, endpoint, ok, detail in external:
                display_endpoint = redact_endpoint_for_display(endpoint)
                color = "green" if ok else "yellow"
                console.print(f"- [{color}]{name}[/{color}] {display_endpoint} ({detail})")
    if not healthy:
        raise typer.Exit(1)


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
        fmt = format.strip().lower()
        if fmt not in {"markdown", "json"}:
            console.print("[red]Invalid --format. Use 'markdown' or 'json'.[/red]")
            raise typer.Exit(1)

        output_path = Path(out).expanduser()
        output_path.parent.mkdir(parents=True, exist_ok=True)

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
        typer.echo(json_lib.dumps(payload, indent=2))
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


app.add_typer(config_app, name="config")

app.add_typer(auth_app, name="auth")
app.add_typer(forge_app, name="forge")
app.add_typer(debug_app, name="debug")
app.add_typer(fault_spool_app, name="fault-spool")
app.add_typer(router_app, name="router")

app.add_typer(tenant_app, name="tenant")
app.add_typer(agent_app, name="agent")
app.add_typer(brain_app, name="brain")
app.add_typer(memory_app, name="memory")

if __name__ == "__main__":
    app()
