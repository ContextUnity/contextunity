"""Focused SQLite proof for non-Cell Engram owner evidence resolution."""

from __future__ import annotations

import sqlite3
from uuid import UUID, uuid4

import pytest
from contextunity.core.engrams import EngramEvidenceRef
from contextunity.core.parsing import json_dumps
from contextunity.core.search_cells import SearchScope, terminal_project_scope_path
from contextunity.core.tokens import ProjectBound
from pydantic import TypeAdapter

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import (
    EngramVerifiedSubject,
    sqlite_owner_receipts,
)
from contextunity.brain.engrams.owner_evidence import resolve_sqlite_owner_evidence
from contextunity.brain.storage.sqlite import SqliteBrainStore

_EVIDENCE: TypeAdapter[EngramEvidenceRef] = TypeAdapter(EngramEvidenceRef)


def _reference(value: dict[str, object]) -> EngramEvidenceRef:
    return _EVIDENCE.validate_python(value)


def _subject() -> EngramVerifiedSubject:
    return EngramVerifiedSubject("tenant-a", "user-a", ProjectBound("project-a"))


def test_service_owner_receipts_fail_closed_before_user_evidence_lookup(
    sqlite_store: SqliteBrainStore,
) -> None:
    service_subject = EngramVerifiedSubject("tenant-a", None, ProjectBound("project-a"))
    reference = _reference({"kind": "brain_synapse", "id": str(uuid4())})

    with (
        sqlite_store.get_sqlite_connection() as db,
        pytest.raises(
            BrainValidationError, match="service-owned Engrams cannot cite user-owned evidence"
        ),
    ):
        sqlite_owner_receipts(
            db,
            subject=service_subject,
            tenant_id="tenant-a",
            user_id="",
            target_scope=SearchScope(mode="tenant"),
            evidence_refs=(reference,),
        )


def _trace(db: sqlite3.Connection, *, v8: bool = True) -> tuple[UUID, UUID]:
    trace_id, run_id = uuid4(), uuid4()
    db.execute(
        "INSERT INTO execution_traces (id, tenant_id, agent_id, user_id, graph_run_id, "
        "payload_digest, terminal_status, metadata, final_verdict) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                    **(
                        {
                            "source_scope_path": terminal_project_scope_path(
                                tenant_id="tenant-a", project_id="project-a"
                            )
                        }
                        if v8
                        else {}
                    ),
                    "secret": "never-export",
                }
            ),
            json_dumps({"outcome": "succeeded", "secret": "never-export"}),
        ),
    )
    return trace_id, run_id


def _resolve(
    db: sqlite3.Connection,
    reference: EngramEvidenceRef,
    *,
    scope: SearchScope | None = None,
):
    return resolve_sqlite_owner_evidence(
        db,
        subject=_subject(),
        tenant_id="tenant-a",
        user_id="user-a",
        project_id="project-a",
        requested_scope=scope or SearchScope(mode="exact", path="project.memory"),
        reference=reference,
    )


