"""Private document-graph publication authority tests."""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from services.brain.tests.document_graph_publication_support import (
    NoWriteStorage,
    RecordingStorage,
    graph_source_command,
    snapshot,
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
from contextunity.brain.graph_enrichment.publication import DocumentGraphPublicationPort
from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_disabled_publication_returns_disabled_without_storage_transaction() -> None:
    source_snapshot = snapshot(visibility="user", owner="user-a")
    node = DerivedDocumentGraphNode(
        source_local_node_key="r:" + sha256(b"document:1").hexdigest(),
        cell_id=uuid4(),
        cell_kind="document",
        content="locked source",
        content_hash=sha256(b"locked source").hexdigest(),
        scope_path=source_snapshot.scope_path,
        visibility="private",
        tenant_id=source_snapshot.tenant_id,
        source_id=source_snapshot.source_id,
        source_revision_id=source_snapshot.source_revision_id,
        record_key="document:1",
        manifest_cell_id=source_snapshot.members[0].manifest_cell_id,
    )
    batch_bytes = document_graph_batch_canonical_bytes(
        tenant_id=source_snapshot.tenant_id,
        source_id=source_snapshot.source_id,
        source_revision_id=source_snapshot.source_revision_id,
        snapshot_digest=source_snapshot.snapshot_digest(),
        nodes=(node,),
        edges=(),
    )
    batch = DerivedDocumentGraphBatch(
        tenant_id=source_snapshot.tenant_id,
        source_id=source_snapshot.source_id,
        source_revision_id=source_snapshot.source_revision_id,
        snapshot_digest=source_snapshot.snapshot_digest(),
        nodes=(node,),
        edges=(),
        batch_bytes=len(batch_bytes),
    )
    storage = NoWriteStorage()
    publication = DocumentGraphPublicationPort(
        storage=storage,
        cell_edges=None,
        config=GraphEnrichmentConfig(enabled=False),
    )
    lease = GraphEnrichmentLease(
        job_id=uuid4(),
        tenant_id=source_snapshot.tenant_id,
        source_id=source_snapshot.source_id,
        source_revision_id=source_snapshot.source_revision_id,
        state="publishing",
        lease_epoch=1,
        claimant_id="brain-test",
        expires_at=datetime(2026, 8, 13, tzinfo=UTC),
    )

    result = await publication.publish_fenced_in_transaction(
        snapshot=source_snapshot,
        batch=batch,
        lease=lease,
    )

    assert isinstance(result, GraphEnrichmentDisabled)
    assert storage.calls == 0


@pytest.mark.asyncio
async def test_publication_rejects_noncanonical_batch_without_storage_mutation() -> None:
    source_snapshot = snapshot(visibility="user", owner="user-a")
    config = GraphEnrichmentConfig(enabled=True)
    batch = extract_document_graph(snapshot=source_snapshot, config=config)
    storage = NoWriteStorage()
    publication = DocumentGraphPublicationPort(
        storage=storage,
        cell_edges=None,
        config=config,
    )
    lease = GraphEnrichmentLease(
        job_id=uuid4(),
        tenant_id=source_snapshot.tenant_id,
        source_id=source_snapshot.source_id,
        source_revision_id=source_snapshot.source_revision_id,
        state="publishing",
        lease_epoch=1,
        claimant_id="brain-test",
        expires_at=datetime(2026, 8, 13, tzinfo=UTC),
    )

    with pytest.raises(GraphEnrichmentBatchRejected):
        await publication.publish_fenced_in_transaction(
            snapshot=source_snapshot,
            batch=batch.model_copy(update={"snapshot_digest": "f" * 64}),
            lease=lease,
        )

    assert storage.calls == 0


@pytest.mark.asyncio
async def test_zero_edge_publication_skips_celledge_and_passes_no_prepared_command() -> None:
    source_snapshot = snapshot(visibility="user", owner="user-a")
    config = GraphEnrichmentConfig(enabled=True)
    batch = extract_document_graph(snapshot=source_snapshot, config=config)
    assert not batch.edges
    storage = RecordingStorage()
    publication = DocumentGraphPublicationPort(
        storage=storage,
        cell_edges=None,
        config=config,
    )
    lease = GraphEnrichmentLease(
        job_id=uuid4(),
        tenant_id=source_snapshot.tenant_id,
        source_id=source_snapshot.source_id,
        source_revision_id=source_snapshot.source_revision_id,
        state="publishing",
        lease_epoch=1,
        claimant_id="brain-test",
        expires_at=datetime(2026, 8, 13, tzinfo=UTC),
    )

    await publication.publish_fenced_in_transaction(
        snapshot=source_snapshot, batch=batch, lease=lease
    )

    assert storage.calls == 1
    assert storage.call is not None
    assert storage.call.prepared_edges is None


@pytest.mark.asyncio
async def test_sqlite_expired_matching_lease_cannot_renew_or_transition_without_writes(
    tmp_path: Path,
) -> None:
    """An exact claimant and epoch still lose every write at deterministic expiry."""
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    source = await store.apply_cell_source_command(
        command=graph_source_command(), producer_source_type="manual"
    )
    request = GraphEnrichmentRequest(
        tenant_id="tenant-a",
        source_id=source.source_id,
        source_revision_id=source.revision_id,
        operation_id=uuid4(),
        snapshot_digest="a" * 64,
    )
    await store.enqueue_graph_enrichment(request=request, retry_limit=1)
    [claim] = await store.claim_graph_enrichment_jobs(
        tenant_id="tenant-a", limit=1, claimant_id="graph-worker", lease_ttl_seconds=5
    )
    renewed = await store.renew_graph_enrichment_lease(lease=claim.lease, lease_ttl_seconds=5)
    assert renewed.claimant_id == claim.lease.claimant_id
    assert renewed.lease_epoch == claim.lease.lease_epoch

    with store.get_sqlite_connection() as connection:
        connection.execute(
            "UPDATE graph_enrichment_jobs SET lease_expires_at = ? "
            "WHERE tenant_id = ? AND job_id = ?",
            (
                datetime(1970, 1, 1, tzinfo=UTC).isoformat(),
                "tenant-a",
                str(renewed.job_id),
            ),
        )
        connection.commit()
        before = connection.execute(
            "SELECT state, claimant_id, lease_epoch, lease_expires_at, updated_at "
            "FROM graph_enrichment_jobs WHERE tenant_id = ? AND job_id = ?",
            ("tenant-a", str(renewed.job_id)),
        ).fetchone()
    assert before is not None

    with pytest.raises(GraphEnrichmentLeaseLost, match="renewal lost its fence"):
        await store.renew_graph_enrichment_lease(lease=renewed, lease_ttl_seconds=5)
    with pytest.raises(GraphEnrichmentLeaseLost, match="transition lost its lease fence"):
        await store.transition_graph_enrichment_job(
            transition=GraphEnrichmentTransition(
                tenant_id="tenant-a",
                job_id=renewed.job_id,
                expected_state="claimed",
                claimant_id=renewed.claimant_id,
                lease_epoch=renewed.lease_epoch,
                state="publishing",
            )
        )

    with store.get_sqlite_connection() as connection:
        after = connection.execute(
            "SELECT state, claimant_id, lease_epoch, lease_expires_at, updated_at "
            "FROM graph_enrichment_jobs WHERE tenant_id = ? AND job_id = ?",
            ("tenant-a", str(renewed.job_id)),
        ).fetchone()
    assert after is not None
    assert tuple(after) == tuple(before)
