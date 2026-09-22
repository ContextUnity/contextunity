"""Post-fetch performance proof for disposable Engram View reads."""

from __future__ import annotations

import sqlite3
import time
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.engrams import EngramCommand, EngramKind, EngramRecord
from contextunity.core.tokens import ProjectBound, TokenBuilder

from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.view import EngramViewPolicySettings, generate_engram_view
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _subject() -> EngramVerifiedSubject:
    project = ProjectBound("project-a")
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=("brain:write",),
        ttl_s=60,
        project_binding=project,
        allowed_tenants=("tenant-a",),
        user_id="user-a",
        agent_id="engram-view-benchmark",
    )
    context = VerifiedAuthContext.from_token(
        token, "benchmark-token", project_binding=project, active_tenant="tenant-a"
    )
    return EngramVerifiedSubject.from_auth_context(context, tenant_id="tenant-a")


def _source_managed_cell(store: SqliteBrainStore) -> str:
    source_id = str(uuid4())
    revision_id = str(uuid4())
    cell_id = str(uuid4())
    content = "benchmark source cell"
    content_hash = "sha256:" + sha256(content.encode()).hexdigest()
    with store.get_sqlite_connection() as db:
        db.execute(
            "INSERT INTO cell_sources (source_id, tenant_id, identity_hash, source_family, ingestion_kind, source_key, visibility, redaction_status, owner_source_type, state, revision_number) VALUES (?, ?, ?, 'ingestion', 'knowledge', 'benchmark', 'tenant', 'not_redacted', 'manual', 'active', 1)",
            (source_id, "tenant-a", sha256(source_id.encode()).hexdigest()),
        )
        db.execute(
            "INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id, revision_number, operation_id, command_hash, operation_kind, normalization_profile_id, normalization_profile_version, producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, record_count) VALUES (?, ?, ?, 1, ?, ?, 'ingest', 'benchmark', 'v1', 'manual', 'not_redacted', ?, 'created', 'active', 1)",
            (revision_id, source_id, "tenant-a", str(uuid4()), content_hash, content_hash),
        )
        db.execute(
            "UPDATE cell_sources SET current_revision_id = ? WHERE source_id = ?",
            (revision_id, source_id),
        )
        db.execute(
            "INSERT INTO cells (id, tenant_id, cell_kind, source_type, source_id, source_revision_id, source_record_key, content, content_hash, visibility) VALUES (?, ?, 'document', 'manual', ?, ?, 'benchmark:0', ?, ?, 'tenant')",
            (cell_id, "tenant-a", source_id, revision_id, content, content_hash),
        )
        db.execute(
            "INSERT INTO cell_source_revision_cells (tenant_id, source_id, revision_id, ordinal, record_key, cell_id, content_hash) VALUES (?, ?, ?, 0, 'benchmark:0', ?, ?)",
            ("tenant-a", source_id, revision_id, cell_id, content_hash),
        )
    return cell_id


def _command(cell_id: str) -> EngramCommand:
    return EngramCommand.model_validate(
        {
            "operation_id": str(uuid4()),
            "markdown": "# Curated topology\n",
            "kind": EngramKind.TOPOLOGY,
            "linked_cell_ids": [cell_id],
            "evidence_refs": [{"kind": "brain_cell", "id": cell_id}],
            "submitted_confidence": 0.9,
        }
    )


def _view_settings() -> EngramViewPolicySettings:
    return EngramViewPolicySettings(
        enabled=True,
        max_index_bytes=65_536,
        max_sections=16,
        max_fidelity_delta=0,
    )


async def _stored_view(store: SqliteBrainStore, *, subject: EngramVerifiedSubject) -> EngramRecord:
    record = await store.curate_engram(
        subject=subject,
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        command=_command(_source_managed_cell(store)),
    )
    record = record.model_copy(update={"markdown": " ".join("answer" for _ in range(512))})
    view = generate_engram_view(record, _view_settings()).view
    assert view is not None
    await store.put_engram_view(tenant_id="tenant-a", parent=record, view=view)
    return record


def _prefetch(store: SqliteBrainStore, record: EngramRecord) -> tuple[sqlite3.Row, ...]:
    return store.fetch_engram_view_rows(
        tenant_id="tenant-a",
        engram_id=str(record.engram_id),
        expected_revision=record.revision,
        expected_source_hash=record.source_hash,
        expected_content_hash=record.content_hash,
    )


@pytest.mark.asyncio
@pytest.mark.slow
async def test_authorized_post_fetch_engram_view_p95_under_5ms_after_warmup(
    tmp_path: Path,
) -> None:
    store = SqliteBrainStore(str(tmp_path / "brain.sqlite3"))
    record = await _stored_view(store, subject=_subject())
    rows = _prefetch(store, record)
    assert store.hydrate_engram_view_rows(parent=record, rows=rows) is not None

    samples_ms: list[float] = []
    for _ in range(20):
        started = time.perf_counter()
        assert store.hydrate_engram_view_rows(parent=record, rows=rows) is not None
        samples_ms.append((time.perf_counter() - started) * 1_000)

    samples_ms.sort()
    p95_ms = samples_ms[18]
    target_ms = 5.0
    print(
        {
            "p95_ms": p95_ms,
            "target_ms": target_ms,
            "target_met": p95_ms <= target_ms,
            "samples_ms": samples_ms,
            "operation": "sqlite_view_post_fetch",
        }
    )
    assert p95_ms <= target_ms, {"p95_ms": p95_ms, "samples_ms": samples_ms}


@pytest.mark.asyncio
@pytest.mark.slow
async def test_engram_view_generation_p95_baseline_after_warmup(tmp_path: Path) -> None:
    store = SqliteBrainStore(str(tmp_path / "engram-view-generation.sqlite3"))
    record = await _stored_view(store, subject=_subject())

    warmup = generate_engram_view(record, _view_settings())
    assert warmup.status == "generated"
    assert warmup.view is not None

    samples_ms: list[float] = []
    for _ in range(20):
        started = time.perf_counter()
        generated = generate_engram_view(record, _view_settings())
        samples_ms.append((time.perf_counter() - started) * 1_000)
        assert generated.status == "generated"
        assert generated.view is not None

    p95_ms = sorted(samples_ms)[18]
    print(
        {
            "operation": "engram_view_generation",
            "p95_ms": p95_ms,
            "target_ms": None,
            "target_met": None,
            "samples_ms": samples_ms,
        }
    )
