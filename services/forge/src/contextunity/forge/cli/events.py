"""forge events — AdminSearchEpisodes."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

console = Console()


async def _events_impl(
    *,
    tenant: str | None,
    session: str | None,
    hours: int,
    limit: int,
    as_json: bool,
) -> None:
    from contextunity.core.narrowing import as_json_dict_list

    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        result = await client.search_episodes(
            tenant_id=tenant,
            session_id=session,
            hours=hours,
            limit=limit,
        )

    if as_json:
        console.print(json.dumps(dict(result), indent=2, default=str))
        return

    events = as_json_dict_list(result.get("events"))
    table = Table(title="Episodic Events")
    table.add_column("ID")
    table.add_column("Session")
    table.add_column("User")
    table.add_column("Created")
    for row in events:
        table.add_row(
            str(row.get("id", "—")),
            str(row.get("session_id", "—")),
            str(row.get("user_id", "—")),
            str(row.get("created_at", "—")),
        )
    console.print(table)
    total = result.get("total", len(events))
    console.print(f"Total: {total}")


def register(app: typer.Typer) -> object:
    @app.command("events")
    def events_cmd(
        tenant: Annotated[
            str | None,
            typer.Option("--tenant", "-t", help="Tenant filter."),
        ] = None,
        session: Annotated[
            str | None,
            typer.Option("--session", "-s", help="Session filter."),
        ] = None,
        hours: Annotated[
            int,
            typer.Option("--hours", help="Time window in hours."),
        ] = 24,
        limit: Annotated[
            int,
            typer.Option("--limit", help="Max events to return."),
        ] = 50,
        as_json: Annotated[
            bool,
            typer.Option("--json", help="Emit machine-readable JSON."),
        ] = False,
    ) -> None:
        """Search episodic events."""
        asyncio.run(
            _events_impl(
                tenant=tenant,
                session=session,
                hours=hours,
                limit=limit,
                as_json=as_json,
            )
        )

    return events_cmd
