"""Backend contract behavior tests."""

from __future__ import annotations

import sqlite3
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_sqlite_source_history_rejects_direct_mutation(
    sqlite_store: SqliteBrainStore,
) -> None:
    """Accepted revisions and manifest members are immutable under SQLite DML."""
    tenant_id = f"sqlite-immutable-{uuid4().hex}"
    created = await sqlite_store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key="immutable-source"),
            scope_path="immutable.source",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="immutable source revision",
                    presentation=KnowledgePresentation(filename="immutable.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    connection = sqlite_store._get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError, match="accepted source revisions are immutable"):
            connection.execute(
                "UPDATE cell_source_revisions SET record_count = 0 WHERE revision_id = ?",
                (str(created.revision_id),),
            )
        with pytest.raises(sqlite3.IntegrityError, match="accepted source manifests are immutable"):
            connection.execute(
                "DELETE FROM cell_source_revision_cells WHERE revision_id = ?",
                (str(created.revision_id),),
            )
    finally:
        connection.close()


@pytest.mark.asyncio
async def test_sqlite_source_managed_cell_payload_is_immutable_but_embedding_is_derived(
    sqlite_store: SqliteBrainStore,
) -> None:
    tenant_id = f"sqlite-cell-immutable-{uuid4().hex}"
    created = await sqlite_store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key="immutable-cell-source"),
            scope_path="immutable.cell",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="immutable source payload",
                    presentation=KnowledgePresentation(filename="immutable-cell.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    [cell] = await sqlite_store.query_cells(tenant_id=tenant_id, scope_path="immutable.cell")
    cell_id = str(cell["id"])
    connection = sqlite_store._get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError, match="source-managed Cell mutation"):
            connection.execute(
                "UPDATE cells SET struct_data = ? WHERE id = ?",
                ('{"forged":true}', cell_id),
            )
        with pytest.raises(sqlite3.IntegrityError, match="source-managed Cell mutation"):
            connection.execute(
                "UPDATE cells SET content = ? WHERE id = ?",
                ("forged payload", cell_id),
            )
        updated = connection.execute(
            "UPDATE cells SET updated_at = updated_at WHERE id = ?",
            (cell_id,),
        )
        assert updated.rowcount == 1
        assert created.record_count == 1
    finally:
        connection.close()
