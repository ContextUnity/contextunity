"""RLS-backed set-based reverse resolution for active Engram evidence."""

from __future__ import annotations

from collections.abc import Awaitable
from contextlib import AbstractAsyncContextManager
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

from .helpers import PgConnection, fetch_all_normalized

_ENGRAM_DEPENDENCIES_CURRENT_SQL = """
AND NOT EXISTS (
    SELECT 1
    FROM engram_dependencies AS current_dependency
    WHERE current_dependency.tenant_id = d.tenant_id
      AND current_dependency.engram_id = d.engram_id
      AND current_dependency.revision = d.revision
      AND (
        (current_dependency.dependency_kind = 'brain_cell' AND NOT EXISTS (
            SELECT 1
            FROM cells AS current_cell
            JOIN cell_sources AS current_source
              ON current_source.tenant_id = current_cell.tenant_id
             AND current_source.source_id = current_cell.source_id
            JOIN cell_source_revisions AS current_source_revision
              ON current_source_revision.tenant_id = current_source.tenant_id
             AND current_source_revision.source_id = current_source.source_id
             AND current_source_revision.revision_id = current_source.current_revision_id
            JOIN cell_source_revision_cells AS current_manifest
              ON current_manifest.tenant_id = current_source.tenant_id
             AND current_manifest.source_id = current_source.source_id
             AND current_manifest.revision_id = current_source.current_revision_id
             AND current_manifest.cell_id = current_cell.id
             AND current_manifest.record_key = current_cell.source_record_key
             AND current_manifest.content_hash = current_cell.content_hash
            WHERE current_cell.tenant_id = current_dependency.tenant_id
              AND current_cell.id::text = current_dependency.dependency_id
              AND current_source.state = 'active'
              AND current_cell.source_revision_id = current_source.current_revision_id
              AND current_dependency.source_id = current_cell.source_id::text
              AND current_dependency.source_revision_id = current_cell.source_revision_id::text
              AND current_dependency.source_content_hash = current_cell.content_hash
              AND current_dependency.source_manifest_hash = current_source_revision.manifest_hash
        ))
        OR (current_dependency.dependency_kind = 'cell_edge_revision' AND NOT EXISTS (
            SELECT 1
            FROM cell_edges AS current_edge
            JOIN cell_edge_revisions AS current_edge_revision
              ON current_edge_revision.tenant_id = current_edge.tenant_id
             AND current_edge_revision.edge_id = current_edge.edge_id
             AND current_edge_revision.revision_id = current_edge.current_revision_id
            WHERE current_edge.tenant_id = current_dependency.tenant_id
              AND current_edge.edge_id::text = current_dependency.dependency_id
              AND current_dependency.edge_revision_id = current_edge_revision.revision_id::text
              AND current_dependency.content_hash = current_edge_revision.content_hash
              AND current_dependency.source_cell_id = current_edge_revision.source_cell_id::text
              AND current_dependency.target_cell_id = current_edge_revision.target_cell_id::text
        ))
      )
)
"""


class _PostgresConnectionOwner(Protocol):
    """Connection seam supplied by the composed RLS-backed PostgreSQL store."""

    def tenant_connection(
        self, tenant_id: str, user_id: str | None = None
    ) -> Awaitable[AbstractAsyncContextManager[PgConnection]]: ...


