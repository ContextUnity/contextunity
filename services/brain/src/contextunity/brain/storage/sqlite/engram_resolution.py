"""Set-based SQLite reverse resolution for active Engram evidence."""

from __future__ import annotations

import sqlite3
from typing import Protocol, cast

from contextunity.core.engram_resolution import (
    BrainCellResolutionRef,
    EngramResolutionRef,
    ResolveEngramsByEvidenceRefsMatch,
    ResolveEngramsByEvidenceRefsRequest,
    ResolveEngramsByEvidenceRefsResult,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOwner
from contextunity.brain.engrams.provenance import scope_allows_scope_path


class _SqliteConnectionOwner(Protocol):
    """Connection seam supplied by the composed SQLite store."""

    def get_sqlite_connection(self) -> sqlite3.Connection: ...


class EngramResolutionMixin:
    """Resolve every input set in bounded SQL rather than one lookup per reference."""

    async def resolve_engrams_by_evidence_refs(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        request: ResolveEngramsByEvidenceRefsRequest,
    ) -> ResolveEngramsByEvidenceRefsResult:
        """Return only current, active, subject-authorized exact reverse matches."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        return await self._resolve_for_owner(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            owner=None,
            request=request,
        )

    async def resolve_owned_engrams_by_evidence_refs(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        request: ResolveEngramsByEvidenceRefsRequest,
    ) -> ResolveEngramsByEvidenceRefsResult:
        """Resolve service Engrams by exact owner, independent of producer-project metadata."""
        if owner.kind == "user":
            raise BrainValidationError(
                "service Engram resolution requires a project or tenant owner"
            )
        if request.audience is not None:
            try:
                requested_owner = EngramOwner.from_audience(
                    request.audience,
                    producer_project_id=owner.project_id,
                )
            except ValueError as exc:
                raise BrainValidationError(
                    "Engram resolver audience does not match its owner"
                ) from exc
            if requested_owner != owner:
                raise BrainValidationError("Engram resolver audience does not match its owner")
        subject.assert_owner(
            tenant_id=owner.tenant_id,
            user_id=None,
            project_id=owner.project_id,
        )
        return await self._resolve_for_owner(
            subject=subject,
            tenant_id=owner.tenant_id,
            user_id=None,
            project_id=owner.project_id,
            owner=owner,
            request=request,
        )

    async def _resolve_for_owner(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str | None,
        project_id: str,
        owner: EngramOwner | None,
        request: ResolveEngramsByEvidenceRefsRequest,
    ) -> ResolveEngramsByEvidenceRefsResult:
        cell_refs = {
            str(reference.id): (index, reference)
            for index, reference in enumerate(request.evidence_refs)
            if isinstance(reference, BrainCellResolutionRef)
        }
        edge_refs = {
            (str(reference.edge_id), str(reference.revision_id), reference.content_hash): (
                index,
                reference,
            )
            for index, reference in enumerate(request.evidence_refs)
            if not isinstance(reference, BrainCellResolutionRef)
        }
        row_limit = request.limit * len(request.evidence_refs)
        store = cast(_SqliteConnectionOwner, self)
        with store.get_sqlite_connection() as db:
            rows = [
                *self._cell_resolution_rows(
                    db,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    owner=owner,
                    cell_ids=tuple(cell_refs),
                    limit=row_limit,
                ),
                *self._edge_resolution_rows(
                    db,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    owner=owner,
                    edge_ids=tuple({key[0] for key in edge_refs}),
                    limit=row_limit,
                ),
            ]
        candidates: list[tuple[int, sqlite3.Row, EngramResolutionRef]] = []
        for row in rows:
            if str(row["dependency_kind"]) == "brain_cell":
                selected = cell_refs.get(str(row["dependency_id"]))
            else:
                selected = edge_refs.get(
                    (
                        str(row["dependency_id"]),
                        str(row["edge_revision_id"]),
                        str(row["content_hash"]),
                    )
                )
            if selected is None or not scope_allows_scope_path(request.scope, row["scope_path"]):
                continue
            candidates.append((selected[0], row, selected[1]))
        matches: list[ResolveEngramsByEvidenceRefsMatch] = []
        seen_engrams: set[str] = set()
        for _, row, reference in sorted(
            candidates, key=lambda item: (item[0], str(item[1]["engram_id"]))
        ):
            engram_id = str(row["engram_id"])
            if engram_id in seen_engrams:
                continue
            seen_engrams.add(engram_id)
            try:
                matches.append(
                    ResolveEngramsByEvidenceRefsMatch.model_validate(
                        {
                            "engram_id": engram_id,
                            "revision": row["revision"],
                            "matched_ref": reference.model_dump(mode="json"),
                            "lifecycle": "active",
                            "eligibility": {
                                "eligible": True,
                                "reason": "provisional",
                                "policy_version": row["cap_policy_version"],
                            },
                            "source_hash": row["source_hash"],
                            "visibility": row["visibility"],
                        }
                    )
                )
            except (TypeError, ValueError) as exc:
                raise BrainValidationError("persisted Engram resolver row is invalid") from exc
            if len(matches) == request.limit:
                break
        return ResolveEngramsByEvidenceRefsResult(matches=tuple(matches))

    @staticmethod
    def _cell_resolution_rows(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str,
        owner: EngramOwner | None,
        cell_ids: tuple[str, ...],
        limit: int,
    ) -> list[sqlite3.Row]:
        if not cell_ids:
            return []
        ids = ", ".join("?" for _ in cell_ids)
        owner_filter = (
            "engram.owner_user_id = ? AND engram.project_id = ?"
            if owner is None
            else "engram.owner_kind = ? AND engram.owner_id = ?"
        )
        dependency_project_filter = (
            "AND dependency.project_id = ? " if owner is None or owner.kind == "project" else ""
        )
        owner_values: tuple[str, ...] = (
            (user_id or "", project_id) if owner is None else (owner.kind, owner.id)
        )
        project_values: tuple[str, ...] = (project_id,) if dependency_project_filter else ()
        return list(
            db.execute(
                f"""
                SELECT dependency.dependency_kind, dependency.dependency_id,
                       dependency.edge_revision_id, dependency.content_hash,
                       engram.engram_id, revision.revision, revision.source_hash,
                       revision.cap_policy_version, revision.scope_path, revision.visibility
                FROM engram_dependencies AS dependency
                JOIN engrams AS engram
                  ON engram.tenant_id = dependency.tenant_id
                 AND engram.engram_id = dependency.engram_id
                 AND engram.current_revision = dependency.revision
                JOIN engram_revisions AS revision
                  ON revision.tenant_id = engram.tenant_id
                 AND revision.engram_id = engram.engram_id
                 AND revision.revision = engram.current_revision
                JOIN cells AS cell
                  ON cell.tenant_id = dependency.tenant_id AND cell.id = dependency.dependency_id
                JOIN cell_sources AS source
                  ON source.tenant_id = cell.tenant_id AND source.source_id = cell.source_id
                JOIN cell_source_revisions AS source_revision
                  ON source_revision.tenant_id = source.tenant_id
                 AND source_revision.source_id = source.source_id
                 AND source_revision.revision_id = source.current_revision_id
                JOIN cell_source_revision_cells AS manifest
                  ON manifest.tenant_id = source.tenant_id AND manifest.source_id = source.source_id
                 AND manifest.revision_id = source.current_revision_id AND manifest.cell_id = cell.id
                 AND manifest.record_key = cell.source_record_key AND manifest.content_hash = cell.content_hash
                WHERE dependency.tenant_id = ? {dependency_project_filter}
                  AND dependency.dependency_kind = 'brain_cell' AND dependency.dependency_id IN ({ids})
                  AND {owner_filter} AND engram.lifecycle = 'active'
                  AND engram.eligibility = 'provisional' AND revision.lifecycle = 'active'
                  AND revision.eligibility = 'provisional' AND source.state = 'active'
                  AND cell.source_revision_id = source.current_revision_id
                  AND dependency.source_id = cell.source_id
                  AND dependency.source_revision_id = cell.source_revision_id
                  AND dependency.source_content_hash = cell.content_hash
                  AND dependency.source_manifest_hash = source_revision.manifest_hash
                  AND NOT EXISTS (
                    SELECT 1 FROM engram_dependencies AS all_dependency
                    WHERE all_dependency.tenant_id = dependency.tenant_id
                      AND all_dependency.engram_id = dependency.engram_id
                      AND all_dependency.revision = dependency.revision
                      AND (
                        (all_dependency.dependency_kind = 'brain_cell' AND NOT EXISTS (
                            SELECT 1 FROM cells AS checked_cell
                            JOIN cell_sources AS checked_source
                              ON checked_source.tenant_id = checked_cell.tenant_id
                             AND checked_source.source_id = checked_cell.source_id
                            JOIN cell_source_revisions AS checked_revision
                              ON checked_revision.tenant_id = checked_source.tenant_id
                             AND checked_revision.source_id = checked_source.source_id
                             AND checked_revision.revision_id = checked_source.current_revision_id
                            JOIN cell_source_revision_cells AS checked_manifest
                              ON checked_manifest.tenant_id = checked_source.tenant_id
                             AND checked_manifest.source_id = checked_source.source_id
                             AND checked_manifest.revision_id = checked_source.current_revision_id
                             AND checked_manifest.cell_id = checked_cell.id
                             AND checked_manifest.record_key = checked_cell.source_record_key
                             AND checked_manifest.content_hash = checked_cell.content_hash
                            WHERE checked_cell.tenant_id = all_dependency.tenant_id
                              AND checked_cell.id = all_dependency.dependency_id
                              AND checked_source.state = 'active'
                              AND checked_cell.source_revision_id = checked_source.current_revision_id
                              AND all_dependency.source_id = checked_cell.source_id
                              AND all_dependency.source_revision_id = checked_cell.source_revision_id
                              AND all_dependency.source_content_hash = checked_cell.content_hash
                              AND all_dependency.source_manifest_hash = checked_revision.manifest_hash
                        ))
                        OR (all_dependency.dependency_kind = 'cell_edge_revision' AND NOT EXISTS (
                            SELECT 1 FROM cell_edges AS checked_edge
                            JOIN cell_edge_revisions AS checked_edge_revision
                              ON checked_edge_revision.tenant_id = checked_edge.tenant_id
                             AND checked_edge_revision.edge_id = checked_edge.edge_id
                             AND checked_edge_revision.revision_id = checked_edge.current_revision_id
                            WHERE checked_edge.tenant_id = all_dependency.tenant_id
                              AND checked_edge.edge_id = all_dependency.dependency_id
                              AND all_dependency.edge_revision_id = checked_edge_revision.revision_id
                              AND all_dependency.content_hash = checked_edge_revision.content_hash
                              AND all_dependency.source_cell_id = checked_edge_revision.source_cell_id
                              AND all_dependency.target_cell_id = checked_edge_revision.target_cell_id
                        ))
                      )
                  )
                ORDER BY dependency.dependency_id, engram.engram_id LIMIT ?
                """,
                (tenant_id, *project_values, *cell_ids, *owner_values, limit),
            ).fetchall()
        )

    @staticmethod
    def _edge_resolution_rows(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str,
        owner: EngramOwner | None,
        edge_ids: tuple[str, ...],
        limit: int,
    ) -> list[sqlite3.Row]:
        if not edge_ids:
            return []
        ids = ", ".join("?" for _ in edge_ids)
        owner_filter = (
            "engram.owner_user_id = ? AND engram.project_id = ?"
            if owner is None
            else "engram.owner_kind = ? AND engram.owner_id = ?"
        )
        dependency_project_filter = (
            "AND dependency.project_id = ? " if owner is None or owner.kind == "project" else ""
        )
        owner_values: tuple[str, ...] = (
            (user_id or "", project_id) if owner is None else (owner.kind, owner.id)
        )
        project_values: tuple[str, ...] = (project_id,) if dependency_project_filter else ()
        return list(
            db.execute(
                f"""
                SELECT dependency.dependency_kind, dependency.dependency_id,
                       dependency.edge_revision_id, dependency.content_hash,
                       engram.engram_id, revision.revision, revision.source_hash,
                       revision.cap_policy_version, revision.scope_path, revision.visibility
                FROM engram_dependencies AS dependency
                JOIN engrams AS engram
                  ON engram.tenant_id = dependency.tenant_id
                 AND engram.engram_id = dependency.engram_id
                 AND engram.current_revision = dependency.revision
                JOIN engram_revisions AS revision
                  ON revision.tenant_id = engram.tenant_id
                 AND revision.engram_id = engram.engram_id
                 AND revision.revision = engram.current_revision
                JOIN cell_edges AS edge
                  ON edge.tenant_id = dependency.tenant_id AND edge.edge_id = dependency.dependency_id
                JOIN cell_edge_revisions AS edge_revision
                  ON edge_revision.tenant_id = edge.tenant_id AND edge_revision.edge_id = edge.edge_id
                 AND edge_revision.revision_id = edge.current_revision_id
                WHERE dependency.tenant_id = ? {dependency_project_filter}
                  AND dependency.dependency_kind = 'cell_edge_revision'
                  AND dependency.dependency_id IN ({ids}) AND {owner_filter}
                  AND engram.lifecycle = 'active' AND engram.eligibility = 'provisional'
                  AND revision.lifecycle = 'active' AND revision.eligibility = 'provisional'
                  AND dependency.edge_revision_id = edge_revision.revision_id
                  AND dependency.content_hash = edge_revision.content_hash
                  AND dependency.source_cell_id = edge_revision.source_cell_id
                  AND dependency.target_cell_id = edge_revision.target_cell_id
                  AND NOT EXISTS (
                    SELECT 1 FROM engram_dependencies AS all_dependency
                    WHERE all_dependency.tenant_id = dependency.tenant_id
                      AND all_dependency.engram_id = dependency.engram_id
                      AND all_dependency.revision = dependency.revision
                      AND all_dependency.dependency_kind = 'cell_edge_revision'
                      AND NOT EXISTS (
                        SELECT 1 FROM cell_edges AS checked_edge
                        JOIN cell_edge_revisions AS checked_edge_revision
                          ON checked_edge_revision.tenant_id = checked_edge.tenant_id
                         AND checked_edge_revision.edge_id = checked_edge.edge_id
                         AND checked_edge_revision.revision_id = checked_edge.current_revision_id
                        WHERE checked_edge.tenant_id = all_dependency.tenant_id
                          AND checked_edge.edge_id = all_dependency.dependency_id
                          AND all_dependency.edge_revision_id = checked_edge_revision.revision_id
                          AND all_dependency.content_hash = checked_edge_revision.content_hash
                          AND all_dependency.source_cell_id = checked_edge_revision.source_cell_id
                          AND all_dependency.target_cell_id = checked_edge_revision.target_cell_id
                      )
                  )
                  AND NOT EXISTS (
                    SELECT 1 FROM engram_dependencies AS all_dependency
                    WHERE all_dependency.tenant_id = dependency.tenant_id
                      AND all_dependency.engram_id = dependency.engram_id
                      AND all_dependency.revision = dependency.revision
                      AND all_dependency.dependency_kind = 'brain_cell'
                      AND NOT EXISTS (
                        SELECT 1 FROM cells AS checked_cell
                        JOIN cell_sources AS checked_source
                          ON checked_source.tenant_id = checked_cell.tenant_id
                         AND checked_source.source_id = checked_cell.source_id
                        JOIN cell_source_revisions AS checked_revision
                          ON checked_revision.tenant_id = checked_source.tenant_id
                         AND checked_revision.source_id = checked_source.source_id
                         AND checked_revision.revision_id = checked_source.current_revision_id
                        JOIN cell_source_revision_cells AS checked_manifest
                          ON checked_manifest.tenant_id = checked_source.tenant_id
                         AND checked_manifest.source_id = checked_source.source_id
                         AND checked_manifest.revision_id = checked_source.current_revision_id
                         AND checked_manifest.cell_id = checked_cell.id
                         AND checked_manifest.record_key = checked_cell.source_record_key
                         AND checked_manifest.content_hash = checked_cell.content_hash
                        WHERE checked_cell.tenant_id = all_dependency.tenant_id
                          AND checked_cell.id = all_dependency.dependency_id
                          AND checked_source.state = 'active'
                          AND checked_cell.source_revision_id = checked_source.current_revision_id
                          AND all_dependency.source_id = checked_cell.source_id
                          AND all_dependency.source_revision_id = checked_cell.source_revision_id
                          AND all_dependency.source_content_hash = checked_cell.content_hash
                          AND all_dependency.source_manifest_hash = checked_revision.manifest_hash
                      )
                  )
                ORDER BY dependency.dependency_id, engram.engram_id LIMIT ?
                """,
                (tenant_id, *project_values, *edge_ids, *owner_values, limit),
            ).fetchall()
        )


__all__ = ("EngramResolutionMixin",)
