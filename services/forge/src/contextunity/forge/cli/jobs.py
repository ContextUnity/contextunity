"""Canonical operational CLI for Forge-local maintenance jobs."""

from __future__ import annotations

import asyncio
from typing import Annotated

import typer

from contextunity.forge.jobs.worker import run_worker


def _worker_command(
    once: Annotated[bool, typer.Option("--once", help="Drain current work and exit.")] = False,
    poll_seconds: Annotated[float, typer.Option("--poll-seconds", min=0.1, max=60.0)] = 1.0,
) -> None:
    """Run the canonical workspace-scoped Forge maintenance worker."""
    asyncio.run(run_worker(once=once, poll_seconds=poll_seconds))


def register(app: typer.Typer) -> object:
    """Register canonical Forge maintenance-job operations."""
    jobs_app = typer.Typer(help="Run Forge-local durable maintenance jobs.")
    jobs_app.command("worker")(_worker_command)
    app.add_typer(jobs_app, name="jobs")
    return jobs_app


__all__ = ["register"]
