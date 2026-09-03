"""Documentation job planning, payload-validation, and lease tests."""

import asyncio
import threading
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.cell_source import CellSourceCommand, CellSourceResult
from support.documentation_jobs import (
    documentation_config,
    documentation_refresh_payload,
    documentation_source,
)
from support.documentation_jobs import documentation_workspace as _workspace

from contextunity.forge.config import ForgeConfig
from contextunity.forge.documentation import jobs as documentation_jobs
from contextunity.forge.documentation import service as documentation_service
from contextunity.forge.documentation.sources import DiscoveredDoc
from contextunity.forge.jobs import runner
from contextunity.forge.jobs.contracts import DOCS_REFRESH_KIND, ClaimedJob
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runner import run_forge_job_once


class PlanDocumentationBrain:
    """Minimal successful Brain boundary for plan-heartbeat composition."""

    async def ingest_document(self, *, command: CellSourceCommand) -> CellSourceResult:
        return CellSourceResult(
            outcome="created",
            state="active",
            source_id=uuid4(),
            revision_id=uuid4(),
            previous_revision_id=None,
            record_count=len(command.records),
        )


def test_documentation_plan_construction_does_not_starve_lease_heartbeat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:slow-plan",
        revision="revision-1",
        payload=documentation_refresh_payload(
            service=None, force=False, paths=["docs/new.md"], deleted_source_paths=[]
        ),
    )
    source = tmp_path / "docs" / "new.md"
    source.parent.mkdir()
    source.write_text("# New\n", encoding="utf-8")
    plan_started = threading.Event()
    renewal_observed = threading.Event()
    release_plan = threading.Event()
    renewals = 0
    original_renew = repository.renew

    def slow_discovery(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        plan_started.set()
        assert release_plan.wait(timeout=1.0)
        return [
            documentation_source(
                rel_path="docs/new.md",
                path=source,
                service="contextunity.docs",
            )
        ]

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    brain = PlanDocumentationBrain()

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[PlanDocumentationBrain]:
        yield brain

    def renew(claim: ClaimedJob, *, lease_seconds: float = 60.0) -> None:
        nonlocal renewals
        renewals += 1
        original_renew(claim, lease_seconds=lease_seconds)
        renewal_observed.set()

    monkeypatch.setattr(documentation_service, "discover_docs_for_refresh", slow_discovery)
    monkeypatch.setattr(documentation_service, "get_config", get_config)
    monkeypatch.setattr(documentation_service, "open_brain_for_refresh", open_brain)
    monkeypatch.setattr(repository, "renew", renew)
    monkeypatch.setattr(runner, "HEARTBEAT_INTERVAL_SECONDS", 0.005)
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    async def run_with_heartbeat_barrier() -> bool:
        task = asyncio.create_task(
            run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
        )
        try:
            assert await asyncio.to_thread(plan_started.wait, 1.0)
            assert await asyncio.to_thread(renewal_observed.wait, 1.0)
        finally:
            release_plan.set()
        return await task

    assert asyncio.run(run_with_heartbeat_barrier())
    assert renewals > 0
    assert (
        repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])["state"]
        == "succeeded"
    )


def test_persisted_documentation_payload_is_revalidated_before_discovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")

    def forbidden_discovery(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        pytest.fail("invalid payload must fail before discovery")

    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "discover_docs_for_refresh",
        forbidden_discovery,
    )
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:invalid",
        revision="revision-1",
        payload={
            "service": 42,
            "force": False,
            "paths": [],
            "deleted_source_paths": [],
        },
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "invalid_payload"


@pytest.mark.parametrize("deleted", [[], ["docs/old.md"]])
def test_documentation_worker_rejects_persisted_unscoped_refresh(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    deleted: list[str],
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")

    def empty_discovery(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return []

    monkeypatch.setattr(documentation_jobs.ingestion, "discover_docs_for_refresh", empty_discovery)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:unscoped",
        revision="revision-1",
        payload=documentation_refresh_payload(
            service=None, force=False, paths=None, deleted_source_paths=deleted
        ),
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "workspace_changed"


def test_documentation_worker_rejects_zero_source_service(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")

    def empty_discovery(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return []

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    monkeypatch.setattr(documentation_jobs.ingestion, "discover_docs_for_refresh", empty_discovery)
    monkeypatch.setattr(documentation_jobs.ingestion, "get_config", get_config)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:empty-service",
        revision="revision-1",
        payload={
            "service": "contextunity.core",
            "force": False,
            "paths": None,
            "deleted_source_paths": [],
        },
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "no_sources"
