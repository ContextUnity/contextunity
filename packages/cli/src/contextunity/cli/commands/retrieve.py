"""Read-only operator CLI for canonical Brain retrieval explanations."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from contextunity.cli.client import CLIClient
from contextunity.cli.commands._options import ProfileOption
from contextunity.core.context_retrieval import (
    RetrieveContextBudget,
    RetrieveContextRequest,
    RetrieveContextResult,
)
from pydantic import ValidationError
from rich.console import Console

retrieve_app = typer.Typer(
    name="retrieve",
    help="Read the canonical redacted retrieval explanation.",
    no_args_is_help=True,
    invoke_without_command=True,
)
console = Console()


def _retrieve_request(
    *,
    query_text: str,
    scope_mode: str,
    scope_path: str | None,
    scope_max_depth: int | None,
) -> RetrieveContextRequest:
    """Validate the complete tenant-free request before creating a CLI client."""
    scope: dict[str, object] = {"mode": scope_mode}
    if scope_path is not None:
        scope["path"] = scope_path
    if scope_max_depth is not None:
        scope["max_depth"] = scope_max_depth
    try:
        return RetrieveContextRequest.model_validate(
            {
                "query_text": query_text,
                "scope": scope,
                "budget": RetrieveContextBudget().model_dump(mode="json"),
            }
        )
    except ValidationError as exc:
        raise typer.BadParameter("invalid RetrieveContext request") from exc


async def _retrieve(
    *,
    request: RetrieveContextRequest,
    profile: str | None,
    url: str | None,
    token: str | None,
) -> RetrieveContextResult:
    client = CLIClient(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        return await brain.retrieve_context(request)
    finally:
        await brain.close()


def _render(result: RetrieveContextResult, *, as_json: bool) -> None:
    """Render only the canonical redacted explanation."""
    explanation = result.explanation.model_dump(mode="json")
    if as_json:
        typer.echo(json.dumps(explanation))
        return
    console.print(explanation)


@retrieve_app.callback()
def retrieve_context_command(
    query_text: Annotated[str, typer.Option(..., "--query")],
    explain: Annotated[bool, typer.Option("--explain")] = False,
    scope_mode: Annotated[str, typer.Option("--scope-mode")] = "tenant",
    scope_path: Annotated[str | None, typer.Option("--scope-path")] = None,
    scope_max_depth: Annotated[int | None, typer.Option("--scope-max-depth")] = None,
    profile: ProfileOption = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Explain bounded graph-first retrieval without exposing retrieved content."""
    if not explain:
        raise typer.BadParameter("--explain is required")
    request = _retrieve_request(
        query_text=query_text,
        scope_mode=scope_mode,
        scope_path=scope_path,
        scope_max_depth=scope_max_depth,
    )
    result = asyncio.run(_retrieve(request=request, profile=profile, url=url, token=token))
    _render(result, as_json=as_json)
    if result.decision == "gate_off":
        raise typer.Exit(1)


__all__ = ["retrieve_app"]
