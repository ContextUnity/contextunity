"""Backend parity for final CellEdge traversal scope projection."""

from __future__ import annotations

from collections.abc import Awaitable
from pathlib import Path
from typing import Protocol
from uuid import uuid4

import pytest
from contextunity.core.cell_edges import CellRelation, TraverseCellGraphInput
from contextunity.core.search_cells import SearchScope

from contextunity.brain.search_cells import AuthorizedSearchScope
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore


class _TraversalStore(Protocol):
    def upsert_cell(self, **kwargs: object) -> Awaitable[object]: ...

    def traverse_cell_graph(self, **kwargs: object) -> Awaitable[object]: ...


async def _assert_deep_entrypoint_is_excluded(store: _TraversalStore) -> None:
    tenant_id = f"scope-depth-{uuid4().hex}"
    cell_id = str(uuid4())
    await store.upsert_cell(
        tenant_id=tenant_id,
        cell_id=cell_id,
        cell_kind="concept",
        content="out of bounded descendant scope",
        source_type="test",
        scope_path="project.deep.too_far",
    )
    scope = SearchScope(mode="descendants", path="project", max_depth=1)
    result = await store.traverse_cell_graph(
        project_id=None,
        authorized_scope=AuthorizedSearchScope(
            tenant_id=tenant_id,
            principal_id="scope-depth-test",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=scope,
        ),
        request=TraverseCellGraphInput(
            tenant_id=tenant_id,
            entrypoint_ids=(cell_id,),
            scope=scope,
            max_hops=1,
            limit=10,
        ),
        allowed_relations=(CellRelation.RELATED_TO,),
    )
    assert result.nodes == ()
    assert result.edges == ()


async def _assert_node_projection_is_deterministic(store: _TraversalStore) -> None:
    tenant_id = f"node-order-{uuid4().hex}"
    low_id = "00000000-0000-4000-8000-000000000001"
    high_id = "00000000-0000-4000-8000-000000000002"
    for cell_id in (high_id, low_id):
        await store.upsert_cell(
            tenant_id=tenant_id,
            cell_id=cell_id,
            cell_kind="concept",
            content=f"node {cell_id}",
            source_type="test",
            scope_path="project.edges",
        )
    scope = SearchScope(mode="tenant")
    result = await store.traverse_cell_graph(
        project_id=None,
        authorized_scope=AuthorizedSearchScope(
            tenant_id=tenant_id,
            principal_id="node-order-test",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=scope,
        ),
        request=TraverseCellGraphInput(
            tenant_id=tenant_id,
            entrypoint_ids=(high_id, low_id),
            scope=scope,
            max_hops=1,
            limit=10,
        ),
        allowed_relations=(CellRelation.RELATED_TO,),
    )
    assert tuple(str(node.cell_id) for node in result.nodes) == (low_id, high_id)


@pytest.mark.asyncio
async def test_sqlite_excludes_entrypoint_beyond_descendant_depth(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "scope-depth.sqlite3"))
    await store.ensure_schema(allow_canonical_lifecycle_bootstrap=True)
    try:
        await _assert_deep_entrypoint_is_excluded(store)
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_postgres_excludes_entrypoint_beyond_descendant_depth(
    brain_test_dsn: str,
) -> None:
    from psycopg import AsyncConnection, sql

    schema = f"cell_edge_scope_depth_{uuid4().hex}"
    store = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        await store.ensure_schema(allow_canonical_lifecycle_bootstrap=True)
        await _assert_deep_entrypoint_is_excluded(store)
    finally:
        await store.close()
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            await admin.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )
        finally:
            await admin.close()


@pytest.mark.asyncio
async def test_sqlite_orders_final_node_projection_by_cell_id(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "node-order.sqlite3"))
    await store.ensure_schema(allow_canonical_lifecycle_bootstrap=True)
    try:
        await _assert_node_projection_is_deterministic(store)
    finally:
        await store.close()


@pytest.mark.asyncio
async def test_postgres_orders_final_node_projection_by_cell_id(
    brain_test_dsn: str,
) -> None:
    from psycopg import AsyncConnection, sql

    schema = f"cell_edge_node_order_{uuid4().hex}"
    store = PostgresBrainStore(
        dsn=brain_test_dsn,
        schema=schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        await store.ensure_schema(allow_canonical_lifecycle_bootstrap=True)
        await _assert_node_projection_is_deterministic(store)
    finally:
        await store.close()
        admin = await AsyncConnection.connect(brain_test_dsn, autocommit=True)
        try:
            await admin.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )
        finally:
            await admin.close()
