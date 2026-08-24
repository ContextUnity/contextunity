"""Private document-graph publication authority tests."""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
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

from contextunity.brain.core.config import GraphEnrichmentConfig
from contextunity.brain.graph_enrichment import (
    DerivedDocumentGraphBatch,
    DerivedDocumentGraphNode,
    GraphEnrichmentBatchRejected,
    GraphEnrichmentDisabled,
    GraphEnrichmentLease,
    GraphEnrichmentLeaseLost,
    GraphEnrichmentRequest,
    GraphEnrichmentTransition,
)
from contextunity.brain.graph_enrichment._models import document_graph_batch_canonical_bytes
from contextunity.brain.graph_enrichment.extractor import extract_document_graph
from contextunity.brain.graph_enrichment.publication import (
    DocumentGraphCellEdgeAuthorityResolver,
    DocumentGraphPublicationPort,
)
from contextunity.brain.storage.sqlite.connection import (
    _ClosingSqliteConnection,  # pyright: ignore[reportPrivateUsage]
)
from contextunity.brain.storage.sqlite.store import SqliteBrainStore
from unit.document_graph_publication_support import _NoWriteStorage, _RecordingStorage, _snapshot


@pytest.mark.asyncio
async def test_disabled_publication_returns_disabled_without_storage_transaction() -> None:
    snapshot = _snapshot(visibility="user", owner="user-a")
    node = DerivedDocumentGraphNode(
        source_local_node_key="r:" + sha256(b"document:1").hexdigest(),
        cell_id=uuid4(),
        cell_kind="document",
        content="locked source",
        content_hash=sha256(b"locked source").hexdigest(),
        scope_path=snapshot.scope_path,
        visibility="private",
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        record_key="document:1",
        manifest_cell_id=snapshot.members[0].manifest_cell_id,
    )
    batch_bytes = document_graph_batch_canonical_bytes(
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        snapshot_digest=snapshot.snapshot_digest(),
        nodes=(node,),
        edges=(),
    )
    batch = DerivedDocumentGraphBatch(
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        snapshot_digest=snapshot.snapshot_digest(),
        nodes=(node,),
        edges=(),
        batch_bytes=len(batch_bytes),
    )
    storage = _NoWriteStorage()
    publication = DocumentGraphPublicationPort(
        storage=storage,
        cell_edges=None,
        config=GraphEnrichmentConfig(enabled=False),
    )
    lease = GraphEnrichmentLease(
        job_id=uuid4(),
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        state="publishing",
        lease_epoch=1,
        claimant_id="brain-test",
        expires_at=datetime(2026, 8, 13, tzinfo=UTC),
    )

    result = await publication.publish_fenced_in_transaction(
        snapshot=snapshot,
        batch=batch,
        lease=lease,
    )

    assert isinstance(result, GraphEnrichmentDisabled)
    assert storage.calls == 0


@pytest.mark.asyncio
async def test_publication_rejects_noncanonical_batch_without_storage_mutation() -> None:
    snapshot = _snapshot(visibility="user", owner="user-a")
    config = GraphEnrichmentConfig(enabled=True)
    batch = extract_document_graph(snapshot=snapshot, config=config)
    storage = _NoWriteStorage()
    publication = DocumentGraphPublicationPort(
        storage=storage,
        cell_edges=None,
        config=config,
    )
    lease = GraphEnrichmentLease(
        job_id=uuid4(),
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        state="publishing",
        lease_epoch=1,
        claimant_id="brain-test",
        expires_at=datetime(2026, 8, 13, tzinfo=UTC),
    )

    with pytest.raises(GraphEnrichmentBatchRejected):
        await publication.publish_fenced_in_transaction(
            snapshot=snapshot,
            batch=batch.model_copy(update={"snapshot_digest": "f" * 64}),
            lease=lease,
        )

    assert storage.calls == 0


@pytest.mark.asyncio
async def test_sqlite_publication_rejects_mismatched_lease_before_connection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    snapshot = _snapshot(visibility="user", owner="user-a")
    config = GraphEnrichmentConfig(enabled=True)
    batch = extract_document_graph(snapshot=snapshot, config=config)
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    monkeypatch.setattr(
        store,
        "_get_connection",
        lambda: (_ for _ in ()).throw(AssertionError("must not open connection")),
    )
    lease = GraphEnrichmentLease(
        job_id=uuid4(),
        tenant_id=snapshot.tenant_id,
        source_id=uuid4(),
        source_revision_id=snapshot.source_revision_id,
        state="publishing",
        lease_epoch=1,
        claimant_id="brain-test",
        expires_at=datetime(2026, 8, 13, tzinfo=UTC),
    )

    with pytest.raises(GraphEnrichmentLeaseLost):
        await store.publish_fenced_in_transaction(
            snapshot=snapshot,
            batch=batch,
            lease=lease,
            authority=DocumentGraphCellEdgeAuthorityResolver.resolve(snapshot=snapshot),
            prepared_edges=None,
        )


@pytest.mark.asyncio
async def test_sqlite_tenant_connection_preserves_primary_failure_when_close_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = SqliteBrainStore(db_path=":memory:")

    class BrokenCloseConnection:
        def close(self) -> None:
            raise RuntimeError("close failed")

    monkeypatch.setattr(store, "_get_connection", lambda: BrokenCloseConnection())

    with pytest.raises(ValueError, match="primary failure") as error:
        async with await store.tenant_connection("tenant-a"):
            raise ValueError("primary failure")

    assert isinstance(error.value.__cause__, RuntimeError)


