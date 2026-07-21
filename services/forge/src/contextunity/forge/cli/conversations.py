"""Bounded Forge Conversation History operator query."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

console = Console()


async def _conversations_impl(*, tenant: str, user: str, limit: int, as_json: bool) -> None:
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        records = await client.query_conversation_history(
            tenant_id=tenant,
            projection="recent",
            user_id=user,
            limit=limit,
        )
    if as_json:
        console.print(json.dumps(records, indent=2, default=str))
        return
    table = Table(title="Conversation History")
    for label in ("Record", "Role", "Kind", "Session", "Created"):
        table.add_column(label)
    for record in records:
        table.add_row(
            str(record.get("record_id", "—")),
            str(record.get("role", "—")),
            str(record.get("kind", "—")),
            str(record.get("session_id", "—")),
            str(record.get("created_at", "—")),
        )
    console.print(table)


def register(app: typer.Typer) -> object:
    @app.command("conversations")
    def conversations_cmd(
        tenant: Annotated[str, typer.Option("--tenant", "-t")],
        user: Annotated[str, typer.Option("--user", "-u")],
        limit: Annotated[int, typer.Option("--limit", min=1, max=500)] = 50,
        as_json: Annotated[bool, typer.Option("--json")] = False,
    ) -> None:
        """Read recent tenant/user-scoped Conversation History."""
        asyncio.run(_conversations_impl(tenant=tenant, user=user, limit=limit, as_json=as_json))

    return conversations_cmd
