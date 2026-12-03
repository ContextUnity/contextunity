"""Read-only operator CLI over canonical Brain Cell search."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from contextunity.cli.client import CLIClient
from contextunity.cli.commands._options import ProfileOption
from contextunity.core.search_cells import SearchCellsRequest, SearchCellsResult
from pydantic import ValidationError
from rich.console import Console

cells_app = typer.Typer(
    name="cells",
    help="Search canonical Brain Cells.",
    no_args_is_help=True,
)
console = Console()


def _search_request(
    *,
    tenant_id: str,
    query_text: str,
    scope_mode: str,
    scope_path: str | None,
    scope_max_depth: int | None,
    source_types: list[str],
    limit: int,
) -> SearchCellsRequest:
    """Validate the complete canonical request before creating a CLI client."""
    scope: dict[str, object] = {"mode": scope_mode}
    if scope_path is not None:
        scope["path"] = scope_path
    if scope_max_depth is not None:
        scope["max_depth"] = scope_max_depth
    try:
        request = SearchCellsRequest.model_validate(
            {
                "tenant_id": tenant_id,
                "query_text": query_text,
                "scope": scope,
                "source_types": tuple(source_types),
                "limit": limit,
            }
        )
    except ValidationError as exc:
        raise typer.BadParameter("invalid SearchCells request") from exc
    return request


async def _search(
    *,
    request: SearchCellsRequest,
    profile: str | None,
    url: str | None,
    token: str | None,
) -> SearchCellsResult:
    client = CLIClient(profile=profile, tenant=request.tenant_id, url=url, token=token)
    brain = client.brain()
    try:
        return await brain.search_cells(
            tenant_id=request.tenant_id,
            query_text=request.query_text,
            scope=request.scope,
            cell_kinds=request.cell_kinds,
            source_types=request.source_types,
            metadata_filter=request.metadata_filter,
            limit=request.limit,
            retrieval_strategy=request.retrieval_strategy,
        )
    finally:
        await brain.close()


def _render(result: SearchCellsResult, *, as_json: bool) -> None:
    """Render canonical cells followed by their one terminal summary."""
    cell_payloads = [cell.model_dump(mode="json") for cell in result.cells]
    summary_payload = result.summary.model_dump(mode="json")
    if as_json:
        items = [
            *({"kind": "cell", "cell": cell_payload} for cell_payload in cell_payloads),
            {"kind": "summary", "summary": summary_payload},
        ]
        typer.echo(json.dumps(items))
        return

    for cell_payload in cell_payloads:
        console.print(cell_payload)
    if result.summary.decision == "gate_off":
        console.print("Search summary: gate_off")
    elif not cell_payloads:
        console.print("Search summary: applied (no cells)")
    else:
        console.print(f"Search summary: applied ({len(cell_payloads)} cells)")


@cells_app.command("search")
def search_cells_command(
    tenant_id: Annotated[str, typer.Option(..., "--tenant")],
    query_text: Annotated[str, typer.Option(..., "--query")],
    scope_mode: Annotated[str, typer.Option("--scope-mode")] = "tenant",
    scope_path: Annotated[str | None, typer.Option("--scope-path")] = None,
    scope_max_depth: Annotated[int | None, typer.Option("--scope-max-depth")] = None,
    source_types: Annotated[list[str], typer.Option("--source-type")] = [],
    limit: Annotated[int, typer.Option("--limit")] = 10,
    profile: ProfileOption = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Search authorized Cells through the sole canonical SearchCells RPC."""
    request = _search_request(
        tenant_id=tenant_id,
        query_text=query_text,
        scope_mode=scope_mode,
        scope_path=scope_path,
        scope_max_depth=scope_max_depth,
        source_types=source_types,
        limit=limit,
    )
    _render(
        asyncio.run(_search(request=request, profile=profile, url=url, token=token)),
        as_json=as_json,
    )


__all__ = ["cells_app"]
