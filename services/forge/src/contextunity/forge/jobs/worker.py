"""Canonical single-consumer runtime for Forge-local maintenance jobs."""

from __future__ import annotations

import asyncio
import math
import os
import time
import uuid
from collections.abc import Callable
from typing import Literal

from contextunity.core.logging import get_contextunit_logger

from contextunity.forge.config import get_config
from contextunity.forge.documentation.jobs import register_documentation_jobs
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runner import run_forge_job_once
from contextunity.forge.jobs.runtime import open_job_repository, resolve_job_workspace
from contextunity.forge.jobs.worker_lock import ForgeWorkerLock
from contextunity.forge.workspace.code_map.refresh_job import (
    reconcile_terminal_code_map_artifacts,
    register_code_map_refresh_job,
)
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
    active_guard: Callable[[], bool] | None = None,
) -> bool:
    """Process one fairly selected Forge maintenance job."""

    def worker_is_current() -> bool:
        return workspace_instance_is_current(job_workspace) and (
            active_guard is None or active_guard()
        )

    reconcile_terminal_code_map_artifacts(job_workspace, job_repository)

    if active_guard is None:
        return await run_forge_job_once(
            job_repository,
            job_workspace.workspace_id,
            job_registry,
            owner=job_owner,
            active_guard=worker_is_current,
        )
    return await run_forge_job_once(
        job_repository,
        job_workspace.workspace_id,
        job_registry,
        owner=job_owner,
        active_guard=worker_is_current,
        inactive_error_code="worker_contract_changed",
        inactive_retryable=True,
    )


async def run_worker(
    *,
    once: bool,
    poll_seconds: float,
    active_guard: Callable[[], bool] | None = None,
    worker_contract: str | None = None,
    readiness: Callable[[Literal["active", "standby"]], None] | None = None,
    on_active: Callable[[], None] | None = None,
) -> None:
    """Drain jobs, reporting startup once and each successful active transition."""
    if not math.isfinite(poll_seconds) or not 0.05 <= poll_seconds <= 60.0:
        raise ValueError("poll_seconds must be between 0.05 and 60")
    poll_seconds = min(poll_seconds, get_config().jobs_idle_poll_ms / 1000.0)
    job_workspace = resolve_job_workspace()
    job_repository = open_job_repository(job_workspace)
    job_registry = ForgeJobRegistry()
    register_code_map_refresh_job(job_registry, job_repository, job_workspace)
    register_documentation_jobs(job_registry, job_repository, job_workspace)
    job_owner = f"forge-worker:{os.getpid()}:{uuid.uuid4()}"
    worker_lock_path = job_workspace.cache_dir / "forge-jobs-worker.lock"
    worker_lock = (
        ForgeWorkerLock(worker_lock_path, timeout_seconds=5.0 if once else None)
        if worker_contract is None
        else ForgeWorkerLock(
            worker_lock_path,
            timeout_seconds=5.0 if once else None,
            owner_contract=worker_contract,
        )
    )
    standby_reported = False
    if once:
        worker_lock.acquire()
    else:
        while not worker_lock.try_acquire():
            if active_guard is not None and not active_guard():
                logger.warning("Forge jobs worker stopped while awaiting its write contract")
                return
            if not workspace_instance_is_current(job_workspace):
                logger.warning("Forge jobs worker stopped while awaiting its workspace")
                return
            if readiness is not None and not standby_reported:
                readiness("standby")
                standby_reported = True
            await asyncio.sleep(min(poll_seconds, 0.1))
    try:
        if active_guard is not None and not active_guard():
            logger.warning("Forge jobs worker stopped after write-contract replacement")
            return
        job_repository.recover_interrupted(workspace_id=job_workspace.workspace_id)
        if on_active is not None:
            on_active()
        if readiness is not None and not standby_reported:
            readiness("active")
        while True:
            if not workspace_instance_is_current(job_workspace) or (
                active_guard is not None and not active_guard()
            ):
                logger.warning("Forge jobs worker stopped after worker-context replacement")
                return
            try:
                worked = await run_worker_once(
                    job_repository=job_repository,
                    job_workspace=job_workspace,
                    job_registry=job_registry,
                    job_owner=job_owner,
                    active_guard=active_guard,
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
                deadline = job_repository.next_readiness_deadline(
                    workspace_id=job_workspace.workspace_id
                )
                delay = poll_seconds
                if deadline is not None:
                    delay = min(delay, max(0.0, deadline - time.time()))
                await asyncio.sleep(delay)
    finally:
        worker_lock.release()


__all__ = ["run_worker", "run_worker_once"]
