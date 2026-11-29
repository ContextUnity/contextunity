"""Backend contract behavior tests."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)
from contextunity.core.search_cells import SearchCellsMetadataFilter, SearchScope

from contextunity.brain.search_cells import (
    AuthorizedSearchScope,
    BrainSearchCellsStore,
    SearchCellsStorageQuery,
)
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_search_currentness_filters_stale_source_cells_before_candidate_limit(
    tmp_path: Path,
) -> None:
    """A current Cell must survive 100 higher-ranked stale candidates."""
    store = SqliteBrainStore(db_path=str(tmp_path / "currentness.sqlite3"), vector_dim=8)
    subject = CellSourceSubject(tenant_id="tenant-a")
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    source = CellSourceRef(
        source_key="candidate-limit-source",
        source_uri="source://candidate-limit-source",
        kind="knowledge",
    )
    query_text = "currentness candidate marker"
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="currentness.candidates",
            visibility="tenant",
            normalization_profile=profile,
            records=tuple(
                CellSourceRecord(
                    record_key=f"stale-{index:03d}",
                    search_text=f"{query_text} stale {index}",
                    title="currentness.txt",
                    payload={"filename": "currentness.txt"},
                )
                for index in range(101)
            ),
        ),
        producer_source_type="manual",
    )
    with store.get_sqlite_connection() as db:
        # This test models a pre-existing corrupted database. The production
        # trigger rejects the same direct write; remove it only to seed the
        # corruption that currentness must fail closed against, then restore it.
        db.execute("DROP TRIGGER cells_source_managed_immutable_guard")
        db.execute(
            "UPDATE cells SET title=? WHERE source_revision_id=?",
            (query_text, str(created.revision_id)),
        )
        db.execute(
            """
            CREATE TRIGGER cells_source_managed_immutable_guard
            BEFORE UPDATE ON cells
            WHEN OLD.source_id IS NOT NULL
              OR OLD.source_revision_id IS NOT NULL
              OR OLD.source_record_key IS NOT NULL
            BEGIN
                SELECT CASE WHEN
                    NEW.id IS NOT OLD.id
                    OR NEW.tenant_id IS NOT OLD.tenant_id
                    OR NEW.user_id IS NOT OLD.user_id
                    OR NEW.cell_kind IS NOT OLD.cell_kind
                    OR NEW.source_type IS NOT OLD.source_type
                    OR NEW.source_ref IS NOT OLD.source_ref
                    OR NEW.title IS NOT OLD.title
                    OR NEW.content IS NOT OLD.content
                    OR NEW.struct_data IS NOT OLD.struct_data
                    OR NEW.keywords_text IS NOT OLD.keywords_text
                    OR NEW.content_hash IS NOT OLD.content_hash
                    OR NEW.scope_path IS NOT OLD.scope_path
                    OR NEW.confidence IS NOT OLD.confidence
                    OR NEW.visibility IS NOT OLD.visibility
                    OR NEW.source_id IS NOT OLD.source_id
                    OR NEW.source_revision_id IS NOT OLD.source_revision_id
                    OR NEW.source_record_key IS NOT OLD.source_record_key
                THEN RAISE(ABORT, 'source-managed Cell mutation requires lifecycle replacement')
                END;
            END
            """
        )
        db.commit()

    replaced = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=created.revision_id,
            source=source,
            scope_path="currentness.candidates",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="current",
                    search_text=f"{query_text} current",
                    title="currentness.txt",
                    payload={"filename": "currentness.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )

    cells = await BrainSearchCellsStore(store).search_cells(
        query=SearchCellsStorageQuery(
            query_text=query_text,
            query_vector=(),
            cell_kinds=(),
            source_types=(),
            metadata_filter=SearchCellsMetadataFilter(),
            limit=1,
        ),
        authorized_scope=AuthorizedSearchScope(
            tenant_id="tenant-a",
            principal_id="reader",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
    )

    assert replaced.outcome == "replaced"
    assert [cell.content for cell in cells] == [f"{query_text} current"]


@pytest.mark.asyncio
async def test_sqlite_vector_search_removes_superseded_source_vectors(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A capped sqlite-vec KNN query cannot be occupied by superseded source Cells."""
    from contextunity.brain.storage.sqlite import search as sqlite_search
    from contextunity.brain.storage.sqlite.codecs import vec_to_bytes

    store = SqliteBrainStore(db_path=str(tmp_path / "currentness-vectors.sqlite3"), vector_dim=8)
    if not store.has_sqlite_vec():
        pytest.skip("sqlite-vec unavailable")
    monkeypatch.setattr(sqlite_search, "_SQLITE_VEC_MAX_K", 1)
    tenant_id = "tenant-a"
    subject = CellSourceSubject(tenant_id=tenant_id)
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    source = CellSourceRef(
        source_key="vector-currentness-source",
        source_uri="source://vector-currentness-source",
        kind="knowledge",
    )
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="currentness.vectors",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="superseded vector source",
                    title="vector-currentness.md",
                    payload={"filename": "vector-currentness.md"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    with store.get_sqlite_connection() as db:
        stale_cell = db.execute(
            "SELECT id FROM cells WHERE source_revision_id = ?",
            (str(created.revision_id),),
        ).fetchone()
        assert stale_cell is not None
        db.execute(
            "INSERT INTO vec_cells (node_id, embedding) VALUES (?, ?)",
            (stale_cell["id"], vec_to_bytes([0.0] * 8)),
        )
        db.commit()

    replaced = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=created.revision_id,
            source=source,
            scope_path="currentness.vectors",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="current vector source",
                    title="vector-currentness.md",
                    payload={"filename": "vector-currentness.md"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    with store.get_sqlite_connection() as db:
        current_cell = db.execute(
            "SELECT id FROM cells WHERE source_revision_id = ?",
            (str(replaced.revision_id),),
        ).fetchone()
        assert current_cell is not None
        db.execute(
            "INSERT INTO vec_cells (node_id, embedding) VALUES (?, ?)",
            (current_cell["id"], vec_to_bytes([0.1] * 8)),
        )
        db.commit()

    cells = await BrainSearchCellsStore(store).search_cells(
        query=SearchCellsStorageQuery(
            query_text="no text match",
            query_vector=(0.0,) * 8,
            cell_kinds=(),
            source_types=(),
            metadata_filter=SearchCellsMetadataFilter(),
            limit=1,
        ),
        authorized_scope=AuthorizedSearchScope(
            tenant_id=tenant_id,
            principal_id="reader",
            user_id=None,
            effective_permissions=("brain:read",),
            scope=SearchScope(mode="tenant"),
        ),
    )

    assert [cell.id for cell in cells] == [str(current_cell["id"])]
    with store.get_sqlite_connection() as db:
        vector_ids = [
            str(row["node_id"])
            for row in db.execute("SELECT node_id FROM vec_cells ORDER BY node_id").fetchall()
        ]
    assert vector_ids == [str(current_cell["id"])]
