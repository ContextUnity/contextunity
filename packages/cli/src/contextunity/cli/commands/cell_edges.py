"""Read-only operator CLI over canonical Brain CellEdge traversal."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from contextunity.cli.client import CLIClient
from contextunity.cli.commands._options import ProfileOption
from contextunity.core.cell_edges import TraverseCellGraphInput
from contextunity.core.types import JsonDict
from pydantic import BaseModel

cell_edges_app = typer.Typer(help="Traverse canonical CellEdges.")


@cell_edges_app.callback()
def cell_edges_group() -> None:
    """Keep `memory edges list` as an explicit stable command path."""


def _print(value: object, *, as_json: bool) -> None:
    """Render canonical SDK models without widening their payload shape."""
    serialized: object = value.model_dump(mode="json") if isinstance(value, BaseModel) else value
    if as_json:
        typer.echo(json.dumps(serialized, sort_keys=True, indent=2))
        return
    typer.echo(json.dumps(serialized, sort_keys=True, indent=2))


async def _list(
    *,
    request: TraverseCellGraphInput,
    profile: str | None,
    url: str | None,
    token: str | None,
) -> object:
    client = CLIClient(profile=profile, tenant=request.tenant_id, url=url, token=token)
    brain = client.brain()
    try:
        return await brain.traverse_cell_graph(request)
    finally:
        await brain.close()


@cell_edges_app.command("list")
def list_cell_edges_command(
    tenant_id: Annotated[str, typer.Option("--tenant")],
    entrypoint_id: Annotated[list[str], typer.Option("--entrypoint")],
    scope_mode: Annotated[str, typer.Option("--scope-mode")] = "tenant",
    scope_path: Annotated[str | None, typer.Option("--scope-path")] = None,
    scope_max_depth: Annotated[int | None, typer.Option("--scope-max-depth")] = None,
    relation: Annotated[list[str], typer.Option("--relation")] = [],
    max_hops: Annotated[int, typer.Option("--max-hops")] = 1,
    limit: Annotated[int, typer.Option("--limit")] = 100,
    profile: ProfileOption = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Traverse authorized topology only; Cell content is never projected."""
    scope: JsonDict = {"mode": scope_mode}
    if scope_path is not None:
        scope["path"] = scope_path
    if scope_max_depth is not None:
        scope["max_depth"] = scope_max_depth
    request = TraverseCellGraphInput.model_validate(
        {
            "tenant_id": tenant_id,
            "entrypoint_ids": entrypoint_id,
            "relations": relation,
            "scope": scope,
            "max_hops": max_hops,
            "limit": limit,
        }
    )
    _print(
        asyncio.run(_list(request=request, profile=profile, url=url, token=token)),
        as_json=as_json,
    )


__all__ = ["cell_edges_app"]
