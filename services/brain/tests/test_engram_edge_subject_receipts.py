"""SQLite persistence and replay proof for CellEdge subject receipts."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import CellEdgeRevisionRef, UuidCellEdgeEvidenceRef
from contextunity.core.engrams import EngramCommand, EngramKind
from services.brain.tests.conftest import EngramSubjectFactory
from services.brain.tests.engram_evidence_test_support import create_edge, source_cell

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import EngramCellEdgeSubjectReceipt
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _command(source_cell_id: UUID, edge: CellEdgeRevisionRef) -> EngramCommand:
    """Build one bounded CellEdge-backed curation command."""
    return EngramCommand(
        operation_id=uuid4(),
        markdown="# CellEdge subject receipt",
        kind=EngramKind.TOPOLOGY,
        linked_cell_ids=(source_cell_id,),
        evidence_refs=(edge,),
        submitted_confidence=0.5,
    )


def _receipt_counts(store: SqliteBrainStore) -> tuple[int, int, int]:
    """Return canonical and receipt-row counts for rollback assertions."""
    with store.get_sqlite_connection() as connection:
        row = connection.execute(
            "SELECT (SELECT COUNT(*) FROM engrams), "
            "(SELECT COUNT(*) FROM engram_replays), "
            "(SELECT COUNT(*) FROM engram_edge_subject_receipts)"
        ).fetchone()
    assert row is not None
    return int(row[0]), int(row[1]), int(row[2])


@pytest.mark.asyncio
async def test_curation_persists_and_revalidates_one_exact_celledge_subject_receipt(
    tmp_path: Path, engram_subject_factory: EngramSubjectFactory
) -> None:
    """A replay rejects a tampered durable receipt without creating any new rows."""
    store = SqliteBrainStore(str(tmp_path / "receipts.sqlite3"))
    source = await source_cell(
        store, scope_path="project.engram", user_id=None, visibility="tenant"
    )
    target = await source_cell(
        store, scope_path="project.engram", user_id=None, visibility="tenant"
    )
    supporting = await source_cell(
        store, scope_path="project.engram", user_id=None, visibility="tenant"
    )
    edge = await create_edge(
        store,
        tenant_id="tenant-a",
        source_cell_id=source.cell_id,
        target_cell_id=target.cell_id,
        review_ref=UuidCellEdgeEvidenceRef(kind="brain_cell", id=supporting.cell_id),
    )
    command = _command(source.cell_id, edge.evidence_ref())
    subject = engram_subject_factory("tenant-a", "user-a", "project-a")

    created = await store.curate_engram(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=command,
    )
    with store.get_sqlite_connection() as connection:
        row = connection.execute(
            "SELECT receipt_json FROM engram_edge_subject_receipts "
            "WHERE engram_id = ? AND revision = 1 AND edge_id = ?",
            (str(created.engram_id), str(edge.edge_id)),
        ).fetchone()
    assert row is not None
    receipt = EngramCellEdgeSubjectReceipt.model_validate(json.loads(row["receipt_json"]))
    assert receipt.tenant_id == "tenant-a"
    assert receipt.owner_user_id == "user-a"
    assert receipt.project.project_id == "project-a"
    assert (receipt.edge_id, receipt.edge_revision_id, receipt.edge_content_hash) == (
        edge.edge_id,
        edge.revision_id,
        edge.content_hash,
    )
    assert (receipt.source_cell_id, receipt.target_cell_id) == (source.cell_id, target.cell_id)
    assert receipt.supporting_cell_ids == (supporting.cell_id,)
    assert (
        await store.curate_engram(
            subject=subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command,
        )
        == created
    )

    with store.get_sqlite_connection() as connection:
        connection.execute(
            "UPDATE engram_edge_subject_receipts SET receipt_json = '{}' "
            "WHERE engram_id = ? AND revision = 1 AND edge_id = ?",
            (str(created.engram_id), str(edge.edge_id)),
        )
    before = _receipt_counts(store)
    with pytest.raises(BrainValidationError, match="CellEdge subject receipt"):
        await store.curate_engram(
            subject=subject,
            tenant_id="tenant-a",
            user_id="user-a",
            project_id="project-a",
            command=command,
        )
    assert _receipt_counts(store) == before
