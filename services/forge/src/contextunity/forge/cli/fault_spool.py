"""Read-only Forge CLI inspection for the configured Router-local FaultSpool."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from rich.console import Console

console = Console()


async def _status_impl(as_json: bool) -> None:
    from contextunity.forge.data.router_fault_spool_client import RouterFaultSpoolClient

    async with RouterFaultSpoolClient() as client:
        status = await client.get_status()
    _print(status.model_dump(mode="json"), as_json)


async def _records_impl(limit: int, as_json: bool) -> None:
    from contextunity.forge.data.router_fault_spool_client import RouterFaultSpoolClient

    async with RouterFaultSpoolClient() as client:
        records = await client.list_records(limit=limit)
    _print({"records": [record.model_dump(mode="json") for record in records]}, as_json)


def _print(payload: object, as_json: bool) -> None:
    if as_json:
        console.print(json.dumps(payload, indent=2, default=str))
        return
    console.print_json(json.dumps(payload, default=str))


def register(app: typer.Typer) -> tuple[object, object]:
    """Register Forge read-only fault-spool commands; no replay/disposition command exists."""

    @app.command("fault-spool-status")
    def fault_spool_status(
        as_json: Annotated[
            bool,
            typer.Option("--json", help="Emit machine-readable JSON."),
        ] = False,
    ) -> None:
        """Read tenant-free bounded status from the configured Router instance."""
        asyncio.run(_status_impl(as_json))

    @app.command("fault-spool-records")
    def fault_spool_records(
        limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 20,
        as_json: Annotated[
            bool,
            typer.Option("--json", help="Emit machine-readable JSON."),
        ] = False,
    ) -> None:
        """Read bounded sanitized records; tenant and delivery payloads remain hidden."""
        asyncio.run(_records_impl(limit, as_json))

    return fault_spool_status, fault_spool_records


__all__ = ["register"]
