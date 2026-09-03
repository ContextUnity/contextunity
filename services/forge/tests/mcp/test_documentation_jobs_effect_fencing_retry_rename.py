"""Documentation job handler, lease, retry, and rename tests."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceResult,
    DeleteCellSourceCommand,
    DocumentSourceRef,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.types import JsonDict
from support.documentation_jobs import (
    documentation_config,
    documentation_refresh_payload,
    documentation_source,
)
from support.documentation_jobs import (
    documentation_workspace as _workspace,
)

from contextunity.forge.config import ForgeConfig
from contextunity.forge.documentation import jobs as documentation_jobs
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
from contextunity.forge.jobs.runner import run_forge_job_once
from contextunity.forge.workspace.identity import LocalWorkspace


class ControlledDocumentationBrain:
    """Public Brain lifecycle surface controlled at the documentation boundary."""

    def __init__(
        self,
        *,
        events: list[str],
        repository: ForgeJobRepository,
        workspace: LocalWorkspace,
        deleted_source_path: str | None = None,
        active_revision_id: UUID | None = None,
        source_id: UUID | None = None,
        ingest_error: PlatformServiceError | None = None,
    ) -> None:
        self.events = events
        self.repository = repository
        self.workspace = workspace
        self.deleted_source_path = deleted_source_path
        self.active_revision_id = active_revision_id
        self.source_id = source_id or uuid4()
        self.ingest_error = ingest_error

    async def delete_document(self, *, command: DeleteCellSourceCommand) -> CellSourceResult:
        assert self.deleted_source_path is not None
        assert self.active_revision_id is not None
        assert isinstance(command.source, DocumentSourceRef)
        assert command.source.source_path == self.deleted_source_path
        assert command.expected_revision_id == self.active_revision_id
        self.events.append("brain:delete")
        return CellSourceResult(
            outcome="deleted",
            state="deleted",
            source_id=self.source_id,
            revision_id=uuid4(),
            previous_revision_id=self.active_revision_id,
            record_count=0,
        )

    async def ingest_document(self, *, command: CellSourceCommand) -> CellSourceResult:
        if self.deleted_source_path is not None:
            receipt = self.repository.latest_document_lifecycle_receipt(
                workspace_id=self.workspace.workspace_id,
                document_key=(f"forge:{self.workspace.workspace_id}:{self.deleted_source_path}"),
            )
            assert receipt is not None
            assert receipt["operation"] == "delete"
            assert receipt["outcome"] == "deleted"
            assert receipt["state"] == "deleted"
            self.events.append("receipt:delete")
        assert command.subject.tenant_id == "_doc"
        self.events.append("brain:upsert")
        if self.ingest_error is not None:
            raise self.ingest_error
        return CellSourceResult(
            outcome="created",
            state="active",
            source_id=uuid4(),
            revision_id=uuid4(),
            previous_revision_id=None,
            record_count=len(command.records),
        )


class _UnavailableRpcError(grpc.RpcError):
    def code(self) -> grpc.StatusCode:
        return grpc.StatusCode.UNAVAILABLE


@pytest.mark.parametrize(
    ("revoke_after_preflight", "expected_state", "expected_ingests"),
    [(False, "succeeded", 1), (True, "queued", 0)],
    ids=["active_claim", "lost_after_preflight"],
)
def test_documentation_upsert_fences_claim_immediately_before_ingest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    revoke_after_preflight: bool,
    expected_state: str,
    expected_ingests: int,
) -> None:
    workspace = _workspace(tmp_path)
    source = tmp_path / "docs" / "guide.md"
    source.parent.mkdir()
    source.write_text("# Guide\n", encoding="utf-8")
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:refresh",
        revision="request-revision",
        payload=documentation_refresh_payload(
            service=None, force=False, paths=["docs/guide.md"], deleted_source_paths=[]
        ),
    )

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    def discover_docs(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return [
            documentation_source(
                rel_path="docs/guide.md",
                path=source,
                service="contextunity.docs",
            )
        ]

    events: list[str] = []
    brain = ControlledDocumentationBrain(
        events=events,
        repository=repository,
        workspace=workspace,
    )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[ControlledDocumentationBrain]:
        yield brain

    original_assert_claim_active = repository.assert_claim_active
    assertions = 0

    def assert_claim_active(claim: ClaimedJob) -> None:
        nonlocal assertions
        assertions += 1
        original_assert_claim_active(claim)
        if revoke_after_preflight and assertions == 1:
            repository.fail(claim, error_code="simulated_lease_loss", retryable=True)

    monkeypatch.setattr(documentation_service, "discover_docs_for_refresh", discover_docs)
    monkeypatch.setattr(documentation_service, "get_config", get_config)
    monkeypatch.setattr(documentation_service, "open_brain_for_refresh", open_brain)
    monkeypatch.setattr(repository, "assert_claim_active", assert_claim_active)
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )

    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert assertions == 2
    assert events.count("brain:upsert") == expected_ingests
    assert status["state"] == expected_state


@pytest.mark.parametrize(
    (
        "scenario",
        "revoke_at_assertion",
        "revoke_at_authority",
        "expected_brain_events",
    ),
    [
        ("refresh", 2, None, []),
        ("delete", 2, None, []),
        ("rename_delete", 2, None, []),
        ("rename_upsert", 3, None, ["brain:delete"]),
        ("refresh", None, 3, ["brain:upsert"]),
        ("delete", None, 3, ["brain:delete"]),
        ("rename_delete", None, 3, ["brain:delete"]),
        (
            "rename_upsert",
            None,
            6,
            ["brain:delete", "receipt:delete", "brain:upsert"],
        ),
    ],
)
def test_documentation_effect_authority_blocks_revoked_worker_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    scenario: str,
    revoke_at_assertion: int | None,
    revoke_at_authority: int | None,
    expected_brain_events: list[str],
) -> None:
    """A local worker contract revocation fences each planned Brain effect."""
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    old_path = "docs/old.md"
    new_path = "docs/new.md"
    source = tmp_path / new_path
    source.parent.mkdir()
    source.write_text("# New\n", encoding="utf-8")
    source_id = uuid4()
    revision_id = uuid4()

    def discover_docs(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return [
            documentation_source(
                rel_path=new_path,
                path=source,
                service="contextunity.core",
            )
        ]

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    def record_active_source() -> None:
        seeded = repository.enqueue(
            workspace_id=workspace.workspace_id,
            kind=DOCS_REFRESH_KIND,
            resource_key="docs:seed",
            revision="seed-revision",
            payload=documentation_refresh_payload(
                service=None, force=False, paths=[old_path], deleted_source_paths=[]
            ),
        )
        seed_claim = repository.claim(workspace_id=workspace.workspace_id, owner="seed")
        assert seed_claim is not None
        repository.record_document_lifecycle_receipt(
            seed_claim,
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
        repository.complete(seed_claim, result_code="documentation_updated")
        assert seeded["job_id"] == seed_claim["job_id"]

    payload: JsonDict
    if scenario == "refresh":
        kind = DOCS_REFRESH_KIND
        payload = documentation_refresh_payload(
            service=None, force=False, paths=[new_path], deleted_source_paths=[]
        )
    elif scenario == "delete":
        record_active_source()
        kind = DOCS_DELETE_KIND
        payload = {"source_paths": [old_path]}
    else:
        record_active_source()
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
    brain = ControlledDocumentationBrain(
        events=events,
        repository=repository,
        workspace=workspace,
        deleted_source_path=old_path if scenario != "refresh" else None,
        active_revision_id=revision_id,
        source_id=source_id,
    )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[ControlledDocumentationBrain]:
        yield brain

    monkeypatch.setattr(documentation_service, "discover_docs_for_refresh", discover_docs)
    monkeypatch.setattr(documentation_service, "get_config", get_config)
    monkeypatch.setattr(documentation_service, "open_brain_for_refresh", open_brain)
    original_assert_claim_active = repository.assert_claim_active
    assertions = 0
    revoked = False

    def assert_claim_active(claim: ClaimedJob) -> None:
        nonlocal assertions, revoked
        original_assert_claim_active(claim)
        assertions += 1
        if assertions == revoke_at_assertion:
            revoked = True

    authority_calls = 0

    def require_effect_authority() -> None:
        nonlocal authority_calls, revoked
        authority_calls += 1
        if authority_calls == revoke_at_authority:
            revoked = True
        if revoked:
            raise documentation_jobs.ForgeJobHandlerError("worker_contract_changed", retryable=True)

    monkeypatch.setattr(repository, "assert_claim_active", assert_claim_active)
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(
        registry,
        repository,
        workspace,
        effect_authority=require_effect_authority,
    )

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )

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


def test_documentation_rename_runs_delete_before_refresh_and_reports_progress(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")

    def open_repository(selected: LocalWorkspace) -> ForgeJobRepository:
        assert selected == workspace
        return repository

    def resolve_workspace() -> LocalWorkspace:
        return workspace

    monkeypatch.setattr(documentation_jobs, "open_job_repository", open_repository)
    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", resolve_workspace)
    replacement = tmp_path / "contextunity" / "docs" / "new.md"
    replacement.parent.mkdir(parents=True)
    replacement.write_text("# New\n", encoding="utf-8")

    def discover_docs(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return [
            documentation_source(
                rel_path="contextunity/docs/new.md",
                path=replacement,
                service="contextunity.core",
            )
        ]

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    monkeypatch.setattr(documentation_service, "discover_docs_for_refresh", discover_docs)
    monkeypatch.setattr(documentation_service, "get_config", get_config)
    effects: list[str] = []
    original_assert_claim_active = repository.assert_claim_active

    def assert_claim_active(claim: ClaimedJob) -> None:
        effects.append("claim")
        original_assert_claim_active(claim)

    active_source_id = uuid4()
    active_revision_id = uuid4()
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:old",
        revision="old-revision",
        payload=documentation_refresh_payload(
            service=None, force=False, paths=["docs/old.md"], deleted_source_paths=[]
        ),
    )
    prior_claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-0")
    assert prior_claim is not None
    repository.record_document_lifecycle_receipt(
        prior_claim,
        receipt={
            "operation_id": str(uuid4()),
            "document_key": f"forge:{workspace.workspace_id}:docs/old.md",
            "input_revision": "a" * 64,
            "expected_revision_id": None,
            "source_id": str(active_source_id),
            "revision_id": str(active_revision_id),
            "previous_revision_id": None,
            "operation": "create",
            "outcome": "created",
            "state": "active",
        },
    )
    repository.complete(prior_claim, result_code="documentation_updated")
    brain = ControlledDocumentationBrain(
        events=effects,
        repository=repository,
        workspace=workspace,
        deleted_source_path="docs/old.md",
        active_revision_id=active_revision_id,
        source_id=active_source_id,
    )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[ControlledDocumentationBrain]:
        yield brain

    monkeypatch.setattr(documentation_service, "open_brain_for_refresh", open_brain)
    monkeypatch.setattr(repository, "assert_claim_active", assert_claim_active)
    result = documentation_jobs.enqueue_doc_rename_job(
        from_source_path="docs/old.md",
        replacement_path="contextunity/docs/new.md",
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    claim = repository.claim_job(
        job_id=result["job_id"], workspace_id=workspace.workspace_id, owner="worker-1"
    )
    assert claim is not None
    assert claim["kind"] == DOCS_RENAME_KIND
    assert claim["payload"] == {
        "from_source_path": "docs/old.md",
        "replacement_path": "contextunity/docs/new.md",
    }
    handler = registry.resolve(claim["kind"])
    assert handler is not None

    async def run_registered_handler() -> None:
        await handler(claim)

    asyncio.run(run_registered_handler())

    assert effects == [
        "claim",
        "claim",
        "brain:delete",
        "claim",
        "claim",
        "receipt:delete",
        "brain:upsert",
    ]
    status = documentation_jobs.get_doc_job_status(result["job_id"])
    assert status == {
        "job_id": result["job_id"],
        "status": "succeeded",
        "files_total": 2,
        "files_completed": 2,
        "files_failed": 0,
        "error": None,
        "successor_job_id": None,
        "successor_state": None,
    }
    deleted_receipt = repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=f"forge:{workspace.workspace_id}:docs/old.md",
    )
    assert deleted_receipt is not None
    assert deleted_receipt["operation"] == "delete"
    assert deleted_receipt["outcome"] == "deleted"
    assert deleted_receipt["state"] == "deleted"
    replacement_receipt = repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=f"forge:{workspace.workspace_id}:contextunity/docs/new.md",
    )
    assert replacement_receipt is not None
    assert replacement_receipt["operation"] == "create"
    assert replacement_receipt["outcome"] == "created"
    assert replacement_receipt["state"] == "active"


def test_documentation_transient_failure_is_retried_by_generic_runner(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    source = tmp_path / "docs" / "a.md"
    source.parent.mkdir()
    source.write_text("# A\n", encoding="utf-8")

    def discover_docs(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return [
            documentation_source(
                rel_path="docs/a.md",
                path=source,
                service="contextunity.core",
            )
        ]

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    unavailable = PlatformServiceError("Brain unavailable")
    unavailable.__cause__ = _UnavailableRpcError()
    events: list[str] = []
    brain = ControlledDocumentationBrain(
        events=events,
        repository=repository,
        workspace=workspace,
        ingest_error=unavailable,
    )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[ControlledDocumentationBrain]:
        yield brain

    monkeypatch.setattr(documentation_service, "discover_docs_for_refresh", discover_docs)
    monkeypatch.setattr(documentation_service, "get_config", get_config)
    monkeypatch.setattr(documentation_service, "open_brain_for_refresh", open_brain)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind=DOCS_REFRESH_KIND,
        resource_key="docs:refresh",
        revision="revision-1",
        payload=documentation_refresh_payload(
            service=None, force=False, paths=["docs/a.md"], deleted_source_paths=[]
        ),
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "queued"
    assert status["error_code"] == "documentation_brain_ingest_failed"


def test_rename_delete_failure_prevents_replacement_refresh(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    old_source = tmp_path / "docs" / "old.md"
    old_source.parent.mkdir()
    old_source.write_text("# Recreated\n", encoding="utf-8")
    replacement = tmp_path / "docs" / "new.md"
    replacement.write_text("# New\n", encoding="utf-8")

    def discover_docs(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return [
            documentation_source(
                rel_path="docs/new.md",
                path=replacement,
                service="contextunity.core",
            )
        ]

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    events: list[str] = []
    brain = ControlledDocumentationBrain(
        events=events,
        repository=repository,
        workspace=workspace,
    )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[ControlledDocumentationBrain]:
        yield brain

    monkeypatch.setattr(documentation_service, "discover_docs_for_refresh", discover_docs)
    monkeypatch.setattr(documentation_service, "get_config", get_config)
    monkeypatch.setattr(documentation_service, "open_brain_for_refresh", open_brain)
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
    assert events == []
