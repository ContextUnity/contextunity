"""Documentation lifecycle identity, receipts, and immutable-plan tests."""

import asyncio
import sqlite3
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core.cell_source import CellSourceCommand, CellSourceResult, DocumentSourceRef
from contextunity.core.exceptions import PlatformServiceError
from support.documentation_jobs import (
    documentation_config,
    documentation_refresh_payload,
    documentation_source,
)
from support.documentation_jobs import (
    documentation_workspace as _workspace,
)

from contextunity.forge.config import ForgeConfig
from contextunity.forge.documentation import execution, lifecycle, planning
from contextunity.forge.documentation import jobs as documentation_jobs
from contextunity.forge.documentation.refresh import (
    DocumentIngestClient,
)
from contextunity.forge.documentation.sources import DiscoveredDoc
from contextunity.forge.jobs.contracts import (
    ClaimedJob,
    DocumentLifecycleReceipt,
    DocumentLifecycleReceiptInput,
)
from contextunity.forge.jobs.errors import ForgeJobHandlerError
from contextunity.forge.jobs.registry import ForgeJobRegistry
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runner import run_forge_job_once


def test_document_lifecycle_operation_id_is_exact_uuid5_over_the_fenced_tuple() -> None:
    operation_id = lifecycle.document_lifecycle_operation_id(
        workspace_id="workspace-1",
        job_id="11111111-1111-4111-8111-111111111111",
        document_key="forge:workspace-1:docs/proof.md",
        operation="create",
        input_revision="a" * 64,
    )

    assert operation_id == UUID("1a7605fc-43a8-59c3-90ed-4a86cd413d1b")


def test_exact_current_job_receipt_converges_after_post_receipt_crash() -> None:
    claim: ClaimedJob = {
        "job_id": "11111111-1111-4111-8111-111111111111",
        "workspace_id": "workspace-1",
        "kind": "docs.refresh.v1",
        "resource_key": "docs:refresh",
        "revision": "request-revision",
        "sequence": 1,
        "payload": {},
        "attempt": 2,
        "max_attempts": 3,
        "plan_digest": "plan",
        "items_total": 1,
        "items_completed": 0,
        "items_failed": 0,
        "lease_epoch": 2,
        "lease_owner": "worker-2",
    }
    document_key = "forge:workspace-1:docs/proof.md"
    input_revision = "a" * 64
    operation_id = lifecycle.document_lifecycle_operation_id(
        workspace_id=claim["workspace_id"],
        job_id=claim["job_id"],
        document_key=document_key,
        operation="replace",
        input_revision=input_revision,
    )
    receipt: DocumentLifecycleReceipt = {
        "operation_id": str(operation_id),
        "workspace_id": claim["workspace_id"],
        "job_id": claim["job_id"],
        "document_key": document_key,
        "input_revision": input_revision,
        "expected_revision_id": "22222222-2222-4222-8222-222222222222",
        "source_id": "33333333-3333-4333-8333-333333333333",
        "revision_id": "44444444-4444-4444-8444-444444444444",
        "previous_revision_id": "22222222-2222-4222-8222-222222222222",
        "operation": "replace",
        "outcome": "replaced",
        "state": "active",
        "receipt_sequence": 2,
        "accepted_at": 1.0,
    }

    assert lifecycle.receipt_completes_operation(
        receipt,
        claim=claim,
        document_key=document_key,
        operation="replace",
        input_revision=input_revision,
    )
    receipt["job_id"] = "55555555-5555-4555-8555-555555555555"
    assert not lifecycle.receipt_completes_operation(
        receipt,
        claim=claim,
        document_key=document_key,
        operation="replace",
        input_revision=input_revision,
    )


