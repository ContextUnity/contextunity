"""forge traces — AdminSearchTraces / AdminGetSessionTraces."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

console = Console()


async def _traces_impl(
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
        if session:
            traces = await client.get_session_traces(session, tenant_id=tenant)
            payload: dict[str, object] = {
                "traces": traces,
                "session_id": session,
                "total": len(traces),
            }
        else:
            result = await client.admin_search_traces(
                tenant_id=tenant,
                hours=hours,
                limit=limit,
            )
            payload = dict(result)

    if as_json:
        console.print(json.dumps(payload, indent=2, default=str))
        return

    traces = as_json_dict_list(payload.get("traces"))
    table = Table(title="Traces")
    table.add_column("ID")
    table.add_column("Agent")
    table.add_column("Graph")
    table.add_column("Timing (ms)")
    for row in traces:
        table.add_row(
            str(row.get("id", row.get("trace_id", "—"))),
            str(row.get("agent_id", "—")),
            str(row.get("graph_name", "—")),
            str(row.get("timing_ms", "—")),
        )
    console.print(table)
    total = payload.get("total", len(traces))
    console.print(f"Total: {total}")


def register(app: typer.Typer) -> object:
    @app.command("traces")
    def traces_cmd(
        tenant: Annotated[
            str | None,
            typer.Option("--tenant", "-t", help="Tenant filter (required unless admin:all)."),
        ] = None,
        session: Annotated[
            str | None,
            typer.Option("--session", "-s", help="Switch to AdminGetSessionTraces."),
        ] = None,
        hours: Annotated[
            int,
            typer.Option("--hours", help="Time window in hours."),
        ] = 24,
        limit: Annotated[
            int,
            typer.Option("--limit", help="Max traces to return."),
        ] = 50,
        as_json: Annotated[
            bool,
            typer.Option("--json", help="Emit machine-readable JSON."),
        ] = False,
    ) -> None:
        """Search agent traces or list traces for a session."""
        asyncio.run(
            _traces_impl(
                tenant=tenant,
                session=session,
                hours=hours,
                limit=limit,
                as_json=as_json,
            )
        )

    return traces_cmd
