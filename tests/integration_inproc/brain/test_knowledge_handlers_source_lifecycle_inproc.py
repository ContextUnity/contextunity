"""Real grpc.aio source-lifecycle contracts for canonical knowledge handlers."""

from __future__ import annotations

from pathlib import Path

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.brain.core.exceptions import StaleSourceRevisionError
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextUnit, brain_pb2_grpc, contextunit_pb2
from contextunity.core.cell_source import decode_cell_source_command_from_contextunit
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions

from services.brain.tests.integration import knowledge_handlers_lifecycle_support as lifecycle_support

from . import (
    test_knowledge_handlers_inproc as handler_harness,
)

LifecycleInventory = lifecycle_support.LifecycleInventory
SourceHead = lifecycle_support.SourceHead
SourceLifecycleReadback = lifecycle_support.SourceLifecycleReadback
SourceRevision = lifecycle_support.SourceRevision
client = handler_harness.client
config = handler_harness.config
read_lifecycle_inventory = lifecycle_support.read_lifecycle_inventory
read_source_lifecycle = lifecycle_support.read_source_lifecycle
server = handler_harness.server
service = handler_harness.service
source_command = handler_harness.source_command
grpc_metadata = handler_harness.grpc_metadata

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


def _documentation_command(
    *, source_path: str, operation_id: str, adapter_detail: str | None = None
) -> dict[str, object]:
    command = source_command(tenant_id="_doc")
    command["operation_id"] = operation_id
    command["source"] = {"source_family": "documentation", "source_path": source_path}
    command["scope_path"] = source_path.removesuffix(".md").replace("/", ".")
    command["normalization_profile"] = {
        "profile_id": "documentation-symbols",
        "profile_version": "1.0.0",
    }
    record: dict[str, object] = {
        "record_key": "root",
        "search_text": "documentation lifecycle content",
        "presentation": {
            "kind": "documentation",
            "source_path": source_path,
            "symbol": "lifecycle",
            "doc_type": "architecture",
        },
    }
    if adapter_detail is not None:
        record["adapter_detail"] = adapter_detail
    command["records"] = [record]
    return command


def _assert_empty_lifecycle(store: SqliteBrainStore) -> None:
    assert read_lifecycle_inventory(store, tenant_id="_doc") == LifecycleInventory(0, 0, 0, 0, 0)


