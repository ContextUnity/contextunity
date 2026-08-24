"""Backend contract behavior tests."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_edges import UuidCellEdgeEvidenceRef
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    DeleteCellSourceCommand,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)

from contextunity.brain.storage.admin_factory import create_admin_ops
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def _assert_replaced_source_is_absent_from_all_currentness_consumers(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    """Exercise reader, lease completion, and CellEdge validation through storage."""
    subject = CellSourceSubject(tenant_id=tenant_id)
    source = KnowledgeSourceRef(source_key="wave2-currentness-consumer")
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    created = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="wave2.currentness",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="obsolete wave two currentness marker",
                    presentation=KnowledgePresentation(filename="wave2-currentness.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    [obsolete] = await store.query_cells(tenant_id=tenant_id, scope_path="wave2.currentness")
    target = await store.upsert_cell(
        tenant_id=tenant_id,
        cell_kind="fact",
        content="current standalone CellEdge endpoint",
        source_type="manual",
    )
    enqueued = await store.enqueue_embedding_job(
        tenant_id=tenant_id,
        cell_id=str(obsolete["id"]),
        content_hash=str(obsolete["content_hash"]),
        profile="default",
        max_pending=8,
    )
    [lease] = await store.claim_embedding_jobs(tenant_id=tenant_id, limit=1, lease_seconds=30)
    replaced = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=created.revision_id,
            source=source,
            scope_path="wave2.currentness",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="current wave two currentness marker",
                    presentation=KnowledgePresentation(filename="wave2-currentness.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    obsolete_id = UUID(str(obsolete["id"]))

    search = await store.hybrid_search(
        query_text="obsolete wave two currentness marker",
        query_vec=[0.0] * 8,
        tenant_id=tenant_id,
        current_only=False,
    )
    endpoints = await store.validate_cell_edge_endpoints(
        tenant_id=tenant_id,
        user_id=None,
        endpoint_pairs=((obsolete_id, UUID(str(target["id"]))),),
    )
    evidence = await store.validate_cell_edge_evidence(
        tenant_id=tenant_id,
        user_id=None,
        project_id=None,
        refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=obsolete_id),),
    )
    completion = await store.complete_embedding_job(
        tenant_id=tenant_id,
        job_id=str(enqueued["job_id"]),
        lease_id=str(lease["lease_id"]),
        vector=[0.1] * 8,
    )
    admin_ops = create_admin_ops(store)
    replacement_admin_cells = await admin_ops.get_cells(
        tenant_id=tenant_id,
        kind=None,
        limit=10,
    )
    replacement_status = await store.get_embedding_status(
        tenant_id=tenant_id,
        cell_id=str(obsolete["id"]),
        content_hash=None,
        profile="default",
    )
    replacement_admin_stats = await admin_ops.get_memory_layer_stats(tenant_id=tenant_id)
    replacement_global_admin_stats = await admin_ops.get_memory_layer_stats(tenant_id=None)
    [current] = await store.query_cells(tenant_id=tenant_id, scope_path="wave2.currentness")
    deletion_job = await store.enqueue_embedding_job(
        tenant_id=tenant_id,
        cell_id=str(current["id"]),
        content_hash=str(current["content_hash"]),
        profile="default",
        max_pending=8,
    )
    [deletion_lease] = await store.claim_embedding_jobs(
        tenant_id=tenant_id,
        limit=1,
        lease_seconds=30,
    )
    deleted = await store.delete_cell_source(
        command=DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=replaced.revision_id,
            source=source,
            scope_path="wave2.currentness",
        ),
        producer_source_type="manual",
    )
    current_id = UUID(str(current["id"]))
    deleted_search = await store.hybrid_search(
        query_text="current wave two currentness marker",
        query_vec=[0.0] * 8,
        tenant_id=tenant_id,
        current_only=False,
    )
    deleted_endpoints = await store.validate_cell_edge_endpoints(
        tenant_id=tenant_id,
        user_id=None,
        endpoint_pairs=((current_id, UUID(str(target["id"]))),),
    )
    deleted_evidence = await store.validate_cell_edge_evidence(
        tenant_id=tenant_id,
        user_id=None,
        project_id=None,
        refs=(UuidCellEdgeEvidenceRef(kind="brain_cell", id=current_id),),
    )
    deleted_completion = await store.complete_embedding_job(
        tenant_id=tenant_id,
        job_id=str(deletion_job["job_id"]),
        lease_id=str(deletion_lease["lease_id"]),
        vector=[0.1] * 8,
    )
    deleted_admin_cells = await admin_ops.get_cells(
        tenant_id=tenant_id,
        kind=None,
        limit=10,
    )
    deleted_status = await store.get_embedding_status(
        tenant_id=tenant_id,
        cell_id=str(current["id"]),
        content_hash=None,
        profile="default",
    )
    deleted_admin_stats = await admin_ops.get_memory_layer_stats(tenant_id=tenant_id)
    deleted_global_admin_stats = await admin_ops.get_memory_layer_stats(tenant_id=None)

    assert replaced.outcome == "replaced"
    assert search == []
    assert endpoints == (False,)
    assert not evidence
    assert completion == {"status": "skipped", "reason_code": "content_superseded"}
    assert str(obsolete["id"]) not in {str(cell["id"]) for cell in replacement_admin_cells}
    assert replacement_status["status"] == "missing"
    assert replacement_admin_stats["cells"] == {
        "count": 2,
        "by_source_type": {"manual": 2},
    }
    assert replacement_admin_stats["embedding_jobs"] == {
        "pending": 0,
        "processing": 0,
        "ready": 0,
        "failed": 0,
        "skipped": 0,
    }
    assert replacement_global_admin_stats == replacement_admin_stats
    assert deleted.outcome == "deleted"
    assert deleted_search == []
    assert deleted_endpoints == (False,)
    assert not deleted_evidence
    assert deleted_completion == {"status": "skipped", "reason_code": "content_superseded"}
    assert str(current["id"]) not in {str(cell["id"]) for cell in deleted_admin_cells}
    assert deleted_status["status"] == "missing"
    assert deleted_admin_stats["cells"] == {
        "count": 1,
        "by_source_type": {"manual": 1},
    }
    assert deleted_admin_stats["embedding_jobs"] == {
        "pending": 0,
        "processing": 0,
        "ready": 0,
        "failed": 0,
        "skipped": 0,
    }
    assert deleted_global_admin_stats == deleted_admin_stats


@pytest.mark.asyncio
async def test_sqlite_replaced_source_is_absent_from_all_currentness_consumers(
    sqlite_store: SqliteBrainStore,
) -> None:
    await _assert_replaced_source_is_absent_from_all_currentness_consumers(
        sqlite_store,
        tenant_id=f"sqlite-wave2-currentness-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_postgres_replaced_source_is_absent_from_all_currentness_consumers(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_replaced_source_is_absent_from_all_currentness_consumers(
        postgres_store,
        tenant_id=f"postgres-wave2-currentness-{uuid4().hex}",
    )
