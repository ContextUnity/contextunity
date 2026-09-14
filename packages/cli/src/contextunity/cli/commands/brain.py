"""Thin operator commands for Brain-owned consolidation runs."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import TYPE_CHECKING, Annotated
from uuid import UUID

import typer
from contextunity.cli import client as cli_client
from rich.console import Console

if TYPE_CHECKING:
    from contextunity.core.consolidation import (
        ConsolidationRequest,
        ConsolidationRun,
        ConsolidationRunExplanation,
    )


_MAX_CONSOLIDATION_INPUT_BYTES = 1024 * 1024

brain_app = typer.Typer(
    name="brain",
    help="Operate authorized Brain-owned workflows.",
    no_args_is_help=True,
)
consolidate_app = typer.Typer(
    name="consolidate",
    help=(
        "Brain Dreamer owns planning and curation; Worker has execution only. Both gates default off; "
        "gate-off and insufficient evidence are no-change without memory writes."
    ),
    no_args_is_help=True,
)
brain_app.add_typer(consolidate_app, name="consolidate")
console = Console()


def _load_request_input(input_path: Path) -> str:
    """Read one bounded UTF-8 consolidation request before SDK validation."""
    if not input_path.is_file():
        raise typer.BadParameter("--input must name a readable file")
    try:
        with input_path.open("rb") as input_file:
            raw_input = input_file.read(_MAX_CONSOLIDATION_INPUT_BYTES + 1)
    except OSError as exc:
        raise typer.BadParameter("Could not read --input") from exc
    if len(raw_input) > _MAX_CONSOLIDATION_INPUT_BYTES:
        raise typer.BadParameter("--input exceeds the 1 MiB local safety limit")
    try:
        return raw_input.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise typer.BadParameter("--input must be UTF-8") from exc


def _load_consolidation_request(input_path: Path) -> ConsolidationRequest:
    """Validate the exact typed SDK request before constructing a Brain client."""
    from contextunity.core.consolidation import ConsolidationRequest
    from pydantic import ValidationError

    try:
        return ConsolidationRequest.model_validate_json(_load_request_input(input_path), strict=True)
    except ValidationError as exc:
        raise typer.BadParameter("--input is not a valid ConsolidationRequest") from exc


def _print_model(model: ConsolidationRun | ConsolidationRunExplanation, as_json: bool) -> None:
    """Render an exact typed Brain response without local policy projection."""
    payload = model.model_dump(mode="json")
    if as_json:
        console.print(json.dumps(payload, indent=2), soft_wrap=True)
        return
    console.print(payload)


async def _start_consolidation_impl(
    request: ConsolidationRequest,
    profile: str,
    url: str | None,
    token: str | None,
) -> ConsolidationRun:
    client = cli_client.create_cli_client(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        return await brain.start_consolidation(request)
    finally:
        await brain.close()


async def _get_consolidation_impl(
    run_id: UUID,
    profile: str,
    url: str | None,
    token: str | None,
) -> ConsolidationRunExplanation | None:
    client = cli_client.create_cli_client(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        return await brain.get_consolidation_run(run_id)
    finally:
        await brain.close()


@consolidate_app.command("trigger")
def trigger(
    input_path: Annotated[
        Path,
        typer.Option("--input", help="Validated ConsolidationRequest JSON file; retry with the same operation_id."),
    ],
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Start or resume one Brain-owned run; Worker never receives curation authority."""
    request = _load_consolidation_request(input_path)
    run = asyncio.run(_start_consolidation_impl(request, profile, url, token))
    _print_model(run, as_json)


def _read_run(
    run_id: UUID,
    profile: str,
    url: str | None,
    token: str | None,
    as_json: bool,
) -> None:
    explanation = asyncio.run(_get_consolidation_impl(run_id, profile, url, token))
    if explanation is None:
        console.print("[red]Consolidation run unavailable or not found.[/red]")
        raise typer.Exit(1)
    _print_model(explanation, as_json)


@consolidate_app.command("status")
def status(
    run_id: Annotated[UUID, typer.Option("--run-id", help="Durable Brain consolidation run UUID.")],
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Read durable status and next_action; this command never dispatches or resumes work."""
    _read_run(run_id, profile, url, token, as_json)


@consolidate_app.command("explain")
def explain(
    run_id: Annotated[UUID, typer.Option("--run-id", help="Durable Brain consolidation run UUID.")],
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Read the full typed status explanation; resume only by re-running trigger unchanged."""
    _read_run(run_id, profile, url, token, as_json)


__all__ = ("brain_app",)
