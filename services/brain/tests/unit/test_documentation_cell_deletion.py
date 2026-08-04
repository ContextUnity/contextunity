"""Atomic `_doc` exact-cell deletion storage regressions."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CELL_SOURCE_COMMAND_SCHEMA,
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    DocumentationPresentation,
    DocumentationSourceRef,
    NormalizationProfile,
)

from contextunity.brain.core.exceptions import BrainCellDataContractError
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_delete_documentation_cells_is_atomic_and_hash_guarded(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=tmp_path / "brain.sqlite3", vector_dim=8)
    first = await store.upsert_cell(
        tenant_id="_doc",
        cell_id="doc-cell-1",
        cell_kind="documentation",
        content="first chunk",
        source_type="documentation",
        metadata={"source_path": "docs/old.md"},
    )
    second = await store.upsert_cell(
        tenant_id="_doc",
        cell_id="doc-cell-2",
        cell_kind="documentation",
        content="second chunk",
        source_type="documentation",
        metadata={"source_path": "docs/old.md"},
    )

    conflict = await store.delete_documentation_cells(
        tenant_id="_doc",
        targets=[
            ("doc-cell-1", str(first["content_hash"])),
            ("doc-cell-2", "stale-hash"),
        ],
    )

    assert conflict == {"status": "conflict", "deleted_count": 0, "expected_count": 2}
    assert await store.get_cell(tenant_id="_doc", cell_id=str(first["id"])) is not None
    assert await store.get_cell(tenant_id="_doc", cell_id=str(second["id"])) is not None

    deleted = await store.delete_documentation_cells(
        tenant_id="_doc",
        targets=[
            ("doc-cell-1", str(first["content_hash"])),
            ("doc-cell-2", str(second["content_hash"])),
        ],
    )

    assert deleted == {"status": "deleted", "deleted_count": 2, "expected_count": 2}
    assert await store.get_cell(tenant_id="_doc", cell_id=str(first["id"])) is None
    assert await store.get_cell(tenant_id="_doc", cell_id=str(second["id"])) is None


@pytest.mark.asyncio
async def test_delete_documentation_cells_cannot_remove_non_documentation_cell(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(db_path=tmp_path / "brain.sqlite3", vector_dim=8)
    cell = await store.upsert_cell(
        tenant_id="_doc",
        cell_id="fact-cell",
        cell_kind="fact",
        content="must remain",
        source_type="manual",
    )

    result = await store.delete_documentation_cells(
        tenant_id="_doc",
        targets=[("fact-cell", str(cell["content_hash"]))],
    )

    assert result == {"status": "conflict", "deleted_count": 0, "expected_count": 1}
    assert await store.get_cell(tenant_id="_doc", cell_id=str(cell["id"])) is not None


@pytest.mark.asyncio
async def test_delete_documentation_cells_cannot_remove_manifest_owned_cell(
    tmp_path: Path,
) -> None:
    """Only DeleteDocument may transition a source-managed documentation Cell."""
    store = SqliteBrainStore(db_path=tmp_path / "brain.sqlite3", vector_dim=8)
    source_path = "docs/managed.md"
    await store.apply_cell_source_command(
        command=CellSourceCommand(
            schema=CELL_SOURCE_COMMAND_SCHEMA,
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="_doc"),
            expected_revision_id=None,
            source=DocumentationSourceRef(source_path=source_path),
            scope_path="docs.managed",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="documentation-symbols",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="managed documentation source",
                    presentation=DocumentationPresentation(
                        source_path=source_path,
                        symbol="root",
                        doc_type="architecture",
                    ),
                ),
            ),
        ),
        producer_source_type="documentation",
    )
    [managed] = await store.query_cells(tenant_id="_doc", scope_path="docs.managed")

    with pytest.raises(BrainCellDataContractError, match="authority boundary"):
        await store.upsert_cell(
            tenant_id="_doc",
            cell_id=str(managed["id"]),
            cell_kind="documentation",
            content="generic mutation must fail",
            source_type="documentation",
            scope_path="docs.managed",
        )

    result = await store.delete_documentation_cells(
        tenant_id="_doc",
        targets=[(str(managed["id"]), str(managed["content_hash"]))],
    )

    assert result == {"status": "conflict", "deleted_count": 0, "expected_count": 1}
    assert await store.get_cell(tenant_id="_doc", cell_id=str(managed["id"])) is not None


@pytest.mark.asyncio
async def test_currentness_requires_membership_in_the_active_exact_manifest(
    tmp_path: Path,
) -> None:
    """A source-revision reference alone cannot make an orphaned Cell current."""
    store = SqliteBrainStore(db_path=tmp_path / "brain.sqlite3", vector_dim=8)
    source_path = "docs/currentness.md"
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            schema=CELL_SOURCE_COMMAND_SCHEMA,
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="_doc"),
            expected_revision_id=None,
            source=DocumentationSourceRef(source_path=source_path),
            scope_path="docs.currentness",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="documentation-symbols",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="exact manifest currentness",
                    presentation=DocumentationPresentation(
                        source_path=source_path,
                        symbol="root",
                        doc_type="architecture",
                    ),
                ),
            ),
        ),
        producer_source_type="documentation",
    )
    [managed] = await store.query_cells(tenant_id="_doc", scope_path="docs.currentness")
    connection = store._get_connection()
    try:
        # Fixture corruption bypasses the SQLite DML guard so the reader still
        # proves that damaged manifest authority fails closed.
        connection.execute("DROP TRIGGER cell_source_revision_cells_no_delete")
        connection.execute(
            "DELETE FROM cell_source_revision_cells WHERE revision_id = ?",
            (str(created.revision_id),),
        )
        connection.commit()
    finally:
        connection.close()

    assert (
        await store.current_cell_ids(
            tenant_id="_doc",
            cell_ids=[str(managed["id"])],
        )
        == frozenset()
    )
    assert await store.get_cell(tenant_id="_doc", cell_id=str(managed["id"])) is None


@pytest.mark.asyncio
async def test_currentness_rejects_a_manifest_cell_with_corrupted_provenance(
    tmp_path: Path,
) -> None:
    """Manifest Cell content must still match its accepted revision row."""
    store = SqliteBrainStore(db_path=tmp_path / "brain.sqlite3", vector_dim=8)
    source_path = "docs/provenance.md"
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            schema=CELL_SOURCE_COMMAND_SCHEMA,
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="_doc"),
            expected_revision_id=None,
            source=DocumentationSourceRef(source_path=source_path),
            scope_path="docs.provenance",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="documentation-symbols",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="manifest provenance",
                    presentation=DocumentationPresentation(
                        source_path=source_path,
                        symbol="root",
                        doc_type="architecture",
                    ),
                ),
            ),
        ),
        producer_source_type="documentation",
    )
    [managed] = await store.query_cells(tenant_id="_doc", scope_path="docs.provenance")
    connection = store._get_connection()
    try:
        connection.commit()
        connection.execute("PRAGMA foreign_keys = OFF")
        connection.execute(
            "UPDATE cells SET content_hash = ? WHERE id = ?",
            ("sha256:" + "0" * 64, str(managed["id"])),
        )
        connection.commit()
        connection.execute("PRAGMA foreign_keys = ON")
    finally:
        connection.close()

    assert (
        await store.current_cell_ids(
            tenant_id="_doc",
            cell_ids=[str(managed["id"])],
        )
        == frozenset()
    )
    assert await store.get_cell(tenant_id="_doc", cell_id=str(managed["id"])) is None
    assert created.record_count == 1


@pytest.mark.asyncio
async def test_manifest_row_must_reference_its_exact_source_revision_cell(
    tmp_path: Path,
) -> None:
    """A manifest cannot attach an unrelated Cell to an accepted source revision."""
    store = SqliteBrainStore(db_path=tmp_path / "brain.sqlite3", vector_dim=8)
    source_path = "docs/manifest-authority.md"
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            schema=CELL_SOURCE_COMMAND_SCHEMA,
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="_doc"),
            expected_revision_id=None,
            source=DocumentationSourceRef(source_path=source_path),
            scope_path="docs.manifest_authority",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="documentation-symbols",
                profile_version="1.0.0",
            ),
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="exact manifest foreign key",
                    presentation=DocumentationPresentation(
                        source_path=source_path,
                        symbol="root",
                        doc_type="architecture",
                    ),
                ),
            ),
        ),
        producer_source_type="documentation",
    )
    unrelated = await store.upsert_cell(
        tenant_id="_doc",
        cell_id="unrelated-cell",
        cell_kind="documentation",
        content="standalone documentation Cell",
        source_type="documentation",
        scope_path="docs.manifest_authority",
    )
    connection = store._get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                """
                INSERT INTO cell_source_revision_cells (
                    tenant_id, source_id, revision_id, ordinal, record_key, cell_id, content_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "_doc",
                    str(created.source_id),
                    str(created.revision_id),
                    1,
                    "unrelated",
                    str(unrelated["id"]),
                    str(unrelated["content_hash"]),
                ),
            )
    finally:
        connection.close()


@pytest.mark.asyncio
async def test_cells_reject_an_orphaned_source_identity_without_a_revision(
    tmp_path: Path,
) -> None:
    """Standalone Cells carry no source lifecycle identifier at all."""
    store = SqliteBrainStore(db_path=tmp_path / "brain.sqlite3", vector_dim=8)
    standalone = await store.upsert_cell(
        tenant_id="_doc",
        cell_id="standalone-cell",
        cell_kind="documentation",
        content="standalone Cell",
        source_type="documentation",
    )
    connection = store._get_connection()
    try:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE cells SET source_id = ? WHERE id = ?",
                ("orphan-source", str(standalone["id"])),
            )
    finally:
        connection.close()
