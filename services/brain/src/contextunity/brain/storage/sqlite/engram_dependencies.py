"""SQLite typed Engram reverse-dependency persistence and lookup."""

from __future__ import annotations

import sqlite3
from uuid import UUID

from contextunity.core.engram_view import EngramViewEvidenceCellEdge
from contextunity.core.engrams import EngramRecord

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    EngramDependencyLookup,
    EngramDependencyTarget,
    EngramResolvedDependencies,
    dependency_rows,
)
from contextunity.brain.engrams.edge_evidence import sqlite_dependencies
from contextunity.brain.engrams.edge_evidence_receipts import (
    ENGRAM_EDGE_RECEIPT_READ_LIMIT,
    EngramVerifiedSubject,
    decode_subject_receipts,
    materialize_view_edge_rows,
    owned_receipt_payloads,
    resolved_subject_receipts,
)

from .connection import SqliteConnectionMixin


class EngramDependenciesMixin(SqliteConnectionMixin):
    """Own normalized dependency writes and the internal bounded reverse lookup."""

    @staticmethod
    def _persist_engram_dependencies(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        project_id: str,
        engram_id: str,
        revision: int,
        resolved: EngramResolvedDependencies,
        subject: EngramVerifiedSubject | None = None,
    ) -> None:
        if subject is None and resolved.edge_dependencies:
            raise BrainValidationError("Engram CellEdge dependencies require a verified subject")
        rows = [
            (
                engram_id,
                revision,
                tenant_id,
                project_id,
                row.kind.value,
                row.dependency_id,
                row.source_id,
                row.source_revision_id,
                row.source_content_hash,
                row.source_manifest_hash,
                row.edge_revision_id,
                row.content_hash,
                row.source_cell_id,
                row.target_cell_id,
            )
            for row in dependency_rows(resolved)
        ]
        if rows:
            values = ", ".join(["(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"] * len(rows))
            db.execute(
                f"""INSERT INTO engram_dependencies (
                    engram_id, revision, tenant_id, project_id, dependency_kind, dependency_id,
                    source_id, source_revision_id, source_content_hash, source_manifest_hash,
                    edge_revision_id, content_hash, source_cell_id, target_cell_id
                ) VALUES {values}""",
                [value for row in rows for value in row],
            )
        if subject is not None:
            EngramDependenciesMixin._persist_engram_subject_receipts(
                db,
                tenant_id=tenant_id,
                engram_id=engram_id,
                revision=revision,
                subject=subject,
                resolved=resolved,
            )

    @staticmethod
    def _persist_engram_subject_receipts(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        engram_id: str,
        revision: int,
        subject: EngramVerifiedSubject,
        resolved: EngramResolvedDependencies,
    ) -> None:
        """Persist immutable CellEdge subject receipts in the enclosing revision transaction."""
        receipts = resolved_subject_receipts(
            subject=subject,
            provenance=resolved.provenance,
            edges=resolved.edge_dependencies,
            dependencies=resolved.current_dependencies,
        )
        if not receipts:
            return
        values = ", ".join(["(?, ?, ?, ?, ?)"] * len(receipts))
        parameters: list[object] = []
        for receipt in receipts:
            payload = receipt.model_dump_json()
            parameters.extend((engram_id, revision, tenant_id, str(receipt.edge_id), payload))
        db.execute(
            f"""INSERT INTO engram_edge_subject_receipts (
                engram_id, revision, tenant_id, edge_id, receipt_json
            ) VALUES {values}""",
            parameters,
        )

    @staticmethod
    def _receipt_payloads(
        db: sqlite3.Connection, tenant_id: str, subject: EngramVerifiedSubject, record: EngramRecord
    ) -> tuple[object, ...]:
        """Read one revision's bounded receipts after matching the subject to its persisted owner."""
        rows = db.execute(
            """SELECT engram.owner_user_id, engram.project_id, receipt.edge_id, receipt.receipt_json
               FROM engrams AS engram LEFT JOIN engram_edge_subject_receipts AS receipt
                 ON receipt.tenant_id = engram.tenant_id AND receipt.engram_id = engram.engram_id
                AND receipt.revision = ?
               WHERE engram.tenant_id = ? AND engram.engram_id = ?
               ORDER BY receipt.edge_id LIMIT ?""",
            (
                record.revision,
                tenant_id,
                str(record.engram_id),
                ENGRAM_EDGE_RECEIPT_READ_LIMIT,
            ),
        ).fetchall()
        return owned_receipt_payloads(
            [dict(row) for row in rows], subject=subject, tenant_id=tenant_id
        )

    async def find_engram_dependents(
        self, *, tenant_id: str, lookup: EngramDependencyLookup, limit: int = 100
    ) -> tuple[EngramDependencyTarget, ...]:
        """Return at most ``limit`` immutable revisions for one exact dependency."""
        if not 1 <= limit <= 100:
            raise BrainValidationError("Engram dependency lookup limit is invalid")
        with self._get_connection() as db:
            rows = db.execute(
                """SELECT engram_id, revision FROM engram_dependencies
                   WHERE tenant_id = ? AND project_id = ? AND dependency_kind = ? AND dependency_id = ?
                     AND source_id IS ? AND source_revision_id IS ? AND source_content_hash IS ?
                     AND source_manifest_hash IS ? AND edge_revision_id IS ?
                     AND content_hash IS ? AND source_cell_id IS ? AND target_cell_id IS ?
                   ORDER BY engram_id, revision LIMIT ?""",
                (
                    tenant_id,
                    lookup.project_id,
                    lookup.kind.value,
                    str(lookup.dependency_id),
                    str(lookup.source_id) if lookup.source_id is not None else None,
                    str(lookup.source_revision_id)
                    if lookup.source_revision_id is not None
                    else None,
                    lookup.source_content_hash,
                    lookup.source_manifest_hash,
                    str(lookup.edge_revision_id) if lookup.edge_revision_id is not None else None,
                    lookup.content_hash,
                    str(lookup.source_cell_id) if lookup.source_cell_id is not None else None,
                    str(lookup.target_cell_id) if lookup.target_cell_id is not None else None,
                    limit,
                ),
            ).fetchall()
        try:
            return tuple(
                EngramDependencyTarget(
                    engram_id=UUID(str(row["engram_id"])), revision=int(row["revision"])
                )
                for row in rows
            )
        except (TypeError, ValueError) as exc:
            raise BrainValidationError("persisted Engram dependency lookup is invalid") from exc

    async def materialize_engram_view_edge_rows(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        record: EngramRecord,
    ) -> tuple[EngramViewEvidenceCellEdge, ...]:
        """Materialize exact View rows from receipts matching current owner-bound evidence."""
        with self._get_connection() as db:
            db.execute("BEGIN")
            payloads = self._receipt_payloads(db, tenant_id, subject, record)
            resolved = sqlite_dependencies(
                db,
                subject=subject,
                tenant_id=tenant_id,
                user_id=subject.owner_user_id,
                linked_cell_ids=record.linked_cell_ids,
                evidence_refs=record.evidence_refs,
            )
        return materialize_view_edge_rows(
            subject=subject,
            record=record,
            resolved=resolved,
            receipts=decode_subject_receipts(payloads),
        )

    @staticmethod
    def _verified_edge_rows(
        db: sqlite3.Connection,
        tenant_id: str,
        subject: EngramVerifiedSubject,
        record: EngramRecord,
        *,
        resolved: EngramResolvedDependencies,
        receipts_optional: bool = False,
    ) -> tuple[EngramViewEvidenceCellEdge, ...]:
        """Require persisted receipts to equal those the resolved current evidence produces.

        ``receipts_optional`` admits a draft stored before proposals wrote receipts: it has none
        and yields no rows. A partial or different set is still rejected.
        """
        payloads = EngramDependenciesMixin._receipt_payloads(db, tenant_id, subject, record)
        if receipts_optional and not payloads:
            return ()
        return materialize_view_edge_rows(
            subject=subject,
            record=record,
            resolved=resolved,
            receipts=decode_subject_receipts(payloads),
        )


__all__ = ("EngramDependenciesMixin",)
