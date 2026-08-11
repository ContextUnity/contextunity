"""Real storage parity for canonical exact-or-descendant scope retrieval."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio

from contextunity.brain.storage.postgres import PostgresBrainStore, ScopePath
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def _seed(store: SqliteBrainStore | PostgresBrainStore) -> None:
    rows = (
        ("root", "system.blueprints"),
        ("child", "system.blueprints.router"),
        ("grandchild", "system.blueprints.router.tools"),
        ("sibling", "system.other"),
    )
    for cell_id, scope_path in rows:
        await store.upsert_cell(
            tenant_id="tenant-a",
            cell_id=cell_id,
            cell_kind="chunk",
            content=f"scope retrieval marker {cell_id}",
            source_type="manual",
            scope_path=scope_path,
            visibility="tenant",
        )
    await store.upsert_cell(
        tenant_id="tenant-b",
        cell_id="other-tenant",
        cell_kind="chunk",
        content="scope retrieval marker",
        source_type="manual",
        scope_path="system.blueprints",
        visibility="tenant",
    )


@pytest_asyncio.fixture(params=("sqlite", "postgres"))
async def scope_store(request: pytest.FixtureRequest, tmp_path: Path) -> AsyncIterator[object]:
    if request.param == "sqlite":
        store = SqliteBrainStore(db_path=tmp_path / "scope.sqlite3", vector_dim=8)
        yield store
        await store.close()
        return

    dsn = os.environ.get("BRAIN_TEST_DSN")
    if not dsn:
        pytest.skip("BRAIN_TEST_DSN not set — skipping PostgreSQL scope parity")
    from psycopg import AsyncConnection, sql

    schema = f"scope_path_{uuid4().hex}"
    store = PostgresBrainStore(dsn=dsn, schema=schema)
    await store.ensure_schema(vector_dim=8, allow_canonical_lifecycle_bootstrap=True)
    try:
        yield store
    finally:
        await store.close()
        admin = await AsyncConnection.connect(dsn, autocommit=True)
        try:
            await admin.execute(
                sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema))
            )
        finally:
            await admin.close()


@pytest.mark.asyncio
async def test_scope_path_retrieval_real_sdk_roundtrip(scope_store: object) -> None:
    assert isinstance(scope_store, (SqliteBrainStore, PostgresBrainStore))
    await _seed(scope_store)

    exact = await scope_store.hybrid_search(
        query_text="scope retrieval marker",
        query_vec=[0.0] * 8,
        tenant_id="tenant-a",
        scope=ScopePath(path="system.blueprints"),
        scope_match="exact",
        max_depth=0,
        limit=10,
    )
    descendants = await scope_store.hybrid_search(
        query_text="scope retrieval marker",
        query_vec=[0.0] * 8,
        tenant_id="tenant-a",
        scope=ScopePath(path="system.blueprints"),
        scope_match="descendants",
        max_depth=1,
        limit=10,
    )

    assert {item.node.id for item in exact} == {"root"}
    assert {item.node.id for item in descendants} == {"root", "child"}
    assert all(item.node.tenant_id == "tenant-a" for item in descendants)


@pytest.mark.asyncio
async def test_scope_storage_rejects_unknown_match_instead_of_widening(
    scope_store: object,
) -> None:
    assert isinstance(scope_store, (SqliteBrainStore, PostgresBrainStore))
    await _seed(scope_store)

    with pytest.raises(ValueError, match="unknown scope_match"):
        await scope_store.hybrid_search(
            query_text="scope retrieval marker",
            query_vec=[0.0] * 8,
            tenant_id="tenant-a",
            scope=ScopePath(path="system.blueprints"),
            scope_match="excat",
            max_depth=8,
            limit=10,
        )
