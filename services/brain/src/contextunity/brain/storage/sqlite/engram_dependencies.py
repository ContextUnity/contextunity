"""SQLite typed Engram reverse-dependency persistence and lookup."""

from __future__ import annotations

import sqlite3
from uuid import UUID

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    EngramDependencyLookup,
    EngramDependencyTarget,
    EngramResolvedDependencies,
    dependency_rows,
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


__all__ = ("EngramDependenciesMixin",)
