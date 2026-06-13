"""forge memory — AdminGetMemoryLayerStats."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

console = Console()


async def _memory_impl(*, tenant: str | None, as_json: bool) -> None:
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        stats = await client.admin_get_memory_layer_stats(tenant_id=tenant)

    if as_json:
        console.print(json.dumps({"layer_stats": stats, "tenant": tenant}, indent=2, default=str))
        return

    table = Table(title="Memory Layer Stats")
    table.add_column("Key", style="cyan")
    table.add_column("Value", style="green")
    for key, value in sorted(stats.items()):
        table.add_row(str(key), str(value))
    console.print(table)


def register(app: typer.Typer) -> object:
    @app.command("memory")
    def memory_cmd(
        tenant: Annotated[
            str | None,
            typer.Option("--tenant", "-t", help="Tenant filter."),
        ] = None,
        as_json: Annotated[
            bool,
            typer.Option("--json", help="Emit machine-readable JSON."),
        ] = False,
    ) -> None:
        """Show memory layer statistics for a tenant."""
        asyncio.run(_memory_impl(tenant=tenant, as_json=as_json))

    return memory_cmd
