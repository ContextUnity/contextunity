"""SQLite restart regressions for documentation operation progress and replay."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path
from typing import TypeAlias

import pytest
from support.frozen_forge_jobs_v1 import create_frozen_forge_jobs_v1_database

from contextunity.forge.documentation import jobs as documentation_jobs
from contextunity.forge.documentation.execution import DocumentOperation
from contextunity.forge.jobs.contracts import ClaimedJob
from contextunity.forge.jobs.errors import ForgeJobHandlerError
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.workspace.identity import LocalWorkspace

SchemaSnapshot: TypeAlias = tuple[int, tuple[tuple[str, str, str], ...]]


def _workspace(tmp_path: Path) -> LocalWorkspace:
    cache = tmp_path / "workspace-1"
    cache.mkdir()
    cache.chmod(0o700)
    marker = cache / ".workspace-instance"
    marker.write_text("fixture-instance", encoding="utf-8")
    marker.chmod(0o600)
    return LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-1",
        instance_token="fixture-instance",
    )


def _enqueue_refresh(repository: ForgeJobRepository, workspace: LocalWorkspace) -> str:
    return repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="request-revision",
        payload={"service": None, "force": False, "paths": [], "deleted_source_paths": []},
    )["job_id"]


def _operation(path: str) -> DocumentOperation:
    return {
        "operation": "upsert",
        "source_path": path,
        "path": f"/tmp/{path}",
        "service": "contextunity.docs",
        "source_group": "contextunity.docs",
        "revision": path,
        "force": False,
    }


def _frozen_schema_snapshot(database: Path) -> SchemaSnapshot:
    with sqlite3.connect(database) as connection:
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        objects = tuple(
            (str(row[0]), str(row[1]), str(row[2]))
            for row in connection.execute(
                "SELECT type, name, sql FROM sqlite_master "
                "WHERE name NOT LIKE 'sqlite_%' ORDER BY type, name"
            )
        )
    return version, objects


def _frozen_repository(workspace: LocalWorkspace) -> tuple[ForgeJobRepository, SchemaSnapshot]:
    database = workspace.cache_dir / "forge-jobs.sqlite3"
    create_frozen_forge_jobs_v1_database(database)
    before = _frozen_schema_snapshot(database)
    return ForgeJobRepository(database), before


def _run_registered_worker(
    repository: ForgeJobRepository,
    workspace: LocalWorkspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker as jobs_worker

    def open_repository(_workspace: LocalWorkspace) -> ForgeJobRepository:
        return repository

    def workspace_is_current(_workspace: LocalWorkspace) -> bool:
        return True

    monkeypatch.setattr(jobs_worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(jobs_worker, "open_job_repository", open_repository)
    monkeypatch.setattr(jobs_worker, "workspace_instance_is_current", workspace_is_current)

    asyncio.run(jobs_worker.run_worker(once=True, poll_seconds=0.05))


def _registered_mcp_status(
    repository: ForgeJobRepository,
    workspace: LocalWorkspace,
    job_id: str,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, object]:
    from contextunity.forge.mcp import server

    def open_repository(_workspace: LocalWorkspace) -> ForgeJobRepository:
        return repository

    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(documentation_jobs, "open_job_repository", open_repository)
    result = asyncio.run(
        server.create_local_mcp().call_tool("get_doc_job_status", {"job_id": job_id})
    )
    assert isinstance(result.structured_content, dict)
    return result.structured_content


def test_permanent_item_failure_advances_durable_progress_position_across_reopen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    repository, schema_before = _frozen_repository(workspace)
    job_id = _enqueue_refresh(repository, workspace)
    operations = [_operation("docs/bad.md"), _operation("docs/good.md")]
    calls: list[str] = []

    def plan(_claim: ClaimedJob, _workspace: LocalWorkspace) -> list[DocumentOperation]:
        return operations

    monkeypatch.setattr(documentation_jobs, "_operations", plan)

    async def execute(
        operation: DocumentOperation,
        _workspace: LocalWorkspace,
        *,
        claim: ClaimedJob,
        repository: ForgeJobRepository,
    ) -> None:
        del claim, repository
        calls.append(operation["source_path"])
        if operation["source_path"] == "docs/bad.md":
            raise ForgeJobHandlerError("invalid_source", retryable=False)

    monkeypatch.setattr(documentation_jobs, "_upsert", execute)
    _run_registered_worker(repository, workspace, monkeypatch)

    reopened = ForgeJobRepository(workspace.cache_dir / "forge-jobs.sqlite3")
    status = reopened.status(workspace_id=workspace.workspace_id, job_id=job_id)
    mcp_status = _registered_mcp_status(reopened, workspace, job_id, monkeypatch)
    assert calls == ["docs/bad.md", "docs/good.md"]
    assert status["state"] == "failed"
    assert status["error_code"] == "documentation_item_failed"
    assert (status["items_completed"], status["items_failed"]) == (1, 1)
    assert status["items_completed"] + status["items_failed"] == 2
    assert mcp_status == {
        "job_id": job_id,
        "status": "failed",
        "files_total": 2,
        "files_completed": 1,
        "files_failed": 1,
        "error_code": "FORGE_DOC_JOB_FAILED",
        "error": "Documentation job failed; inspect local worker logs",
        "failure_reason": "documentation_item_failed",
        "successor_job_id": None,
        "successor_state": None,
    }
    assert _frozen_schema_snapshot(workspace.cache_dir / "forge-jobs.sqlite3") == schema_before


def test_same_plan_drift_replay_resumes_after_prior_success_without_double_counting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    repository, schema_before = _frozen_repository(workspace)
    job_id = _enqueue_refresh(repository, workspace)
    operations = [_operation("docs/first.md"), _operation("docs/drift.md")]
    calls: list[str] = []
    drifted = False

    def plan(_claim: ClaimedJob, _workspace: LocalWorkspace) -> list[DocumentOperation]:
        return operations

    monkeypatch.setattr(documentation_jobs, "_operations", plan)

    async def execute(
        operation: DocumentOperation,
        _workspace: LocalWorkspace,
        *,
        claim: ClaimedJob,
        repository: ForgeJobRepository,
    ) -> None:
        del claim, repository
        nonlocal drifted
        calls.append(operation["source_path"])
        if operation["source_path"] == "docs/drift.md" and not drifted:
            drifted = True
            raise ForgeJobHandlerError("source_revision_changed", retryable=False)

    monkeypatch.setattr(documentation_jobs, "_upsert", execute)
    _run_registered_worker(repository, workspace, monkeypatch)

    reopened = ForgeJobRepository(workspace.cache_dir / "forge-jobs.sqlite3")
    status = reopened.status(workspace_id=workspace.workspace_id, job_id=job_id)
    mcp_status = _registered_mcp_status(reopened, workspace, job_id, monkeypatch)
    assert calls == ["docs/first.md", "docs/drift.md", "docs/drift.md"]
    assert status["state"] == "succeeded"
    assert status["error_code"] is None
    assert (status["items_completed"], status["items_failed"]) == (2, 0)
    assert status["items_completed"] + status["items_failed"] == 2
    assert mcp_status == {
        "job_id": job_id,
        "status": "succeeded",
        "files_total": 2,
        "files_completed": 2,
        "files_failed": 0,
        "error_code": None,
        "error": None,
        "failure_reason": None,
        "successor_job_id": None,
        "successor_state": None,
    }
    assert _frozen_schema_snapshot(workspace.cache_dir / "forge-jobs.sqlite3") == schema_before
