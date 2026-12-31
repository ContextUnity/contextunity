"""Real grpc.aio SearchCells contracts for canonical knowledge handlers."""

from __future__ import annotations

import grpc
import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import knowledge as knowledge_sdk
from contextunity.core.sdk.clients.brain.search_cells import encode_search_cells_request
from contextunity.core.search_cells import SearchCellsMetadataFilter, SearchCellsRequest, SearchScope
from contextunity.core.types import ContextUnitPayload, is_json_dict

from tests.integration_inproc.brain.knowledge_handlers_support import (
    knowledge_client,
    knowledge_harness,
    knowledge_metadata,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


async def test_search_emits_cells_followed_by_exactly_one_summary() -> None:
    request = ContextUnit(
        payload={
            "tenant_id": "tenant-a",
            "query_text": "searchable",
            "scope": {"mode": "tenant"},
            "cell_kinds": [],
            "source_types": [],
            "metadata_filter": {},
            "limit": 10,
        }
    )
    async with knowledge_harness() as harness, harness.stub() as stub:
        await harness.storage.upsert_cell(tenant_id="tenant-a", cell_kind="fact", content="searchable fact")
        responses = [
            ContextUnit.from_protobuf(response).payload
            async for response in stub.SearchCells(
                request.to_protobuf(contextunit_pb2),
                metadata=knowledge_metadata(harness, Permissions.BRAIN_READ),
            )
        ]
    assert [response["kind"] for response in responses] == ["cell", "summary"]


def _drop_source_prefix(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the SDK encoder lose the literal source prefix."""

    def omit_source_prefix(request: SearchCellsRequest) -> ContextUnitPayload:
        payload = encode_search_cells_request(request)
        metadata = payload["metadata_filter"]
        assert is_json_dict(metadata)
        metadata.pop("source_key_prefix", None)
        return payload

    monkeypatch.setattr(knowledge_sdk, "encode_search_cells_request", omit_source_prefix)


@pytest.mark.parametrize("drop_prefix", [False, True], ids=["canonical-prefix", "sensitivity-drop-prefix"])
async def test_search_sdk_filters_source_prefix_before_limit(
    monkeypatch: pytest.MonkeyPatch, drop_prefix: bool
) -> None:
    """Preserve service and literal source prefix through the SDK before limiting."""
    if drop_prefix:
        _drop_source_prefix(monkeypatch)
    async with knowledge_harness() as harness:
        for ordinal, (service_name, source_key) in enumerate(
            (("brain", "other/first"), ("forge", "owned_%/other-service"), ("brain", "owned_%/target"))
        ):
            await harness.storage.upsert_cell(
                tenant_id="tenant-a",
                cell_id=f"00000000-0000-4000-8000-00000000000{ordinal}",
                cell_kind="fact",
                content="prefix needle",
                scope_path="project.docs",
                metadata={"service": service_name, "source_key": source_key},
            )
        async with knowledge_client(harness, Permissions.BRAIN_READ) as client:
            result = await client.search_cells(
                tenant_id="tenant-a",
                query_text="prefix needle",
                scope=SearchScope(mode="exact", path="project.docs"),
                metadata_filter=SearchCellsMetadataFilter(service="brain", source_key_prefix="owned_%/"),
                limit=1,
                retrieval_strategy="keyword",
            )
        assert len(await harness.storage.query_cells(tenant_id="tenant-a")) == 3
    assert result.summary.decision == "applied"
    assert len(result.cells) == 1
    selected_target = result.cells[0].metadata["source_key"] == "owned_%/target"
    assert selected_target is not drop_prefix, "source prefix must select before limit"


async def test_search_gate_off_and_read_denial_return_no_cells() -> None:
    """A disabled search stays distinct from no matches and cannot bypass read authority."""
    scope = SearchScope(mode="tenant")
    async with knowledge_harness(search_enabled=False) as harness:
        await harness.storage.upsert_cell(tenant_id="tenant-a", cell_kind="fact", content="stored gate sentinel")
        async with knowledge_client(harness, Permissions.BRAIN_READ) as reader:
            result = await reader.search_cells(tenant_id="tenant-a", query_text="stored gate sentinel", scope=scope)
        async with knowledge_client(harness, Permissions.ADMIN_READ) as writer:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await writer.search_cells(tenant_id="tenant-a", query_text="stored gate sentinel", scope=scope)
        assert len(await harness.storage.query_cells(tenant_id="tenant-a")) == 1
    assert result.cells == ()
    assert result.summary.decision == "gate_off"


async def test_search_empty_result_is_applied_in_submitted_tenant_scope() -> None:
    scope = SearchScope(mode="tenant")
    async with knowledge_harness() as harness:
        async with knowledge_client(harness, Permissions.BRAIN_READ) as client:
            result = await client.search_cells(tenant_id="tenant-a", query_text="no matching cells", scope=scope)

    assert result.cells == ()
    assert result.summary.decision == "applied"
    assert result.summary.effective_scope == scope


async def test_search_rejects_tenant_spoof_before_storage() -> None:
    async with knowledge_harness() as harness:
        await harness.storage.upsert_cell(tenant_id="tenant-a", cell_kind="fact", content="not visible")
        async with knowledge_client(harness, Permissions.BRAIN_READ) as client:
            with pytest.raises(PlatformServiceError):
                await client.search_cells(
                    tenant_id="tenant-b", query_text="not visible", scope=SearchScope(mode="tenant")
                )
        assert len(await harness.storage.query_cells(tenant_id="tenant-a")) == 1


@pytest.mark.parametrize("limit", [None, 0, 101])
async def test_search_rejects_malformed_payload_before_storage(limit: int | None) -> None:
    payload: ContextUnitPayload = {"tenant_id": "tenant-a"}
    if limit is not None:
        payload.update(query_text="bounded sentinel", scope={"mode": "tenant"}, limit=limit)
    received: list[contextunit_pb2.ContextUnit] = []
    async with knowledge_harness() as harness, harness.stub() as stub:
        await harness.storage.upsert_cell(tenant_id="tenant-a", cell_kind="fact", content="bounded sentinel")
        with pytest.raises(grpc.aio.AioRpcError) as error:
            async for response in stub.SearchCells(
                ContextUnit(payload=payload).to_protobuf(contextunit_pb2),
                metadata=knowledge_metadata(harness, Permissions.BRAIN_READ),
            ):
                received.append(response)
        assert len(await harness.storage.query_cells(tenant_id="tenant-a")) == 1
    assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
    assert received == []
