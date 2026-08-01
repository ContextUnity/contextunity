"""Canonical CellEdge public-surface regression tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core import brain_pb2
from contextunity.core.cell_edges import (
    CellEdgeFaultCode,
    CellEdgeReviewInput,
    CellRelation,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ContextToken, ProjectBound
from psycopg import Error as PsycopgError
from psycopg_pool import PoolClosed, PoolTimeout

import contextunity.brain.storage.postgres.store._cell_edges_traversal as postgres_cell_edges_module
from contextunity.brain.core.exceptions import BrainStorageError
from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.service.handlers.cell_edges import _authority
from contextunity.brain.storage.postgres import PostgresBrainStore


def test_canonical_cell_edge_rpcs_replace_legacy_graph_rpcs() -> None:
    methods = brain_pb2.DESCRIPTOR.services_by_name["BrainService"].methods_by_name

    assert {"CreateCellEdges", "ReviseCellEdges", "TraverseCellGraph"} <= set(methods)
    assert "GraphSearch" not in methods
    assert "CreateKGRelation" not in methods


def test_cell_edge_authority_preserves_verified_project_binding() -> None:
    authority = _authority(
        ContextToken(
            token_id="project-bound",
            project_binding=ProjectBound("project-a"),
            allowed_tenants=("tenant-a",),
        ),
        "tenant-a",
    )

    assert authority.project_id == "project-a"


def test_pool_failures_are_psycopg_errors_at_the_publication_boundary() -> None:
    assert issubclass(PoolTimeout, PsycopgError)
    assert issubclass(PoolClosed, PsycopgError)


@pytest.mark.asyncio
async def test_postgres_revise_maps_pool_timeout_to_backend_unavailable(monkeypatch) -> None:
    store = PostgresBrainStore(dsn="postgresql://unused")

    async def fail_connection(*_args: object, **_kwargs: object) -> object:
        raise PoolTimeout("pool unavailable")

    monkeypatch.setattr(store, "tenant_connection", fail_connection)
    result = await store.revise_cell_edges(
        tenant_id="tenant-a",
        user_id=None,
        request=ReviseCellEdgesInput(
            tenant_id="tenant-a",
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=uuid4(),
                    expected_revision_id=uuid4(),
                    weight=0.5,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
        allowed_relations=tuple(CellRelation),
    )

    assert result.decision == "rejected"
    assert result.items[0].fault is not None
    assert result.items[0].fault.code is CellEdgeFaultCode.BACKEND_UNAVAILABLE


@pytest.mark.asyncio
async def test_postgres_traversal_fails_closed_at_candidate_work_budget(
    monkeypatch,
) -> None:
    class _ConnectionContext:
        async def __aenter__(self) -> object:
            return object()

        async def __aexit__(self, *_args: object) -> None:
            return None

    store = PostgresBrainStore(dsn="postgresql://unused")

    async def tenant_connection(*_args: object, **_kwargs: object) -> _ConnectionContext:
        return _ConnectionContext()

    async def fetch_candidate_rows(*_args: object, **_kwargs: object) -> list[dict[str, object]]:
        return [{"edge_id": uuid4()}, {"edge_id": uuid4()}]

    monkeypatch.setattr(store, "tenant_connection", tenant_connection)
    monkeypatch.setattr(postgres_cell_edges_module, "fetch_all", fetch_candidate_rows)
    monkeypatch.setattr(
        postgres_cell_edges_module,
        "CELL_EDGE_MAX_TRAVERSAL_RESULTS",
        1,
    )

    with pytest.raises(BrainStorageError, match="candidate budget"):
        await store.traverse_cell_graph(
            project_id=None,
            authorized_scope=AuthorizedSearchScope(
                tenant_id="tenant-a",
                principal_id="test-principal",
                user_id=None,
                effective_permissions=("brain:read",),
                scope=SearchScope(mode="tenant"),
            ),
            request=TraverseCellGraphInput(
                tenant_id="tenant-a",
                entrypoint_ids=(uuid4(),),
                relations=(CellRelation.SUPPORTS,),
                scope=SearchScope(mode="tenant"),
                max_hops=1,
                limit=1,
            ),
            allowed_relations=(CellRelation.SUPPORTS,),
        )


@pytest.mark.asyncio
async def test_postgres_truncated_traversal_keeps_returned_edge_endpoints(
    monkeypatch,
) -> None:
    class _ConnectionContext:
        async def __aenter__(self) -> object:
            return object()

        async def __aexit__(self, *_args: object) -> None:
            return None

    store = PostgresBrainStore(dsn="postgresql://unused")
    source_id = uuid4()
    target_ids = (uuid4(), uuid4())

    async def tenant_connection(*_args: object, **_kwargs: object) -> _ConnectionContext:
        return _ConnectionContext()

    async def fetch_rows(_conn: object, query: str, _params: object) -> list[dict[str, object]]:
        if "FROM cells WHERE" in query:
            return [
                {
                    "id": str(source_id),
                    "cell_kind": "concept",
                    "source_type": "test",
                    "scope_path": "project.edges",
                    "visibility": "tenant",
                    "title": None,
                    "user_id": None,
                },
                {
                    "id": str(target_ids[0]),
                    "cell_kind": "concept",
                    "source_type": "test",
                    "scope_path": "project.edges",
                    "visibility": "tenant",
                    "title": None,
                    "user_id": None,
                },
            ]
        return [
            {
                "edge_id": uuid4(),
                "revision_id": uuid4(),
                "source_cell_id": source_id,
                "target_cell_id": target_id,
                "relation": CellRelation.SUPPORTS.value,
                "weight": 0.5,
                "evidence_refs": [],
                "review": {"review_state": "not_required", "review_ref": None},
                "origin": "api",
            }
            for target_id in target_ids
        ]

    monkeypatch.setattr(store, "tenant_connection", tenant_connection)
    monkeypatch.setattr(postgres_cell_edges_module, "fetch_all", fetch_rows)

    traversal = await store.traverse_cell_graph(
        project_id=None,
        authorized_scope=AuthorizedSearchScope(
            tenant_id="tenant-a",
            principal_id="test-principal",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
        request=TraverseCellGraphInput(
            tenant_id="tenant-a",
            entrypoint_ids=(source_id,),
            relations=(CellRelation.SUPPORTS,),
            scope=SearchScope(mode="tenant"),
            max_hops=1,
            limit=1,
        ),
        allowed_relations=(CellRelation.SUPPORTS,),
    )

    assert traversal.truncated is True
    node_ids = {node.cell_id for node in traversal.nodes}
    assert len(traversal.edges) == 1
    assert {
        traversal.edges[0].source_cell_id,
        traversal.edges[0].target_cell_id,
    } <= node_ids
