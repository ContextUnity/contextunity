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
)

from contextunity.brain.graph_enrichment import (
    GraphEnrichmentRequest,
    GraphEnrichmentSemanticConflict,
)
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def _assert_nonconcrete_tenant_rejects_graph_boundaries(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> None:
    request = GraphEnrichmentRequest(
        tenant_id=tenant_id,
        source_id=uuid4(),
        source_revision_id=uuid4(),
        operation_id=uuid4(),
        snapshot_digest="a" * 64,
    )

    with pytest.raises(GraphEnrichmentSemanticConflict, match="tenant is not concrete"):
        await store.enqueue_graph_enrichment(request=request, retry_limit=0)
    if isinstance(store, SqliteBrainStore):
        connection = store._get_connection()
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
    else:
        async with await store.tenant_connection("tenant-transaction-boundary") as connection:
            with pytest.raises(GraphEnrichmentSemanticConflict, match="tenant is not concrete"):
                await store.enqueue_graph_enrichment_in_transaction(
                    transaction=connection,
                    request=request,
                    retry_limit=0,
                )
    with pytest.raises(GraphEnrichmentSemanticConflict, match="tenant is not concrete"):
        await store.claim_graph_enrichment_jobs(
            tenant_id=tenant_id,
            limit=1,
            claimant_id="tenant-boundary-test",
            lease_ttl_seconds=60,
        )


async def _graph_replay_request(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
) -> GraphEnrichmentRequest:
    source = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id, user_id="graph-owner"),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key=f"graph-replay-{uuid4().hex}"),
            scope_path="graph.replay",
            visibility="tenant",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="record",
                    search_text="semantic replay source",
                    presentation=KnowledgePresentation(filename="semantic-replay.txt"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    return GraphEnrichmentRequest(
        tenant_id=tenant_id,
        source_id=source.source_id,
        source_revision_id=source.revision_id,
        operation_id=uuid4(),
        snapshot_digest="a" * 64,
    )


async def _assert_corrupt_replay_rejects_before_comparison(
    store: SqliteBrainStore | PostgresBrainStore,
    *,
    tenant_id: str,
    transactional: bool,
) -> None:
    request = await _graph_replay_request(store, tenant_id=tenant_id)
    await store.enqueue_graph_enrichment(request=request, retry_limit=0)
    if isinstance(store, SqliteBrainStore):
        connection = store._get_connection()
        try:
            connection.execute(
                "UPDATE graph_enrichment_jobs SET semantic_digest = ? WHERE tenant_id = ?",
                ("f" * 64, tenant_id),
            )
            connection.commit()
        finally:
            connection.close()
    else:
        async with await store.tenant_connection(tenant_id) as connection:
            await connection.execute(
                "UPDATE graph_enrichment_jobs SET semantic_digest = %s WHERE tenant_id = %s",
                ("f" * 64, tenant_id),
            )

    replays = (request, request.model_copy(update={"operation_id": uuid4()}))
    if not transactional:
        for replay in replays:
            with pytest.raises(
                GraphEnrichmentSemanticConflict, match="divergent semantic identity"
            ):
                await store.enqueue_graph_enrichment(request=replay, retry_limit=0)
        return
    if isinstance(store, SqliteBrainStore):
        connection = store._get_connection()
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
        return
    async with await store.tenant_connection(tenant_id) as connection:
        for replay in replays:
            with pytest.raises(
                GraphEnrichmentSemanticConflict, match="divergent semantic identity"
            ):
                await store.enqueue_graph_enrichment_in_transaction(
                    transaction=connection,
                    request=replay,
                    retry_limit=0,
                )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tenant_id", (" ", "*", "system", "project", "system:worker", "project:worker")
)
async def test_sqlite_nonconcrete_tenant_rejects_graph_boundaries(
    sqlite_store: SqliteBrainStore,
    tenant_id: str,
) -> None:
    await _assert_nonconcrete_tenant_rejects_graph_boundaries(
        sqlite_store,
        tenant_id=tenant_id,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tenant_id", (" ", "*", "system", "project", "system:worker", "project:worker")
)
async def test_postgres_nonconcrete_tenant_rejects_graph_boundaries(
    postgres_store: PostgresBrainStore,
    tenant_id: str,
) -> None:
    await _assert_nonconcrete_tenant_rejects_graph_boundaries(
        postgres_store,
        tenant_id=tenant_id,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("transactional", (False, True))
async def test_sqlite_corrupt_semantic_replay_rejects_before_comparison(
    sqlite_store: SqliteBrainStore,
    transactional: bool,
) -> None:
    await _assert_corrupt_replay_rejects_before_comparison(
        sqlite_store,
        tenant_id=f"sqlite-corrupt-replay-{uuid4().hex}",
        transactional=transactional,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("transactional", (False, True))
async def test_postgres_corrupt_semantic_replay_rejects_before_comparison(
    postgres_store: PostgresBrainStore,
    transactional: bool,
) -> None:
    await _assert_corrupt_replay_rejects_before_comparison(
        postgres_store,
        tenant_id=f"postgres-corrupt-replay-{uuid4().hex}",
        transactional=transactional,
    )
