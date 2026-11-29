"""Contract tests proving format-agnostic CellSourceRecord lifecycle in Brain."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    NormalizationProfile,
    cell_source_command_hash,
)

from contextunity.brain.storage.sqlite import SqliteBrainStore


@pytest.mark.asyncio
async def test_source_lifecycle_open_records_and_custom_normalization_profile(
    sqlite_store: SqliteBrainStore,
) -> None:
    tenant_id = "tenant-open-proof"
    source = CellSourceRef(
        kind="custom_format",
        source_uri="urn:custom:proof:123",
        source_key="custom-proof-key",
        payload={"origin": "harvester", "extra_meta": 42},
    )
    profile = NormalizationProfile(
        profile_id="unlisted-community-pipeline",
        profile_version="3.2.1",
    )
    record = CellSourceRecord(
        record_key="record-001",
        search_text="Open format record content for universal retrieval",
        title="Universal Document Title",
        url="https://docs.example.org/guide",
        locator="section/intro",
        anchor="overview-anchor",
        page_start=12,
        page_end=14,
        raw_content_hash="sha256:fedcba0987654321",
        payload={"custom_score": 0.95, "flags": ["verified"]},
    )
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id),
        expected_revision_id=None,
        source=source,
        scope_path="open.proof",
        visibility="tenant",
        normalization_profile=profile,
        records=(record,),
    )

    result = await sqlite_store.apply_cell_source_command(
        command=command,
        producer_source_type="manual",
    )

    assert result.outcome == "created"
    assert result.record_count == 1

    # Verify audit provenance in cell_source_revisions: profile_id and profile_version recorded
    with sqlite_store.get_sqlite_connection() as connection:
        rev_row = connection.execute(
            "SELECT normalization_profile_id, normalization_profile_version "
            "FROM cell_source_revisions WHERE tenant_id = ? AND revision_id = ?",
            (tenant_id, str(result.revision_id)),
        ).fetchone()
        assert rev_row is not None
        assert rev_row[0] == "unlisted-community-pipeline"
        assert rev_row[1] == "3.2.1"

        # Verify cell_sources record preserves open kind directly without closed enum restriction
        source_row = connection.execute(
            "SELECT source_family, ingestion_kind, source_key "
            "FROM cell_sources WHERE tenant_id = ? AND source_id = ?",
            (tenant_id, str(result.source_id)),
        ).fetchone()
        assert source_row is not None
        assert source_row[0] == "ingestion"
        assert source_row[1] == "custom_format"

        # Verify BrainCell projection: format-agnostic metadata preserved in struct_data
        cell_row = connection.execute(
            "SELECT cell_kind, source_type, source_id, source_record_key, content, struct_data "
            "FROM cells WHERE tenant_id = ? AND source_record_key = ?",
            (tenant_id, "record-001"),
        ).fetchone()
        assert cell_row is not None
        assert cell_row[1] == "manual"  # producer_source_type preserved
        assert cell_row[3] == "record-001"
        assert cell_row[4] == "Open format record content for universal retrieval"

        struct_data = json.loads(cell_row[5])
        assert struct_data["kind"] == "custom_format"
        assert struct_data["title"] == "Universal Document Title"
        assert struct_data["url"] == "https://docs.example.org/guide"
        assert struct_data["locator"] == "section/intro"
        assert struct_data["anchor"] == "overview-anchor"
        assert struct_data["page_start"] == 12
        assert struct_data["page_end"] == 14
        assert struct_data["raw_content_hash"] == "sha256:fedcba0987654321"
        assert struct_data["payload"] == {"custom_score": 0.95, "flags": ["verified"]}


@pytest.mark.asyncio
async def test_source_lifecycle_embedding_jobs_enqueued_when_enabled(
    sqlite_store: SqliteBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config.main import get_core_config

    cfg = get_core_config()
    monkeypatch.setattr(cfg.embedding_enrichment, "enabled", True)

    tenant_id = "tenant-embed-enqueue-proof"
    source = CellSourceRef(
        kind="book",
        source_uri="urn:book:proof:456",
        source_key="proof-book-key",
    )
    records = (
        CellSourceRecord(
            record_key="ch-1",
            search_text="Chapter 1 content for embedding queue proof",
            title="Chapter 1",
            page_start=1,
            page_end=5,
        ),
        CellSourceRecord(
            record_key="ch-2",
            search_text="Chapter 2 content for embedding queue proof",
            title="Chapter 2",
            page_start=6,
            page_end=10,
        ),
    )
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id),
        expected_revision_id=None,
        source=source,
        scope_path="book.embed.proof",
        visibility="tenant",
        normalization_profile=NormalizationProfile(
            profile_id="book",
            profile_version="1.0.0",
        ),
        records=records,
    )

    result = await sqlite_store.apply_cell_source_command(
        command=command,
        producer_source_type="manual",
    )

    assert result.outcome == "created"
    assert result.record_count == 2
    assert result.embedding_jobs_queued == 2

    with sqlite_store.get_sqlite_connection() as connection:
        rev_row = connection.execute(
            "SELECT embedding_jobs_queued FROM cell_source_revisions "
            "WHERE tenant_id = ? AND revision_id = ?",
            (tenant_id, str(result.revision_id)),
        ).fetchone()
        assert rev_row is not None
        assert rev_row[0] == 2

        job_rows = connection.execute(
            "SELECT cell_id, content_hash, profile, status, attempt "
            "FROM cell_embedding_jobs WHERE tenant_id = ?",
            (tenant_id,),
        ).fetchall()
        assert len(job_rows) == 2
        for job in job_rows:
            assert job["status"] == "pending"
            assert job["attempt"] == 0
            assert job["profile"] == cfg.embeddings.space_id

    # Test replay preserves embedding_jobs_queued count
    replay = await sqlite_store.get_cell_source_replay(
        tenant_id=tenant_id,
        user_id=command.subject.user_id,
        operation_id=str(command.operation_id),
        command_hash=cell_source_command_hash(command),
        producer_source_type="manual",
    )
    assert replay is not None
    assert replay.replayed is True
    assert replay.embedding_jobs_queued == 2
    assert replay.record_count == 2


@pytest.mark.asyncio
async def test_source_lifecycle_embedding_jobs_not_enqueued_when_disabled(
    sqlite_store: SqliteBrainStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config.main import get_core_config

    cfg = get_core_config()
    monkeypatch.setattr(cfg.embedding_enrichment, "enabled", False)

    tenant_id = "tenant-embed-disabled-proof"
    source = CellSourceRef(
        kind="article",
        source_uri="urn:article:123",
        source_key="article-key",
    )
    command = CellSourceCommand(
        operation_id=uuid4(),
        subject=CellSourceSubject(tenant_id=tenant_id),
        expected_revision_id=None,
        source=source,
        scope_path="article.proof",
        visibility="tenant",
        normalization_profile=NormalizationProfile(
            profile_id="article-norm",
            profile_version="1.0.0",
        ),
        records=(
            CellSourceRecord(
                record_key="rec-1",
                search_text="No embedding jobs expected here",
            ),
        ),
    )

    result = await sqlite_store.apply_cell_source_command(
        command=command,
        producer_source_type="manual",
    )

    assert result.outcome == "created"
    assert result.record_count == 1
    assert result.embedding_jobs_queued == 0

    with sqlite_store.get_sqlite_connection() as connection:
        job_count = connection.execute(
            "SELECT COUNT(*) FROM cell_embedding_jobs WHERE tenant_id = ?",
            (tenant_id,),
        ).fetchone()[0]
        assert job_count == 0
