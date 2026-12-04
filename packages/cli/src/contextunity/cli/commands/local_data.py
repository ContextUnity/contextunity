"""Local Brain data and diagnostic commands."""

from __future__ import annotations

from typing import Annotated

import typer
from contextunity.core.narrowing import as_json_dict_list
from rich.console import Console

local_data_app = typer.Typer()
console = Console()


@local_data_app.command("blackboard-smoke")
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
    """Prove a scoped Blackboard write/read round trip through SDK and gRPC."""
    import asyncio

    from contextunity.cli.client import CLIClient
    from contextunity.cli.operator_policy import OperatorDestination
    from contextunity.core.permissions import Permissions
    from contextunity.core.tokens import TokenBuilder

    async def _run() -> None:
        client = CLIClient(url=url)
        brain_url, operator_token = client.resolve_token(OperatorDestination.BRAIN)
        scoped_token = TokenBuilder().attenuate(
            operator_token,
            permissions=(Permissions.MEMORY_READ, Permissions.MEMORY_WRITE),
            allowed_tenants=(tenant,),
        )

        from contextunity.core.sdk import BrainClient

        brain = BrainClient(host=brain_url, token=scoped_token, tenant_id=tenant)
        try:
            written = await brain.write_blackboard(
                tenant_id=tenant,
                scope_path=f"{tenant.replace('-', '_')}.cli.smoke",
                content={"smoke_test": True},
            )
            read = await brain.read_blackboard(ids=[str(written["id"])], tenant_id=tenant)
            if len(as_json_dict_list(read.get("records"))) != 1:
                console.print(f"[red]✗ Blackboard read did not return the written record: {read!r}[/red]")
                raise typer.Exit(1)
            console.print("[green]✓ Blackboard write/read round trip succeeded[/green]")
            console.print(f"  Brain: {brain_url}")
            console.print(f"  Tenant: {tenant}")
            console.print(f"  Record id: {written['id']}")
        finally:
            await brain.close()

    asyncio.run(_run())


@local_data_app.command("create-forge-admin")
def local_create_forge_admin() -> None:
    """Explain the token-auth replacement for the retired Django admin."""
    console.print("[yellow]ContextForge does not use Django admin. Use forge token auth instead.[/yellow]")
    raise typer.Exit(0)


@local_data_app.command("create-view-admin", hidden=True)
def local_create_view_admin() -> None:
    """Deprecated View alias retained as a CLI migration message."""
    local_create_forge_admin()


__all__ = ["local_data_app"]
