"""Reusable SQLite harness for canonical Engram component proofs."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID, uuid4

from contextunity.core.consolidation import (
    CONSOLIDATION_ACTIVITY_SLOTS,
    ConsolidationActivityResult,
    ConsolidationDraft,
    ConsolidationJob,
    ConsolidationWorkerResult,
)
from contextunity.core.engrams import (
    EngramCommand,
    EngramDebugCaseEvidenceRef,
    EngramEvidenceRef,
    EngramEvidenceUuidRef,
    EngramKind,
    ExecutionTraceArtifactCellEdgeEvidenceRef,
    ProposeEngramInput,
)
from contextunity.core.parsing import json_dumps
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ExecutionTraceArtifactRef,
)

from contextunity.brain.storage.sqlite import SqliteBrainStore


@dataclass(frozen=True)
class FullUnionOwnerEvidence:
    """One current terminal-owner bundle accepted by the automatic union selector."""

    trace_id: UUID
    evidence_refs: tuple[EngramEvidenceRef, ...]


def source_managed_cell(
    store: SqliteBrainStore,
    *,
    content: str = "verified source cell",
    scope_path: str | None = None,
    user_id: str | None = None,
    source_id: UUID | None = None,
    source_revision_id: UUID | None = None,
    cell_id: UUID | None = None,
) -> str:
    tenant_id = "tenant-a"
    source_key = str(source_id or uuid4())
    revision_key = str(source_revision_id or uuid4())
    cell_key = str(cell_id or uuid4())
    content_hash = "sha256:" + sha256(content.encode()).hexdigest()
    source_visibility = "user" if user_id is not None else "tenant"
    cell_visibility = "private" if user_id is not None else "tenant"
    with store.get_sqlite_connection() as db:
        db.execute(
            "INSERT INTO cell_sources (source_id, tenant_id, user_id, identity_hash, source_family, ingestion_kind, source_key, scope_path, visibility, redaction_status, owner_source_type, state, revision_number) VALUES (?, ?, ?, ?, 'ingestion', 'knowledge', 'fixture', ?, ?, 'not_redacted', 'manual', 'active', 1)",
            (
                source_key,
                tenant_id,
                user_id,
                sha256(source_key.encode()).hexdigest(),
                scope_path,
                source_visibility,
            ),
        )
        db.execute(
            "INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id, revision_number, operation_id, command_hash, operation_kind, normalization_profile_id, normalization_profile_version, producer_source_type, redaction_status, manifest_hash, applied_outcome, result_state, record_count) VALUES (?, ?, ?, 1, ?, ?, 'ingest', 'fixture', 'v1', 'manual', 'not_redacted', ?, 'created', 'active', 1)",
            (revision_key, source_key, tenant_id, str(uuid4()), content_hash, content_hash),
        )
        db.execute(
            "UPDATE cell_sources SET current_revision_id = ? WHERE source_id = ?",
            (revision_key, source_key),
        )
        db.execute(
            "INSERT INTO cells (id, tenant_id, user_id, cell_kind, source_type, source_id, source_revision_id, source_record_key, content, content_hash, scope_path, visibility) VALUES (?, ?, ?, 'document', 'manual', ?, ?, 'fixture:0', ?, ?, ?, ?)",
            (
                cell_key,
                tenant_id,
                user_id,
                source_key,
                revision_key,
                content,
                content_hash,
                scope_path,
                cell_visibility,
            ),
        )
        db.execute(
            "INSERT INTO cell_source_revision_cells (tenant_id, source_id, revision_id, ordinal, record_key, cell_id, content_hash) VALUES (?, ?, ?, 0, 'fixture:0', ?, ?)",
            (tenant_id, source_key, revision_key, cell_key, content_hash),
        )
    return cell_key


def seed_current_cell_edge(
    store: SqliteBrainStore, *, source_cell_id: str, target_cell_id: str
) -> None:
    """Seed one immutable current CellEdge over source-current Cells."""
    edge_id, revision_id = uuid4(), uuid4()
    with store.get_sqlite_connection() as db:
        db.execute(
            "INSERT INTO cell_edge_revisions (tenant_id, edge_id, revision_id, revision_number, "
            "source_cell_id, target_cell_id, relation, weight, evidence_refs, review, origin, content_hash) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "tenant-a",
                str(edge_id),
                str(revision_id),
                1,
                source_cell_id,
                target_cell_id,
                "SUPPORTS",
                0.5,
                json_dumps([]),
                json_dumps({"review_state": "not_required"}),
                "api",
                "f" * 64,
            ),
        )
        db.execute(
            "INSERT INTO cell_edges (tenant_id, edge_id, source_cell_id, target_cell_id, relation, "
            "current_revision_id) VALUES (?, ?, ?, ?, ?, ?)",
            (
                "tenant-a",
                str(edge_id),
                source_cell_id,
                target_cell_id,
                "SUPPORTS",
                str(revision_id),
            ),
        )


def command(*, cell_id: str, **changes: object) -> EngramCommand:
    values: dict[str, object] = {
        "operation_id": str(uuid4()),
        "markdown": "# Curated topology\n",
        "kind": EngramKind.TOPOLOGY,
        "linked_cell_ids": [cell_id],
        "evidence_refs": [{"kind": "brain_cell", "id": cell_id}],
        "submitted_confidence": 0.9,
    }
    values.update(changes)
    return EngramCommand.model_validate(values)


def proposal(*, cell_id: UUID, markdown: str) -> ProposeEngramInput:
    return ProposeEngramInput.model_validate(
        {
            "operation_id": str(uuid4()),
            "markdown": markdown,
            "kind": EngramKind.TOPOLOGY,
            "linked_cell_ids": [str(cell_id)],
            "evidence_refs": [{"kind": "brain_cell", "id": str(cell_id)}],
            "submitted_confidence": 0.9,
        }
    )


def seed_full_union_owner_evidence(db: sqlite3.Connection) -> FullUnionOwnerEvidence:
    """Seed the current owner records and return their typed evidence bundle."""
    trace_id, run_id, synapse_id = uuid4(), uuid4(), uuid4()
    db.execute(
        "INSERT INTO execution_traces (id, tenant_id, agent_id, user_id, graph_run_id, payload_digest, "
        "terminal_status, metadata, final_verdict) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(trace_id),
            "tenant-a",
            "agent-a",
            "user-a",
            str(run_id),
            "a" * 64,
            "succeeded",
            json_dumps(
                {
                    "project_id": "project-a",
                    "scope_path": "project.memory",
                    "source_scope_path": "project.memory",
                }
            ),
            json_dumps({"outcome": "succeeded"}),
        ),
    )
    db.execute(
        "INSERT INTO synapses (id, tenant_id, agent_id, graph_run_id, action_type, action_data, status, scope_path) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(synapse_id),
            "tenant-a",
            "agent-a",
            str(run_id),
            "test",
            json_dumps({"safe": True}),
            "confirmed",
            "project.memory",
        ),
    )
    case_id, occurrence_id = uuid4(), uuid4()
    db.execute(
        "INSERT INTO debug_cases (case_id, tenant_id, fingerprint_version, fingerprint, fault_class, "
        "operation_kind, policy_version, comparison_key, state, fault_count, success_count, q_error, "
        "case_revision, first_occurred_at, last_occurred_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(case_id),
            "tenant-a",
            "contextunity.udb-fingerprint/v1",
            "b" * 64,
            "agent_fault",
            "brain_read",
            "contextunity.error-evidence/v1",
            "key",
            "open",
            1,
            0,
            1.0,
            1,
            "2026-01-01",
            "2026-01-01",
        ),
    )
    db.execute(
        "INSERT INTO debug_case_occurrences (occurrence_id, case_id, tenant_id, producer_id, idempotency_key, "
        "fingerprint_version, fingerprint, fault_class, operation_kind, fault_code, policy_version, comparison_key, "
        "trace_id, graph_run_id, occurred_at, canonical_digest) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(occurrence_id),
            str(case_id),
            "tenant-a",
            "producer",
            str(occurrence_id),
            "contextunity.udb-fingerprint/v1",
            "c" * 64,
            "agent_fault",
            "brain_read",
            "fault",
            "contextunity.error-evidence/v1",
            "key",
            str(trace_id),
            str(run_id),
            "2026-01-01",
            "d" * 64,
        ),
    )
    artifact_id, invocation_id, provider_attempt_id = uuid4(), uuid4(), uuid4()
    identity = ExecutionTraceArtifactIdentity(
        tenant_id="tenant-a",
        project_id="project-a",
        user_id="user-a",
        trace_id=trace_id,
        graph_run_id=run_id,
        invocation_id=invocation_id,
        provider_attempt_id=provider_attempt_id,
        artifact_kind="model_io",
    )
    digest = "hmac-sha256:" + "e" * 64
    artifact_ref = ExecutionTraceArtifactRef(
        artifact_id=artifact_id,
        identity=identity,
        capture_state="captured",
        storage_state="hot",
        content_digest=digest,
        request_bytes=1,
        response_bytes=2,
    )
    db.execute(
        "INSERT INTO execution_trace_artifacts (artifact_id, tenant_id, project_id, trace_id, graph_run_id, "
        "invocation_id, provider_attempt_id, artifact_kind, content_schema, capture_state, storage_state, "
        "lifecycle_profile_id, content_digest, reservation_digest, protected_envelope, request_bytes, response_bytes, revision) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(artifact_id),
            "tenant-a",
            "project-a",
            str(trace_id),
            str(run_id),
            str(invocation_id),
            str(provider_attempt_id),
            "model_io",
            "contextunity.model-io-content/v1",
            "captured",
            "hot",
            "default",
            digest,
            "f" * 64,
            json_dumps(
                {
                    "purpose": "execution_trace_artifact/model_io",
                    "identity": identity.model_dump(mode="json"),
                    "artifact_id": str(artifact_id),
                    "ciphertext_b64": "opaque",
                    "content_digest": digest,
                    "algorithm": "fernet-v1",
                    "key_epoch": "epoch-1",
                }
            ),
            1,
            2,
            1,
        ),
    )
    return FullUnionOwnerEvidence(
        trace_id=trace_id,
        evidence_refs=(
            EngramEvidenceUuidRef(kind="brain_synapse", id=synapse_id),
            EngramEvidenceUuidRef(kind="final_verdict", id=trace_id),
            EngramEvidenceUuidRef(kind="execution_trace", id=trace_id),
            EngramDebugCaseEvidenceRef(kind="debug_case", id=case_id, occurrence_id=occurrence_id),
            ExecutionTraceArtifactCellEdgeEvidenceRef(
                kind="execution_trace_artifact", artifact_ref=artifact_ref
            ),
        ),
    )


def draft_ready_worker_result(job: ConsolidationJob) -> ConsolidationWorkerResult:
    """Build one valid draft result against a Brain-issued immutable snapshot."""
    snapshot = job.snapshot
    assert snapshot is not None
    activities = tuple(
        ConsolidationActivityResult(
            run_id=job.run_id,
            tenant_id=job.tenant_id,
            project_id=job.project_id,
            plan_digest=job.plan_digest,
            snapshot_id=snapshot.snapshot_id,
            slot_id=slot,
            payload_ref=uuid4(),
            content_hash=sha256(output.encode("utf-8")).hexdigest(),
            redacted_output=output,
        )
        for slot, output in zip(
            CONSOLIDATION_ACTIVITY_SLOTS,
            ("grouped", "supported", "draft markdown", "quality checked"),
            strict=True,
        )
    )
    draft = ConsolidationDraft(
        run_id=job.run_id,
        tenant_id=job.tenant_id,
        project_id=job.project_id,
        plan_digest=job.plan_digest,
        snapshot_id=snapshot.snapshot_id,
        markdown=activities[2].redacted_output,
        activity_results=activities,
        fan_in_refs=tuple(activity.fan_in_ref() for activity in activities),
    )
    return ConsolidationWorkerResult(
        run_id=job.run_id,
        plan_digest=job.plan_digest,
        status="draft_ready",
        reason="draft_compiled",
        draft=draft,
    )


def engram_counts(
    store: SqliteBrainStore, *, tenant_id: str
) -> tuple[int, int, int, int, int, int]:
    with store.get_sqlite_connection() as db:
        row = db.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM engrams WHERE tenant_id = ?) AS engrams,
                (SELECT COUNT(*) FROM engram_revisions WHERE tenant_id = ?) AS revisions,
                (SELECT COUNT(*) FROM engram_links WHERE tenant_id = ?) AS links,
                (SELECT COUNT(*) FROM engram_evidence WHERE tenant_id = ?) AS evidence,
                (SELECT COUNT(*) FROM engram_dependencies WHERE tenant_id = ?) AS dependencies,
                (SELECT COUNT(*) FROM engram_replays WHERE tenant_id = ?) AS replays
            """,
            (tenant_id, tenant_id, tenant_id, tenant_id, tenant_id, tenant_id),
        ).fetchone()
    assert row is not None
    return (
        int(row["engrams"]),
        int(row["revisions"]),
        int(row["links"]),
        int(row["evidence"]),
        int(row["dependencies"]),
        int(row["replays"]),
    )


__all__ = (
    "command",
    "draft_ready_worker_result",
    "engram_counts",
    "FullUnionOwnerEvidence",
    "proposal",
    "seed_current_cell_edge",
    "seed_full_union_owner_evidence",
    "source_managed_cell",
)
