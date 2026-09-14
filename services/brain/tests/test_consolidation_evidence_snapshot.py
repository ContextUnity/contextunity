"""Owner isolation and exact evidence pins for Brain snapshot materialization."""

from __future__ import annotations

import sqlite3
from uuid import UUID, uuid4

import pytest
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceSubject,
    KnowledgePresentation,
    KnowledgeSourceRef,
    NormalizationProfile,
)
from contextunity.core.consolidation import ConsolidationRequest, ConsolidationRun
from contextunity.core.parsing import json_dumps
from contextunity.core.tokens import ProjectBound

from contextunity.brain.consolidation.evidence_snapshot import materialize_sqlite_evidence_snapshot
from contextunity.brain.consolidation.models import StoredConsolidationRun
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.storage.sqlite import SqliteBrainStore


def _record(
    refs: list[dict[str, object]], *, scope: dict[str, object] | None = None
) -> StoredConsolidationRun:
    request = ConsolidationRequest.model_validate(
        {
            "operation_id": uuid4(),
            "scope": scope or {"mode": "tenant"},
            "evidence_refs": refs,
        }
    )
    return StoredConsolidationRun(
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        request=request,
        run=ConsolidationRun(
            run_id=uuid4(),
            operation_id=request.operation_id,
            request_digest=request.canonical_digest(),
            status="planned",
            scope=request.scope,
        ),
    )


def _subject() -> EngramVerifiedSubject:
    return EngramVerifiedSubject("tenant-a", "user-a", ProjectBound("project-a"))


def _trace(
    db: sqlite3.Connection, *, user_id: str = "user-a", project_id: str = "project-a"
) -> tuple[UUID, UUID]:
    trace_id, run_id = uuid4(), uuid4()
    db.execute(
        "INSERT INTO execution_traces (id, tenant_id, agent_id, user_id, graph_run_id, "
        "payload_digest, terminal_status, metadata, final_verdict) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(trace_id),
            "tenant-a",
            "agent-a",
            user_id,
            str(run_id),
            "a" * 64,
            "succeeded",
            json_dumps({"project_id": project_id, "secret": "must-not-leak"}),
            json_dumps({"outcome": "succeeded", "secret": "must-not-leak"}),
        ),
    )
    return trace_id, run_id


def test_trace_and_verdict_snapshot_is_owner_bound_and_contains_no_raw_payload(
    sqlite_store: SqliteBrainStore,
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, _ = _trace(db)
        record = _record(
            [{"kind": kind, "id": str(trace_id)} for kind in ("execution_trace", "final_verdict")]
        )
        snapshot = materialize_sqlite_evidence_snapshot(
            db, subject=_subject(), record=record, snapshot_id=uuid4()
        )
    assert [entry.evidence_ref.kind for entry in snapshot.entries] == [
        "execution_trace",
        "final_verdict",
    ]
    assert snapshot.run_id == record.run.run_id
    assert "must-not-leak" not in snapshot.model_dump_json()
    assert all("succeeded" in entry.redacted_analysis for entry in snapshot.entries)


@pytest.mark.asyncio
async def test_current_cell_source_materializes_under_exact_scope(
    sqlite_store: SqliteBrainStore,
) -> None:
    """Cell evidence resolves through its active manifest, not a bare Cell row."""
    created = await sqlite_store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id="tenant-a", user_id="user-a"),
            expected_revision_id=None,
            source=KnowledgeSourceRef(source_key="consolidation-current-cell"),
            scope_path="project.consolidation",
            visibility="user",
            normalization_profile=NormalizationProfile(
                profile_id="knowledge", profile_version="1.0.0"
            ),
            records=(
                CellSourceRecord(
                    record_key="current",
                    search_text="current owner-managed source",
                    presentation=KnowledgePresentation(filename="consolidation.md"),
                ),
            ),
        ),
        producer_source_type="manual",
    )
    with sqlite_store.get_sqlite_connection() as db:
        row = db.execute(
            "SELECT id FROM cells WHERE source_revision_id = ?", (str(created.revision_id),)
        ).fetchone()
        assert row is not None
        snapshot = materialize_sqlite_evidence_snapshot(
            db,
            subject=_subject(),
            record=_record(
                [{"kind": "brain_cell", "id": str(row["id"])}],
                scope={"mode": "exact", "path": "project.consolidation"},
            ),
            snapshot_id=uuid4(),
        )
    assert snapshot.entries[0].evidence_ref.kind == "brain_cell"


