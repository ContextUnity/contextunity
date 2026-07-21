"""Canonical single-consumer runtime for Forge-local maintenance jobs."""

from __future__ import annotations

import asyncio
import math
import os
import uuid

from contextunity.core.logging import get_contextunit_logger

from contextunity.forge.documentation.jobs import register_documentation_jobs
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runner import run_forge_job_once
from contextunity.forge.jobs.runtime import open_job_repository, resolve_job_workspace
from contextunity.forge.jobs.worker_lock import ForgeWorkerLock
from contextunity.forge.workspace.code_map.refresh_job import register_code_map_refresh_job
from contextunity.forge.workspace.identity import (
    LocalWorkspace,
    workspace_instance_is_current,
)

logger = get_contextunit_logger(__name__)


async def run_worker_once(
    *,
    job_repository: ForgeJobRepository,
    job_workspace: LocalWorkspace,
    job_registry: ForgeJobRegistry,
    job_owner: str,
) -> bool:
    """Process one fairly selected Forge maintenance job."""
    return await run_forge_job_once(
        job_repository,
        job_workspace.workspace_id,
        job_registry,
        owner=job_owner,
        active_guard=lambda: workspace_instance_is_current(job_workspace),
    )


async def run_worker(*, once: bool, poll_seconds: float) -> None:
    """Drain Forge maintenance jobs under the canonical workspace-cache lock."""
    if not math.isfinite(poll_seconds) or not 0.1 <= poll_seconds <= 60.0:
        raise ValueError("poll_seconds must be between 0.1 and 60")
    job_workspace = resolve_job_workspace()
    job_repository = open_job_repository(job_workspace)
    job_registry = ForgeJobRegistry()
    register_code_map_refresh_job(job_registry, job_repository, job_workspace)
    register_documentation_jobs(job_registry, job_repository, job_workspace)
    job_owner = f"forge-worker:{os.getpid()}:{uuid.uuid4()}"
    worker_lock_path = job_workspace.cache_dir / "forge-jobs-worker.lock"
    with ForgeWorkerLock(
        worker_lock_path,
        timeout_seconds=5.0 if once else None,
    ):
        while True:
            if not workspace_instance_is_current(job_workspace):
                logger.warning("Forge jobs worker stopped after workspace replacement")
                return
            try:
                worked = await run_worker_once(
                    job_repository=job_repository,
                    job_workspace=job_workspace,
                    job_registry=job_registry,
                    job_owner=job_owner,
                )
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Forge jobs worker iteration failed")
                await asyncio.sleep(poll_seconds)
                continue
            if once and not worked:
                return
            if not worked:
                await asyncio.sleep(poll_seconds)


__all__ = ["run_worker", "run_worker_once"]
