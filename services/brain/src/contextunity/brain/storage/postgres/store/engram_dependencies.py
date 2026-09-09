"""PostgreSQL typed Engram reverse-dependency persistence and lookup."""

from __future__ import annotations

from abc import ABC
from uuid import UUID

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import (
    EngramDependencyLookup,
    EngramDependencyTarget,
    EngramResolvedDependencies,
    dependency_rows,
)

from .base import PostgresStoreBase
from .helpers import PgConnection, fetch_all_normalized


class EngramDependenciesMixin(PostgresStoreBase, ABC):
    """Own typed reverse-index writes in the enclosing tenant transaction."""

    async def _persist_engram_dependencies(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        project_id: str,
        engram_id: str,
        revision: int,
        resolved: EngramResolvedDependencies,
    ) -> None:
        for row in dependency_rows(resolved):
            _ = await conn.execute(
                """INSERT INTO engram_dependencies (
                    engram_id, revision, tenant_id, project_id, dependency_kind, dependency_id,
                    source_id, source_revision_id, source_content_hash, source_manifest_hash,
                    edge_revision_id, content_hash, source_cell_id, target_cell_id
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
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
                ),
            )

    async def find_engram_dependents(
        self, *, tenant_id: str, lookup: EngramDependencyLookup, limit: int = 100
    ) -> tuple[EngramDependencyTarget, ...]:
        """Return at most ``limit`` immutable revisions for one exact dependency."""
        if not 1 <= limit <= 100:
            raise BrainValidationError("Engram dependency lookup limit is invalid")
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all_normalized(
                conn,
                """SELECT engram_id::text AS engram_id, revision FROM engram_dependencies
                   WHERE tenant_id = %(tenant_id)s AND project_id = %(project_id)s
                     AND dependency_kind = %(kind)s AND dependency_id = %(dependency_id)s
                     AND source_id IS NOT DISTINCT FROM %(source_id)s
                     AND source_revision_id IS NOT DISTINCT FROM %(source_revision_id)s
                     AND source_content_hash IS NOT DISTINCT FROM %(source_content_hash)s
                     AND source_manifest_hash IS NOT DISTINCT FROM %(source_manifest_hash)s
                     AND edge_revision_id IS NOT DISTINCT FROM %(edge_revision_id)s
                     AND content_hash IS NOT DISTINCT FROM %(content_hash)s
                     AND source_cell_id IS NOT DISTINCT FROM %(source_cell_id)s
                     AND target_cell_id IS NOT DISTINCT FROM %(target_cell_id)s
                   ORDER BY engram_id, revision LIMIT %(limit)s""",
                {
                    "tenant_id": tenant_id,
                    "project_id": lookup.project_id,
                    "kind": lookup.kind.value,
                    "dependency_id": str(lookup.dependency_id),
                    "source_id": str(lookup.source_id) if lookup.source_id is not None else None,
                    "source_revision_id": str(lookup.source_revision_id)
                    if lookup.source_revision_id is not None
                    else None,
                    "source_content_hash": lookup.source_content_hash,
                    "source_manifest_hash": lookup.source_manifest_hash,
                    "edge_revision_id": str(lookup.edge_revision_id)
                    if lookup.edge_revision_id is not None
                    else None,
                    "content_hash": lookup.content_hash,
                    "source_cell_id": str(lookup.source_cell_id)
                    if lookup.source_cell_id is not None
                    else None,
                    "target_cell_id": str(lookup.target_cell_id)
                    if lookup.target_cell_id is not None
                    else None,
                    "limit": limit,
                },
            )
        try:
            return tuple(
                EngramDependencyTarget(
                    engram_id=UUID(_required_text(row, "engram_id")),
                    revision=_required_revision(row),
                )
                for row in rows
            )
        except (TypeError, ValueError) as exc:
            raise BrainValidationError("persisted Engram dependency lookup is invalid") from exc


def _required_text(row: dict[str, object], field: str) -> str:
    value = row.get(field)
    if isinstance(value, str):
        return value
    raise ValueError(field)


def _required_revision(row: dict[str, object]) -> int:
    value = row.get("revision")
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
        return value
    raise ValueError("revision")


__all__ = ("EngramDependenciesMixin",)
