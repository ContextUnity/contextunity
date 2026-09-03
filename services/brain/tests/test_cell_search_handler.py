"""Real SQLite search persistence contracts."""

from __future__ import annotations

from pathlib import Path

import pytest

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_search_returns_persisted_tenant_cell(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "search.sqlite3"), vector_dim=8)
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id="search-1",
        user_id=None,
        cell_kind="chunk",
        content="bounded canonical result",
        source_type="manual",
        scope_path="docs.test",
        visibility="tenant",
    )
    results = await store.hybrid_search(
        query_text="canonical result", query_vec=[], tenant_id="tenant-a"
    )
    assert [result.node.id for result in results] == ["search-1"]


@pytest.mark.asyncio
async def test_search_does_not_cross_tenant_boundary(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "search.sqlite3"), vector_dim=8)
    await store.upsert_cell(
        tenant_id="tenant-a",
        cell_id="search-1",
        user_id=None,
        cell_kind="chunk",
        content="tenant confined",
        source_type="manual",
        visibility="tenant",
    )
    assert (
        await store.hybrid_search(query_text="tenant confined", query_vec=[], tenant_id="tenant-b")
        == []
    )
