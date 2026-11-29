"""Backend contract behavior tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
)

from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import (
    BrainConfig,
    GraphEnrichmentConfig,
    SourceLifecycleConfig,
)
from contextunity.brain.source_lifecycle import SourceLifecycleUseCase
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.storage.sqlite import SqliteBrainStore


async def assert_exact_replay_survives_c0_limit_narrowing(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    source_key = f"replay-after-limit-{uuid4().hex}"
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id, user_id="snapshot-graph-owner"),
        expected_revision_id=None,
        source=CellSourceRef(
            source_key=source_key, source_uri=f"source://{source_key}", kind="knowledge"
        ),
        scope_path="replay.limit_change",
        visibility="tenant",
        normalization_profile=NormalizationProfile(
            profile_id="knowledge",
            profile_version="1.0.0",
        ),
        records=(
            CellSourceRecord(
                record_key="one",
                search_text="first replay record",
                title="replay.txt",
                payload={"filename": "replay.txt"},
            ),
            CellSourceRecord(
                record_key="two",
                search_text="second replay record",
                title="replay.txt",
                payload={"filename": "replay.txt"},
            ),
        ),
    )
    reset_core_config()
    try:
        set_core_config(BrainConfig(source_lifecycle=SourceLifecycleConfig(max_records=2)))
        accepted = await SourceLifecycleUseCase(store).ingest(
            command=command,
            producer_source_type="manual",
        )
        set_core_config(BrainConfig(source_lifecycle=SourceLifecycleConfig(max_records=1)))
        replay = await SourceLifecycleUseCase(store).ingest(
            command=command,
            producer_source_type="manual",
        )
    finally:
        reset_core_config()

    assert replay.replayed is True
    assert replay.revision_id == accepted.revision_id


async def assert_accepted_current_enqueues_before_a_following_replacement(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
) -> None:
    source_key = f"atomic-graph-{uuid4().hex}"
    source = CellSourceRef(
        source_key=source_key, source_uri=f"source://{source_key}", kind="knowledge"
    )
    first = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id, user_id="atomic-graph-owner"),
        expected_revision_id=None,
        source=source,
        scope_path="atomic.graph",
        visibility="tenant",
        normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
        records=(
            CellSourceRecord(
                record_key="one",
                search_text="first",
                title="first.txt",
                payload={"filename": "first.txt"},
            ),
        ),
    )
    reset_core_config()
    try:
        set_core_config(BrainConfig(graph_enrichment=GraphEnrichmentConfig(enabled=True)))
        accepted = await SourceLifecycleUseCase(store).ingest(
            command=first, producer_source_type="manual"
        )
        replacement = await store.apply_cell_source_command(
            command=first.model_copy(
                update={"operation_id": uuid4(), "expected_revision_id": accepted.revision_id}
            ),
            producer_source_type="manual",
        )
        replay = await SourceLifecycleUseCase(store).ingest(
            command=first,
            producer_source_type="manual",
        )
    finally:
        reset_core_config()

    claims = await store.claim_graph_enrichment_jobs(
        tenant_id=tenant_id,
        limit=1,
        claimant_id="atomic-enqueue-test",
        lease_ttl_seconds=60,
    )
    assert replacement.revision_id != accepted.revision_id
    assert replay.replayed is True
    assert replay.revision_id == accepted.revision_id
    assert len(claims) == 1
    assert claims[0].job.ref.source_revision_id == accepted.revision_id


@pytest.mark.asyncio
async def test_sqlite_accepted_current_enqueues_before_a_following_replacement(
    sqlite_store: SqliteBrainStore,
) -> None:
    await assert_accepted_current_enqueues_before_a_following_replacement(
        sqlite_store,
        tenant_id=f"sqlite-atomic-graph-{uuid4().hex}",
    )


@pytest.mark.asyncio
async def test_sqlite_exact_replay_survives_c0_limit_narrowing(
    sqlite_store: SqliteBrainStore,
) -> None:
    await assert_exact_replay_survives_c0_limit_narrowing(
        sqlite_store,
        tenant_id=f"sqlite-replay-limit-{uuid4().hex}",
    )
