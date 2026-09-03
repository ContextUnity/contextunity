"""Owner tests split from the Forge durable job suite."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from support.forge_job_setup import enqueue

from contextunity.forge.jobs.contracts import (
    CODE_MAP_REFRESH_KIND,
    ClaimedJob,
)
from contextunity.forge.jobs.errors import (
    ForgeJobConflictError,
    ForgeJobInvalidArgumentError,
    ForgeJobStorageError,
)
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository


def test_runner_treats_invalid_job_contract_as_non_retryable(tmp_path: Path) -> None:
    from contextunity.forge.jobs.runner import run_forge_job_once

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()

    async def invalid(_claim: ClaimedJob) -> None:
        raise ForgeJobInvalidArgumentError("invalid progress")

    registry.register(CODE_MAP_REFRESH_KIND, invalid)
    assert asyncio.run(run_forge_job_once(repository, "workspace-1", registry, owner="worker-1"))
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "failed"
    assert status["attempt"] == 1
    assert status["error_code"] == "invalid_job_contract"


def test_runner_treats_job_storage_failure_as_non_retryable(tmp_path: Path) -> None:
    from contextunity.forge.jobs.runner import run_forge_job_once

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()

    async def storage_invalid(_claim: ClaimedJob) -> None:
        raise ForgeJobStorageError("unsafe store")

    registry.register(CODE_MAP_REFRESH_KIND, storage_invalid)
    assert asyncio.run(run_forge_job_once(repository, "workspace-1", registry, owner="worker-1"))
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "failed"
    assert status["attempt"] == 1
    assert status["error_code"] == "job_storage_invalid"


def test_progress_bound_covers_documentation_discovery_limit(tmp_path: Path) -> None:
    from contextunity.forge.jobs.repository import MAX_PROGRESS_ITEMS

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    enqueue(repository, "revision-1")
    claim = repository.claim(workspace_id="workspace-1", owner="worker-1")
    assert claim is not None
    repository.bind_plan(claim, plan_digest="a" * 64, items_total=4_160)
    repository.update_progress(
        claim,
        items_total=4_160,
        items_completed=4_160,
        items_failed=0,
    )
    with pytest.raises(ForgeJobInvalidArgumentError):
        repository.update_progress(
            claim,
            items_total=MAX_PROGRESS_ITEMS + 1,
            items_completed=0,
            items_failed=0,
        )


def test_runner_converts_unexpected_handler_error_to_retry_state(tmp_path: Path) -> None:
    from contextunity.forge.jobs.runner import run_forge_job_once

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()

    async def fail(_claim: ClaimedJob) -> None:
        raise RuntimeError("secret detail")

    registry.register(CODE_MAP_REFRESH_KIND, fail)
    assert asyncio.run(run_forge_job_once(repository, "workspace-1", registry, owner="worker-1"))
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "queued"
    assert status["error_code"] == "handler_failed"


@pytest.mark.asyncio
async def test_runner_cancels_handler_immediately_when_lease_renewal_is_lost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import runner

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def blocked(_claim: ClaimedJob) -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    def lose_lease(_claim: ClaimedJob, *, lease_seconds: float = 60.0) -> None:
        raise ForgeJobConflictError("lost")

    registry.register(CODE_MAP_REFRESH_KIND, blocked)
    monkeypatch.setattr(runner, "HEARTBEAT_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr(repository, "renew", lose_lease)

    assert await runner.run_forge_job_once(repository, "workspace-1", registry, owner="worker-1")
    assert started.is_set()
    assert cancelled.is_set()


@pytest.mark.asyncio
async def test_runner_cancels_handler_when_workspace_identity_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.jobs import runner

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = enqueue(repository, "revision-1")
    registry = ForgeJobRegistry()
    started = asyncio.Event()
    cancelled = asyncio.Event()
    active = [True]

    async def blocked(_claim: ClaimedJob) -> None:
        started.set()
        active[0] = False
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    registry.register(CODE_MAP_REFRESH_KIND, blocked)
    monkeypatch.setattr(runner, "HEARTBEAT_INTERVAL_SECONDS", 0.01)

    assert await runner.run_forge_job_once(
        repository,
        "workspace-1",
        registry,
        owner="worker-1",
        active_guard=lambda: active[0],
    )
    assert started.is_set()
    assert cancelled.is_set()
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "failed"
    assert status["error_code"] == "workspace_changed"


@pytest.mark.asyncio
async def test_runner_records_worker_contract_loss_after_claim(tmp_path: Path) -> None:
    from contextunity.forge.jobs.runner import run_forge_job_once

    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    job_id = enqueue(repository, "revision-1")
    active = iter((True, False))

    assert await run_forge_job_once(
        repository,
        "workspace-1",
        ForgeJobRegistry(),
        owner="worker-1",
        active_guard=lambda: next(active),
        inactive_error_code="worker_contract_changed",
        inactive_retryable=True,
    )
    status = repository.status(workspace_id="workspace-1", job_id=job_id)
    assert status["state"] == "queued"
    assert status["error_code"] == "worker_contract_changed"