@pytest.mark.parametrize(
    ("user_id", "project_id"), [("foreign", "project-a"), ("user-a", "foreign")]
)
def test_trace_rejects_foreign_owner(
    sqlite_store: SqliteBrainStore, user_id: str, project_id: str
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, _ = _trace(db, user_id=user_id, project_id=project_id)
        with pytest.raises(BrainValidationError, match="foreign owner"):
            materialize_sqlite_evidence_snapshot(
                db,
                subject=_subject(),
                record=_record([{"kind": "execution_trace", "id": str(trace_id)}]),
                snapshot_id=uuid4(),
            )


@pytest.mark.parametrize("status", ["active", "confirmed"])
def test_synapse_accepts_terminal_owner_pin_without_optional_content_hash(
    sqlite_store: SqliteBrainStore, status: str
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        _, run_id = _trace(db)
        synapse_id = uuid4()
        db.execute(
            "INSERT INTO synapses (id, tenant_id, agent_id, graph_run_id, action_type, action_data, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                str(synapse_id),
                "tenant-a",
                "agent-a",
                str(run_id),
                "test",
                '{"secret":"must-not-leak"}',
                status,
            ),
        )
        snapshot = materialize_sqlite_evidence_snapshot(
            db,
            subject=_subject(),
            record=_record([{"kind": "brain_synapse", "id": str(synapse_id)}]),
            snapshot_id=uuid4(),
        )
    assert snapshot.entries[0].evidence_ref.kind == "brain_synapse"
    assert "must-not-leak" not in snapshot.model_dump_json()


def _debug_case(db: sqlite3.Connection, trace_id: UUID, run_id: UUID) -> tuple[UUID, UUID]:
    case_id, occurrence_id = uuid4(), uuid4()
    db.execute(
        "INSERT INTO debug_cases (case_id, tenant_id, fingerprint_version, fingerprint, fault_class, operation_kind, policy_version, comparison_key, state, fault_count, success_count, q_error, case_revision, first_occurred_at, last_occurred_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            str(case_id),
            "tenant-a",
            "contextunity.udb-fingerprint/v1",
            str(case_id).replace("-", "") * 2,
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
        "INSERT INTO debug_case_occurrences (occurrence_id, case_id, tenant_id, producer_id, idempotency_key, fingerprint_version, fingerprint, fault_class, operation_kind, fault_code, policy_version, comparison_key, trace_id, graph_run_id, occurred_at, canonical_digest) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
            "failed",
            "contextunity.error-evidence/v1",
            "key",
            str(trace_id),
            str(run_id),
            "2026-01-01",
            "d" * 64,
        ),
    )
    return case_id, occurrence_id


def test_debug_case_materializes_the_exact_requested_occurrence(
    sqlite_store: SqliteBrainStore,
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, run_id = _trace(db)
        case_id, occurrence_id = _debug_case(db, trace_id, run_id)
        foreign_occurrence_id = uuid4()
        db.execute(
            "INSERT INTO debug_case_occurrences (occurrence_id, case_id, tenant_id, producer_id, idempotency_key, fingerprint_version, fingerprint, fault_class, operation_kind, fault_code, policy_version, comparison_key, trace_id, graph_run_id, occurred_at, canonical_digest) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(foreign_occurrence_id),
                str(case_id),
                "tenant-a",
                "producer",
                str(foreign_occurrence_id),
                "contextunity.udb-fingerprint/v1",
                "c" * 64,
                "agent_fault",
                "brain_read",
                "failed",
                "contextunity.error-evidence/v1",
                "key",
                str(trace_id),
                str(run_id),
                "2026-01-02",
                "d" * 64,
            ),
        )
        valid_ref: dict[str, object] = {
            "kind": "debug_case",
            "id": str(case_id),
            "occurrence_id": str(occurrence_id),
        }
        snapshot = materialize_sqlite_evidence_snapshot(
            db, subject=_subject(), record=_record([valid_ref]), snapshot_id=uuid4()
        )
        assert snapshot.entries[0].evidence_ref.model_dump(mode="json") == valid_ref
        second = materialize_sqlite_evidence_snapshot(
            db,
            subject=_subject(),
            record=_record([{**valid_ref, "occurrence_id": str(foreign_occurrence_id)}]),
            snapshot_id=uuid4(),
        )
        assert second.entries[0].evidence_ref.model_dump(mode="json") == {
            **valid_ref,
            "occurrence_id": str(foreign_occurrence_id),
        }
        with pytest.raises(BrainValidationError, match="missing or ambiguous"):
            materialize_sqlite_evidence_snapshot(
                db,
                subject=_subject(),
                record=_record([{**valid_ref, "occurrence_id": str(uuid4())}]),
                snapshot_id=uuid4(),
            )


