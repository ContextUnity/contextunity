"""contextunity tenant — read-only tenant admin commands via SDK BrainAdminMixin."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from contextunity.cli.client import CLIClient
from rich.console import Console
from rich.table import Table

tenant_app = typer.Typer(
    name="tenant",
    help="Tenant admin commands (remote Brain via SDK).",
    no_args_is_help=True,
)
console = Console()


def _client(profile: str | None, tenant: str | None, url: str | None, token: str | None) -> CLIClient:
    return CLIClient(profile=profile, tenant=tenant, url=url, token=token)


@tenant_app.command("list")
def tenant_list(
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """List tenants the caller may administer."""
    asyncio.run(_tenant_list_impl(profile, url, token, as_json))


async def _tenant_list_impl(profile: str | None, url: str | None, token: str | None, as_json: bool) -> None:
    client = _client(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        tenants = await brain.list_tenants()
    finally:
        await brain.close()

    if as_json:
        console.print(json.dumps({"tenants": tenants}, indent=2, default=str), soft_wrap=True)
        return

    table = Table(title="Tenants")
    table.add_column("Tenant ID", style="cyan")
    for entry in tenants:
        table.add_row(str(entry.get("tenant_id", entry)))
    console.print(table)


@tenant_app.command("stats")
def tenant_stats(
    tenant: Annotated[str, typer.Option(..., "--tenant", "-t", help="Tenant to report stats for.")],
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    hours: Annotated[int, typer.Option("--hours")] = 24,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Analytics and memory-layer stats for one tenant."""
    asyncio.run(_tenant_stats_impl(tenant, profile, url, token, hours, as_json))


async def _tenant_stats_impl(
    tenant: str,
    profile: str | None,
    url: str | None,
    token: str | None,
    hours: int,
    as_json: bool,
) -> None:
    client = _client(profile=profile, tenant=tenant, url=url, token=token)
    brain = client.brain()
    try:
        analytics = await brain.get_analytics_summary(tenant_id=tenant, hours=hours)
        memory_stats = await brain.admin_get_memory_layer_stats(tenant_id=tenant)
    finally:
        await brain.close()

    payload = {"tenant": tenant, "analytics": analytics, "memory": memory_stats}
    if as_json:
        console.print(json.dumps(payload, indent=2, default=str), soft_wrap=True)
        return

    table = Table(title=f"Tenant Stats — {tenant}")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="green")
    table.add_row("Traces (window)", str(analytics.get("total_traces", "—")))
    table.add_row("Memory layers", str(len(memory_stats)))
    console.print(table)


__all__ = ["tenant_app"]
