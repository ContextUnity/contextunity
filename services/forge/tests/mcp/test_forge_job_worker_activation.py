"""Owner tests split from the Forge durable job suite."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Never
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceResult,
    DeleteCellSourceCommand,
)
from contextunity.core.types import JsonDict
from support.documentation_jobs import (
    documentation_config,
    documentation_refresh_payload,
    documentation_source,
    documentation_workspace,
)

from contextunity.forge.config import ForgeConfig
from contextunity.forge.documentation import service as documentation_service
from contextunity.forge.documentation.sources import DiscoveredDoc
from contextunity.forge.jobs.contracts import (
    DOCS_DELETE_KIND,
    DOCS_REFRESH_KIND,
    DOCS_RENAME_KIND,
    ClaimedJob,
)
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository


@pytest.mark.asyncio
async def test_worker_does_not_acquire_lock_when_contract_is_inactive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker
    from contextunity.forge.workspace.identity import LocalWorkspace

    cache = tmp_path / "cache"
    cache.mkdir()
    local_workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path.parent,
        cache_dir=cache,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(cache / "jobs.sqlite3")

    def open_repository(_workspace: object) -> ForgeJobRepository:
        return repository

    def register_job(*_args: object, **_kwargs: object) -> None:
        return None

    def recover_interrupted(**_kwargs: object) -> Never:
        pytest.fail("inactive worker must not recover jobs")

    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: local_workspace)
    monkeypatch.setattr(worker, "open_job_repository", open_repository)
    monkeypatch.setattr(worker, "register_code_map_refresh_job", register_job)
    monkeypatch.setattr(worker, "register_documentation_jobs", register_job)
    monkeypatch.setattr(repository, "recover_interrupted", recover_interrupted)
    contract = f"sha256:{'a' * 64}"

    await worker.run_worker(
        once=False,
        poll_seconds=0.1,
        active_guard=lambda: False,
        worker_contract=contract,
    )

    assert not (cache / "forge-jobs-worker.lock").exists()


@pytest.mark.asyncio
async def test_worker_once_skips_artifact_reconciliation_when_contract_is_inactive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker
    from contextunity.forge.workspace.identity import LocalWorkspace

    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path.parent,
        cache_dir=tmp_path,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")

    def reconcile_artifacts(*_args: object) -> Never:
        pytest.fail("inactive worker must not reconcile artifacts")

    monkeypatch.setattr(
        worker,
        "reconcile_terminal_code_map_artifacts",
        reconcile_artifacts,
    )

    assert not await worker.run_worker_once(
        job_repository=repository,
        job_workspace=workspace,
        job_registry=ForgeJobRegistry(),
        job_owner="worker-1",
        active_guard=lambda: False,
    )


@pytest.mark.asyncio
async def test_worker_skips_standby_when_contract_lapses_during_lock_attempt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker
    from contextunity.forge.workspace.identity import LocalWorkspace

    class Lock:
        def try_acquire(self) -> bool:
            active[0] = False
            return False

        def release(self) -> None:
            return None

    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path.parent,
        cache_dir=tmp_path,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    active = [True]
    readiness: list[str] = []

    def open_repository(_workspace: object) -> ForgeJobRepository:
        return repository

    def create_lock(*_args: object, **_kwargs: object) -> Lock:
        return Lock()

    def register_job(*_args: object, **_kwargs: object) -> None:
        return None

    def recover_interrupted(**_kwargs: object) -> Never:
        pytest.fail("inactive worker must not recover jobs")

    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(worker, "open_job_repository", open_repository)
    monkeypatch.setattr(worker, "ForgeWorkerLock", create_lock)
    monkeypatch.setattr(worker, "register_code_map_refresh_job", register_job)
    monkeypatch.setattr(worker, "register_documentation_jobs", register_job)
    monkeypatch.setattr(repository, "recover_interrupted", recover_interrupted)

    await worker.run_worker(
        once=False,
        poll_seconds=0.1,
        active_guard=lambda: active[0],
        readiness=readiness.append,
    )

    assert readiness == []


@pytest.mark.asyncio
async def test_worker_skips_activation_after_contract_lapses_during_recovery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker
    from contextunity.forge.workspace.identity import LocalWorkspace

    class Lock:
        def acquire(self) -> None:
            return None

        def release(self) -> None:
            return None

    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path.parent,
        cache_dir=tmp_path,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    active = [True]
    readiness: list[str] = []
    activations: list[str] = []

    def open_repository(_workspace: object) -> ForgeJobRepository:
        return repository

    def create_lock(*_args: object, **_kwargs: object) -> Lock:
        return Lock()

    def register_job(*_args: object, **_kwargs: object) -> None:
        return None

    def run_worker_once(**_kwargs: object) -> Never:
        pytest.fail("inactive worker must not run jobs")

    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(worker, "open_job_repository", open_repository)
    monkeypatch.setattr(worker, "ForgeWorkerLock", create_lock)
    monkeypatch.setattr(worker, "register_code_map_refresh_job", register_job)
    monkeypatch.setattr(worker, "register_documentation_jobs", register_job)

    def recover_interrupted(**_kwargs: object) -> int:
        active[0] = False
        return 0

    monkeypatch.setattr(repository, "recover_interrupted", recover_interrupted)
    monkeypatch.setattr(
        worker,
        "run_worker_once",
        run_worker_once,
    )

    await worker.run_worker(
        once=True,
        poll_seconds=0.1,
        active_guard=lambda: active[0],
        readiness=readiness.append,
        on_active=lambda: activations.append("active"),
    )

    assert activations == []
    assert readiness == []


@pytest.mark.asyncio
async def test_local_worker_threads_contract_authority_to_documentation_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker
    from contextunity.forge.jobs.errors import ForgeJobHandlerError
    from contextunity.forge.workspace.identity import LocalWorkspace

    class Lock:
        def acquire(self) -> None:
            return None

        def release(self) -> None:
            return None

    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path.parent,
        cache_dir=tmp_path,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    active = [True]
    authorities: list[Callable[[], None] | None] = []

    def open_repository(_workspace: object) -> ForgeJobRepository:
        return repository

    def register_code_map(*_args: object) -> None:
        return None

    def register_docs(
        *_args: object,
        effect_authority: Callable[[], None] | None = None,
    ) -> None:
        authorities.append(effect_authority)

    async def no_work(**_kwargs: object) -> bool:
        return False

    def create_lock(*_args: object, **_kwargs: object) -> Lock:
        return Lock()

    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(worker, "open_job_repository", open_repository)
    monkeypatch.setattr(worker, "ForgeWorkerLock", create_lock)
    monkeypatch.setattr(worker, "register_code_map_refresh_job", register_code_map)
    monkeypatch.setattr(worker, "register_documentation_jobs", register_docs)
    monkeypatch.setattr(worker, "run_worker_once", no_work)

    await worker.run_worker(once=True, poll_seconds=0.1, active_guard=lambda: active[0])

    assert len(authorities) == 1
    authority = authorities[0]
    assert authority is not None
    active[0] = False
    with pytest.raises(ForgeJobHandlerError) as error:
        authority()
    assert error.value.error_code == "worker_contract_changed"
    assert error.value.retryable is True


@pytest.mark.asyncio
async def test_nonlocal_worker_composes_docs_without_effect_authority(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.forge.jobs import worker
    from contextunity.forge.workspace.identity import LocalWorkspace

    class Lock:
        def acquire(self) -> None:
            return None

        def release(self) -> None:
            return None

    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path.parent,
        cache_dir=tmp_path,
        workspace_id="workspace-1",
    )
    repository = ForgeJobRepository(tmp_path / "jobs.sqlite3")
    authorities: list[Callable[[], None] | None] = []

    def register_code_map(*_args: object) -> None:
        return None

    def register_docs(
        *_args: object,
        effect_authority: Callable[[], None] | None = None,
    ) -> None:
        authorities.append(effect_authority)

    def create_lock(*_args: object, **_kwargs: object) -> Lock:
        return Lock()

    async def no_work(**_kwargs: object) -> bool:
        return False

    def open_repository(_workspace: object) -> ForgeJobRepository:
        return repository

    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(worker, "open_job_repository", open_repository)
    monkeypatch.setattr(worker, "ForgeWorkerLock", create_lock)
    monkeypatch.setattr(worker, "register_code_map_refresh_job", register_code_map)
    monkeypatch.setattr(worker, "register_documentation_jobs", register_docs)
    monkeypatch.setattr(worker, "run_worker_once", no_work)

    await worker.run_worker(once=True, poll_seconds=0.1)

    assert authorities == [None]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    (
        "scenario",
        "revoke_at_assertion",
        "revoke_before_return_effect",
        "expected_brain_events",
    ),
    [
        ("refresh", 2, None, []),
        ("delete", 2, None, []),
        ("rename_delete", 2, None, []),
        ("rename_upsert", 3, None, ["brain:delete"]),
        ("refresh", None, "upsert", ["brain:upsert"]),
        ("delete", None, "delete", ["brain:delete"]),
        ("rename_delete", None, "delete", ["brain:delete"]),
        ("rename_upsert", None, "upsert", ["brain:delete", "brain:upsert"]),
    ],
)
async def test_worker_composition_fences_workspace_replacement_before_docs_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
    revoke_at_assertion: int | None,
    revoke_before_return_effect: str | None,
    expected_brain_events: list[str],
) -> None:
    """A replaced workspace blocks subsequent local-worker Brain effects and receipts."""
    from contextunity.forge.jobs import worker

    class Lock:
        def acquire(self) -> None:
            return None

        def release(self) -> None:
            return None

    class Brain:
        async def delete_document(self, *, command: DeleteCellSourceCommand) -> CellSourceResult:
            events.append("brain:delete")
            result = CellSourceResult(
                outcome="deleted",
                state="deleted",
                source_id=source_id,
                revision_id=uuid4(),
                previous_revision_id=revision_id,
                record_count=0,
            )
            if revoke_before_return_effect == "delete":
                current[0] = False
            return result

        async def ingest_document(self, *, command: CellSourceCommand) -> CellSourceResult:
            events.append("brain:upsert")
            result = CellSourceResult(
                outcome="created",
                state="active",
                source_id=uuid4(),
                revision_id=uuid4(),
                previous_revision_id=None,
                record_count=len(command.records),
            )
            if revoke_before_return_effect == "upsert":
                current[0] = False
            return result

    workspace = documentation_workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    old_path = "docs/old.md"
    new_path = "docs/new.md"
    source = tmp_path / new_path
    source.parent.mkdir()
    source.write_text("# New\n", encoding="utf-8")
    source_id = uuid4()
    revision_id = uuid4()

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    def discover_docs(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return [
            documentation_source(
                rel_path=new_path,
                path=source,
                service="contextunity.core",
            )
        ]

    def seed_active_source() -> None:
        repository.enqueue(
            workspace_id=workspace.workspace_id,
            kind=DOCS_REFRESH_KIND,
            resource_key="docs:seed",
            revision="seed-revision",
            payload=documentation_refresh_payload(
                service=None, force=False, paths=[old_path], deleted_source_paths=[]
            ),
        )
        claim = repository.claim(workspace_id=workspace.workspace_id, owner="seed")
        assert claim is not None
        repository.record_document_lifecycle_receipt(
            claim,
            receipt={
                "operation_id": str(uuid4()),
                "document_key": f"forge:{workspace.workspace_id}:{old_path}",
                "input_revision": "a" * 64,
                "expected_revision_id": None,
                "source_id": str(source_id),
                "revision_id": str(revision_id),
                "previous_revision_id": None,
                "operation": "create",
                "outcome": "created",
                "state": "active",
            },
        )
        repository.complete(claim, result_code="documentation_updated")

    payload: JsonDict
    if scenario == "refresh":
        kind = DOCS_REFRESH_KIND
        payload = documentation_refresh_payload(
            service=None, force=False, paths=[new_path], deleted_source_paths=[]
        )
    elif scenario == "delete":
        seed_active_source()
        kind = DOCS_DELETE_KIND
        payload = {"source_paths": [old_path]}
    else:
        seed_active_source()
        kind = DOCS_RENAME_KIND
        payload = {"from_source_path": old_path, "replacement_path": new_path}
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=kind,
        resource_key=f"docs:{scenario}",
        revision="request-revision",
        payload=payload,
    )
    events: list[str] = []

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain]:
        yield Brain()

    current = [True]
    original_assert_claim_active = repository.assert_claim_active
    assertions = 0

    def assert_claim_active(claim: ClaimedJob) -> None:
        nonlocal assertions
        original_assert_claim_active(claim)
        assertions += 1
        if assertions == revoke_at_assertion:
            current[0] = False

    def create_lock(*_args: object, **_kwargs: object) -> Lock:
        return Lock()

    def open_repository(_workspace: object) -> ForgeJobRepository:
        return repository

    def workspace_is_current(_workspace: object) -> bool:
        return current[0]

    def reconcile_artifacts(*_args: object) -> None:
        return None

    monkeypatch.setattr(worker, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(worker, "open_job_repository", open_repository)
    monkeypatch.setattr(worker, "ForgeWorkerLock", create_lock)
    monkeypatch.setattr(worker, "workspace_instance_is_current", workspace_is_current)
    monkeypatch.setattr(worker, "reconcile_terminal_code_map_artifacts", reconcile_artifacts)
    monkeypatch.setattr(documentation_service, "discover_docs_for_refresh", discover_docs)
    monkeypatch.setattr(documentation_service, "get_config", get_config)
    monkeypatch.setattr(documentation_service, "open_brain_for_refresh", open_brain)
    monkeypatch.setattr(repository, "assert_claim_active", assert_claim_active)

    await worker.run_worker(once=True, poll_seconds=0.1, active_guard=lambda: True)

    status = repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])
    assert status["state"] == "queued"
    assert status["error_code"] == "worker_contract_changed"
    assert events == expected_brain_events
    replacement = repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=f"forge:{workspace.workspace_id}:{new_path}",
    )
    assert replacement is None
    old = repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=f"forge:{workspace.workspace_id}:{old_path}",
    )
    if scenario == "rename_upsert":
        assert old is not None
        assert old["state"] == "deleted"
    elif scenario == "refresh":
        assert old is None
    else:
        assert old is not None
        assert old["state"] == "active"