@pytest.mark.asyncio
async def test_delete_canonical_subject_logically_removes_source_cells(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "delete.sqlite3"), vector_dim=8)
    async with server(service(store), config) as host:
        async with client(host, Permissions.BRAIN_WRITE) as brain:
            created = await brain.ingest_document(command=source_command())
            deleted = await brain.delete_document(
                command={
                    "schema": "contextunity.cell-source-delete/v1",
                    "operation_id": "55555555-5555-4555-8555-555555555555",
                    "subject": {"tenant_id": "tenant-a", "user_id": None},
                    "source": {
                        "source_family": "ingestion",
                        "ingestion_kind": "knowledge",
                        "source_key": "document-1",
                    },
                    "scope_path": "tenant_a.documents",
                    "expected_revision_id": str(created.revision_id),
                    "purge": False,
                }
            )
    assert deleted.outcome == "deleted"
    lifecycle: SourceLifecycleReadback = read_source_lifecycle(
        store, source_id=str(created.source_id), revision_id=str(deleted.revision_id)
    )
    assert deleted.previous_revision_id == created.revision_id
    assert lifecycle.head == SourceHead("deleted", str(deleted.revision_id), 2)
    assert lifecycle.revision == SourceRevision("delete", "deleted", "deleted", 0, str(created.revision_id))
    assert (
        lifecycle.source_count,
        lifecycle.revision_count,
        lifecycle.manifest_count,
        lifecycle.cell_count,
    ) == (1, 2, 1, 1)
    with pytest.raises(StaleSourceRevisionError):
        await store.read_immutable_source_revision(
            tenant_id="tenant-a",
            source_id=created.source_id,
            source_revision_id=created.revision_id,
        )
    assert await store.query_cells(tenant_id="tenant-a") == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("profile_id", "source", "presentation"),
    (
        (
            "knowledge",
            {
                "source_family": "ingestion",
                "ingestion_kind": "knowledge",
                "source_key": "knowledge",
            },
            {"kind": "knowledge", "filename": "knowledge.md"},
        ),
        (
            "book",
            {"source_family": "ingestion", "ingestion_kind": "book", "book_key": "book"},
            {"kind": "book", "book_title": "Book", "page_start": 1, "page_end": 1},
        ),
        (
            "qa",
            {"source_family": "ingestion", "ingestion_kind": "qa", "session_key": "qa"},
            {"kind": "qa", "question": "Q", "answer": "A"},
        ),
        (
            "video",
            {"source_family": "ingestion", "ingestion_kind": "video", "video_id": "video"},
            {
                "kind": "video",
                "video_id": "video",
                "video_name": "Video",
                "timestamp_seconds": 0,
            },
        ),
        (
            "web",
            {
                "source_family": "ingestion",
                "ingestion_kind": "web",
                "crawl_seed_url": "https://example.test",
            },
            {"kind": "web", "url": "https://example.test"},
        ),
        (
            "documentation-symbols",
            {"source_family": "documentation", "source_path": "docs/allowed.md"},
            {
                "kind": "documentation",
                "source_path": "docs/allowed.md",
                "symbol": "allowed",
                "doc_type": "architecture",
            },
        ),
    ),
)
async def test_allowlisted_source_profile_kind_pairs_persist_lifecycle(
    tmp_path: Path,
    config: BrainConfig,
    profile_id: str,
    source: dict[str, object],
    presentation: dict[str, object],
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / f"{profile_id}.sqlite3"), vector_dim=8)
    command = source_command(tenant_id="_doc")
    command["source"] = source
    command["scope_path"] = f"docs.{profile_id.replace('-', '_')}"
    command["normalization_profile"] = {"profile_id": profile_id, "profile_version": "1.0.0"}
    command["records"] = [{"record_key": "root", "search_text": "persisted", "presentation": presentation}]
    permissions = (Permissions.BRAIN_WRITE, Permissions.DOCS_WRITE)
    async with server(service(store), config) as host:
        async with client(host, *permissions, tenant_id="_doc") as brain:
            result = await brain.ingest_document(command=command)
    lifecycle = read_source_lifecycle(
        store,
        tenant_id="_doc",
        source_id=str(result.source_id),
        revision_id=str(result.revision_id),
    )
    assert lifecycle.head == SourceHead("active", str(result.revision_id), 1)
    assert lifecycle.revision == SourceRevision("ingest", "created", "active", 1)
    assert (
        lifecycle.source_count,
        lifecycle.revision_count,
        lifecycle.manifest_count,
        lifecycle.cell_count,
    ) == (1, 1, 1, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("profile_id", "source", "presentation"),
    (
        (
            "unknown-profile",
            {"source_family": "ingestion", "ingestion_kind": "knowledge", "source_key": "bad"},
            {"kind": "knowledge", "filename": "bad.md"},
        ),
        (
            "knowledge",
            {"source_family": "documentation", "source_path": "docs/bad.md"},
            {
                "kind": "documentation",
                "source_path": "docs/bad.md",
                "symbol": "bad",
                "doc_type": "architecture",
            },
        ),
    ),
    ids=("unknown-profile", "profile-kind-mismatch"),
)
async def test_source_profile_rejections_leave_no_lifecycle_mutation(
    tmp_path: Path,
    config: BrainConfig,
    profile_id: str,
    source: dict[str, object],
    presentation: dict[str, object],
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "profile.sqlite3"), vector_dim=8)
    command = source_command(tenant_id="_doc")
    command["source"] = source
    command["scope_path"] = "docs.profile_rejection"
    command["normalization_profile"] = {"profile_id": profile_id, "profile_version": "1.0.0"}
    command["records"] = [{"record_key": "root", "search_text": "must not persist", "presentation": presentation}]
    async with server(service(store), config) as host:
        async with client(host, Permissions.BRAIN_WRITE, Permissions.DOCS_WRITE, tenant_id="_doc") as brain:
            with pytest.raises(PlatformServiceError, match="(?i)normalization profile"):
                await brain.ingest_document(command=command)
    _assert_empty_lifecycle(store)


