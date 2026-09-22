"""SQLite p95 receipt for automatic full-union consolidation selection."""

from __future__ import annotations

import time
from collections.abc import Awaitable
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.consolidation import ConsolidationEvidenceWindow, ConsolidationRequest
from contextunity.core.parsing import json_dumps
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ProjectBound

from contextunity.brain.consolidation.admission import select_consolidation_request
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore

_CANDIDATE_COUNT = 32
_SAMPLE_COUNT = 50
_P95_INDEX = 47
_P95_TARGET_MS = 200.0


def _source_managed_cell(store: SqliteBrainStore, *, index: int) -> str:
    """Seed one local source-current Cell without benchmark-time service calls."""
    source_id, revision_id, cell_id = uuid4(), uuid4(), uuid4()
    content = f"frozen consolidation candidate {index}"
    content_hash = "sha256:" + sha256(content.encode()).hexdigest()
    with store.get_sqlite_connection() as db:
        db.execute(
            "INSERT INTO cell_sources (source_id, tenant_id, user_id, identity_hash, source_family, "
            "ingestion_kind, source_key, scope_path, visibility, redaction_status, owner_source_type, state, "
            "revision_number, current_revision_id) VALUES (?, ?, ?, ?, 'ingestion', 'knowledge', 'fixture', "
            "?, 'user', 'not_redacted', 'manual', 'active', 1, ?)",
            (
                str(source_id),
                "tenant-a",
                "user-a",
                sha256(str(source_id).encode()).hexdigest(),
                "project.memory",
                str(revision_id),
            ),
        )
        db.execute(
            "INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id, revision_number, operation_id, "
            "command_hash, operation_kind, normalization_profile_id, normalization_profile_version, "
            "producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, record_count) "
            "VALUES (?, ?, ?, 1, ?, ?, 'ingest', 'fixture', 'v1', 'manual', 'not_redacted', ?, 'created', 'active', 1)",
            (
                str(revision_id),
                str(source_id),
                "tenant-a",
                str(uuid4()),
                content_hash,
                content_hash,
            ),
        )
        db.execute(
            "INSERT INTO cells (id, tenant_id, user_id, cell_kind, source_type, source_id, source_revision_id, "
            "source_record_key, content, content_hash, scope_path, visibility) VALUES (?, ?, ?, 'document', "
            "'manual', ?, ?, 'fixture:0', ?, ?, ?, 'private')",
            (
                str(cell_id),
                "tenant-a",
                "user-a",
                str(source_id),
                str(revision_id),
                content,
                content_hash,
                "project.memory",
            ),
        )
        db.execute(
            "INSERT INTO cell_source_revision_cells (tenant_id, source_id, revision_id, ordinal, record_key, "
            "cell_id, content_hash) VALUES (?, ?, ?, 0, 'fixture:0', ?, ?)",
            ("tenant-a", str(source_id), str(revision_id), str(cell_id), content_hash),
        )
    return str(cell_id)


