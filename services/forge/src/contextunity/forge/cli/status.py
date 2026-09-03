"""forge status — ListTenants + AdminGetAnalyticsSummary."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

console = Console()


async def _status_impl(*, tenant: str | None, hours: int, as_json: bool) -> None:
    from contextunity.core.service_health.reader import ServiceHealthReader

    from contextunity.forge.config import get_config
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        tenants = await client.list_tenants()
        analytics = await client.get_analytics_summary(tenant_id=tenant, hours=hours)
    service_health_reader = ServiceHealthReader(get_config())
    try:
        service_health = await service_health_reader.read()
    finally:
        await service_health_reader.aclose()

    if as_json:
        console.print(
            json.dumps(
                {
                    "tenants": tenants,
                    "analytics": analytics,
                    "tenant_filter": tenant,
                    "service_health": [view.model_dump(mode="json") for view in service_health],
                },
                indent=2,
                default=str,
            )
        )
        return

    table = Table(title="Forge Status")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="green")
    table.add_row("Brain", "ONLINE")
    table.add_row("Tenants", str(len(tenants)))
    trace_count = analytics.get("total_traces", analytics.get("traces_24h", "—"))
    table.add_row("Traces (window)", str(trace_count))
    table.add_row("MCP", "stdio ready")
    for view in service_health:
        identity = view.identity
        if identity is not None:
            table.add_row(
                f"{identity.service}/{identity.instance}",
                f"liveness={view.liveness}; degradation={view.degradation}",
            )
    console.print(table)

    if tenants:
        tenant_table = Table(title="Tenants")
        tenant_table.add_column("ID")
        tenant_table.add_column("Trace count")
        for row in tenants:
            tenant_table.add_row(str(row.get("id", "—")), str(row.get("trace_count", "—")))
        console.print(tenant_table)


def register(app: typer.Typer) -> object:
    @app.command("status")
    def status_cmd(
        tenant: Annotated[
            str | None,
            typer.Option("--tenant", "-t", help="Optional tenant filter for analytics."),
        ] = None,
        hours: Annotated[
            int,
            typer.Option("--hours", help="Analytics time window in hours."),
        ] = 24,
        as_json: Annotated[
            bool,
            typer.Option("--json", help="Emit machine-readable JSON."),
        ] = False,
    ) -> None:
        """Show Brain connectivity, tenant count, and analytics summary."""
        asyncio.run(_status_impl(tenant=tenant, hours=hours, as_json=as_json))

    return status_cmd