def test_delete_retry_after_receipt_append_does_not_call_brain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.delete.v1",
        resource_key="docs:delete",
        revision="request-revision",
        payload={"source_paths": ["docs/old.md"]},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    document_key = "forge:workspace-1:docs/old.md"
    input_revision = "a" * 64
    operation_id = lifecycle.document_lifecycle_operation_id(
        workspace_id=workspace.workspace_id,
        job_id=queued["job_id"],
        document_key=document_key,
        operation="delete",
        input_revision=input_revision,
    )
    receipt: DocumentLifecycleReceiptInput = {
        "operation_id": str(operation_id),
        "document_key": document_key,
        "input_revision": input_revision,
        "expected_revision_id": "22222222-2222-4222-8222-222222222222",
        "source_id": "33333333-3333-4333-8333-333333333333",
        "revision_id": "44444444-4444-4444-8444-444444444444",
        "previous_revision_id": "22222222-2222-4222-8222-222222222222",
        "operation": "delete",
        "outcome": "deleted",
        "state": "deleted",
    }
    repository.record_document_lifecycle_receipt(claim, receipt=receipt)
    stored_receipt = repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=document_key,
    )
    assert stored_receipt is not None
    stored_receipt["job_id"] = "55555555-5555-4555-8555-555555555555"
    assert not lifecycle.receipt_completes_operation(
        stored_receipt,
        claim=claim,
        document_key=document_key,
        operation="delete",
        input_revision=input_revision,
    )

    def unexpected_brain() -> object:
        pytest.fail("completed delete must not call Brain")

    monkeypatch.setattr(documentation_jobs.ingestion, "open_brain_for_refresh", unexpected_brain)

    asyncio.run(
        execution.delete_source(
            "docs/old.md",
            workspace,
            claim=claim,
            repository=repository,
        )
    )


def test_forced_replace_retry_after_receipt_append_does_not_call_brain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workspace = _workspace(tmp_path)
    source = tmp_path / "docs" / "guide.md"
    source.parent.mkdir()
    source.write_text("# Guide\n", encoding="utf-8")
    input_revision = execution.source_revision(
        workspace,
        "docs/guide.md",
        max_file_bytes=1024,
    )
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="request-revision",
        payload=documentation_refresh_payload(
            service=None, force=True, paths=[], deleted_source_paths=[]
        ),
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    document_key = "forge:workspace-1:docs/guide.md"
    operation_id = lifecycle.document_lifecycle_operation_id(
        workspace_id=workspace.workspace_id,
        job_id=queued["job_id"],
        document_key=document_key,
        operation="replace",
        input_revision=input_revision,
    )
    receipt: DocumentLifecycleReceiptInput = {
        "operation_id": str(operation_id),
        "document_key": document_key,
        "input_revision": input_revision,
        "expected_revision_id": "22222222-2222-4222-8222-222222222222",
        "source_id": "33333333-3333-4333-8333-333333333333",
        "revision_id": "44444444-4444-4444-8444-444444444444",
        "previous_revision_id": "22222222-2222-4222-8222-222222222222",
        "operation": "replace",
        "outcome": "replaced",
        "state": "active",
    }
    repository.record_document_lifecycle_receipt(claim, receipt=receipt)
    stored_receipt = repository.latest_document_lifecycle_receipt(
        workspace_id=workspace.workspace_id,
        document_key=document_key,
    )
    assert stored_receipt is not None
    stored_receipt["job_id"] = "55555555-5555-4555-8555-555555555555"
    assert not lifecycle.receipt_completes_operation(
        stored_receipt,
        claim=claim,
        document_key=document_key,
        operation="replace",
        input_revision=input_revision,
    )

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    def unexpected_brain() -> object:
        pytest.fail("completed replacement must not call Brain")

    monkeypatch.setattr(documentation_jobs.ingestion, "get_config", get_config)
    monkeypatch.setattr(documentation_jobs.ingestion, "open_brain_for_refresh", unexpected_brain)
    operation: execution.DocumentOperation = {
        "operation": "upsert",
        "source_path": "docs/guide.md",
        "path": str(source),
        "service": "contextunity",
        "source_group": "contextunity.docs",
        "revision": input_revision,
        "force": True,
    }

    async def unexpected_ingest(
        *,
        doc: DiscoveredDoc,
        brain: DocumentIngestClient,
        tenant: str,
        workspace_id: str,
        workspace_root: Path,
        max_file_bytes: int,
        input_revision: str,
        operation_id: UUID,
        expected_revision_id: UUID | None,
        reactivate_deleted: bool,
    ) -> CellSourceResult:
        raise AssertionError("durable receipt must prevent ingestion")

    asyncio.run(
        execution.upsert(
            operation,
            workspace,
            claim=claim,
            repository=repository,
            ingest_document=unexpected_ingest,
        )
    )