def _seed_full_union_owners(
    store: SqliteBrainStore, *, source_cell_id: str, target_cell_id: str
) -> None:
    """Seed one valid selection candidate for every non-Cell evidence family."""
    edge_id, revision_id, trace_id, run_id = uuid4(), uuid4(), uuid4(), uuid4()
    synapse_id, case_id, occurrence_id = uuid4(), uuid4(), uuid4()
    artifact_id, invocation_id, provider_attempt_id = uuid4(), uuid4(), uuid4()
    identity = {
        "tenant_id": "tenant-a",
        "project_id": "project-a",
        "user_id": "user-a",
        "trace_id": str(trace_id),
        "graph_run_id": str(run_id),
        "invocation_id": str(invocation_id),
        "provider_attempt_id": str(provider_attempt_id),
        "artifact_kind": "model_io",
    }
    digest = "hmac-sha256:" + "e" * 64
    with store.get_sqlite_connection() as db:
        db.execute(
            "INSERT INTO cell_edge_revisions (tenant_id, edge_id, revision_id, revision_number, source_cell_id, "
            "target_cell_id, relation, weight, evidence_refs, review, origin, content_hash) VALUES (?, ?, ?, 1, ?, ?, "
            "'SUPPORTS', 0.5, '[]', '{\"review_state\":\"not_required\"}', 'api', ?)",
            ("tenant-a", str(edge_id), str(revision_id), source_cell_id, target_cell_id, "f" * 64),
        )
        db.execute(
            "INSERT INTO cell_edges (tenant_id, edge_id, source_cell_id, target_cell_id, relation, current_revision_id) "
            "VALUES (?, ?, ?, ?, 'SUPPORTS', ?)",
            ("tenant-a", str(edge_id), source_cell_id, target_cell_id, str(revision_id)),
        )
        db.execute(
            "INSERT INTO execution_traces (id, tenant_id, agent_id, user_id, graph_run_id, payload_digest, terminal_status, "
            "metadata, final_verdict) VALUES (?, ?, ?, ?, ?, ?, 'succeeded', ?, ?)",
            (
                str(trace_id),
                "tenant-a",
                "agent-a",
                "user-a",
                str(run_id),
                "a" * 64,
                json_dumps({"project_id": "project-a", "source_scope_path": "project.memory"}),
                json_dumps({"outcome": "succeeded"}),
            ),
        )
        db.execute(
            "INSERT INTO synapses (id, tenant_id, agent_id, graph_run_id, action_type, action_data, status, scope_path) "
            "VALUES (?, ?, ?, ?, 'test', '{}', 'confirmed', 'project.memory')",
            (str(synapse_id), "tenant-a", "agent-a", str(run_id)),
        )
        db.execute(
            "INSERT INTO debug_cases (case_id, tenant_id, fingerprint_version, fingerprint, fault_class, operation_kind, "
            "policy_version, comparison_key, state, fault_count, success_count, q_error, case_revision, first_occurred_at, "
            "last_occurred_at) VALUES (?, ?, 'contextunity.udb-fingerprint/v1', ?, 'agent_fault', 'brain_read', "
            "'contextunity.error-evidence/v1', 'key', 'open', 1, 0, 1.0, 1, '2026-01-01', '2026-01-01')",
            (str(case_id), "tenant-a", "b" * 64),
        )
        db.execute(
            "INSERT INTO debug_case_occurrences (occurrence_id, case_id, tenant_id, producer_id, idempotency_key, "
            "fingerprint_version, fingerprint, fault_class, operation_kind, fault_code, policy_version, comparison_key, "
            "trace_id, graph_run_id, occurred_at, canonical_digest) VALUES (?, ?, ?, 'producer', ?, "
            "'contextunity.udb-fingerprint/v1', ?, 'agent_fault', 'brain_read', 'fault', "
            "'contextunity.error-evidence/v1', 'key', ?, ?, '2026-01-01', ?)",
            (
                str(occurrence_id),
                str(case_id),
                "tenant-a",
                str(occurrence_id),
                "c" * 64,
                str(trace_id),
                str(run_id),
                "d" * 64,
            ),
        )
        db.execute(
            "INSERT INTO execution_trace_artifacts (artifact_id, tenant_id, project_id, trace_id, graph_run_id, invocation_id, "
            "provider_attempt_id, artifact_kind, content_schema, capture_state, storage_state, lifecycle_profile_id, content_digest, "
            "reservation_digest, protected_envelope, request_bytes, response_bytes, revision) VALUES (?, ?, ?, ?, ?, ?, ?, "
            "'model_io', 'contextunity.model-io-content/v1', 'captured', 'hot', 'default', ?, ?, ?, 1, 2, 1)",
            (
                str(artifact_id),
                "tenant-a",
                "project-a",
                str(trace_id),
                str(run_id),
                str(invocation_id),
                str(provider_attempt_id),
                digest,
                "f" * 64,
                json_dumps(
                    {
                        "purpose": "execution_trace_artifact/model_io",
                        "identity": identity,
                        "artifact_id": str(artifact_id),
                        "ciphertext_b64": "opaque",
                        "content_digest": digest,
                        "algorithm": "fernet-v1",
                        "key_epoch": "epoch-1",
                    }
                ),
            ),
        )


def _p95(samples_ms: list[float]) -> float:
    """Return the fixed nearest-rank p95 for fifty selector samples."""
    return sorted(samples_ms)[_P95_INDEX]


async def _time_ms(operation: Awaitable[ConsolidationRequest]) -> float:
    """Measure one complete selector call after fixture warmup."""
    started = time.perf_counter()
    await operation
    return (time.perf_counter() - started) * 1000


@pytest.mark.asyncio
@pytest.mark.slow
async def test_select_consolidation_request_sqlite_p95(tmp_path: Path) -> None:
    """Keep p95 selection below the admitted local planning budget on frozen data."""
    store = SqliteBrainStore(str(tmp_path / "consolidation-selection.sqlite3"))
    evidence_window = ConsolidationEvidenceWindow()
    assert evidence_window.max_candidates == _CANDIDATE_COUNT
    cell_ids = [_source_managed_cell(store, index=index) for index in range(_CANDIDATE_COUNT - 6)]
    _seed_full_union_owners(store, source_cell_id=cell_ids[0], target_cell_id=cell_ids[1])
    request = ConsolidationRequest(
        operation_id=uuid4(),
        scope=SearchScope(mode="exact", path="project.memory"),
        evidence_window=evidence_window,
    )
    subject = EngramVerifiedSubject(
        tenant_id="tenant-a",
        owner_user_id="user-a",
        project=ProjectBound("project-a"),
    )

    warmup = await select_consolidation_request(
        subject=subject,
        storage=store,
        request=request,
    )
    assert len(warmup.evidence_refs) == _CANDIDATE_COUNT
    assert {reference.kind for reference in warmup.evidence_refs} == {
        "brain_cell",
        "cell_edge_revision",
        "brain_synapse",
        "final_verdict",
        "execution_trace",
        "debug_case",
        "execution_trace_artifact",
    }

    samples_ms = [
        await _time_ms(
            select_consolidation_request(
                subject=subject,
                storage=store,
                request=request,
            )
        )
        for _ in range(_SAMPLE_COUNT)
    ]
    p95 = _p95(samples_ms)
    print(
        {
            "operation": "select_consolidation_request_sqlite",
            "p95_ms": p95,
            "target_ms": _P95_TARGET_MS,
            "target_met": p95 <= _P95_TARGET_MS,
            "samples_ms": samples_ms,
        }
    )
    assert p95 <= _P95_TARGET_MS
