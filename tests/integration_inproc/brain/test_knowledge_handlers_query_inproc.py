"""Real grpc.aio QueryCells contracts for canonical knowledge handlers."""

from __future__ import annotations

from pathlib import Path
from typing import override

import grpc
import pytest
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.cell_source import CellSourceSubject
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.types import JsonDict

from tests.integration_inproc.brain.knowledge_handlers_support import (
    knowledge_client,
    knowledge_harness,
    knowledge_metadata,
    seed_subject_cells,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


class _CorruptPageStore(SqliteBrainStore):
    """Append one row with an unknown kind to every queried page."""

    @override
    async def query_cells(
        self,
        *,
        tenant_id: str,
        query_text: str | None = None,
        cell_kind: str | None = None,
        source_type: str | None = None,
        scope_path: str | None = None,
        metadata_filter: JsonDict | None = None,
        limit: int = 10,
        offset: int = 0,
        user_id: str | None = None,
        subject: CellSourceSubject | None = None,
    ) -> list[JsonDict]:
        rows = await super().query_cells(
            tenant_id=tenant_id,
            query_text=query_text,
            cell_kind=cell_kind,
            source_type=source_type,
            scope_path=scope_path,
            metadata_filter=metadata_filter,
            limit=limit,
            offset=offset,
            user_id=user_id,
            subject=subject,
        )
        return [*rows, {"id": "corrupt", "cell_kind": "not-a-cell-kind"}]


async def test_query_validates_complete_page_before_first_streamed_message(tmp_path: Path) -> None:
    store = _CorruptPageStore(db_path=str(tmp_path / "query.sqlite3"), vector_dim=8)
    await store.upsert_cell(tenant_id="tenant-a", cell_id="query-1", cell_kind="fact", content="query result")
    received: list[contextunit_pb2.ContextUnit] = []
    async with knowledge_harness(storage=store) as harness, harness.stub() as stub:
        with pytest.raises(grpc.aio.AioRpcError) as error:
            async for response in stub.QueryCells(
                ContextUnit(payload={"tenant_id": "tenant-a"}).to_protobuf(contextunit_pb2),
                metadata=knowledge_metadata(harness, Permissions.BRAIN_READ),
            ):
                received.append(response)

    assert error.value.code() is grpc.StatusCode.INTERNAL
    assert received == []


async def test_query_cells_exact_subject_is_independent_of_requester_visibility() -> None:
    async with knowledge_harness() as harness:
        await seed_subject_cells(harness)
        async with knowledge_client(harness, Permissions.BRAIN_READ, user_id="user-a") as client:
            visible = await client.query_all_cells(tenant_id="tenant-a", user_id="user-a", page_size=1)
            exact_user = await client.query_all_cells(
                tenant_id="tenant-a",
                user_id="user-a",
                subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
                page_size=1,
            )
        async with knowledge_client(harness, Permissions.BRAIN_READ) as service_reader:
            exact_null_owner = await service_reader.query_all_cells(
                user_id="platform",
                subject=CellSourceSubject(tenant_id="tenant-a", user_id=None),
                page_size=1,
            )

    assert {cell["id"] for cell in visible} == {"owner-null", "owner-a-tenant", "owner-a-private"}
    assert {cell["id"] for cell in exact_user} == {"owner-a-tenant", "owner-a-private"}
    assert [cell["id"] for cell in exact_null_owner] == ["owner-null"]


async def test_query_cells_denies_subjects_outside_requester_authority() -> None:
    mismatched = ContextUnit(payload={"tenant_id": "tenant-a", "subject": {"tenant_id": "tenant-b", "user_id": None}})
    async with knowledge_harness() as harness:
        await seed_subject_cells(harness)
        async with knowledge_client(harness, Permissions.BRAIN_READ, user_id="user-a") as client:
            with pytest.raises(PlatformServiceError) as null_subject_denied:
                await client.query_all_cells(
                    user_id="user-a",
                    subject=CellSourceSubject(tenant_id="tenant-a", user_id=None),
                    page_size=1,
                )
            assert null_subject_denied.value.details["upstream_rpc"] == "QueryCells"
            with pytest.raises(PlatformServiceError) as user_denied:
                await client.query_cells(subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-b"))
            assert user_denied.value.details["upstream_rpc"] == "QueryCells"
            with pytest.raises(ValueError, match="subject tenant_id"):
                await client.query_cells(
                    tenant_id="tenant-a", subject=CellSourceSubject(tenant_id="tenant-b", user_id=None)
                )
        async with knowledge_client(harness, Permissions.BRAIN_READ) as service_reader:
            exact_null_owner = await service_reader.query_all_cells(
                user_id="platform", subject=CellSourceSubject(tenant_id="tenant-a", user_id=None), page_size=1
            )
        async with harness.stub() as stub:
            with pytest.raises(grpc.aio.AioRpcError) as tenant_mismatch:
                async for _ in stub.QueryCells(
                    mismatched.to_protobuf(contextunit_pb2),
                    metadata=knowledge_metadata(harness, Permissions.BRAIN_READ),
                ):
                    pass
    assert [cell["id"] for cell in exact_null_owner] == ["owner-null"]
    assert tenant_mismatch.value.code() is grpc.StatusCode.PERMISSION_DENIED


async def test_query_rejects_read_permission_tenant_and_user_before_sqlite_read() -> None:
    async with knowledge_harness() as harness:
        await harness.storage.upsert_cell(tenant_id="tenant-a", user_id="owner-a", cell_kind="fact", content="private")
        async with knowledge_client(harness) as denied:
            with pytest.raises(PlatformServiceError):
                await denied.query_cells()
        async with knowledge_client(harness, Permissions.BRAIN_READ) as tenant_client:
            with pytest.raises(PlatformServiceError):
                await tenant_client.query_cells(tenant_id="tenant-b")
        async with knowledge_client(harness, Permissions.BRAIN_READ, user_id="owner-b") as user_client:
            with pytest.raises(PlatformServiceError):
                await user_client.query_cells(user_id="owner-a")
        assert len(await harness.storage.query_cells(tenant_id="tenant-a", user_id="owner-a")) == 1


async def test_empty_tenant_authority_denies_signed_client_read_and_mutation_before_sqlite() -> None:
    async with knowledge_harness() as harness:
        await harness.storage.upsert_cell(tenant_id="tenant-a", cell_kind="fact", content="existing")
        async with knowledge_client(harness, Permissions.BRAIN_READ, Permissions.BRAIN_WRITE, tenant_id=None) as client:
            with pytest.raises(PlatformServiceError) as read_denied:
                await client.query_cells(tenant_id="tenant-a")
            with pytest.raises(PlatformServiceError) as mutation_denied:
                await client.upsert_cell(cell_kind="fact", content="must not persist", tenant_id="tenant-a")
        rows = await harness.storage.query_cells(tenant_id="tenant-a")

    assert read_denied.value.details == {
        "upstream_error_code": "SECURITY_ERROR",
        "upstream_service": "Brain",
        "upstream_rpc": "QueryCells",
    }
    assert mutation_denied.value.details == {
        "upstream_error_code": "SECURITY_ERROR",
        "upstream_service": "Brain",
        "upstream_rpc": "UpsertCell",
    }
    assert [row["content"] for row in rows] == ["existing"]


async def test_query_filters_and_paginates_real_stream() -> None:
    async with knowledge_harness() as harness:
        for ordinal, content in enumerate(("match one", "match two", "other")):
            await harness.storage.upsert_cell(
                tenant_id="tenant-a",
                cell_id=f"00000000-0000-4000-8000-00000000000{ordinal}",
                cell_kind="fact",
                content=content,
                scope_path="scope",
                metadata={"source_key": "page-fixture", "source_record_ordinal": ordinal},
            )
        async with knowledge_client(harness, Permissions.BRAIN_READ) as client:
            first_page, second_page = [
                await client.query_cells(
                    query_text="match",
                    scope_path="scope",
                    metadata_filter={"source_key": "page-fixture"},
                    limit=1,
                    offset=offset,
                )
                for offset in (0, 1)
            ]
    assert [row["content"] for row in first_page] == ["match one"]
    assert [row["content"] for row in second_page] == ["match two"]
    assert first_page[0]["id"] != second_page[0]["id"]
