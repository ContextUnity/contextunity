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

    from contextunity.core.engram_view import EngramViewFocusResponse, EngramViewIndex, EngramViewRequest
    from contextunity.core.engrams import EngramCommand, EngramRecord, ProposeEngramInput
    from contextunity.core.sdk import BrainClient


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


def _print_engram_view(view: EngramViewIndex, as_json: bool) -> None:
    """Render the exact typed View returned by Brain without local source expansion."""
    payload = {"kind": "view", "view": view.model_dump(mode="json")}
    if as_json:
        console.print(json.dumps(payload, indent=2), soft_wrap=True)
        return
    console.print(payload)


def _print_engram_markdown_fallback(record: EngramRecord, as_json: bool) -> None:
    """Render only the fresh authorized canonical fallback returned by Brain."""
    from contextunity.core.engram_view import EngramMarkdownResponse

    fallback = EngramMarkdownResponse(record=record)
    if as_json:
        console.print(json.dumps(fallback.model_dump(mode="json"), indent=2), soft_wrap=True)
        return
    console.print(record.markdown, markup=False, soft_wrap=True)


def _print_engram_view_focus(response: EngramViewFocusResponse, as_json: bool) -> None:
    """Render one typed focused View line without accessing canonical sources."""
    payload = response.model_dump(mode="json")
    if as_json:
        console.print(json.dumps(payload, indent=2), soft_wrap=True)
        return
    console.print(response.line.text, markup=False, soft_wrap=True)


def _engram_scope(scope_mode: str, scope_path: str | None) -> SearchScope:
    """Validate the caller's bounded Brain scope before creating a client."""
    try:
        return SearchScope.model_validate(
            {"mode": scope_mode, **({"path": scope_path} if scope_path is not None else {})}
        )
    except ValueError as exc:
        raise typer.BadParameter("invalid Engram SearchScope", param_hint="--scope-mode") from exc


def _view_request(record: EngramRecord, scope: SearchScope) -> EngramViewRequest:
    """Pin a View operation to the authorized parent record returned by Brain."""
    from contextunity.core.engram_view import EngramViewRequest

    return EngramViewRequest(
        engram_id=record.engram_id,
        scope=scope,
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )


async def _authorized_view_or_markdown(
    brain: BrainClient, engram_id: str, scope: SearchScope
) -> tuple[EngramRecord, EngramViewIndex | None] | None:
    """Read an exact View or reauthorize Brain's Markdown fallback after absence."""
    record = await brain.get_engram(engram_id=engram_id, scope=scope)
    if record is None:
        return None
    view = await brain.get_engram_view(_view_request(record, scope))
    if view is not None:
        return record, view
    fallback = await brain.get_engram(engram_id=engram_id, scope=scope)
    if fallback is None or not fallback.eligibility.eligible:
        return None
    return fallback, None


@engrams_app.command("propose")
def engrams_propose(
    input_path: Annotated[Path, typer.Option("--input", help="Validated Engram proposal JSON file.")],
    profile: Annotated[str | None, typer.Option("--profile")] = None,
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
    profile: str | None,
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
    profile: Annotated[str | None, typer.Option("--profile")] = None,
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
    profile: str | None,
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
    profile: Annotated[str | None, typer.Option("--profile")] = None,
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
    profile: str | None,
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
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Show one authorized Engram by identity."""
    scope = _engram_scope(scope_mode, scope_path)
    record = asyncio.run(_engrams_show_impl(engram_id, scope, profile, url, token))
    if record is None:
        console.print("Engram unavailable or not found.")
        raise typer.Exit(code=1)
    _print_record(record, as_json)


async def _engrams_show_impl(
    engram_id: str,
    scope: SearchScope,
    profile: str | None,
    url: str | None,
    token: str | None,
) -> EngramRecord | None:
    client = cli_client.create_cli_client(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        return await brain.get_engram(engram_id=engram_id, scope=scope)
    finally:
        await brain.close()


@engrams_app.command("view")
def engrams_view(
    engram_id: Annotated[str, typer.Option("--engram-id")],
    scope_mode: Annotated[str, typer.Option("--scope-mode")],
    scope_path: Annotated[str | None, typer.Option("--scope-path")] = None,
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Read a pinned Engram View or Brain's freshly authorized Markdown fallback."""
    result = asyncio.run(_engrams_view_impl(engram_id, _engram_scope(scope_mode, scope_path), profile, url, token))
    if result is None:
        console.print("Engram unavailable or not found.")
        raise typer.Exit(code=1)
    record, view = result
    if view is None:
        _print_engram_markdown_fallback(record, as_json)
        return
    _print_engram_view(view, as_json)


async def _engrams_view_impl(
    engram_id: str, scope: SearchScope, profile: str | None, url: str | None, token: str | None
) -> tuple[EngramRecord, EngramViewIndex | None] | None:
    client = cli_client.create_cli_client(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        return await _authorized_view_or_markdown(brain, engram_id, scope)
    finally:
        await brain.close()


@engrams_app.command("focus")
def engrams_focus(
    engram_id: Annotated[str, typer.Option("--engram-id")],
    scope_mode: Annotated[str, typer.Option("--scope-mode")],
    line_id: Annotated[str, typer.Option("--line-id")],
    scope_path: Annotated[str | None, typer.Option("--scope-path")] = None,
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Focus one pinned View line or return Brain's authorized Markdown fallback."""
    result = asyncio.run(
        _engrams_focus_impl(engram_id, _engram_scope(scope_mode, scope_path), line_id, profile, url, token)
    )
    if result is None:
        console.print("Engram unavailable or not found.")
        raise typer.Exit(code=1)
    record, response = result
    if response is None:
        _print_engram_markdown_fallback(record, as_json)
        return
    _print_engram_view_focus(response, as_json)


async def _engrams_focus_impl(
    engram_id: str,
    scope: SearchScope,
    line_id: str,
    profile: str | None,
    url: str | None,
    token: str | None,
) -> tuple[EngramRecord, EngramViewFocusResponse | None] | None:
    from contextunity.core.engram_view import FocusEngramViewRequest

    client = cli_client.create_cli_client(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        result = await _authorized_view_or_markdown(brain, engram_id, scope)
        if result is None:
            return None
        record, view = result
        if view is None:
            return record, None
        request = _view_request(record, scope)
        response = await brain.focus_engram_view(
            FocusEngramViewRequest(
                engram_id=request.engram_id,
                scope=request.scope,
                expected_revision=request.expected_revision,
                expected_source_hash=request.expected_source_hash,
                expected_content_hash=request.expected_content_hash,
                line_id=line_id,
            )
        )
        return record, response
    finally:
        await brain.close()


__all__ = ["engrams_app"]
