"""Operator commands for curated Brain Engrams."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer
from contextunity.cli import client as cli_client
from contextunity.cli.commands._options import ProfileOption, TokenOption
from contextunity.core.search_cells import SearchScope
from rich.console import Console

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable

    from contextunity.core.cell_edges import CellEdgeBatchResult
    from contextunity.core.engram_view import EngramViewFocusResponse, EngramViewIndex, EngramViewRequest
    from contextunity.core.engrams import EngramCommand, EngramRecord, ProposeEngramInput
    from contextunity.core.sdk import BrainClient
    from pydantic import BaseModel


# This permits the approved 256 KiB Markdown envelope plus reference metadata
# without treating a CLI file-size guard as an SDK payload contract.
_MAX_ENGRAM_INPUT_BYTES = 1024 * 1024

engrams_app = typer.Typer(
    name="engrams",
    help="Propose, curate, and inspect authorized Brain Engrams.",
    no_args_is_help=True,
)
edges_app = typer.Typer(
    name="edges",
    help="Create, revise, and inspect canonical CellEdges.",
    no_args_is_help=True,
)
engrams_app.add_typer(edges_app)
console = Console()


def _load_engram_input(input_path: Path) -> str:
    """Read one bounded UTF-8 JSON envelope before SDK validation."""
    try:
        if not input_path.is_file():
            raise typer.BadParameter("--input must name a readable file")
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


def _load_validated[ModelT: BaseModel](input_path: Path, model: type[ModelT], label: str) -> ModelT:
    """Validate one local JSON envelope with its typed SDK model."""
    from pydantic import ValidationError

    try:
        return model.model_validate_json(_load_engram_input(input_path), strict=True)
    except ValidationError as exc:
        raise typer.BadParameter(f"--input is not a valid {label}") from exc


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
    profile: ProfileOption = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: TokenOption = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Propose one authenticated review-required Engram draft."""
    from contextunity.core.engrams import ProposeEngramInput

    proposal = _load_validated(input_path, ProposeEngramInput, "Engram proposal")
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
    profile: ProfileOption = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: TokenOption = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Curate one authenticated Engram from a local command envelope."""
    from contextunity.core.engrams import EngramCommand

    command = _load_validated(input_path, EngramCommand, "Engram command")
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
    profile: ProfileOption = None,
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 100,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: TokenOption = None,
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
    profile: ProfileOption = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: TokenOption = None,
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
    profile: ProfileOption = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: TokenOption = None,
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
    profile: ProfileOption = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: TokenOption = None,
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


def _call_edges[ResultT: BaseModel](
    call: Callable[[BrainClient], Awaitable[ResultT]],
    *,
    tenant_id: str,
    profile: str | None,
    url: str | None,
    token: str | None,
    as_json: bool,
) -> ResultT:
    """Run one CellEdge SDK call, close its Brain client, and render the typed result.

    A typed credential, transport, Brain or wire-codec failure is reported on stderr with exit code 1.
    """
    from contextunity.core.cell_edges import CellEdgeCodecError
    from contextunity.core.exceptions import ContextUnityError

    async def run() -> ResultT:
        client = cli_client.create_cli_client(profile=profile, tenant=tenant_id, url=url, token=token)
        brain = client.brain()
        try:
            return await call(brain)
        finally:
            await brain.close()

    try:
        result = asyncio.run(run())
    except (ContextUnityError, CellEdgeCodecError) as exc:
        typer.echo(f"CellEdge request failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    if as_json:
        typer.echo(result.model_dump_json(indent=2))
    else:
        console.print(result.model_dump(mode="json"))
    return result


def _exit_on_rejection(result: CellEdgeBatchResult) -> None:
    """Exit non-zero when Brain rejected the atomic batch."""
    if result.decision == "rejected":
        raise typer.Exit(code=1)


@edges_app.command("create")
def edges_create(
    input_path: Annotated[Path, typer.Option("--input", help="Validated CellEdge create batch JSON file.")],
    profile: ProfileOption = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: TokenOption = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Create one atomic batch of CellEdges; exit 1 when Brain rejects it."""
    from contextunity.core.cell_edges import CreateCellEdgesInput

    request = _load_validated(input_path, CreateCellEdgesInput, "CellEdge create batch")
    result = _call_edges(
        lambda brain: brain.create_cell_edges(request),
        tenant_id=request.tenant_id,
        profile=profile,
        url=url,
        token=token,
        as_json=as_json,
    )
    _exit_on_rejection(result)


@edges_app.command("revise")
def edges_revise(
    input_path: Annotated[Path, typer.Option("--input", help="Validated CellEdge revise batch JSON file.")],
    profile: ProfileOption = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: TokenOption = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Append immutable CellEdge revisions by expected head; exit 1 when Brain rejects them."""
    from contextunity.core.cell_edges import ReviseCellEdgesInput

    request = _load_validated(input_path, ReviseCellEdgesInput, "CellEdge revise batch")
    result = _call_edges(
        lambda brain: brain.revise_cell_edges(request),
        tenant_id=request.tenant_id,
        profile=profile,
        url=url,
        token=token,
        as_json=as_json,
    )
    _exit_on_rejection(result)


@edges_app.command("inspect")
def edges_inspect(
    tenant_id: Annotated[str, typer.Option("--tenant")],
    cell_id: Annotated[list[str], typer.Option("--cell-id", help="Entrypoint Cell UUID; repeatable.")],
    scope_mode: Annotated[str, typer.Option("--scope-mode")] = "tenant",
    scope_path: Annotated[str | None, typer.Option("--scope-path")] = None,
    scope_max_depth: Annotated[int | None, typer.Option("--scope-max-depth")] = None,
    max_hops: Annotated[int, typer.Option("--max-hops")] = 1,
    limit: Annotated[int, typer.Option("--limit")] = 100,
    profile: ProfileOption = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: TokenOption = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Inspect current authorized CellEdge revisions around the given Cells."""
    from contextunity.core.cell_edges import TraverseCellGraphInput
    from pydantic import ValidationError

    try:
        request = TraverseCellGraphInput.model_validate(
            {
                "tenant_id": tenant_id,
                "entrypoint_ids": cell_id,
                "scope": {"mode": scope_mode, "path": scope_path, "max_depth": scope_max_depth},
                "max_hops": max_hops,
                "limit": limit,
            }
        )
    except ValidationError as exc:
        raise typer.BadParameter("invalid CellEdge inspection request") from exc
    _ = _call_edges(
        lambda brain: brain.traverse_cell_graph(request),
        tenant_id=request.tenant_id,
        profile=profile,
        url=url,
        token=token,
        as_json=as_json,
    )


__all__ = ["engrams_app"]
