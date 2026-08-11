"""Thin package-CLI adapter for durable Forge document jobs."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Annotated

import typer

docs_app = typer.Typer(
    name="docs",
    help="Submit and inspect durable Forge documentation jobs.",
    no_args_is_help=True,
)


def _json_line(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _emit_submit(result: Mapping[str, object]) -> None:
    status = result.get("status")
    if status in {"queued", "running", "succeeded"}:
        typer.echo(_json_line(result))
        return
    typer.echo(_json_line(result), err=True)
    raise typer.Exit(1)


def _emit_status(result: Mapping[str, object]) -> None:
    status = result.get("status")
    if status in {"queued", "running", "succeeded"}:
        typer.echo(_json_line(result))
        return
    typer.echo(_json_line(result), err=True)
    raise typer.Exit(3 if status == "not_found" else 1)


@docs_app.command("refresh")
def refresh(
    paths: Annotated[
        list[str] | None,
        typer.Option("--path", help="Admissible workspace-relative file or directory; repeatable."),
    ] = None,
    deleted_source_paths: Annotated[
        list[str] | None,
        typer.Option("--deleted-source-path", help="Deleted source path; repeatable."),
    ] = None,
    service: Annotated[str | None, typer.Option("--service")] = None,
    force: Annotated[bool, typer.Option("--force")] = False,
) -> None:
    """Enqueue a bounded full, service-scoped, or path-scoped refresh."""
    from contextunity.cli.local.forge_document_jobs import (
        ForgeDocumentJobArgumentError,
        enqueue_refresh,
    )

    try:
        result = enqueue_refresh(
            paths=paths,
            deleted_source_paths=deleted_source_paths,
            service=service,
            force=force,
        )
    except ForgeDocumentJobArgumentError as error:
        raise typer.BadParameter(str(error)) from error
    _emit_submit(result)


@docs_app.command("delete")
def delete(
    source_paths: Annotated[
        list[str],
        typer.Option("--source-path", help="Deleted source path; repeatable."),
    ],
) -> None:
    """Enqueue exact deletion for one or more absent sources."""
    from contextunity.cli.local.forge_document_jobs import (
        ForgeDocumentJobArgumentError,
        enqueue_delete,
    )

    try:
        result = enqueue_delete(source_paths)
    except ForgeDocumentJobArgumentError as error:
        raise typer.BadParameter(str(error)) from error
    _emit_submit(result)


@docs_app.command("rename")
def rename(
    from_source_path: Annotated[str, typer.Option("--from-source-path")],
    replacement_path: Annotated[str, typer.Option("--path")],
) -> None:
    """Enqueue fenced source deletion followed by replacement publication."""
    from contextunity.cli.local.forge_document_jobs import (
        ForgeDocumentJobArgumentError,
        enqueue_rename,
    )

    try:
        result = enqueue_rename(
            from_source_path=from_source_path,
            replacement_path=replacement_path,
        )
    except ForgeDocumentJobArgumentError as error:
        raise typer.BadParameter(str(error)) from error
    _emit_submit(result)


@docs_app.command("status")
def status(job_id: str) -> None:
    """Return bounded status for one durable Forge document job."""
    from contextunity.cli.local.forge_document_jobs import (
        ForgeDocumentJobArgumentError,
        get_status,
    )

    try:
        result = get_status(job_id)
    except ForgeDocumentJobArgumentError as error:
        raise typer.BadParameter(str(error)) from error
    _emit_status(result)


__all__ = ["docs_app"]
