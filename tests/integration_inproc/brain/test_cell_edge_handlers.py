"""CellEdge handler contracts through the authenticated Brain RPC seam."""

from __future__ import annotations

from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.brain.core.config.main import CellEdgesConfig
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.search_cells import SearchScope

from tests.integration_inproc.brain.harness import BrainHarness

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_READ_WRITE = (Permissions.BRAIN_WRITE, Permissions.BRAIN_READ)
_NOT_REVIEWED = CellEdgeReviewInput(review_state="not_required")


def _harness() -> BrainHarness:
    return BrainHarness(cell_edges=CellEdgesConfig(enabled=True))


def _create_request(*, tenant_id: str, source_id: UUID, target_id: UUID) -> CreateCellEdgesInput:
    return CreateCellEdgesInput(
        tenant_id=tenant_id,
        mutations=(
            CreateCellEdgeMutation(
                command_id=uuid4(),
                source_cell_id=source_id,
                target_cell_id=target_id,
                relation=CellRelation.SUPPORTS,
                weight=0.5,
                evidence_refs=(),
                review=_NOT_REVIEWED,
            ),
        ),
    )


def _revise_request(*, tenant_id: str, edge_id: UUID, revision_id: UUID, weight: float) -> ReviseCellEdgesInput:
    return ReviseCellEdgesInput(
        tenant_id=tenant_id,
        mutations=(
            ReviseCellEdgeMutation(
                command_id=uuid4(),
                edge_id=edge_id,
                expected_revision_id=revision_id,
                weight=weight,
                evidence_refs=(),
                review=_NOT_REVIEWED,
            ),
        ),
    )


def _traverse_request(*, tenant_id: str, source_id: UUID) -> TraverseCellGraphInput:
    return TraverseCellGraphInput(
        tenant_id=tenant_id,
        entrypoint_ids=(source_id,),
        relations=(CellRelation.SUPPORTS,),
        scope=SearchScope(mode="tenant"),
        max_hops=1,
        limit=1,
    )


async def test_cell_edge_client_persists_current_revision_and_traverses() -> None:
    source_id, target_id = uuid4(), uuid4()
    async with _harness() as harness:
        for cell_id in (source_id, target_id):
            await harness.storage.upsert_cell(
                tenant_id="tenant-a",
                cell_id=str(cell_id),
                cell_kind="concept",
                content="authenticated endpoint",
                source_type="test",
                scope_path="tenant_a.edges",
            )
        async with harness.client(permissions=_READ_WRITE, user_id=None) as client:
            created = await client.create_cell_edges(
                _create_request(tenant_id="tenant-a", source_id=source_id, target_id=target_id)
            )
            edge = created.items[0].edge
            assert edge is not None
            revised = await client.revise_cell_edges(
                _revise_request(tenant_id="tenant-a", edge_id=edge.edge_id, revision_id=edge.revision_id, weight=0.75)
            )
            revised_edge = revised.items[0].edge
            assert revised_edge is not None
            traversal = await client.traverse_cell_graph(_traverse_request(tenant_id="tenant-a", source_id=source_id))

    assert revised.items[0].status == "revised"
    assert len(traversal.edges) == 1
    traversal_edge = traversal.edges[0]
    assert traversal_edge.target_cell_id == target_id
    assert traversal_edge.revision_id == revised_edge.revision_id
    assert traversal_edge.revision_id != edge.revision_id
    assert traversal_edge.weight == revised_edge.weight == 0.75


@pytest.mark.parametrize("operation", ("create", "revise", "traverse"))
async def test_cell_edge_client_rejects_tenant_spoof_without_mutation(operation: str) -> None:
    source_id, target_id = uuid4(), uuid4()
    async with _harness() as harness:
        async with harness.client(permissions=_READ_WRITE, user_id=None) as client:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                if operation == "create":
                    await client.create_cell_edges(
                        _create_request(tenant_id="tenant-b", source_id=source_id, target_id=target_id)
                    )
                elif operation == "revise":
                    await client.revise_cell_edges(
                        _revise_request(tenant_id="tenant-b", edge_id=uuid4(), revision_id=uuid4(), weight=0.5)
                    )
                else:
                    await client.traverse_cell_graph(_traverse_request(tenant_id="tenant-b", source_id=source_id))

        assert await harness.storage.query_cells(tenant_id="tenant-a") == []
        assert await harness.storage.query_cells(tenant_id="tenant-b") == []


async def test_cell_edge_generated_stub_rejects_malformed_payload_before_mutation() -> None:
    async with _harness() as harness, harness.stub() as stub:
        writer = harness.token(permissions=(Permissions.BRAIN_WRITE,), user_id=None)
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await stub.CreateCellEdges(
                ContextUnit(payload={}).to_protobuf(contextunit_pb2), metadata=harness.metadata(writer)
            )

        assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
        assert await harness.storage.query_cells(tenant_id="tenant-a") == []
