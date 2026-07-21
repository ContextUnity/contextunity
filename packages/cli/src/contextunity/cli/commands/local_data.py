"""Local Brain data and diagnostic commands."""

from __future__ import annotations

from typing import Annotated

import typer
from contextunity.core.narrowing import as_json_dict_list
from rich.console import Console

local_data_app = typer.Typer()
console = Console()


@local_data_app.command("brain-export")
def local_brain_export(
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output directory for the portable archive."),
    ] = "./brain-export",
    tenant: Annotated[
        list[str] | None,
        typer.Option("--tenant", "-t", help="Tenant IDs to export (repeatable; at least one required)."),
    ] = None,
    db_path: Annotated[
        str | None,
        typer.Option("--db-path", help="Path to local SQLite brain database."),
    ] = None,
) -> None:
    """Export local Brain data to the current portable archive format."""
    import asyncio
    from pathlib import Path

    from contextunity.brain.storage.portable import BrainPortableArchiveWriter
    from contextunity.brain.storage.sqlite import SqliteBrainStore

    if db_path is None:
        from contextunity.brain.core.config import get_core_config as get_brain_config

        db_path = get_brain_config().sqlite_path
    db = Path(db_path).expanduser()
    if not db.exists():
        console.print(f"[red]Database not found: {db}[/red]")
        raise typer.Exit(1)

    store = SqliteBrainStore(db_path=str(db))
    writer = BrainPortableArchiveWriter(Path(output))
    if not tenant:
        raise typer.BadParameter("at least one explicit tenant is required", param_hint="--tenant")
    manifest = asyncio.run(writer.export(store, tenant_ids=tenant))

    console.print(f"[green]✓ Archive exported to {output}[/green]")
    console.print(f"  Tenants: {manifest.tenants}")
    for rtype, count in sorted(manifest.record_counts.items()):
        console.print(f"  {rtype}: {count}")


@local_data_app.command("brain-validate")
def local_brain_validate(
    archive: Annotated[str, typer.Argument(help="Path to the portable archive directory.")],
) -> None:
    """Validate a portable Brain archive before import."""
    from pathlib import Path

    from contextunity.brain.storage.portable import BrainPortableArchiveReader

    reader = BrainPortableArchiveReader(Path(archive))
    errors = reader.validate()
    if errors:
        console.print(f"[red]✗ Archive invalid ({len(errors)} errors):[/red]")
        for error in errors:
            console.print(f"  • {error}")
        raise typer.Exit(1)

    console.print("[green]✓ Archive is valid[/green]")
    if reader.manifest:
        console.print(f"  Tenants: {reader.manifest.tenants}")
        console.print(f"  Records: {reader.manifest.record_counts}")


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
            if len(as_json_dict_list(read.get("records"))) != 1:
                console.print(f"[red]✗ Blackboard read did not return the written record: {read!r}[/red]")
                raise typer.Exit(1)
            console.print("[green]✓ Blackboard write/read round trip succeeded[/green]")
            console.print(f"  Brain: {client.resolve_brain_url()}")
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
