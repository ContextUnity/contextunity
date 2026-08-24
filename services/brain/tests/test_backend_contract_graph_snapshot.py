"""Backend contract behavior tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
    VideoPresentation,
    VideoSourceRef,
)

from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import BrainConfig, GraphEnrichmentConfig
from contextunity.brain.graph_enrichment import GraphEnrichmentSnapshotRejected
from contextunity.brain.source_lifecycle import SourceLifecycleUseCase
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def _assert_graph_job_binds_to_reread_snapshot(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id, user_id="snapshot-graph-owner"),
        expected_revision_id=None,
        source=VideoSourceRef(video_id=f"video-{uuid4().hex}"),
        scope_path="graph.snapshot_digest",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="video", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="presentation",
                search_text="revision-bound video source",
                presentation=VideoPresentation(
                    video_id="video-proof",
                    video_name="Presentation title",
                    video_url="https://video.example/presentation",
                    timestamp="12:34",
                ),
            ),
        ),
    )
    reset_core_config()
    try:
        set_core_config(BrainConfig(graph_enrichment=GraphEnrichmentConfig(enabled=True)))
        accepted = await SourceLifecycleUseCase(store).ingest(
            command=command,
            producer_source_type="manual",
        )
    finally:
        reset_core_config()

    claims = await store.claim_graph_enrichment_jobs(
        tenant_id=tenant_id,
        limit=1,
        claimant_id="snapshot-digest-test",
        lease_ttl_seconds=60,
    )
    assert len(claims) == 1
    snapshot = await store.read_immutable_source_revision(
        tenant_id=tenant_id,
        source_id=accepted.source_id,
        source_revision_id=accepted.revision_id,
    )
    assert claims[0].job.ref.snapshot_digest == snapshot.snapshot_digest()
    [member] = snapshot.members
    assert (
        member.title,
        member.reference_label,
        member.reference_locator,
        member.reference_anchor,
    ) == (
        "Presentation title",
        "Presentation title",
        "https://video.example/presentation",
        "12:34",
    )


async def _assert_invalid_source_owner_rejects_graph_trigger(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    owner = "system:source"
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id, user_id=owner),
        expected_revision_id=None,
        source=KnowledgeSourceRef(source_key=f"invalid-graph-owner-{uuid4().hex}"),
        scope_path="graph.invalid_owner",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="record",
                search_text="invalid graph owner",
                presentation=KnowledgePresentation(filename="invalid-owner.txt"),
            ),
        ),
    )
    reset_core_config()
    try:
        set_core_config(BrainConfig(graph_enrichment=GraphEnrichmentConfig(enabled=True)))
        with pytest.raises(GraphEnrichmentSnapshotRejected, match="concrete source owner"):
            await SourceLifecycleUseCase(store).ingest(
                command=command,
                producer_source_type="manual",
            )
    finally:
        reset_core_config()

    assert (
        await store.query_cells(
            tenant_id=tenant_id,
            user_id=owner,
            scope_path="graph.invalid_owner",
        )
        == []
    )
    assert (
        await store.claim_graph_enrichment_jobs(
            tenant_id=tenant_id,
            limit=1,
            claimant_id="invalid-owner-test",
            lease_ttl_seconds=60,
        )
        == ()
    )


@pytest.mark.asyncio
async def test_sqlite_graph_job_binds_to_reread_snapshot(sqlite_store: SqliteBrainStore) -> None:
    await _assert_graph_job_binds_to_reread_snapshot(
        sqlite_store,
        tenant_id=f"sqlite-snapshot-digest-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_postgres_graph_job_binds_to_reread_snapshot(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_graph_job_binds_to_reread_snapshot(
        postgres_store,
        tenant_id=f"postgres-snapshot-digest-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_sqlite_invalid_source_owner_rejects_graph_trigger(
    sqlite_store: SqliteBrainStore,
) -> None:
    await _assert_invalid_source_owner_rejects_graph_trigger(
        sqlite_store,
        tenant_id=f"sqlite-invalid-graph-owner-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_postgres_invalid_source_owner_rejects_graph_trigger(
    postgres_store: PostgresBrainStore,
) -> None:
    await _assert_invalid_source_owner_rejects_graph_trigger(
        postgres_store,
        tenant_id=f"postgres-invalid-graph-owner-{uuid4().hex}",
    )
