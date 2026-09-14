"""Owner-verified source materialization for immutable Worker evidence snapshots."""

from __future__ import annotations

import hashlib
import sqlite3
from typing import TYPE_CHECKING
from uuid import UUID

from contextunity.core.consolidation import (
    ConsolidationEvidenceSnapshot,
    ConsolidationEvidenceSnapshotEntry,
)
from contextunity.core.engrams import EngramEvidenceRef

from contextunity.brain.consolidation.models import StoredConsolidationRun
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence import postgres_dependencies, sqlite_dependencies
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner_evidence import (
    resolve_postgres_owner_evidence,
    resolve_sqlite_owner_evidence,
)
from contextunity.brain.engrams.provenance import scope_allows_scope_path

if TYPE_CHECKING:
    from contextunity.brain.storage.postgres.store.helpers import PgConnection


def _entry(
    reference: EngramEvidenceRef, *, source_hash: str, analysis: str
) -> ConsolidationEvidenceSnapshotEntry:
    """Build one Worker-safe entry from a Brain-owned immutable owner pin."""
    return ConsolidationEvidenceSnapshotEntry(
        evidence_ref=reference,
        source_hash=source_hash,
        content_hash=hashlib.sha256(analysis.encode("utf-8")).hexdigest(),
        redacted_analysis=analysis,
    )


def _check_scope(path: str | None, record: StoredConsolidationRun) -> None:
    """Reject a Cell dependency outside the scope selected by BrainDreamer."""
    if not scope_allows_scope_path(record.request.scope, path):
        raise BrainValidationError("consolidation evidence is outside requested scope")


def _cell_entry(
    reference: EngramEvidenceRef,
    *,
    source_hash: str,
) -> ConsolidationEvidenceSnapshotEntry:
    return _entry(
        reference,
        source_hash=source_hash,
        analysis=f"Current {reference.kind} verified against its active source manifest.",
    )


def materialize_sqlite_evidence_snapshot(
    db: sqlite3.Connection,
    *,
    subject: EngramVerifiedSubject,
    record: StoredConsolidationRun,
    snapshot_id: UUID,
) -> ConsolidationEvidenceSnapshot:
    """Resolve every requested source under the caller-owned SQLite transaction."""
    subject.assert_row_keys(
        tenant_id=record.tenant_id, user_id=record.user_id, project_id=record.project_id
    )
    entries: list[ConsolidationEvidenceSnapshotEntry] = []
    for reference in record.request.evidence_refs:
        if reference.kind in {"brain_cell", "cell_edge_revision"}:
            resolved = sqlite_dependencies(
                db,
                subject=subject,
                tenant_id=record.tenant_id,
                user_id=record.user_id,
                linked_cell_ids=(),
                evidence_refs=(reference,),
            )
            for dependency in resolved.current_dependencies:
                _check_scope(dependency.scope_path, record)
            entries.append(_cell_entry(reference, source_hash=resolved.provenance.source_hash))
            continue
        resolved_owner = resolve_sqlite_owner_evidence(
            db,
            subject=subject,
            tenant_id=record.tenant_id,
            user_id=record.user_id,
            project_id=record.project_id,
            requested_scope=record.request.scope,
            reference=reference,
        )
        entries.append(
            _entry(
                reference,
                source_hash=resolved_owner.source_hash,
                analysis=resolved_owner.snapshot_analysis,
            )
        )
    return _snapshot(record, snapshot_id, entries)


async def materialize_postgres_evidence_snapshot(
    conn: PgConnection,
    *,
    subject: EngramVerifiedSubject,
    record: StoredConsolidationRun,
    snapshot_id: UUID,
) -> ConsolidationEvidenceSnapshot:
    """Resolve exact sources on the caller's transaction and established RLS context."""
    subject.assert_row_keys(
        tenant_id=record.tenant_id, user_id=record.user_id, project_id=record.project_id
    )
    entries: list[ConsolidationEvidenceSnapshotEntry] = []
    for reference in record.request.evidence_refs:
        if reference.kind in {"brain_cell", "cell_edge_revision"}:
            resolved = await postgres_dependencies(
                conn,
                subject=subject,
                tenant_id=record.tenant_id,
                user_id=record.user_id,
                linked_cell_ids=(),
                evidence_refs=(reference,),
            )
            for dependency in resolved.current_dependencies:
                _check_scope(dependency.scope_path, record)
            entries.append(_cell_entry(reference, source_hash=resolved.provenance.source_hash))
            continue
        resolved_owner = await resolve_postgres_owner_evidence(
            conn,
            subject=subject,
            tenant_id=record.tenant_id,
            user_id=record.user_id,
            project_id=record.project_id,
            requested_scope=record.request.scope,
            reference=reference,
        )
        entries.append(
            _entry(
                reference,
                source_hash=resolved_owner.source_hash,
                analysis=resolved_owner.snapshot_analysis,
            )
        )
    return _snapshot(record, snapshot_id, entries)


def _snapshot(
    record: StoredConsolidationRun,
    snapshot_id: UUID,
    entries: list[ConsolidationEvidenceSnapshotEntry],
) -> ConsolidationEvidenceSnapshot:
    return ConsolidationEvidenceSnapshot(
        snapshot_id=snapshot_id,
        run_id=record.run.run_id,
        tenant_id=record.tenant_id,
        project_id=record.project_id,
        request_digest=record.run.request_digest,
        entries=tuple(entries),
    )
