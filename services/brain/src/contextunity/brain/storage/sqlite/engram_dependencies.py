"""SQLite typed Engram reverse-dependency persistence and lookup."""

from __future__ import annotations

import sqlite3
from uuid import UUID

from contextunity.core.engram_view import EngramViewEvidenceCellEdge
from contextunity.core.engrams import EngramRecord
from contextunity.core.parsing import json_loads
from contextunity.core.types import is_object_dict

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    EngramCellEdgeSubjectReceipt,
    EngramDependencyLookup,
    EngramDependencyTarget,
    EngramResolvedDependencies,
    dependency_rows,
)
from contextunity.brain.engrams.edge_evidence_receipts import (
    EngramVerifiedSubject,
    materialize_view_edge_rows,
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
        rows = dependency_rows(resolved)
        db.executemany(
            """INSERT INTO engram_dependencies (
                engram_id, revision, tenant_id, project_id, dependency_kind, dependency_id,
                source_id, source_revision_id, source_content_hash, source_manifest_hash,
                edge_revision_id, content_hash, source_cell_id, target_cell_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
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
                for row in rows
            ],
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
        db.executemany(
            "INSERT INTO engram_edge_subject_receipts (engram_id, revision, tenant_id, edge_id, receipt_json) VALUES (?, ?, ?, ?, ?)",
            [
                (engram_id, revision, tenant_id, str(receipt.edge_id), receipt.model_dump_json())
                for receipt in receipts
            ],
        )

    @staticmethod
    def _revalidate_receipts(
        db: sqlite3.Connection,
        tenant_id: str,
        subject: EngramVerifiedSubject,
        record: EngramRecord,
        resolved: EngramResolvedDependencies,
    ) -> None:
        """Reject replay when persisted CellEdge receipts differ from current exact evidence."""
        expected = resolved_subject_receipts(
            subject=subject,
            provenance=resolved.provenance,
            edges=resolved.edge_dependencies,
            dependencies=resolved.current_dependencies,
        )
        rows = db.execute(
            "SELECT receipt_json FROM engram_edge_subject_receipts WHERE tenant_id = ? AND engram_id = ? AND revision = ? ORDER BY edge_id",
            (tenant_id, str(record.engram_id), record.revision),
        ).fetchall()
        try:
            actual = tuple(
                EngramCellEdgeSubjectReceipt.model_validate(json_loads(str(row["receipt_json"])))
                for row in rows
            )
        except (TypeError, ValueError) as exc:
            raise BrainValidationError(
                "persisted Engram CellEdge subject receipt is invalid"
            ) from exc
        if actual != expected:
            raise BrainValidationError("persisted Engram CellEdge subject receipt is not current")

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
        """Materialize exact View rows from persisted replay-validated receipts only."""
        subject_tenant_id, _, _ = subject.row_keys()
        if tenant_id != subject_tenant_id:
            raise BrainValidationError("Engram verified subject does not match row keys")
        with self._get_connection() as db:
            rows = db.execute(
                "SELECT receipt_json FROM engram_edge_subject_receipts WHERE tenant_id = ? AND engram_id = ? AND revision = ? ORDER BY edge_id",
                (tenant_id, str(record.engram_id), record.revision),
            ).fetchall()
        try:
            receipts = tuple(
                EngramCellEdgeSubjectReceipt.model_validate(
                    _view_receipt_json(str(row["receipt_json"]))
                )
                for row in rows
            )
        except (TypeError, ValueError) as exc:
            raise BrainValidationError(
                "persisted Engram CellEdge subject receipt is invalid"
            ) from exc
        return materialize_view_edge_rows(subject=subject, record=record, receipts=receipts)


def _view_receipt_json(receipt_json: str) -> object:
    """Reject a pre-P3 receipt rather than defaulting a missing CellEdge relation."""
    raw = json_loads(receipt_json)
    if not is_object_dict(raw) or not isinstance(raw.get("relation"), str):
        raise ValueError("relation")
    return raw


__all__ = ("EngramDependenciesMixin",)