def test_debug_case_rejects_noncanonical_occurrence_digest(sqlite_store: SqliteBrainStore) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, run_id = _trace(db)
        case_id, occurrence_id = _debug_case(db, trace_id, run_id)
        db.execute(
            "UPDATE debug_case_occurrences SET canonical_digest = ? WHERE occurrence_id = ?",
            ("legacy-unpinned", str(occurrence_id)),
        )
        with pytest.raises(BrainValidationError, match="immutable digest"):
            materialize_sqlite_evidence_snapshot(
                db,
                subject=_subject(),
                record=_record(
                    [
                        {
                            "kind": "debug_case",
                            "id": str(case_id),
                            "occurrence_id": str(occurrence_id),
                        }
                    ]
                ),
                snapshot_id=uuid4(),
            )


def test_source_digest_changes_without_exposing_payload(sqlite_store: SqliteBrainStore) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, _ = _trace(db)
        record = _record([{"kind": "execution_trace", "id": str(trace_id)}])
        first = materialize_sqlite_evidence_snapshot(
            db, subject=_subject(), record=record, snapshot_id=uuid4()
        )
        db.execute(
            "UPDATE execution_traces SET payload_digest = ? WHERE id = ?", ("b" * 64, str(trace_id))
        )
        second = materialize_sqlite_evidence_snapshot(
            db, subject=_subject(), record=record, snapshot_id=uuid4()
        )
    assert first.entries[0].source_hash != second.entries[0].source_hash
    assert first.entries[0].content_hash == second.entries[0].content_hash


