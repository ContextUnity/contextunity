"""Repeatable SQLite latency characterization for Brain-owned source selection."""

from __future__ import annotations

import json
import math
import time
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.core.engram_audience import ProjectEngramAudience
from contextunity.core.engram_sources import GrantEngramSourceInput, SelectEngramSourcesRequest

from contextunity.brain.storage.sqlite import SqliteBrainStore

_SOURCE_COUNT = 32
_WARMUP_COUNT = 10
_SAMPLE_COUNT = 100


def _seed_source(
    store: SqliteBrainStore, *, source_id: UUID, revision_id: UUID, index: int
) -> None:
    """Create one current public Cell before the timed selection calls."""
    cell_id = uuid4()
    content = f"source fact {index}"
    content_hash = "sha256:" + sha256(content.encode()).hexdigest()
    with store.get_sqlite_connection() as db:
        db.execute(
            "INSERT INTO cell_sources (source_id, tenant_id, user_id, identity_hash, source_family, "
            "ingestion_kind, source_key, visibility, redaction_status, owner_source_type, state, "
            "revision_number, current_revision_id) VALUES (?, 'tenant-a', NULL, ?, 'ingestion', "
            "'knowledge', 'benchmark', 'tenant', 'not_redacted', 'manual', 'active', 1, ?)",
            (str(source_id), sha256(str(source_id).encode()).hexdigest(), str(revision_id)),
        )
        db.execute(
            "INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id, revision_number, operation_id, "
            "command_hash, operation_kind, normalization_profile_id, normalization_profile_version, "
            "producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, record_count) "
            "VALUES (?, ?, 'tenant-a', 1, ?, ?, 'ingest', 'benchmark', 'v1', 'manual', 'not_redacted', "
            "?, 'created', 'active', 1)",
            (str(revision_id), str(source_id), str(uuid4()), content_hash, content_hash),
        )
        db.execute(
            "INSERT INTO cells (id, tenant_id, user_id, cell_kind, source_type, source_id, source_revision_id, "
            "source_record_key, content, content_hash, visibility) VALUES (?, 'tenant-a', NULL, 'document', "
            "'manual', ?, ?, 'benchmark:0', ?, ?, 'tenant')",
            (str(cell_id), str(source_id), str(revision_id), content, content_hash),
        )
        db.execute(
            "INSERT INTO cell_source_revision_cells (tenant_id, source_id, revision_id, ordinal, record_key, "
            "cell_id, content_hash) VALUES ('tenant-a', ?, ?, 0, 'benchmark:0', ?, ?)",
            (str(source_id), str(revision_id), str(cell_id), content_hash),
        )


def _nearest_rank_ms(samples_ms: list[float], percentile: float) -> float:
    """Use one documented percentile definition across all benchmark runs."""
    return sorted(samples_ms)[math.ceil(percentile * len(samples_ms)) - 1]


async def _measure_selection(
    store: SqliteBrainStore,
    request: SelectEngramSourcesRequest,
    *,
    producer_project_id: str,
    expected_cells: int,
) -> dict[str, float | int]:
    """Measure the public store call after warmup, excluding fixture creation."""
    for _ in range(_WARMUP_COUNT):
        warmup = await store.select_engram_sources(
            request=request, producer_project_id=producer_project_id
        )
        assert len(warmup.cells) == expected_cells

    samples_ms: list[float] = []
    for _ in range(_SAMPLE_COUNT):
        started = time.perf_counter_ns()
        receipt = await store.select_engram_sources(
            request=request,
            producer_project_id=producer_project_id,
        )
        samples_ms.append((time.perf_counter_ns() - started) / 1_000_000)
        assert len(receipt.cells) == expected_cells

    return {
        "sources": expected_cells,
        "samples": len(samples_ms),
        "p50_ms": _nearest_rank_ms(samples_ms, 0.50),
        "p95_ms": _nearest_rank_ms(samples_ms, 0.95),
        "min_ms": min(samples_ms),
        "max_ms": max(samples_ms),
    }


@pytest.mark.asyncio
@pytest.mark.slow
@pytest.mark.parametrize("source_count", (0, _SOURCE_COUNT), ids=("empty", "full"))
async def test_select_engram_sources_sqlite_latency(tmp_path: Path, source_count: int) -> None:
    """Characterize empty and bounded full selection on the current Brain path."""
    store = SqliteBrainStore(str(tmp_path / "engram-selection.sqlite3"))
    for index in range(source_count):
        source_id, revision_id = uuid4(), uuid4()
        _seed_source(store, source_id=source_id, revision_id=revision_id, index=index)
        await store.grant_engram_source(
            command=GrantEngramSourceInput(
                tenant_id="tenant-a",
                audience_kind="project",
                audience_id="project-a",
                source_kind="cell_source",
                source_id=str(source_id),
                source_revision_id=str(revision_id),
                expected_revision=0,
            ),
            actor_user_id="benchmark-user",
            actor_project_id="project-a",
        )

    now = datetime.now(UTC)
    request = SelectEngramSourcesRequest(
        audience=ProjectEngramAudience(
            kind="project", tenant_id="tenant-a", project_id="project-a"
        ),
        accepted_at_start=now - timedelta(days=1),
        accepted_at_end=now + timedelta(days=1),
        max_source_refs=_SOURCE_COUNT,
    )
    result = await _measure_selection(
        store, request, producer_project_id="project-a", expected_cells=source_count
    )
    print(json.dumps({"operation": "select_engram_sources_sqlite", **result}))
