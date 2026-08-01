"""Generic Forge lifecycle tests for documentation maintenance jobs."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

import pytest

from contextunity.forge.documentation import jobs as documentation_jobs
from contextunity.forge.jobs.contracts import DOCS_RENAME_KIND, ClaimedJob
from contextunity.forge.jobs.errors import ForgeJobHandlerError
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runner import run_forge_job_once
from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError
from contextunity.forge.workspace.identity import LocalWorkspace


def _workspace(tmp_path: Path) -> LocalWorkspace:
    cache = tmp_path / "cache"
    cache.mkdir()
    return LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=cache,
        workspace_id="workspace-1",
    )


def test_documentation_plan_construction_does_not_starve_lease_heartbeat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import runner

    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_RENAME_KIND,
        resource_key="docs:slow-plan",
        revision="revision-1",
        payload={
            "from_source_path": "docs/old.md",
            "replacement_path": "docs/new.md",
        },
    )
    renewals = 0
    original_renew = repository.renew

    def slow_operations(_claim: ClaimedJob, _workspace: LocalWorkspace) -> list[object]:
        time.sleep(0.05)
        return []

    def renew(claim: ClaimedJob, *, lease_seconds: float = 60.0) -> None:
        nonlocal renewals
        renewals += 1
        original_renew(claim, lease_seconds=lease_seconds)

    monkeypatch.setattr(documentation_jobs, "_operations", slow_operations)
    monkeypatch.setattr(repository, "renew", renew)
    monkeypatch.setattr(runner, "HEARTBEAT_INTERVAL_SECONDS", 0.005)
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    assert renewals > 0
    assert (
        repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])["state"]
        == "succeeded"
    )


def test_documentation_rename_runs_delete_before_refresh_and_reports_progress(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    replacement = tmp_path / "contextunity" / "docs" / "new.md"
    replacement.parent.mkdir(parents=True)
    replacement.write_text("# New\n", encoding="utf-8")
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "discover_docs_for_refresh",
        lambda _service, _paths: [
            {
                "rel_path": "contextunity/docs/new.md",
                "path": str(replacement),
                "service": "contextunity.core",
                "doc_type": "guide",
            }
        ],
    )
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "get_config",
        lambda: type(
            "Config",
            (),
            {"librarian_max_file_bytes": 1024, "monorepo_path": tmp_path},
        )(),
    )
    effects: list[str] = []

    async def delete(source_path: str, _workspace: LocalWorkspace) -> None:
        effects.append(f"delete:{source_path}")

    async def upsert(operation: object, _workspace: LocalWorkspace) -> None:
        effects.append("upsert")

    monkeypatch.setattr(documentation_jobs, "_delete_source", delete)
    monkeypatch.setattr(documentation_jobs, "_upsert", upsert)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_RENAME_KIND,
        resource_key="docs:rename",
        revision="revision-1",
        payload={
            "from_source_path": "docs/old.md",
            "replacement_path": "contextunity/docs/new.md",
        },
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )

    assert effects == ["delete:docs/old.md", "upsert"]
    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "succeeded"
    assert status["items_total"] == 2
    assert status["items_completed"] == 2
    assert status["items_failed"] == 0


def test_documentation_transient_failure_is_retried_by_generic_runner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(
        documentation_jobs,
        "_operations",
        lambda _claim, _workspace: [
            {
                "operation": "upsert",
                "source_path": "docs/a.md",
                "path": "/tmp/a.md",
                "service": "contextunity.core",
                "doc_type": "guide",
                "revision": "revision",
            }
        ],
    )

    async def fail(_operation: object, _workspace: LocalWorkspace) -> None:
        raise ForgeJobHandlerError("brain_unavailable", retryable=True)

    monkeypatch.setattr(documentation_jobs, "_upsert", fail)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="revision-1",
        payload={
            "service": None,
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
    assert status["state"] == "queued"
    assert status["error_code"] == "brain_unavailable"


def test_documentation_producer_uses_generic_repository_and_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(
        documentation_jobs,
        "open_job_repository",
        lambda _workspace: repository,
    )

    result = documentation_jobs.enqueue_doc_delete_job(["docs/old.md"])
    status = documentation_jobs.get_doc_job_status(result["job_id"])

    assert result["status"] == "queued"
    assert status["status"] == "queued"
    assert status["files_total"] == 0


def test_documentation_producer_uses_explicit_workspace_without_global_resolution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(
        documentation_jobs,
        "resolve_job_workspace",
        lambda: pytest.fail("explicit workspace must not be re-resolved"),
    )
    monkeypatch.setattr(
        documentation_jobs,
        "open_job_repository",
        lambda selected: repository if selected == workspace else pytest.fail("wrong workspace"),
    )

    result = documentation_jobs.enqueue_doc_refresh_job(
        paths=["docs/architecture.md"],
        workspace=workspace,
    )

    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "queued"


def test_repeated_documentation_requests_coalesce_exact_request(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(documentation_jobs, "open_job_repository", lambda _workspace: repository)
    paths = [f"docs/{index:02d}-{'x' * 480}.md" for index in range(64)]

    first = documentation_jobs.enqueue_doc_refresh_job(
        service=None,
        force=False,
        paths=paths,
    )
    second = documentation_jobs.enqueue_doc_refresh_job(
        service=None,
        force=False,
        paths=paths,
    )

    assert first == second
    status = repository.status(workspace_id=workspace.workspace_id, job_id=first["job_id"])
    assert status["state"] == "queued"


def test_rename_delete_failure_prevents_replacement_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    operations = [
        {
            "operation": "delete",
            "source_path": "docs/old.md",
            "path": "",
            "service": "",
            "doc_type": "",
            "revision": "deleted:docs/old.md",
        },
        {
            "operation": "upsert",
            "source_path": "docs/new.md",
            "path": "/tmp/new.md",
            "service": "contextunity.core",
            "doc_type": "guide",
            "revision": "new",
        },
    ]
    monkeypatch.setattr(documentation_jobs, "_operations", lambda *_args: operations)

    async def fail_delete(_source: str, _workspace: LocalWorkspace) -> None:
        raise ForgeJobHandlerError("source_recreated", retryable=False)

    async def forbidden_upsert(*_args: object) -> None:
        pytest.fail("replacement refresh must not run after delete failure")

    monkeypatch.setattr(documentation_jobs, "_delete_source", fail_delete)
    monkeypatch.setattr(documentation_jobs, "_upsert", forbidden_upsert)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_RENAME_KIND,
        resource_key="docs:rename",
        revision="revision-1",
        payload={"from_source_path": "docs/old.md", "replacement_path": "docs/new.md"},
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "source_recreated"
    assert status["items_failed"] == 1


def test_persisted_documentation_payload_is_revalidated_before_discovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "discover_docs_for_refresh",
        lambda *_args: pytest.fail("invalid payload must fail before discovery"),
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


@pytest.mark.parametrize("paths", [None, []])
def test_documentation_producer_rejects_empty_refresh(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    paths: list[str] | None,
) -> None:
    workspace = _workspace(tmp_path)
    repo = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(documentation_jobs, "open_job_repository", lambda _workspace: repo)

    with pytest.raises(ForgeLabInvalidArgumentError, match="at least one source"):
        documentation_jobs.enqueue_doc_refresh_job(service=None, force=False, paths=paths)


def test_documentation_producer_canonicalizes_deletion_only_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def enqueue(kind: str, payload: dict[str, object], **_kwargs: object) -> dict[str, str]:
        captured.update(kind=kind, payload=payload)
        return {"job_id": "job-1", "status": "queued"}

    monkeypatch.setattr(documentation_jobs, "_enqueue", enqueue)

    result = documentation_jobs.enqueue_doc_refresh_job(deleted_source_paths=["docs/old.md"])

    assert result == {"job_id": "job-1", "status": "queued"}
    assert captured["payload"] == {
        "service": None,
        "force": False,
        "paths": [],
        "deleted_source_paths": ["docs/old.md"],
    }


def test_documentation_producer_accepts_deleted_service_markdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def enqueue(kind: str, payload: dict[str, object], **_kwargs: object) -> dict[str, str]:
        captured.update(kind=kind, payload=payload)
        return {"job_id": "job-1", "status": "queued"}

    monkeypatch.setattr(documentation_jobs, "_enqueue", enqueue)

    documentation_jobs.enqueue_doc_refresh_job(deleted_source_paths=["services/brain/README.md"])

    assert captured["payload"] == {
        "service": None,
        "force": False,
        "paths": [],
        "deleted_source_paths": ["services/brain/README.md"],
    }


@pytest.mark.parametrize(
    "source_path",
    [".agents/README.md", "services/brain/secrets/README.md"],
)
def test_documentation_producer_rejects_deleted_non_admissible_source(
    source_path: str,
) -> None:
    with pytest.raises(ForgeLabInvalidArgumentError, match="Invalid documentation source"):
        documentation_jobs.enqueue_doc_delete_job([source_path])


@pytest.mark.parametrize(
    "source_path",
    [".agents/README.md", "services/brain/secrets/README.md"],
)
def test_documentation_producer_rejects_refresh_non_admissible_source(
    source_path: str,
) -> None:
    with pytest.raises(ForgeLabInvalidArgumentError, match="Invalid workspace-relative"):
        documentation_jobs.enqueue_doc_refresh_job(paths=[source_path])


def test_documentation_producer_rejects_rename_replacement_non_admissible_source() -> None:
    with pytest.raises(ForgeLabInvalidArgumentError, match="Invalid workspace-relative"):
        documentation_jobs.enqueue_doc_rename_job(
            from_source_path="docs/old.md",
            replacement_path="services/brain/secrets/README.md",
        )


@pytest.mark.parametrize("deleted", [[], ["docs/old.md"]])
def test_documentation_worker_rejects_persisted_unscoped_refresh(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    deleted: list[str],
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "discover_docs_for_refresh",
        lambda *_args: pytest.fail("unscoped payload must fail before discovery"),
    )
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:unscoped",
        revision="revision-1",
        payload={
            "service": None,
            "force": False,
            "paths": None,
            "deleted_source_paths": deleted,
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


def test_documentation_worker_rejects_zero_source_service(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspace = _workspace(tmp_path)
    repo = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    monkeypatch.setattr(
        documentation_jobs.ingestion, "discover_docs_for_refresh", lambda *_args: []
    )
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "get_config",
        lambda: type("Config", (), {"monorepo_path": tmp_path, "librarian_max_file_bytes": 1024})(),
    )
    result = repo.enqueue(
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
    documentation_jobs.register_documentation_jobs(registry, repo, workspace)

    assert asyncio.run(run_forge_job_once(repo, workspace.workspace_id, registry, owner="worker-1"))
    status = repo.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "no_sources"


def test_documentation_force_is_part_of_worker_operation_plan(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspace = _workspace(tmp_path)
    source = tmp_path / "docs" / "a.md"
    source.parent.mkdir()
    source.write_text("# A\n", encoding="utf-8")
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "discover_docs_for_refresh",
        lambda *_args: [
            {
                "rel_path": "docs/a.md",
                "path": str(source),
                "service": "contextunity.docs",
                "doc_type": "documentation",
            }
        ],
    )
    monkeypatch.setattr(
        documentation_jobs.ingestion,
        "get_config",
        lambda: type("Config", (), {"monorepo_path": tmp_path, "librarian_max_file_bytes": 1024})(),
    )
    repo = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    repo.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:force",
        revision="revision-1",
        payload={
            "service": None,
            "force": False,
            "paths": ["docs/a.md"],
            "deleted_source_paths": [],
        },
    )
    claim = repo.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None

    operations = documentation_jobs._operations(claim, workspace)

    assert operations[0]["force"] is False


def test_documentation_retry_rejects_changed_operation_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    selected = {"source_path": "docs/a.md"}

    def operations(*_args: object) -> list[dict[str, str]]:
        return [
            {
                "operation": "upsert",
                "source_path": selected["source_path"],
                "path": f"/tmp/{selected['source_path']}",
                "service": "contextunity.core",
                "doc_type": "guide",
                "revision": selected["source_path"],
            }
        ]

    effects = {"count": 0}

    async def transient(*_args: object) -> None:
        effects["count"] += 1
        raise ForgeJobHandlerError("brain_unavailable", retryable=True)

    monkeypatch.setattr(documentation_jobs, "_operations", operations)
    monkeypatch.setattr(documentation_jobs, "_upsert", transient)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="revision-1",
        payload={"service": None, "force": False, "paths": [], "deleted_source_paths": []},
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)
    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    selected["source_path"] = "docs/b.md"
    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-2")
    )

    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "operation_set_changed"
    assert effects["count"] == 1