@pytest.mark.parametrize("kind", ["execution_trace", "final_verdict"])
def test_terminal_owner_receipt_is_private_and_raw_content_free(
    sqlite_store: SqliteBrainStore, kind: str
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, _ = _trace(db)
        result = _resolve(db, _reference({"kind": kind, "id": str(trace_id)}))
    assert result.receipt.owner_user_id == "user-a"
    assert result.receipt.visibility == "private"
    assert result.receipt.source_visibility == "user"
    assert result.receipt.source_scope == SearchScope(mode="tenant")
    assert "never-export" not in result.snapshot_analysis
    assert result.source_hash == result.receipt.source_hash


def test_v8_terminal_owner_can_be_narrowed_without_mapping_project_attestation_to_memory_scope(
    sqlite_store: SqliteBrainStore,
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, _ = _trace(db)
        result = _resolve(
            db,
            _reference({"kind": "execution_trace", "id": str(trace_id)}),
            scope=SearchScope(mode="descendants", path="memory", max_depth=1),
        )
    assert result.receipt.source_scope == SearchScope(mode="tenant")


def test_legacy_terminal_owner_rejects_an_exact_memory_scope(
    sqlite_store: SqliteBrainStore,
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, _ = _trace(db, v8=False)
        with pytest.raises(BrainValidationError, match="requires v8 scope attestation"):
            _resolve(db, _reference({"kind": "execution_trace", "id": str(trace_id)}))


def test_v8_terminal_source_hash_pins_its_attestation_and_terminal_state(
    sqlite_store: SqliteBrainStore,
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, _ = _trace(db)
        reference = _reference({"kind": "execution_trace", "id": str(trace_id)})
        first = _resolve(db, reference)
        db.execute(
            "UPDATE execution_traces SET metadata = ? WHERE id = ?",
            (
                json_dumps(
                    {
                        "project_id": "project-a",
                        "source_scope_path": "tenant_a.project_a_rebound",
                        "secret": "never-export",
                    }
                ),
                str(trace_id),
            ),
        )
        repinned = _resolve(db, reference)
        db.execute(
            "UPDATE execution_traces SET terminal_status = ? WHERE id = ?",
            ("failed", str(trace_id)),
        )
        terminal_state_changed = _resolve(db, reference)
    assert first.source_hash != repinned.source_hash
    assert repinned.source_hash != terminal_state_changed.source_hash
    assert "never-export" not in terminal_state_changed.snapshot_analysis


def test_synapse_and_debug_occurrence_require_the_same_terminal_owner(
    sqlite_store: SqliteBrainStore,
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, run_id = _trace(db)
        synapse_id = uuid4()
        db.execute(
            "INSERT INTO synapses (id, tenant_id, agent_id, graph_run_id, action_type, action_data, "
            "status, scope_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(synapse_id),
                "tenant-a",
                "agent-a",
                str(run_id),
                "test",
                json_dumps({"secret": "never-export"}),
                "confirmed",
                "memory.private",
            ),
        )
        synapse = _resolve(
            db,
            _reference({"kind": "brain_synapse", "id": str(synapse_id)}),
            scope=SearchScope(mode="exact", path="memory.private"),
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
            "INSERT INTO debug_case_occurrences (occurrence_id, case_id, tenant_id, producer_id, "
            "idempotency_key, fingerprint_version, fingerprint, fault_class, operation_kind, fault_code, "
            "policy_version, comparison_key, trace_id, graph_run_id, occurred_at, canonical_digest) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
        debug_case = _resolve(
            db,
            _reference(
                {"kind": "debug_case", "id": str(case_id), "occurrence_id": str(occurrence_id)}
            ),
        )
        with pytest.raises(BrainValidationError, match="missing or ambiguous"):
            _resolve(
                db,
                _reference(
                    {"kind": "debug_case", "id": str(case_id), "occurrence_id": str(uuid4())}
                ),
            )
    assert synapse.receipt.evidence_ref.kind == "brain_synapse"
    assert debug_case.receipt.evidence_ref.kind == "debug_case"
    assert "never-export" not in synapse.snapshot_analysis


def test_synapse_requires_v8_terminal_owner_only_for_non_tenant_memory_scope(
    sqlite_store: SqliteBrainStore,
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        _, run_id = _trace(db, v8=False)
        synapse_id = uuid4()
        db.execute(
            "INSERT INTO synapses (id, tenant_id, agent_id, graph_run_id, action_type, action_data, "
            "status, scope_path) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                str(synapse_id),
                "tenant-a",
                "agent-a",
                str(run_id),
                "test",
                json_dumps({"secret": "never-export"}),
                "confirmed",
                "memory.private",
            ),
        )
        reference = _reference({"kind": "brain_synapse", "id": str(synapse_id)})
        tenant = _resolve(db, reference, scope=SearchScope(mode="tenant"))
        with pytest.raises(BrainValidationError, match="requires v8 scope attestation"):
            _resolve(db, reference, scope=SearchScope(mode="exact", path="memory.private"))
    assert tenant.receipt.source_scope == SearchScope(mode="exact", path="memory.private")


def test_artifact_requires_typed_hot_proof_and_exact_purged_tombstone(
    sqlite_store: SqliteBrainStore,
) -> None:
    with sqlite_store.get_sqlite_connection() as db:
        trace_id, run_id = _trace(db)
        artifact_id = uuid4()
        identity = {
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
        envelope = {
            "purpose": "execution_trace_artifact/model_io",
            "identity": identity,
            "artifact_id": str(artifact_id),
            "ciphertext_b64": "secret-ciphertext-not-exported",
            "content_digest": digest,
            "algorithm": "fernet-v1",
            "key_epoch": "epoch-1",
        }
        db.execute(
            "INSERT INTO execution_trace_artifacts (artifact_id, tenant_id, project_id, trace_id, "
            "graph_run_id, invocation_id, provider_attempt_id, artifact_kind, content_schema, capture_state, "
            "storage_state, lifecycle_profile_id, content_digest, reservation_digest, protected_envelope, "
            "request_bytes, response_bytes, revision) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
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
                1,
                2,
                2,
            ),
        )
        base_ref: dict[str, object] = {
            "artifact_id": str(artifact_id),
            "identity": identity,
            "capture_state": "captured",
            "storage_state": "hot",
            "content_digest": digest,
            "request_bytes": 1,
            "response_bytes": 2,
        }
        hot = _resolve(
            db,
            _reference({"kind": "execution_trace_artifact", "artifact_ref": base_ref}),
        )
        assert "secret-ciphertext" not in hot.snapshot_analysis
        db.execute(
            "UPDATE execution_trace_artifacts SET protected_envelope = NULL, archive_receipt = ?, "
            "storage_state = 'purged', capture_state = 'disabled' WHERE artifact_id = ?",
            (json_dumps({"identity": identity}), str(artifact_id)),
        )
        purged = _resolve(
            db,
            _reference(
                {
                    "kind": "execution_trace_artifact",
                    "artifact_ref": {
                        **base_ref,
                        "capture_state": "disabled",
                        "storage_state": "purged",
                        "content_digest": None,
                    },
                }
            ),
        )
    assert purged.receipt.evidence_ref.kind == "execution_trace_artifact"