def test_documentation_plan_rejects_any_source_without_strict_records(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspace = _workspace(tmp_path)
    ordinary = tmp_path / "ordinary.py"
    ordinary.write_text("def helper() -> None:\n    return None\n", encoding="utf-8")
    empty = tmp_path / "empty.py"
    empty.write_text("", encoding="utf-8")
    configuration = tmp_path / "settings.py"
    configuration.write_text("class AppConfig:\n    enabled: bool = True\n", encoding="utf-8")

    def discover_docs(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return [
            documentation_source(
                rel_path=ordinary.name,
                path=ordinary,
                service="contextunity.core",
                source_group="contextunity.workspace",
            ),
            documentation_source(
                rel_path=configuration.name,
                path=configuration,
                service="contextunity.core",
                source_group="contextunity.workspace",
            ),
            documentation_source(
                rel_path=empty.name,
                path=empty,
                service="contextunity.core",
                source_group="contextunity.workspace",
            ),
        ]

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    monkeypatch.setattr(documentation_jobs.ingestion, "discover_docs_for_refresh", discover_docs)
    monkeypatch.setattr(documentation_jobs.ingestion, "get_config", get_config)
    claim: ClaimedJob = {
        "job_id": "11111111-1111-4111-8111-111111111111",
        "workspace_id": workspace.workspace_id,
        "kind": "docs.refresh.v1",
        "resource_key": "docs:contextunity.core",
        "revision": "request-revision",
        "sequence": 1,
        "payload": documentation_refresh_payload(
            service="contextunity.core", force=True, paths=None, deleted_source_paths=[]
        ),
        "attempt": 1,
        "max_attempts": 3,
        "plan_digest": None,
        "items_total": 0,
        "items_completed": 0,
        "items_failed": 0,
        "lease_epoch": 1,
        "lease_owner": "worker-1",
    }

    with pytest.raises(ForgeJobHandlerError) as error:
        planning.operations(claim, workspace)

    assert error.value.error_code == "invalid_source"
    assert error.value.retryable is False


def test_documentation_delete_rejects_symlinked_parent_before_receipt_lookup(
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.delete.v1",
        resource_key="docs:delete",
        revision="request-revision",
        payload={"source_paths": ["docs/old.md"]},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "docs").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ForgeJobHandlerError) as error:
        asyncio.run(
            execution.delete_source(
                "docs/old.md",
                workspace,
                claim=claim,
                repository=repository,
            )
        )

    assert error.value.error_code == "source_recreated"


def test_documentation_delete_rechecks_absence_after_receipt_lookup(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.delete.v1",
        resource_key="docs:delete",
        revision="request-revision",
        payload={"source_paths": ["docs/recreated.md"]},
    )
    claim = repository.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None
    document_key = "forge:workspace-1:docs/recreated.md"
    repository.record_document_lifecycle_receipt(
        claim,
        receipt={
            "operation_id": str(uuid4()),
            "document_key": document_key,
            "input_revision": "a" * 64,
            "expected_revision_id": None,
            "source_id": str(uuid4()),
            "revision_id": str(uuid4()),
            "previous_revision_id": None,
            "operation": "create",
            "outcome": "created",
            "state": "active",
        },
    )
    original_lookup = repository.latest_document_lifecycle_receipt
    recreated = tmp_path / "docs" / "recreated.md"

    def recreate_after_lookup(
        *, workspace_id: str, document_key: str
    ) -> DocumentLifecycleReceipt | None:
        receipt = original_lookup(
            workspace_id=workspace_id,
            document_key=document_key,
        )
        recreated.parent.mkdir()
        recreated.write_text("# Recreated\n", encoding="utf-8")
        return receipt

    monkeypatch.setattr(
        repository,
        "latest_document_lifecycle_receipt",
        recreate_after_lookup,
    )

    def unexpected_brain() -> object:
        pytest.fail("recreated source must block Brain deletion")

    monkeypatch.setattr(documentation_jobs.ingestion, "open_brain_for_refresh", unexpected_brain)

    with pytest.raises(ForgeJobHandlerError) as error:
        asyncio.run(
            execution.delete_source(
                "docs/recreated.md",
                workspace,
                claim=claim,
                repository=repository,
            )
        )

    assert error.value.error_code == "source_recreated"


def test_documentation_force_is_part_of_worker_operation_plan(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    workspace = _workspace(tmp_path)
    source = tmp_path / "docs" / "a.md"
    source.parent.mkdir()
    source.write_text("# A\n", encoding="utf-8")

    def discover_docs(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return [
            documentation_source(rel_path="docs/a.md", path=source, service="contextunity.docs")
        ]

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    monkeypatch.setattr(documentation_jobs.ingestion, "discover_docs_for_refresh", discover_docs)
    monkeypatch.setattr(documentation_jobs.ingestion, "get_config", get_config)
    repo = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    repo.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:force",
        revision="revision-1",
        payload=documentation_refresh_payload(
            service=None, force=False, paths=["docs/a.md"], deleted_source_paths=[]
        ),
    )
    claim = repo.claim(workspace_id=workspace.workspace_id, owner="worker-1")
    assert claim is not None

    operations = planning.operations(claim, workspace)

    assert operations[0]["force"] is False


def test_documentation_retry_rejects_changed_operation_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    source = tmp_path / "docs" / "guide.md"
    source.parent.mkdir()
    source.write_text("# First revision\n", encoding="utf-8")
    effects: list[CellSourceCommand] = []

    class UnavailableRpcError(grpc.RpcError):
        def code(self) -> grpc.StatusCode:
            return grpc.StatusCode.UNAVAILABLE

    class UnavailableBrain:
        async def ingest_document(self, *, command: CellSourceCommand) -> CellSourceResult:
            effects.append(command)
            try:
                raise UnavailableRpcError()
            except grpc.RpcError as error:
                raise PlatformServiceError("Brain unavailable") from error

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[UnavailableBrain]:
        yield UnavailableBrain()

    def discover_docs(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return [
            documentation_source(rel_path="docs/guide.md", path=source, service="contextunity.docs")
        ]

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    monkeypatch.setattr(documentation_jobs.ingestion, "discover_docs_for_refresh", discover_docs)
    monkeypatch.setattr(documentation_jobs.ingestion, "get_config", get_config)
    monkeypatch.setattr(documentation_jobs.ingestion, "open_brain_for_refresh", open_brain)
    result = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="revision-1",
        payload=documentation_refresh_payload(
            service=None, force=False, paths=["docs/guide.md"], deleted_source_paths=[]
        ),
    )
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)
    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )
    source.write_text("# Second revision\n", encoding="utf-8")
    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-2")
    )

    status = repository.status(workspace_id=workspace.workspace_id, job_id=result["job_id"])
    assert status["state"] == "failed"
    assert status["error_code"] == "operation_set_changed"
    assert len(effects) == 1