def test_artifact_exact_identity_is_checked_without_exporting_ciphertext(
    sqlite_store: SqliteBrainStore,
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, run_id = _trace(db)
        artifact_id = uuid4()
        identity: dict[str, object] = {
            "tenant_id": "tenant-a",
            "project_id": "project-a",
            "user_id": "user-a",
            "trace_id": str(trace_id),
            "graph_run_id": str(run_id),
            "invocation_id": str(uuid4()),
            "provider_attempt_id": str(uuid4()),
            "artifact_kind": "model_io",
        }
        digest = "hmac-sha256:" + "e" * 64
        envelope: dict[str, object] = {
            "identity": identity,
            "artifact_id": str(artifact_id),
            "content_digest": digest,
            "ciphertext_b64": "secret-ciphertext-not-for-worker",
            "purpose": "execution_trace_artifact/model_io",
            "algorithm": "fernet-v1",
            "key_epoch": "epoch-1",
        }
        db.execute(
            "INSERT INTO execution_trace_artifacts (artifact_id, tenant_id, project_id, trace_id, graph_run_id, invocation_id, provider_attempt_id, artifact_kind, content_schema, capture_state, storage_state, lifecycle_profile_id, content_digest, reservation_digest, protected_envelope, request_bytes, response_bytes, revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(artifact_id),
                "tenant-a",
                "project-a",
                str(trace_id),
                str(run_id),
                identity["invocation_id"],
                identity["provider_attempt_id"],
                "model_io",
                "contextunity.model-io-content/v1",
                "captured",
                "hot",
                "default",
                digest,
                "f" * 64,
                json_dumps(envelope),
                10,
                20,
                2,
            ),
        )
        artifact_ref: dict[str, object] = {
            "artifact_id": str(artifact_id),
            "identity": identity,
            "capture_state": "captured",
            "storage_state": "hot",
            "content_digest": digest,
            "request_bytes": 10,
            "response_bytes": 20,
        }
        reference: dict[str, object] = {
            "kind": "execution_trace_artifact",
            "artifact_ref": artifact_ref,
        }
        record = _record([reference])
        snapshot = materialize_sqlite_evidence_snapshot(
            db, subject=_subject(), record=record, snapshot_id=uuid4()
        )
        assert snapshot.entries[0].evidence_ref.kind == "execution_trace_artifact"
        assert "secret-ciphertext" not in snapshot.model_dump_json()
        db.execute(
            "UPDATE execution_trace_artifacts SET protected_envelope = ? WHERE artifact_id = ?",
            (
                json_dumps(
                    {key: value for key, value in envelope.items() if key != "ciphertext_b64"}
                ),
                str(artifact_id),
            ),
        )
        with pytest.raises(BrainValidationError, match="invalid protected identity"):
            materialize_sqlite_evidence_snapshot(
                db, subject=_subject(), record=record, snapshot_id=uuid4()
            )
        envelope["identity"] = {**identity, "user_id": "foreign"}
        db.execute(
            "UPDATE execution_trace_artifacts SET protected_envelope = ? WHERE artifact_id = ?",
            (json_dumps(envelope), str(artifact_id)),
        )
        with pytest.raises(BrainValidationError, match="protected identity"):
            materialize_sqlite_evidence_snapshot(
                db, subject=_subject(), record=record, snapshot_id=uuid4()
            )
        archive_receipt: dict[str, object] = {
            "artifact_id": str(artifact_id),
            "identity": identity,
            "content_digest": digest,
            "offload_profile_id": "test_archive",
            "archive_generation": str(uuid4()),
            "source_revision": 2,
        }
        db.execute(
            "UPDATE execution_trace_artifacts SET protected_envelope = NULL, archive_receipt = ?, storage_state = 'cold' WHERE artifact_id = ?",
            (json_dumps(archive_receipt), str(artifact_id)),
        )
        cold_reference: dict[str, object] = {
            "kind": "execution_trace_artifact",
            "artifact_ref": {**artifact_ref, "storage_state": "cold"},
        }
        cold = materialize_sqlite_evidence_snapshot(
            db, subject=_subject(), record=_record([cold_reference]), snapshot_id=uuid4()
        )
        assert cold.entries[0].evidence_ref.kind == "execution_trace_artifact"
        db.execute(
            "UPDATE execution_trace_artifacts SET protected_envelope = NULL, archive_receipt = ?, storage_state = 'purged' WHERE artifact_id = ?",
            (json_dumps({"identity": identity}), str(artifact_id)),
        )
        purged_reference: dict[str, object] = {
            "kind": "execution_trace_artifact",
            "artifact_ref": {**artifact_ref, "storage_state": "purged"},
        }
        purged = materialize_sqlite_evidence_snapshot(
            db, subject=_subject(), record=_record([purged_reference]), snapshot_id=uuid4()
        )
        assert purged.entries[0].evidence_ref.kind == "execution_trace_artifact"
        assert "secret-ciphertext" not in purged.model_dump_json()
        db.execute(
            "UPDATE execution_trace_artifacts SET capture_state = 'disabled' WHERE artifact_id = ?",
            (str(artifact_id),),
        )
        uncaptured_reference: dict[str, object] = {
            "kind": "execution_trace_artifact",
            "artifact_ref": {
                **artifact_ref,
                "capture_state": "disabled",
                "storage_state": "purged",
                "content_digest": None,
            },
        }
        uncaptured = materialize_sqlite_evidence_snapshot(
            db, subject=_subject(), record=_record([uncaptured_reference]), snapshot_id=uuid4()
        )
        assert uncaptured.entries[0].evidence_ref.kind == "execution_trace_artifact"
