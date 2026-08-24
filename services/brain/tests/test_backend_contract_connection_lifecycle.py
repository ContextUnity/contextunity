"""Backend contract behavior tests."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    DeleteCellSourceCommand,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_sqlite_cell_operations_close_each_connection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Per-call SQLite operations must not accumulate file handles across a suite."""
    store = SqliteBrainStore(db_path=tmp_path / "brain.sqlite3", vector_dim=8)
    opened: list[sqlite3.Connection] = []
    original_get_connection = store._get_connection

    def tracked_connection() -> sqlite3.Connection:
        connection = original_get_connection()
        opened.append(connection)
        return connection

    monkeypatch.setattr(store, "_get_connection", tracked_connection)
    tenant_id = "sqlite-connection-lifecycle"
    cell = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="fact",
        content="close the connection after a write",
        source_type="manual",
    )
    assert await store.query_cells(tenant_id=tenant_id) != []
    assert await store.get_cell(tenant_id=tenant_id, cell_id=str(cell["id"])) is not None
    assert await store.get_debug_case(tenant_id=tenant_id, case_id=uuid4()) is None
    source = KnowledgeSourceRef(source_key="connection-lifecycle")
    subject = CellSourceSubject(tenant_id=tenant_id)
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="connection.lifecycle",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="source connection lifecycle",
                    presentation=KnowledgePresentation(filename="connection.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    deleted = await store.delete_cell_source(
        command=DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            source=source,
            scope_path="connection.lifecycle",
            expected_revision_id=created.revision_id,
        ),
        producer_source_type="manual",
    )
    assert deleted.outcome == "deleted"

    assert len(opened) == 6
    for connection in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
            connection.execute("SELECT 1")
