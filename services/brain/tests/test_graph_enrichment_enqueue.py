"""Focused source-owner and replay-integrity graph enqueue proofs."""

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

from contextunity.brain.core.config import (
    BrainConfig,
    GraphEnrichmentConfig,
    reset_core_config,
    set_core_config,
)
from contextunity.brain.graph_enrichment import (
    GraphEnrichmentRequest,
    GraphEnrichmentSemanticConflict,
    GraphEnrichmentSnapshotRejected,
    graph_source_owner_eligibility,
    has_concrete_graph_tenant,
)
from contextunity.brain.source_lifecycle import SourceLifecycleUseCase
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _command(*, tenant_id: str, user_id: str | None) -> CellSourceCommand:
    return CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id, user_id=user_id),
        expected_revision_id=None,
        source=CellSourceRef(
            source_key="graph-source",
            source_uri="source://graph-source",
            kind="knowledge",
        ),
        scope_path="documents.graph",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="record-1",
                search_text="graph source remains ingestible",
                title="graph-source.txt",
                payload={"filename": "graph-source.txt"},
            ),
        ),
    )


@pytest.mark.parametrize(
    ("owner", "expected"),
    (
        (None, "ownerless"),
        ("graph-owner", "eligible"),
        ("", "invalid"),
        (" ", "invalid"),
        ("*", "invalid"),
        ("system", "invalid"),
        ("project", "invalid"),
        ("system:worker", "invalid"),
        ("project:worker", "invalid"),
    ),
)
def test_graph_source_owner_eligibility_distinguishes_ownerless_from_invalid(
    owner: str | None, expected: str
) -> None:
    assert graph_source_owner_eligibility(owner) == expected


@pytest.mark.parametrize(
    "tenant_id", (" ", "*", "system", "project", "system:worker", "project:worker")
)
def test_graph_tenant_eligibility_rejects_synthetic_or_ambiguous_identity(tenant_id: str) -> None:
    assert not has_concrete_graph_tenant(tenant_id)


@pytest.mark.asyncio
async def test_ownerless_source_commits_without_graph_job(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    command = _command(tenant_id="tenant-ownerless", user_id=None)
    reset_core_config()
    try:
        set_core_config(BrainConfig(graph_enrichment=GraphEnrichmentConfig(enabled=True)))
        result = await SourceLifecycleUseCase(store).ingest(
            command=command,
            producer_source_type="manual",
        )
    finally:
        reset_core_config()

    assert result.state == "active"
    connection = store.get_sqlite_connection()
    try:
        [row] = connection.execute(
            "SELECT COUNT(*) AS job_count FROM graph_enrichment_jobs WHERE tenant_id = ?",
            ("tenant-ownerless",),
        ).fetchall()
    finally:
        connection.close()
    assert row["job_count"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "owner", (" ", "*", "system", "project", "system:worker", "project:worker")
)
async def test_sqlite_rejects_invalid_source_graph_owner(tmp_path: Path, owner: str) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    command = _command(tenant_id="tenant-invalid-owner", user_id=owner)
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
            tenant_id="tenant-invalid-owner", user_id=owner, scope_path="documents.graph"
        )
        == []
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tenant_id", (" ", "*", "system", "project", "system:worker", "project:worker")
)
async def test_sqlite_rejects_nonconcrete_tenant_before_enqueue_or_reaper(
    tmp_path: Path, tenant_id: str
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    request = GraphEnrichmentRequest(
        tenant_id=tenant_id,
        source_id=uuid4(),
        source_revision_id=uuid4(),
        operation_id=uuid4(),
        snapshot_digest="a" * 64,
    )

    with pytest.raises(GraphEnrichmentSemanticConflict, match="tenant is not concrete"):
        await store.enqueue_graph_enrichment(request=request, retry_limit=0)
    connection = store.get_sqlite_connection()
    try:
        connection.execute("BEGIN")
        with pytest.raises(GraphEnrichmentSemanticConflict, match="tenant is not concrete"):
            await store.enqueue_graph_enrichment_in_transaction(
                transaction=connection,
                request=request,
                retry_limit=0,
            )
    finally:
        connection.rollback()
        connection.close()
    with pytest.raises(GraphEnrichmentSemanticConflict, match="tenant is not concrete"):
        await store.claim_graph_enrichment_jobs(
            tenant_id=tenant_id,
            limit=1,
            claimant_id="tenant-boundary-test",
            lease_ttl_seconds=60,
        )


@pytest.mark.asyncio
async def test_sqlite_enqueue_rejects_corrupt_semantic_identity_replay(tmp_path: Path) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"))
    command = _command(tenant_id="tenant-graph", user_id="graph-owner")
    source = await store.apply_cell_source_command(command=command, producer_source_type="manual")
    request = GraphEnrichmentRequest(
        tenant_id="tenant-graph",
        source_id=source.source_id,
        source_revision_id=source.revision_id,
        operation_id=uuid4(),
        snapshot_digest="a" * 64,
    )
    await store.enqueue_graph_enrichment(request=request, retry_limit=0)
    connection = store.get_sqlite_connection()
    try:
        connection.execute(
            "UPDATE graph_enrichment_jobs SET semantic_digest = ? WHERE tenant_id = ?",
            ("f" * 64, request.tenant_id),
        )
        connection.commit()
    finally:
        connection.close()

    replays = (request, request.model_copy(update={"operation_id": uuid4()}))
    for replay in replays:
        with pytest.raises(GraphEnrichmentSemanticConflict, match="divergent semantic identity"):
            await store.enqueue_graph_enrichment(request=replay, retry_limit=0)

    connection = store.get_sqlite_connection()
    try:
        connection.execute("BEGIN")
        for replay in replays:
            with pytest.raises(
                GraphEnrichmentSemanticConflict, match="divergent semantic identity"
            ):
                await store.enqueue_graph_enrichment_in_transaction(
                    transaction=connection,
                    request=replay,
                    retry_limit=0,
                )
    finally:
        connection.rollback()
        connection.close()
