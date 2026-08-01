"""Durable documentation refresh queue and worker commands."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer

from contextunity.forge.documentation.jobs import (
    enqueue_doc_delete_job,
    enqueue_doc_refresh_job,
    enqueue_doc_rename_job,
    get_doc_job_status,
)
from contextunity.forge.jobs import worker as forge_jobs
from contextunity.forge.lab.mcp.tools import docs as doc_queries
from contextunity.forge.lab.mcp.tools import ingestion


def _print_json(value: object) -> None:
    typer.echo(json.dumps(value, indent=2, default=str))


async def run_worker_once(
    *,
    job_repository: object | None = None,
    job_workspace: object | None = None,
    job_registry: object | None = None,
    job_owner: str | None = None,
) -> bool:
    """Deprecated docs CLI adapter for one generic Forge maintenance job."""
    if job_repository is None or job_workspace is None or job_registry is None or job_owner is None:
        return False
    from contextunity.forge.jobs.registry import ForgeJobRegistry
    from contextunity.forge.jobs.repository import ForgeJobRepository
    from contextunity.forge.workspace.identity import LocalWorkspace

    if (
        not isinstance(job_repository, ForgeJobRepository)
        or not isinstance(job_workspace, LocalWorkspace)
        or not isinstance(job_registry, ForgeJobRegistry)
    ):
        raise TypeError("Invalid Forge jobs worker binding")
    return await forge_jobs.run_worker_once(
        job_repository=job_repository,
        job_workspace=job_workspace,
        job_registry=job_registry,
        job_owner=job_owner,
    )


async def run_worker(*, once: bool, poll_seconds: float) -> None:
    """Deprecated docs CLI alias for the canonical Forge jobs worker."""
    await forge_jobs.run_worker(once=once, poll_seconds=poll_seconds)


def _refresh_command(
    paths: Annotated[
        list[str] | None,
        typer.Option("--path", help="Workspace-relative Markdown root; repeatable."),
    ] = None,
    deleted_source_paths: Annotated[
        list[str] | None,
        typer.Option(
            "--deleted-source-path",
            help="Deleted admissible monorepo Markdown source; repeatable.",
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
            "--source-path", help="Deleted admissible monorepo Markdown source; repeatable."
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
        typer.Option("--path", help="One workspace-relative replacement Markdown path."),
    ],
) -> None:
    """Enqueue ordered old-source cleanup and replacement-source refresh."""
    if len(paths) != 1:
        raise typer.BadParameter("rename requires exactly one --path")
    _print_json(enqueue_doc_rename_job(old_source_path, paths[0]))


def _status_command(job_id: str) -> None:
    """Show bounded status for one refresh job."""
    _print_json(get_doc_job_status(job_id))


def _worker_command(
    once: Annotated[bool, typer.Option("--once", help="Drain current work and exit.")] = False,
    poll_seconds: Annotated[float, typer.Option("--poll-seconds", min=0.1, max=60.0)] = 1.0,
) -> None:
    """Run the workspace-scoped single documentation writer."""
    asyncio.run(run_worker(once=once, poll_seconds=poll_seconds))


def _sources_command(
    paths: Annotated[list[str] | None, typer.Option("--path")] = None,
) -> None:
    """Preview bounded filesystem sources outside MCP."""
    _print_json(ingestion.list_doc_sources(paths=paths))


def _staleness_command() -> None:
    _print_json(asyncio.run(ingestion.check_staleness()))


def _stats_command() -> None:
    _print_json(asyncio.run(doc_queries.doc_stats()))


def register(app: typer.Typer) -> object:
    """Register documentation maintenance under ``contextunity-forge docs``."""
    docs_app = typer.Typer(help="Maintain and inspect the Brain-backed _doc index.")
    docs_app.command("refresh")(_refresh_command)
    docs_app.command("delete")(_delete_command)
    docs_app.command("rename")(_rename_command)
    docs_app.command("status")(_status_command)
    docs_app.command("worker")(_worker_command)
    docs_app.command("sources")(_sources_command)
    docs_app.command("staleness")(_staleness_command)
    docs_app.command("stats")(_stats_command)
    app.add_typer(docs_app, name="docs")
    return docs_app


__all__ = ["register", "run_worker", "run_worker_once"]