def test_documentation_same_plan_source_aba_second_drift_is_retryable_without_effects(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One ABA replay is allowed; a second source drift cannot reach Brain twice."""
    workspace = _workspace(tmp_path)
    source = tmp_path / "docs" / "guide.md"
    source.parent.mkdir()
    stable_source = "# Stable guide\n"
    drifted_source = "# Drifted guide\n"
    source.write_text(stable_source, encoding="utf-8")
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="request-revision",
        payload=documentation_refresh_payload(
            service=None, force=False, paths=["docs/guide.md"], deleted_source_paths=[]
        ),
    )

    def discover_docs(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return [
            documentation_source(rel_path="docs/guide.md", path=source, service="contextunity.docs")
        ]

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    def unexpected_brain() -> object:
        pytest.fail("source revision drift must be rejected before the Brain effect")

    source_reads: list[bytes] = []
    original_read_source = execution.read_document_source_bytes

    def read_source_with_aba(
        workspace_root: Path, source_path: str, *, max_file_bytes: int
    ) -> bytes:
        if len(source_reads) in {2, 5}:
            source.write_text(drifted_source, encoding="utf-8")
        elif len(source_reads) in {3, 6}:
            source.write_text(stable_source, encoding="utf-8")
        result = original_read_source(workspace_root, source_path, max_file_bytes=max_file_bytes)
        source_reads.append(result)
        return result

    failures: list[tuple[str, bool]] = []
    original_fail = repository.fail

    def fail(claim: ClaimedJob, *, error_code: str, retryable: bool) -> None:
        failures.append((error_code, retryable))
        original_fail(claim, error_code=error_code, retryable=retryable)

    monkeypatch.setattr(documentation_jobs.ingestion, "discover_docs_for_refresh", discover_docs)
    monkeypatch.setattr(documentation_jobs.ingestion, "get_config", get_config)
    monkeypatch.setattr(documentation_jobs.ingestion, "open_brain_for_refresh", unexpected_brain)
    monkeypatch.setattr(execution, "read_document_source_bytes", read_source_with_aba)
    monkeypatch.setattr(repository, "fail", fail)
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)

    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )

    status = repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])
    assert status["state"] == "queued"
    assert status["error_code"] == "source_revision_changed"
    assert failures == [("source_revision_changed", True)]
    assert source_reads == [
        stable_source.encode(),
        stable_source.encode(),
        drifted_source.encode(),
        stable_source.encode(),
        stable_source.encode(),
        drifted_source.encode(),
        stable_source.encode(),
        stable_source.encode(),
    ]
    with sqlite3.connect(repository.database) as connection:
        row = connection.execute(
            "SELECT count(*) FROM forge_document_lifecycle_receipts"
        ).fetchone()
        assert row == (0,)


def test_documentation_drift_successor_rediscovers_refresh_intent_across_reopen(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = _workspace(tmp_path)
    repository = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    source = tmp_path / "docs" / "a.md"
    source.parent.mkdir()
    stable_source = "# First revision\n"
    drifted_source = "# Second revision\n"
    source.write_text(stable_source, encoding="utf-8")
    queued = repository.enqueue(
        workspace_id=workspace.workspace_id,
        kind="docs.refresh.v1",
        resource_key="docs:refresh",
        revision="request-revision",
        payload={
            "service": None,
            "force": False,
            "paths": ["docs/a.md"],
            "deleted_source_paths": [],
        },
    )
    source_reads: list[bytes] = []
    original_read_source = execution.read_document_source_bytes

    def read_source_with_successor_drift(
        workspace_root: Path, source_path: str, *, max_file_bytes: int
    ) -> bytes:
        if len(source_reads) == 2:
            source.write_text(drifted_source, encoding="utf-8")
        result = original_read_source(workspace_root, source_path, max_file_bytes=max_file_bytes)
        source_reads.append(result)
        return result

    effects: list[CellSourceCommand] = []

    class Brain:
        async def ingest_document(self, *, command: CellSourceCommand) -> CellSourceResult:
            effects.append(command)
            return CellSourceResult(
                outcome="created",
                state="active",
                source_id=uuid4(),
                revision_id=uuid4(),
                previous_revision_id=None,
                record_count=len(command.records),
            )

    @asynccontextmanager
    async def open_brain() -> AsyncGenerator[Brain]:
        yield Brain()

    def discover_docs(_service: str | None, _paths: list[str] | None) -> list[DiscoveredDoc]:
        return [
            documentation_source(rel_path="docs/a.md", path=source, service="contextunity.docs")
        ]

    def get_config() -> ForgeConfig:
        return documentation_config(tmp_path)

    monkeypatch.setattr(documentation_jobs.ingestion, "discover_docs_for_refresh", discover_docs)
    monkeypatch.setattr(documentation_jobs.ingestion, "get_config", get_config)
    monkeypatch.setattr(documentation_jobs.ingestion, "open_brain_for_refresh", open_brain)
    monkeypatch.setattr(execution, "read_document_source_bytes", read_source_with_successor_drift)
    registry = ForgeJobRegistry()
    documentation_jobs.register_documentation_jobs(registry, repository, workspace)
    assert asyncio.run(
        run_forge_job_once(repository, workspace.workspace_id, registry, owner="worker-1")
    )

    predecessor = repository.status(workspace_id=workspace.workspace_id, job_id=queued["job_id"])
    assert predecessor["state"] == "superseded"
    assert predecessor["successor_job_id"] is not None
    reopened = ForgeJobRepository(workspace.cache_dir / "jobs.sqlite3")
    successor = reopened.status(
        workspace_id=workspace.workspace_id, job_id=predecessor["successor_job_id"]
    )
    assert successor["state"] == "queued"
    assert asyncio.run(
        run_forge_job_once(reopened, workspace.workspace_id, registry, owner="worker-2")
    )
    assert not asyncio.run(
        run_forge_job_once(reopened, workspace.workspace_id, registry, owner="worker-3")
    )
    assert (
        source_reads
        == [stable_source.encode(), stable_source.encode()] + [drifted_source.encode()] * 6
    )
    assert len(effects) == 1
    assert isinstance(effects[0].source, DocumentSourceRef)
    assert effects[0].source.source_path == "docs/a.md"
    assert (
        reopened.status(workspace_id=workspace.workspace_id, job_id=successor["job_id"])["state"]
        == "succeeded"
    )
    with sqlite3.connect(reopened.database) as connection:
        row = connection.execute("SELECT count(*) FROM forge_jobs").fetchone()
        assert row is not None
        count = row[0]
        assert isinstance(count, int)
        assert count == 2
