"""Authorized operator commands for the Router-local FaultSpool."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from contextunity.cli.client import CLIClient
from rich.console import Console

fault_spool_app = typer.Typer(
    name="fault-spool",
    help="Inspect and operate the current Router instance's local UDB delivery spool.",
    no_args_is_help=True,
)
console = Console()


def _client(profile: str | None, router_url: str | None, token: str | None) -> CLIClient:
    return CLIClient(profile=profile, router_url=router_url, token=token)


@fault_spool_app.command("status")
def status(
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    router_url: Annotated[str | None, typer.Option("--router-url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Read bounded tenant-free state; this command cannot trigger replay."""
    asyncio.run(_status(profile, router_url, token, as_json))


async def _status(profile: str | None, router_url: str | None, token: str | None, as_json: bool) -> None:
    router = _client(profile, router_url, token).router()
    try:
        result = await router.get_fault_spool_status()
    finally:
        await router.close()
    _print(result.model_dump(mode="json"), as_json)


@fault_spool_app.command("list")
def list_records(
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    router_url: Annotated[str | None, typer.Option("--router-url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    limit: Annotated[int, typer.Option("--limit")] = 20,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """List at most 100 sanitized records; tenant and delivery payload stay server-side."""
    asyncio.run(_list_records(profile, router_url, token, limit, as_json))


async def _list_records(
    profile: str | None,
    router_url: str | None,
    token: str | None,
    limit: int,
    as_json: bool,
) -> None:
    router = _client(profile, router_url, token).router()
    try:
        records = await router.list_fault_spool_records(limit=limit)
    finally:
        await router.close()
    _print({"records": [record.model_dump(mode="json") for record in records]}, as_json)


def _print(payload: object, as_json: bool) -> None:
    if as_json:
        console.print(json.dumps(payload, indent=2, default=str), soft_wrap=True)
        return
    console.print_json(json.dumps(payload, default=str))


__all__ = ["fault_spool_app"]
