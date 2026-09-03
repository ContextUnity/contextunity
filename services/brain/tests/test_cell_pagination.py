"""Canonical BrainCell pagination and filter-order tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_sqlite_public_store_pages_deterministically_without_mutation(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "cells.sqlite3"), vector_dim=8)
    try:
        for cell_id, ordinal, tenant_id in (
            ("first-target", 1, "tenant-a"),
            ("second-target", 2, "tenant-a"),
            ("other-tenant-target", 0, "tenant-b"),
        ):
            await store.upsert_cell(
                tenant_id=tenant_id,
                cell_id=cell_id,
                cell_kind="documentation",
                content=f"target chunk {ordinal}",
                metadata={"source_key": "target", "source_record_ordinal": ordinal},
                source_type="documentation",
            )

        before = await store.query_cells(
            tenant_id="tenant-a",
            metadata_filter={"source_key": "target"},
            limit=10,
        )
        first = await store.query_cells(
            tenant_id="tenant-a",
            metadata_filter={"source_key": "target"},
            limit=1,
            offset=0,
        )
        second = await store.query_cells(
            tenant_id="tenant-a",
            metadata_filter={"source_key": "target"},
            limit=1,
            offset=1,
        )
        repeated_first = await store.query_cells(
            tenant_id="tenant-a",
            metadata_filter={"source_key": "target"},
            limit=1,
            offset=0,
        )
        after = await store.query_cells(
            tenant_id="tenant-a",
            metadata_filter={"source_key": "target"},
            limit=10,
        )

        assert [row["id"] for row in before] == ["first-target", "second-target"]
        assert [row["id"] for row in first] == ["first-target"]
        assert [row["id"] for row in second] == ["second-target"]
        assert first == repeated_first
        assert before == after
    finally:
        await store.close()
