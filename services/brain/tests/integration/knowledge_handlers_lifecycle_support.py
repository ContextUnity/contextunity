"""Typed SQLite lifecycle readback for knowledge-handler transport contracts."""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.brain.storage.sqlite import SqliteBrainStore


@dataclass(frozen=True)
class SourceHead:
    state: str
    revision_id: str
    revision_number: int


@dataclass(frozen=True)
class SourceRevision:
    operation: str
    outcome: str
    state: str
    record_count: int
    parent_revision_id: str | None = None


@dataclass(frozen=True)
class SourceLifecycleReadback:
    source_count: int
    head: SourceHead | None
    revision: SourceRevision | None
    revision_count: int
    manifest_count: int
    cell_count: int


@dataclass(frozen=True)
class LifecycleInventory:
    source_count: int
    head_count: int
    revision_count: int
    manifest_count: int
    cell_count: int


def read_source_lifecycle(
    store: SqliteBrainStore, *, tenant_id: str = "tenant-a", source_id: str, revision_id: str
) -> SourceLifecycleReadback:
    """Read source authority and lifecycle-managed records through the SQLite port."""
    with store.get_sqlite_connection() as connection:
        source_count = connection.execute(
            "SELECT COUNT(*) FROM cell_sources WHERE tenant_id = ? AND source_id = ?",
            (tenant_id, source_id),
        ).fetchone()
        head_row = connection.execute(
            "SELECT state, current_revision_id, revision_number FROM cell_sources "
            "WHERE tenant_id = ? AND source_id = ?",
            (tenant_id, source_id),
        ).fetchone()
        revision_row = connection.execute(
            "SELECT operation_kind, applied_outcome, result_state, record_count, parent_revision_id "
            "FROM cell_source_revisions WHERE tenant_id = ? AND source_id = ? AND revision_id = ?",
            (tenant_id, source_id, revision_id),
        ).fetchone()
        revision_count = connection.execute(
            "SELECT COUNT(*) FROM cell_source_revisions WHERE tenant_id = ? AND source_id = ?",
            (tenant_id, source_id),
        ).fetchone()
        manifest_count = connection.execute(
            "SELECT COUNT(*) FROM cell_source_revision_cells WHERE tenant_id = ? AND source_id = ?",
            (tenant_id, source_id),
        ).fetchone()
        cell_count = connection.execute(
            "SELECT COUNT(*) FROM cells WHERE tenant_id = ? AND source_id = ?",
            (tenant_id, source_id),
        ).fetchone()
    assert source_count is not None
    assert revision_count is not None
    assert manifest_count is not None
    assert cell_count is not None
    head = (
        None
        if head_row is None
        else SourceHead(str(head_row[0]), str(head_row[1]), int(head_row[2]))
    )
    revision = (
        None
        if revision_row is None
        else SourceRevision(
            str(revision_row[0]),
            str(revision_row[1]),
            str(revision_row[2]),
            int(revision_row[3]),
            None if revision_row[4] is None else str(revision_row[4]),
        )
    )
    return SourceLifecycleReadback(
        source_count=int(source_count[0]),
        head=head,
        revision=revision,
        revision_count=int(revision_count[0]),
        manifest_count=int(manifest_count[0]),
        cell_count=int(cell_count[0]),
    )


def read_lifecycle_inventory(store: SqliteBrainStore, *, tenant_id: str) -> LifecycleInventory:
    """Read every persisted lifecycle authority table for one tenant."""
    with store.get_sqlite_connection() as connection:
        source_count = connection.execute(
            "SELECT COUNT(*) FROM cell_sources WHERE tenant_id = ?", (tenant_id,)
        ).fetchone()
        head_count = connection.execute(
            "SELECT COUNT(*) FROM cell_sources WHERE tenant_id = ? AND current_revision_id IS NOT NULL",
            (tenant_id,),
        ).fetchone()
        revision_count = connection.execute(
            "SELECT COUNT(*) FROM cell_source_revisions WHERE tenant_id = ?", (tenant_id,)
        ).fetchone()
        manifest_count = connection.execute(
            "SELECT COUNT(*) FROM cell_source_revision_cells WHERE tenant_id = ?", (tenant_id,)
        ).fetchone()
        cell_count = connection.execute(
            "SELECT COUNT(*) FROM cells WHERE tenant_id = ?", (tenant_id,)
        ).fetchone()
    assert source_count is not None
    assert head_count is not None
    assert revision_count is not None
    assert manifest_count is not None
    assert cell_count is not None
    return LifecycleInventory(
        source_count=int(source_count[0]),
        head_count=int(head_count[0]),
        revision_count=int(revision_count[0]),
        manifest_count=int(manifest_count[0]),
        cell_count=int(cell_count[0]),
    )