class EngramResolutionMixin:
    """Use at most one bounded set query per closed evidence-reference kind."""

    async def resolve_engrams_by_evidence_refs(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        request: ResolveEngramsByEvidenceRefsRequest,
    ) -> ResolveEngramsByEvidenceRefsResult:
        """Return only current active matches under the transaction's RLS tenant binding."""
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
        """Resolve active service Engrams by their exact typed owner, independent of audit project."""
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
        store = cast(_PostgresConnectionOwner, self)
        async with await store.tenant_connection(tenant_id, user_id) as conn:
            cell_rows = await self._cell_rows(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                owner=owner,
                cell_ids=tuple(cell_refs),
                limit=row_limit,
            )
            edge_rows = await self._edge_rows(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                owner=owner,
                edge_ids=tuple({key[0] for key in edge_refs}),
                limit=row_limit,
            )
        candidates: list[tuple[int, dict[str, object], EngramResolutionRef]] = []
        for row in (*cell_rows, *edge_rows):
            if row.get("dependency_kind") == "brain_cell":
                selected = cell_refs.get(_text(row, "dependency_id"))
            else:
                selected = edge_refs.get(
                    (
                        _text(row, "dependency_id"),
                        _text(row, "edge_revision_id"),
                        _text(row, "content_hash"),
                    )
                )
            if selected is None or not scope_allows_scope_path(
                request.scope, _optional_text(row, "scope_path")
            ):
                continue
            candidates.append((selected[0], row, selected[1]))
        matches: list[ResolveEngramsByEvidenceRefsMatch] = []
        seen_engrams: set[str] = set()
        for _, row, reference in sorted(
            candidates, key=lambda item: (item[0], _text(item[1], "engram_id"))
        ):
            engram_id = _text(row, "engram_id")
            if engram_id in seen_engrams:
                continue
            seen_engrams.add(engram_id)
            try:
                matches.append(
                    ResolveEngramsByEvidenceRefsMatch.model_validate(
                        {
                            "engram_id": engram_id,
                            "revision": _positive_int(row, "revision"),
                            "matched_ref": reference.model_dump(mode="json"),
                            "lifecycle": "active",
                            "eligibility": {
                                "eligible": True,
                                "reason": "provisional",
                                "policy_version": _text(row, "cap_policy_version"),
                            },
                            "source_hash": _text(row, "source_hash"),
                            "visibility": _text(row, "visibility"),
                        }
                    )
                )
            except (TypeError, ValueError) as exc:
                raise BrainValidationError("persisted Engram resolver row is invalid") from exc
            if len(matches) == request.limit:
                break
        return ResolveEngramsByEvidenceRefsResult(matches=tuple(matches))

    async def _cell_rows(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str,
        owner: EngramOwner | None,
        cell_ids: tuple[str, ...],
        limit: int,
    ) -> list[dict[str, object]]:
        if not cell_ids:
            return []
        owner_filter = (
            "AND e.owner_user_id = %(user_id)s"
            if owner is None
            else "AND e.owner_kind = %(owner_kind)s AND e.owner_id = %(owner_id)s"
        )
        project_filter = "AND d.project_id = %(project_id)s" if owner is None else ""
        parameters: dict[str, object] = {
            "tenant_id": tenant_id,
            "ids": list(cell_ids),
            "limit": limit,
        }
        if owner is None:
            parameters.update({"user_id": user_id, "project_id": project_id})
        else:
            parameters.update({"owner_kind": owner.kind, "owner_id": owner.id})
        return await fetch_all_normalized(
            conn,
            f"""
            SELECT d.dependency_kind, d.dependency_id, d.edge_revision_id, d.content_hash,
                   e.engram_id::text AS engram_id, r.revision, r.source_hash,
                   r.cap_policy_version, r.scope_path::text AS scope_path, r.visibility
            FROM engram_dependencies AS d
            JOIN engrams AS e ON e.tenant_id = d.tenant_id AND e.engram_id = d.engram_id
              AND e.current_revision = d.revision
            JOIN engram_revisions AS r ON r.tenant_id = e.tenant_id AND r.engram_id = e.engram_id
              AND r.revision = e.current_revision
            JOIN cells AS c ON c.tenant_id = d.tenant_id AND c.id::text = d.dependency_id
            JOIN cell_sources AS s ON s.tenant_id = c.tenant_id AND s.source_id = c.source_id
            JOIN cell_source_revisions AS sr ON sr.tenant_id = s.tenant_id AND sr.source_id = s.source_id
              AND sr.revision_id = s.current_revision_id
            JOIN cell_source_revision_cells AS m ON m.tenant_id = s.tenant_id AND m.source_id = s.source_id
              AND m.revision_id = s.current_revision_id AND m.cell_id::text = c.id::text
              AND m.record_key = c.source_record_key AND m.content_hash = c.content_hash
            WHERE d.tenant_id = %(tenant_id)s {project_filter}
              AND d.dependency_kind = 'brain_cell' AND d.dependency_id = ANY(%(ids)s)
              {owner_filter} AND e.lifecycle = 'active' AND e.eligibility = 'provisional'
              AND r.lifecycle = 'active' AND r.eligibility = 'provisional' AND s.state = 'active'
              AND c.source_revision_id = s.current_revision_id AND d.source_id = s.source_id::text
              AND d.source_revision_id = c.source_revision_id::text
              AND d.source_content_hash = c.content_hash AND d.source_manifest_hash = sr.manifest_hash
              {_ENGRAM_DEPENDENCIES_CURRENT_SQL}
            ORDER BY d.dependency_id, e.engram_id LIMIT %(limit)s
            """,
            parameters,
        )

    async def _edge_rows(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str,
        owner: EngramOwner | None,
        edge_ids: tuple[str, ...],
        limit: int,
    ) -> list[dict[str, object]]:
        if not edge_ids:
            return []
        owner_filter = (
            "AND e.owner_user_id = %(user_id)s"
            if owner is None
            else "AND e.owner_kind = %(owner_kind)s AND e.owner_id = %(owner_id)s"
        )
        project_filter = "AND d.project_id = %(project_id)s" if owner is None else ""
        parameters: dict[str, object] = {
            "tenant_id": tenant_id,
            "ids": list(edge_ids),
            "limit": limit,
        }
        if owner is None:
            parameters.update({"user_id": user_id, "project_id": project_id})
        else:
            parameters.update({"owner_kind": owner.kind, "owner_id": owner.id})
        return await fetch_all_normalized(
            conn,
            f"""
            SELECT d.dependency_kind, d.dependency_id, d.edge_revision_id, d.content_hash,
                   e.engram_id::text AS engram_id, r.revision, r.source_hash,
                   r.cap_policy_version, r.scope_path::text AS scope_path, r.visibility
            FROM engram_dependencies AS d
            JOIN engrams AS e ON e.tenant_id = d.tenant_id AND e.engram_id = d.engram_id
              AND e.current_revision = d.revision
            JOIN engram_revisions AS r ON r.tenant_id = e.tenant_id AND r.engram_id = e.engram_id
              AND r.revision = e.current_revision
            JOIN cell_edges AS edge ON edge.tenant_id = d.tenant_id AND edge.edge_id::text = d.dependency_id
            JOIN cell_edge_revisions AS er ON er.tenant_id = edge.tenant_id AND er.edge_id = edge.edge_id
              AND er.revision_id = edge.current_revision_id
            WHERE d.tenant_id = %(tenant_id)s {project_filter}
              AND d.dependency_kind = 'cell_edge_revision' AND d.dependency_id = ANY(%(ids)s)
              {owner_filter} AND e.lifecycle = 'active' AND e.eligibility = 'provisional'
              AND r.lifecycle = 'active' AND r.eligibility = 'provisional'
              AND d.edge_revision_id = er.revision_id::text AND d.content_hash = er.content_hash
              AND d.source_cell_id = er.source_cell_id::text AND d.target_cell_id = er.target_cell_id::text
              {_ENGRAM_DEPENDENCIES_CURRENT_SQL}
            ORDER BY d.dependency_id, e.engram_id LIMIT %(limit)s
            """,
            parameters,
        )


def _text(row: dict[str, object], field: str) -> str:
    value = row.get(field)
    if isinstance(value, str):
        return value
    raise BrainValidationError(f"persisted Engram resolver {field} is invalid")


def _optional_text(row: dict[str, object], field: str) -> str | None:
    value = row.get(field)
    if value is None or isinstance(value, str):
        return value
    raise BrainValidationError(f"persisted Engram resolver {field} is invalid")


def _positive_int(row: dict[str, object], field: str) -> int:
    value = row.get(field)
    if isinstance(value, int) and not isinstance(value, bool) and value >= 1:
        return value
    raise BrainValidationError(f"persisted Engram resolver {field} is invalid")


__all__ = ("EngramResolutionMixin",)
