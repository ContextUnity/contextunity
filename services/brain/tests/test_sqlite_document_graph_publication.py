"""SQLite durable document-graph publication contracts."""

from __future__ import annotations

import sqlite3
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

from contextunity.brain.core.config import GraphEnrichmentConfig
from contextunity.brain.core.exceptions import BrainStorageError
from contextunity.brain.graph_enrichment import (
    DerivedDocumentGraphBatch,
    GraphEnrichmentLease,
    GraphEnrichmentLeaseLost,
    GraphEnrichmentRequest,
    GraphEnrichmentTransition,
    ImmutableSourceRevisionSnapshot,
)
from contextunity.brain.graph_enrichment.extractor import extract_document_graph
from contextunity.brain.graph_enrichment.publication import DocumentGraphPublicationPort
from contextunity.brain.storage.sqlite.store import SqliteBrainStore


async def _publishing_graph(
    store: SqliteBrainStore,
) -> tuple[GraphEnrichmentLease, ImmutableSourceRevisionSnapshot, DerivedDocumentGraphBatch]:
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
        expected_revision_id=None,
        source=CellSourceRef(
            source_key="document-graph-source",
            source_uri="source://document-graph-source",
            kind="knowledge",
        ),
        scope_path="documents.private",
        visibility="user",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="document:1",
                search_text="locked source",
                title="source.txt",
                payload={"filename": "source.txt"},
            ),
        ),
    )
    source_record = await store.apply_cell_source_command(
        command=command, producer_source_type="manual"
    )
    source_snapshot = await store.read_immutable_source_revision(
        tenant_id="tenant-a",
        source_id=source_record.source_id,
        source_revision_id=source_record.revision_id,
    )
    batch = extract_document_graph(
        snapshot=source_snapshot, config=GraphEnrichmentConfig(enabled=True)
    )
    job = await store.enqueue_graph_enrichment(
        request=GraphEnrichmentRequest(
            tenant_id=source_snapshot.tenant_id,
            source_id=source_snapshot.source_id,
            source_revision_id=source_snapshot.source_revision_id,
            operation_id=uuid4(),
            snapshot_digest=source_snapshot.snapshot_digest(),
        ),
        retry_limit=0,
    )
    [claim] = await store.claim_graph_enrichment_jobs(
        tenant_id=source_snapshot.tenant_id,
        limit=1,
        claimant_id="brain-test",
        lease_ttl_seconds=60,
    )
    await store.transition_graph_enrichment_job(
        transition=GraphEnrichmentTransition(
            tenant_id=source_snapshot.tenant_id,
            job_id=job.job_id,
            expected_state="claimed",
            claimant_id=claim.lease.claimant_id,
            lease_epoch=claim.lease.lease_epoch,
            state="publishing",
        )
    )
    return (
        GraphEnrichmentLease(
            job_id=job.job_id,
            tenant_id=source_snapshot.tenant_id,
            source_id=source_snapshot.source_id,
            source_revision_id=source_snapshot.source_revision_id,
            state="publishing",
            lease_epoch=claim.lease.lease_epoch,
            claimant_id=claim.lease.claimant_id,
            expires_at=claim.lease.expires_at,
        ),
        source_snapshot,
        batch,
    )


def _count(connection: sqlite3.Connection, table: str) -> int:
    [row] = connection.execute(f"SELECT COUNT(*) AS count FROM {table}").fetchall()
    return int(row["count"])


@pytest.mark.asyncio
async def test_publication_port_rejects_mismatched_lease_without_durable_publication(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    lease, source_snapshot, batch = await _publishing_graph(store)
    publication = DocumentGraphPublicationPort(
        storage=store,
        cell_edges=None,
        config=GraphEnrichmentConfig(enabled=True),
    )

    for stale_lease in (
        lease.model_copy(update={"claimant_id": "stale-claimant"}),
        lease.model_copy(update={"lease_epoch": lease.lease_epoch + 1}),
    ):
        with pytest.raises(GraphEnrichmentLeaseLost):
            await publication.publish_fenced_in_transaction(
                snapshot=source_snapshot,
                batch=batch,
                lease=stale_lease,
            )

    connection = store.get_sqlite_connection()
    try:
        assert _count(connection, "graph_enrichment_batches") == 0
        assert _count(connection, "graph_enrichment_batch_cells") == 0
        assert _count(connection, "graph_enrichment_batch_edges") == 0
        assert _count(connection, "graph_enrichment_heads") == 0
        [job] = connection.execute(
            "SELECT state, claimant_id, lease_epoch FROM graph_enrichment_jobs WHERE job_id = ?",
            (str(lease.job_id),),
        ).fetchall()
    finally:
        connection.close()

    assert dict(job) == {
        "state": "publishing",
        "claimant_id": lease.claimant_id,
        "lease_epoch": lease.lease_epoch,
    }


@pytest.mark.asyncio
async def test_sqlite_zero_edge_publication_persists_batch_and_terminal_job(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    lease, source_snapshot, batch = await _publishing_graph(store)
    assert not batch.edges

    await DocumentGraphPublicationPort(
        storage=store, cell_edges=None, config=GraphEnrichmentConfig(enabled=True)
    ).publish_fenced_in_transaction(snapshot=source_snapshot, batch=batch, lease=lease)

    connection = store.get_sqlite_connection()
    try:
        assert _count(connection, "graph_enrichment_batches") == 1
        assert _count(connection, "graph_enrichment_batch_cells") == 1
        assert _count(connection, "graph_enrichment_batch_edges") == 0
        assert _count(connection, "graph_enrichment_heads") == 1
        assert _count(connection, "cells") == 2
        [job] = connection.execute(
            "SELECT state FROM graph_enrichment_jobs WHERE job_id = ?", (str(lease.job_id),)
        ).fetchall()
    finally:
        connection.close()

    assert job["state"] == "published"


@pytest.mark.asyncio
async def test_sqlite_mid_transaction_failure_rolls_back_all_publication_writes(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    lease, source_snapshot, batch = await _publishing_graph(store)
    connection = store.get_sqlite_connection()
    try:
        connection.execute(
            "CREATE TRIGGER reject_document_graph_batch "
            "BEFORE INSERT ON graph_enrichment_batches "
            "BEGIN SELECT RAISE(ABORT, 'interrupt publication'); END"
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(BrainStorageError, match="publication backend is unavailable"):
        await DocumentGraphPublicationPort(
            storage=store, cell_edges=None, config=GraphEnrichmentConfig(enabled=True)
        ).publish_fenced_in_transaction(snapshot=source_snapshot, batch=batch, lease=lease)

    connection = store.get_sqlite_connection()
    try:
        assert _count(connection, "graph_enrichment_batches") == 0
        assert _count(connection, "graph_enrichment_batch_cells") == 0
        assert _count(connection, "graph_enrichment_batch_edges") == 0
        assert _count(connection, "graph_enrichment_heads") == 0
        [job] = connection.execute(
            "SELECT state FROM graph_enrichment_jobs WHERE job_id = ?", (str(lease.job_id),)
        ).fetchall()
        [derived_cells] = connection.execute(
            "SELECT COUNT(*) AS count FROM cells WHERE source_type = 'document_graph'"
        ).fetchall()
    finally:
        connection.close()

    assert job["state"] == "publishing"
    assert derived_cells["count"] == 0
