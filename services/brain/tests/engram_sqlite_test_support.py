"""Reusable SQLite harness for canonical Engram component proofs."""

from __future__ import annotations

from hashlib import sha256
from uuid import UUID, uuid4

from contextunity.core.engrams import EngramCommand, EngramKind, ProposeEngramInput

from contextunity.brain.storage.sqlite import SqliteBrainStore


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


__all__ = ("command", "engram_counts", "proposal", "source_managed_cell")
