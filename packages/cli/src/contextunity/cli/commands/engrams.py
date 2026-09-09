"""Operator commands for curated Brain Engrams."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer
from contextunity.cli import client as cli_client
from contextunity.core.search_cells import SearchScope
from rich.console import Console

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from contextunity.core.engrams import EngramCommand, EngramRecord, ProposeEngramInput


# This permits the approved 256 KiB Markdown envelope plus reference metadata
# without treating a CLI file-size guard as an SDK payload contract.
_MAX_ENGRAM_INPUT_BYTES = 1024 * 1024

engrams_app = typer.Typer(
    name="engrams",
    help="Propose, curate, and inspect authorized Brain Engrams.",
    no_args_is_help=True,
)
console = Console()


def _load_engram_input(input_path: Path) -> str:
    """Read one bounded UTF-8 Engram envelope before SDK validation."""
    if not input_path.is_file():
        raise typer.BadParameter("--input must name a readable file")
    try:
        with input_path.open("rb") as input_file:
            raw_input = input_file.read(_MAX_ENGRAM_INPUT_BYTES + 1)
    except OSError as exc:
        raise typer.BadParameter("Could not read --input") from exc
    if len(raw_input) > _MAX_ENGRAM_INPUT_BYTES:
        raise typer.BadParameter("--input exceeds the 1 MiB local safety limit")
    try:
        return raw_input.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise typer.BadParameter("--input must be UTF-8") from exc


def _load_engram_command(input_path: Path) -> EngramCommand:
    """Validate a local curation command with the typed SDK model."""
    from contextunity.core.engrams import EngramCommand
    from pydantic import ValidationError

    try:
        return EngramCommand.model_validate_json(_load_engram_input(input_path), strict=True)
    except ValidationError as exc:
        raise typer.BadParameter("--input is not a valid Engram command") from exc


def _load_engram_proposal(input_path: Path) -> ProposeEngramInput:
    """Validate a local draft proposal with the typed SDK model."""
    from contextunity.core.engrams import ProposeEngramInput
    from pydantic import ValidationError

    try:
        return ProposeEngramInput.model_validate_json(_load_engram_input(input_path), strict=True)
    except ValidationError as exc:
        raise typer.BadParameter("--input is not a valid Engram proposal") from exc


def _print_record(record: EngramRecord, as_json: bool) -> None:
    """Render an SDK-owned response without projecting evolving record fields."""
    payload = record.model_dump(mode="json")
    if as_json:
        console.print(json.dumps(payload, indent=2), soft_wrap=True)
        return
    console.print(payload)


def _print_proposal_record(record: EngramRecord, as_json: bool) -> None:
    """Render draft-only metadata without returning proposal Markdown."""
    payload = record.model_dump(
        mode="json",
        include={"engram_id", "revision", "kind", "materialization_state", "governance_state"},
    )
    if as_json:
        console.print(json.dumps(payload, indent=2), soft_wrap=True)
        return
    console.print(payload)


def _print_records(records: list[EngramRecord], as_json: bool) -> None:
    """Render a bounded SDK-owned page without accessing record internals."""
    payload = {"engrams": [record.model_dump(mode="json") for record in records]}
    if as_json:
        console.print(json.dumps(payload, indent=2), soft_wrap=True)
        return
    console.print(payload)


@engrams_app.command("propose")
def engrams_propose(
    input_path: Annotated[Path, typer.Option("--input", help="Validated Engram proposal JSON file.")],
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Propose one authenticated review-required Engram draft."""
    proposal = _load_engram_proposal(input_path)
    record = asyncio.run(_engrams_propose_impl(proposal, profile, url, token))
    _print_proposal_record(record, as_json)


async def _engrams_propose_impl(
    proposal: ProposeEngramInput,
    profile: str,
    url: str | None,
    token: str | None,
) -> EngramRecord:
    client = cli_client.create_cli_client(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        return await brain.propose_engram(proposal)
    finally:
        await brain.close()


@engrams_app.command("curate")
def engrams_curate(
    input_path: Annotated[Path, typer.Option("--input", help="Validated Engram command JSON file.")],
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Curate one authenticated Engram from a local command envelope."""
    command = _load_engram_command(input_path)
    record = asyncio.run(_engrams_curate_impl(command, profile, url, token))
    _print_record(record, as_json)


async def _engrams_curate_impl(
    command: EngramCommand,
    profile: str,
    url: str | None,
    token: str | None,
) -> EngramRecord:
    client = cli_client.create_cli_client(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        return await brain.curate_engram(command)
    finally:
        await brain.close()


@engrams_app.command("list")
def engrams_list(
    profile: Annotated[str, typer.Option("--profile")] = "default",
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 100,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """List one bounded page of authorized Engrams."""
    records = asyncio.run(_engrams_list_impl(limit, profile, url, token))
    _print_records(records, as_json)


async def _engrams_list_impl(
    limit: int,
    profile: str,
    url: str | None,
    token: str | None,
) -> list[EngramRecord]:
    from contextunity.core.engrams import EngramQuery

    client = cli_client.create_cli_client(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        records: list[EngramRecord] = []
        query: EngramQuery = EngramQuery(limit=limit)
        stream: AsyncIterator[EngramRecord] = brain.query_engrams(query)
        async for record in stream:
            records.append(record)
        return records
    finally:
        await brain.close()


@engrams_app.command("show")
def engrams_show(
    engram_id: Annotated[str, typer.Option("--engram-id")],
    scope_mode: Annotated[str, typer.Option("--scope-mode")],
    scope_path: Annotated[str | None, typer.Option("--scope-path")] = None,
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Show one authorized Engram by identity."""
    try:
        scope = SearchScope.model_validate(
            {"mode": scope_mode, **({"path": scope_path} if scope_path is not None else {})}
        )
    except ValueError as exc:
        raise typer.BadParameter("invalid Engram SearchScope", param_hint="--scope-mode") from exc
    record = asyncio.run(_engrams_show_impl(engram_id, scope, profile, url, token))
    if record is None:
        console.print("Engram unavailable or not found.")
        raise typer.Exit(code=1)
    _print_record(record, as_json)


async def _engrams_show_impl(
    engram_id: str,
    scope: SearchScope,
    profile: str,
    url: str | None,
    token: str | None,
) -> EngramRecord | None:
    client = cli_client.create_cli_client(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        return await brain.get_engram(engram_id=engram_id, scope=scope)
    finally:
        await brain.close()


__all__ = ["engrams_app"]