@pytest.mark.asyncio
async def test_adapter_detail_is_rejected_by_public_decoder_and_grpc_before_mutation(
    tmp_path: Path, config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "adapter-detail.sqlite3"), vector_dim=8)
    command = _documentation_command(
        source_path="docs/adapter.md",
        operation_id="11111111-1111-4111-8111-111111111111",
        adapter_detail="forged",
    )
    payload = ContextUnit(payload=command).to_protobuf(contextunit_pb2)
    with pytest.raises(ValueError, match="invalid Cell-source command payload"):
        decode_cell_source_command_from_contextunit(ContextUnit.from_protobuf(payload).payload)
    async with server(service(store), config) as host:
        channel = grpc.aio.insecure_channel(host)
        stub = brain_pb2_grpc.BrainServiceStub(channel)
        try:
            with pytest.raises(grpc.aio.AioRpcError) as error:
                await stub.IngestDocument(payload, metadata=grpc_metadata(Permissions.BRAIN_WRITE))
        finally:
            await channel.close()
    assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    _assert_empty_lifecycle(store)


@pytest.mark.asyncio
async def test_doc_permission_denial_leaves_no_source_mutation(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "doc-denied.sqlite3"), vector_dim=8)
    command = _documentation_command(source_path="docs/denied.md", operation_id="22222222-2222-4222-8222-222222222222")
    async with server(service(store), config) as host:
        async with client(host, Permissions.BRAIN_WRITE, tenant_id="_doc") as brain:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await brain.ingest_document(command=command)
    _assert_empty_lifecycle(store)


@pytest.mark.asyncio
async def test_active_source_replacement_cannot_widen_visibility(tmp_path: Path, config: BrainConfig) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "visibility.sqlite3"), vector_dim=8)
    command = source_command()
    command["subject"] = {"tenant_id": "tenant-a", "user_id": "owner-a"}
    command["visibility"] = "user"
    async with server(service(store), config) as host:
        async with client(host, Permissions.BRAIN_WRITE, user_id="owner-a") as brain:
            created = await brain.ingest_document(command=command)
            command["operation_id"] = "33333333-3333-4333-8333-333333333333"
            command["expected_revision_id"] = str(created.revision_id)
            command["visibility"] = "tenant"
            with pytest.raises(PlatformServiceError, match="cannot widen visibility"):
                await brain.ingest_document(command=command)
    lifecycle = read_source_lifecycle(store, source_id=str(created.source_id), revision_id=str(created.revision_id))
    assert lifecycle.head == SourceHead("active", str(created.revision_id), 1)
    assert lifecycle.revision == SourceRevision("ingest", "created", "active", 1)
    assert (
        lifecycle.source_count,
        lifecycle.revision_count,
        lifecycle.manifest_count,
        lifecycle.cell_count,
    ) == (1, 1, 1, 1)


@pytest.mark.asyncio
async def test_docs_source_replays_after_sqlite_service_restart(tmp_path: Path, config: BrainConfig) -> None:
    db_path = tmp_path / "restart.sqlite3"
    command = _documentation_command(source_path="docs/restart.md", operation_id="44444444-4444-4444-8444-444444444444")
    store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    permissions = (Permissions.BRAIN_WRITE, Permissions.BRAIN_READ, Permissions.DOCS_WRITE)
    async with server(service(store), config) as host:
        async with client(host, *permissions, tenant_id="_doc") as brain:
            created = await brain.ingest_document(command=command)
            command["operation_id"] = "55555555-5555-4555-8555-555555555555"
            command["expected_revision_id"] = str(created.revision_id)
            current = await brain.ingest_document(command=command)
    restarted_store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    async with server(service(restarted_store), config) as host:
        async with client(host, *permissions, tenant_id="_doc") as brain:
            replayed = await brain.ingest_document(command=command)
            visible = await brain.query_cells(scope_path="docs.restart")
    lifecycle = read_source_lifecycle(
        restarted_store,
        tenant_id="_doc",
        source_id=str(created.source_id),
        revision_id=str(current.revision_id),
    )
    with pytest.raises(StaleSourceRevisionError):
        await restarted_store.read_immutable_source_revision(
            tenant_id="_doc", source_id=created.source_id, source_revision_id=created.revision_id
        )
    assert replayed.replayed is True
    assert current.revision_id != created.revision_id
    assert current.previous_revision_id == created.revision_id
    assert replayed.previous_revision_id == created.revision_id
    assert (replayed.source_id, replayed.revision_id, replayed.state, replayed.record_count) == (
        current.source_id,
        current.revision_id,
        current.state,
        current.record_count,
    )
    assert lifecycle.head == SourceHead("active", str(current.revision_id), 2)
    assert lifecycle.revision == SourceRevision("ingest", "replaced", "active", 1, str(created.revision_id))
    assert lifecycle.revision_count == 2
    assert [cell["content"] for cell in visible] == ["documentation lifecycle content"]
