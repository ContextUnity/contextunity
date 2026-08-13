"""Durable documentation refresh queue and worker commands."""

from __future__ import annotations

import json
from typing import Annotated

import typer

from contextunity.forge.documentation.jobs import (
    enqueue_doc_delete_job,
    enqueue_doc_refresh_job,
    enqueue_doc_rename_job,
    get_doc_job_status,
)


def _print_json(value: object) -> None:
    typer.echo(json.dumps(value, indent=2, default=str))


def _refresh_command(
    paths: Annotated[
        list[str] | None,
        typer.Option("--path", help="Workspace-relative Markdown root; repeatable."),
    ] = None,
    deleted_source_paths: Annotated[
        list[str] | None,
        typer.Option(
            "--deleted-source-path",
            help="Deleted admissible monorepo documentation source; repeatable.",
        ),
    ] = None,
    service: Annotated[str | None, typer.Option("--service")] = None,
    force: Annotated[bool, typer.Option("--force")] = False,
) -> None:
    """Enqueue bounded refresh and deletion metadata, returning a durable job ID."""
    _print_json(
        enqueue_doc_refresh_job(
            service=service,
            force=force,
            paths=paths,
            deleted_source_paths=deleted_source_paths,
        )
    )


def _delete_command(
    source_paths: Annotated[
        list[str],
        typer.Option(
            "--source-path", help="Deleted admissible monorepo documentation source; repeatable."
        ),
    ],
) -> None:
    """Enqueue exact documentation-source cleanup without reading the source path."""
    _print_json(enqueue_doc_delete_job(source_paths))


def _rename_command(
    old_source_path: Annotated[
        str,
        typer.Option("--from-source-path", help="Deleted monorepo docs/*.md source."),
    ],
    paths: Annotated[
        list[str],
        typer.Option("--path", help="One workspace-relative replacement documentation path."),
    ],
) -> None:
    """Enqueue ordered old-source cleanup and replacement-source refresh."""
    if len(paths) != 1:
        raise typer.BadParameter("rename requires exactly one --path")
    _print_json(enqueue_doc_rename_job(old_source_path, paths[0]))


def _status_command(job_id: str) -> None:
    """Show bounded status for one refresh job."""
    _print_json(get_doc_job_status(job_id))


def register(app: typer.Typer) -> object:
    """Register documentation maintenance under ``contextunity-forge docs``."""
    docs_app = typer.Typer(help="Maintain and inspect the Brain-backed _doc index.")
    docs_app.command("refresh")(_refresh_command)
    docs_app.command("delete")(_delete_command)
    docs_app.command("rename")(_rename_command)
    docs_app.command("status")(_status_command)
    app.add_typer(docs_app, name="docs")
    return docs_app


__all__ = ["register"]
