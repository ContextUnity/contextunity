"""contextunity forge — umbrella admin commands via SDK BrainAdminMixin."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from contextunity.cli.client import CLIClient
from contextunity.core.narrowing import as_json_dict_list
from rich.console import Console
from rich.table import Table

forge_app = typer.Typer(
    name="forge",
    help="Forge observability commands (remote Brain via SDK).",
    no_args_is_help=True,
)

console = Console()


def _client(
    *,
    profile: str | None,
    tenant: str | None,
    url: str | None,
    token: str | None,
) -> CLIClient:
    return CLIClient(profile=profile, tenant=tenant, url=url, token=token)


@forge_app.command("status")
def forge_status(
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    tenant: Annotated[str | None, typer.Option("--tenant", "-t")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    hours: Annotated[int, typer.Option("--hours")] = 24,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """List tenants and analytics summary."""
    asyncio.run(_forge_status_impl(profile, tenant, url, token, hours, as_json))


async def _forge_status_impl(
    profile: str | None,
    tenant: str | None,
    url: str | None,
    token: str | None,
    hours: int,
    as_json: bool,
) -> None:
    client = _client(profile=profile, tenant=tenant, url=url, token=token)
    brain = client.brain()
    try:
        tenants = await brain.list_tenants()
        analytics = await brain.get_analytics_summary(tenant_id=tenant, hours=hours)
    finally:
        await brain.close()

    if as_json:
        console.print(json.dumps({"tenants": tenants, "analytics": analytics}, indent=2, default=str), soft_wrap=True)
        return

    table = Table(title="Forge Status (umbrella CLI)")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", style="green")
    table.add_row("Brain", client.resolve_brain_url())
    table.add_row("Tenants", str(len(tenants)))
    table.add_row("Traces (window)", str(analytics.get("total_traces", "—")))
    console.print(table)


@forge_app.command("traces")
def forge_traces(
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    tenant: Annotated[str | None, typer.Option("--tenant", "-t")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    session: Annotated[str | None, typer.Option("--session", "-s")] = None,
    hours: Annotated[int, typer.Option("--hours")] = 24,
    limit: Annotated[int, typer.Option("--limit")] = 50,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Search traces or list session traces."""
    asyncio.run(_forge_traces_impl(profile, tenant, url, token, session, hours, limit, as_json))


async def _forge_traces_impl(
    profile: str | None,
    tenant: str | None,
    url: str | None,
    token: str | None,
    session: str | None,
    hours: int,
    limit: int,
    as_json: bool,
) -> None:
    client = _client(profile=profile, tenant=tenant, url=url, token=token)
    brain = client.brain()
    try:
        if session:
            traces = await brain.get_session_traces(session, tenant_id=tenant)
            payload: dict[str, object] = {"traces": traces, "session_id": session}
        else:
            payload = dict(await brain.admin_search_traces(tenant_id=tenant, hours=hours, limit=limit))
    finally:
        await brain.close()

    if as_json:
        console.print(json.dumps(payload, indent=2, default=str), soft_wrap=True)
        return

    traces = as_json_dict_list(payload.get("traces"))
    console.print(f"Traces: {len(traces)}")


@forge_app.command("memory")
def forge_memory(
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    tenant: Annotated[str | None, typer.Option("--tenant", "-t")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Memory layer statistics."""
    asyncio.run(_forge_memory_impl(profile, tenant, url, token, as_json))


async def _forge_memory_impl(
    profile: str | None,
    tenant: str | None,
    url: str | None,
    token: str | None,
    as_json: bool,
) -> None:
    client = _client(profile=profile, tenant=tenant, url=url, token=token)
    brain = client.brain()
    try:
        stats = await brain.admin_get_memory_layer_stats(tenant_id=tenant)
    finally:
        await brain.close()

    if as_json:
        console.print(json.dumps({"layer_stats": stats}, indent=2, default=str), soft_wrap=True)
        return
    console.print(json.dumps(stats, indent=2, default=str), soft_wrap=True)


@forge_app.command("conversations")
def forge_conversations(
    tenant: Annotated[str, typer.Option("--tenant", "-t")],
    user: Annotated[str, typer.Option("--user", "-u")],
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    limit: Annotated[int, typer.Option("--limit")] = 50,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Read recent tenant/user-scoped Conversation History."""
    asyncio.run(_forge_conversations_impl(profile, tenant, user, url, token, limit, as_json))


async def _forge_conversations_impl(
    profile: str | None,
    tenant: str,
    user: str,
    url: str | None,
    token: str | None,
    limit: int,
    as_json: bool,
) -> None:
    client = _client(profile=profile, tenant=tenant, url=url, token=token)
    brain = client.brain()
    try:
        records = await brain.query_conversation_history(
            tenant_id=tenant,
            projection="recent",
            user_id=user,
            limit=limit,
        )
    finally:
        await brain.close()

    if as_json:
        console.print(
            json.dumps([record.model_dump(mode="json") for record in records], indent=2),
            soft_wrap=True,
        )
        return
    console.print(f"Conversation records: {len(records)}")
