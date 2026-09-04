"""Router retrieval through the canonical Brain gRPC and SDK boundary."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
)
from contextunity.core.config import get_core_config
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk import BrainClient
from contextunity.router.cortex.compiler.platform_tools.brain.executors import (
    brain_traverse_cell_graph_executor,
)
from contextunity.router.cortex.compiler.platform_tools.brain.read_search import (
    brain_search_executor,
)
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import (
    BrainSearchConfig,
    BrainTraverseCellGraphConfig,
)
from contextunity.router.cortex.types.state import is_graph_state

pytestmark = pytest.mark.inproc


def _token(token_builder: TokenBuilder, tenant_id: str) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "brain:write"),
        allowed_tenants=(tenant_id,),
        user_id="router-retrieval-user",
        ttl_s=3600.0,
    )


async def _seed_cell(address: str, token: ContextToken, tenant_id: str, content: str) -> None:
    async with BrainClient(host=address, token=token) as client:
        await client.upsert_cell(
            tenant_id=tenant_id,
            cell_kind="chunk",
            content=content,
            user_id="router-retrieval-user",
            scope_path="system.router",
        )


@pytest.mark.asyncio
async def test_router_search_uses_public_brain_sdk_and_excludes_foreign_tenant(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = "tenant-a"
    token = _token(token_builder, tenant_id)
    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    await _seed_cell(brain_grpc_addr, token, tenant_id, "router retrieval marker")
    await _seed_cell(
        brain_grpc_addr,
        _token(token_builder, "tenant-b"),
        "tenant-b",
        "router retrieval marker",
    )

    state = {
        "tenant_id": tenant_id,
        "__token__": token,
        "dynamic": {"query": "router retrieval marker"},
    }
    assert is_graph_state(state)
    result = await brain_search_executor(
        state,
        BrainSearchConfig(
            top_k=10,
            collection="manual",
            scope_path="system.router",
            scope_match="exact",
        ),
    )

    rendered_results = str(result["results"])
    assert "tenant-a" in rendered_results
    assert "router retrieval marker" in rendered_results
    assert "tenant-b" not in rendered_results
    assert result["search_summary"] == {
        "decision": "applied",
        "ranking_mode": "semantic",
        "degraded_reason": None,
        "effective_scope": {"mode": "exact", "path": "system.router", "max_depth": None},
    }


@pytest.mark.asyncio
async def test_router_traverses_public_brain_cell_edge_graph(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = "tenant-a"
    token = _token(token_builder, tenant_id)
    source_id = "10000000-0000-4000-8000-000000000001"
    target_id = "20000000-0000-4000-8000-000000000002"
    source_uuid = UUID(source_id)
    target_uuid = UUID(target_id)
    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    async with BrainClient(host=brain_grpc_addr, token=token) as client:
        for cell_id in (source_id, target_id):
            await client.upsert_cell(
                tenant_id=tenant_id,
                cell_id=cell_id,
                cell_kind="concept",
                content=f"cell edge {cell_id}",
                user_id="router-retrieval-user",
                scope_path="system.router",
            )
        created = await client.create_cell_edges(
            CreateCellEdgesInput(
                tenant_id=tenant_id,
                mutations=(
                    CreateCellEdgeMutation(
                        command_id=UUID("30000000-0000-4000-8000-000000000003"),
                        source_cell_id=source_uuid,
                        target_cell_id=target_uuid,
                        relation=CellRelation.SUPPORTS,
                        weight=0.75,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                ),
            )
        )
    assert created.decision == "applied"

    state = {
        "tenant_id": tenant_id,
        "__token__": token,
        "dynamic": {"cell_edge_entrypoint_ids": [source_id]},
    }
    assert is_graph_state(state)
    traversal = await brain_traverse_cell_graph_executor(
        state,
        BrainTraverseCellGraphConfig(
            scope_path="system.router",
            scope_match="exact",
            max_hops=1,
            limit=10,
        ),
    )

    rendered_traversal = str(traversal)
    assert source_id in rendered_traversal
    assert target_id in rendered_traversal
    assert "SUPPORTS" in rendered_traversal


@pytest.mark.asyncio
async def test_router_search_fails_closed_when_brain_backend_is_unavailable(
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_core_config(), "brain_url", "127.0.0.1:1")
    state = {
        "tenant_id": "tenant-a",
        "__token__": _token(token_builder, "tenant-a"),
        "dynamic": {"query": "backend outage marker"},
    }
    assert is_graph_state(state)

    with pytest.raises(PlatformServiceError, match="Brain SearchCells"):
        await brain_search_executor(state, BrainSearchConfig())