def test_closing_sqlite_connection_preserves_body_failure_when_close_fails() -> None:
    class BrokenCloseConnection(_ClosingSqliteConnection):
        def close(self) -> None:
            raise RuntimeError("close failed")

    connection = BrokenCloseConnection(":memory:")
    with pytest.raises(ValueError, match="primary failure") as error:
        with connection:
            raise ValueError("primary failure")

    assert isinstance(error.value.__cause__, RuntimeError)


@pytest.mark.asyncio
async def test_zero_edge_publication_skips_celledge_and_passes_no_prepared_command() -> None:
    snapshot = _snapshot(visibility="user", owner="user-a")
    config = GraphEnrichmentConfig(enabled=True)
    batch = extract_document_graph(snapshot=snapshot, config=config)
    assert not batch.edges
    storage = _RecordingStorage()
    publication = DocumentGraphPublicationPort(
        storage=storage,
        cell_edges=None,
        config=config,
    )
    lease = GraphEnrichmentLease(
        job_id=uuid4(),
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        state="publishing",
        lease_epoch=1,
        claimant_id="brain-test",
        expires_at=datetime(2026, 8, 13, tzinfo=UTC),
    )

    await publication.publish_fenced_in_transaction(snapshot=snapshot, batch=batch, lease=lease)

    assert storage.calls == 1
    assert storage.kwargs is not None
    assert storage.kwargs["prepared_edges"] is None


@pytest.mark.asyncio
async def test_sqlite_zero_edge_publication_atomically_persists_cells_batch_mapping_head_and_job(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
        expected_revision_id=None,
        source=KnowledgeSourceRef(source_key="document-graph-source"),
        scope_path="documents.private",
        visibility="user",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="document:1",
                search_text="locked source",
                presentation=KnowledgePresentation(filename="source.txt"),
            ),
        ),
    )
    source = await store.apply_cell_source_command(command=command, producer_source_type="manual")
    snapshot = await store.read_immutable_source_revision(
        tenant_id="tenant-a",
        source_id=source.source_id,
        source_revision_id=source.revision_id,
    )
    config = GraphEnrichmentConfig(enabled=True)
    batch = extract_document_graph(snapshot=snapshot, config=config)
    assert not batch.edges
    job = await store.enqueue_graph_enrichment(
        request=GraphEnrichmentRequest(
            tenant_id=snapshot.tenant_id,
            source_id=snapshot.source_id,
            source_revision_id=snapshot.source_revision_id,
            operation_id=uuid4(),
            snapshot_digest=snapshot.snapshot_digest(),
        ),
        retry_limit=0,
    )
    [claim] = await store.claim_graph_enrichment_jobs(
        tenant_id=snapshot.tenant_id,
        limit=1,
        claimant_id="brain-test",
        lease_ttl_seconds=60,
    )
    await store.transition_graph_enrichment_job(
        transition=GraphEnrichmentTransition(
            tenant_id=snapshot.tenant_id,
            job_id=job.job_id,
            expected_state="claimed",
            claimant_id=claim.lease.claimant_id,
            lease_epoch=claim.lease.lease_epoch,
            state="publishing",
        )
    )
    lease = GraphEnrichmentLease(
        job_id=job.job_id,
        tenant_id=snapshot.tenant_id,
        source_id=snapshot.source_id,
        source_revision_id=snapshot.source_revision_id,
        state="publishing",
        lease_epoch=claim.lease.lease_epoch,
        claimant_id=claim.lease.claimant_id,
        expires_at=claim.lease.expires_at,
    )

    await DocumentGraphPublicationPort(
        storage=store,
        cell_edges=None,
        config=config,
    ).publish_fenced_in_transaction(snapshot=snapshot, batch=batch, lease=lease)

    connection = store._get_connection()
    try:
        [row] = connection.execute(
            "SELECT batch_id FROM graph_enrichment_heads WHERE tenant_id = ? AND source_id = ?",
            (snapshot.tenant_id, str(snapshot.source_id)),
        ).fetchall()
        batch_id = row["batch_id"]
        [batch_cells] = connection.execute(
            "SELECT COUNT(*) AS count FROM graph_enrichment_batch_cells WHERE batch_id = ?",
            (batch_id,),
        ).fetchall()
        [batches] = connection.execute(
            "SELECT COUNT(*) AS count FROM graph_enrichment_batches WHERE batch_id = ?",
            (batch_id,),
        ).fetchall()
        [batch_edges] = connection.execute(
            "SELECT COUNT(*) AS count FROM graph_enrichment_batch_edges WHERE batch_id = ?",
            (batch_id,),
        ).fetchall()
        [derived_cells] = connection.execute(
            "SELECT COUNT(*) AS count FROM cells WHERE tenant_id = ? AND source_type = 'document_graph'",
            (snapshot.tenant_id,),
        ).fetchall()
        [published_job] = connection.execute(
            "SELECT state FROM graph_enrichment_jobs WHERE job_id = ?",
            (str(job.job_id),),
        ).fetchall()
    finally:
        connection.close()

    assert batch_cells["count"] == 1
    assert batches["count"] == 1
    assert batch_edges["count"] == 0
    assert derived_cells["count"] == 1
    assert published_job["state"] == "published"
