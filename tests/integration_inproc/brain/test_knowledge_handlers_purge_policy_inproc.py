"""Real grpc.aio purge-policy contracts for canonical knowledge handlers."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from contextunity.brain.core.exceptions import BrainGraphError
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    DeleteCellSourceCommand,
    NormalizationProfile,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient

from services.brain.tests.integration.knowledge_handlers_lifecycle_support import (
    SourceLifecycleReadback,
    read_source_lifecycle,
)
from tests.integration_inproc.brain.knowledge_handlers_support import knowledge_client, knowledge_harness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_TENANT_ID = "tenant-a"


def _source_command(*, user_id: str | None = None) -> CellSourceCommand:
    return CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=_TENANT_ID, user_id=user_id),
        expected_revision_id=None,
        source=CellSourceRef(
            source_key=f"purge-policy-{uuid4().hex}",
            source_uri="source://purge-policy",
            kind="knowledge",
        ),
        scope_path="purge.policy",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="root",
                search_text="purge-policy source record",
                title="purge-policy.md",
                payload={"filename": "purge-policy.md"},
            ),
        ),
    )


def _purge_command(command: CellSourceCommand, revision_id: UUID) -> DeleteCellSourceCommand:
    return DeleteCellSourceCommand(
        operation_id=uuid4(),
        subject=command.subject,
        source=command.source,
        scope_path=command.scope_path,
        expected_revision_id=revision_id,
        purge=True,
    )


async def _create_source(client: BrainClient, command: CellSourceCommand) -> tuple[str, UUID]:
    created = await client.ingest_document(command=command)
    return str(created.source_id), created.revision_id


def _readback(store: SqliteBrainStore, source_id: str, revision_id: UUID) -> SourceLifecycleReadback:
    return read_source_lifecycle(store, source_id=source_id, revision_id=str(revision_id))


async def test_disabled_policy_rejects_purge_without_mutation() -> None:
    command = _source_command()
    async with knowledge_harness(purge_enabled=False) as harness:
        store = harness.storage
        async with knowledge_client(harness, Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE) as client:
            source_id, revision_id = await _create_source(client, command)
            before = _readback(store, source_id, revision_id)
            with pytest.raises(PlatformServiceError, match="purge is disabled"):
                await client.delete_document(command=_purge_command(command, revision_id))
        assert _readback(store, source_id, revision_id) == before
        assert len(await store.query_cells(tenant_id=_TENANT_ID)) == 1


@pytest.mark.parametrize(
    ("permissions", "tenant_id", "owner_id", "requester_id"),
    [
        pytest.param((Permissions.BRAIN_WRITE,), _TENANT_ID, None, None, id="write-only"),
        pytest.param((Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE), "tenant-b", None, None, id="foreign-tenant"),
        pytest.param(
            (Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE), _TENANT_ID, "owner-a", "owner-b", id="non-owner"
        ),
    ],
)
async def test_unauthorized_principal_rejects_purge_without_mutation(
    permissions: tuple[str, ...], tenant_id: str, owner_id: str | None, requester_id: str | None
) -> None:
    command = _source_command(user_id=owner_id)
    async with knowledge_harness() as harness:
        store = harness.storage
        async with knowledge_client(harness, Permissions.BRAIN_WRITE, user_id=owner_id) as owner:
            source_id, revision_id = await _create_source(owner, command)
        before = _readback(store, source_id, revision_id)
        async with knowledge_client(harness, *permissions, tenant_id=tenant_id, user_id=requester_id) as requester:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await requester.delete_document(command=_purge_command(command, revision_id))
        assert _readback(store, source_id, revision_id) == before
        assert len(await store.query_cells(tenant_id=_TENANT_ID, user_id=owner_id)) == 1


async def test_enabled_policy_physically_removes_source_and_stale_retry_cannot_mutate() -> None:
    command = _source_command()
    async with knowledge_harness() as harness:
        store = harness.storage
        async with knowledge_client(harness, Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE) as client:
            source_id, revision_id = await _create_source(client, command)
            purged = await client.delete_document(command=_purge_command(command, revision_id))
            after_purge = _readback(store, source_id, revision_id)
            with pytest.raises(PlatformServiceError, match="BRAIN_STALE_SOURCE_REVISION"):
                await client.delete_document(command=_purge_command(command, revision_id))
        assert purged.outcome == "purged"
        assert purged.source_id == UUID(source_id)
        assert purged.revision_id == revision_id
        assert after_purge == SourceLifecycleReadback(0, None, None, 0, 0, 0)
        assert _readback(store, source_id, revision_id) == after_purge
        with pytest.raises(BrainGraphError, match="Source snapshot was not found"):
            await store.read_immutable_source_revision(
                tenant_id=_TENANT_ID, source_id=UUID(source_id), source_revision_id=revision_id
            )
        assert await store.query_cells(tenant_id=_TENANT_ID) == []
