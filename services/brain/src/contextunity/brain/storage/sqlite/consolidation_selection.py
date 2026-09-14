"""SQLite automatic full-union evidence selection for BrainDreamer."""

from __future__ import annotations

import sqlite3

from contextunity.core.engrams import EngramEvidenceRef
from contextunity.core.search_cells import SearchScope

from contextunity.brain.consolidation.evidence_selection import (
    automatic_evidence_union,
    brain_cell_reference,
    brain_synapse_reference,
    cell_edge_revision_reference,
    debug_case_reference,
    execution_trace_artifact_reference,
    execution_trace_reference,
    final_verdict_reference,
)
from contextunity.brain.core.exceptions import BrainStorageError, BrainValidationError
from contextunity.brain.engrams.edge_evidence import sqlite_dependencies
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner_evidence import resolve_sqlite_owner_evidence
from contextunity.brain.engrams.provenance import scope_allows_scope_path
from contextunity.brain.storage.currentness import cell_currentness_sql

from .connection import SqliteConnectionMixin


class SqliteConsolidationSelectionMixin(SqliteConnectionMixin):
    """Select only currently resolvable evidence before a consolidation ledger write."""

    async def select_consolidation_evidence(
        self,
        *,
        subject: EngramVerifiedSubject,
        scope: SearchScope,
        max_candidates: int,
    ) -> tuple[EngramEvidenceRef, ...]:
        """Return one tenant/project/visibility-fenced deterministic evidence union."""
        tenant_id, user_id, project_id = subject.row_keys()
        try:
            with self._get_connection() as db:
                references = self._candidate_references(
                    db,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    scope=scope,
                    max_candidates=max_candidates,
                )
                eligible = tuple(
                    reference
                    for reference in references
                    if self._is_eligible(
                        db,
                        subject=subject,
                        tenant_id=tenant_id,
                        user_id=user_id,
                        project_id=project_id,
                        scope=scope,
                        reference=reference,
                    )
                )
        except sqlite3.Error as exc:
            raise BrainStorageError(
                "consolidation evidence selection backend is unavailable"
            ) from exc
        return automatic_evidence_union(eligible, max_candidates=max_candidates)

    def _candidate_references(
        self,
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        scope: SearchScope,
        max_candidates: int,
    ) -> tuple[EngramEvidenceRef, ...]:
        references: list[EngramEvidenceRef] = []
        references.extend(
            brain_cell_reference(row)
            for row in self._query_cells(
                db, tenant_id=tenant_id, user_id=user_id, scope=scope, limit=max_candidates
            )
        )
        references.extend(
            cell_edge_revision_reference(row)
            for row in self._query_cell_edges(
                db, tenant_id=tenant_id, user_id=user_id, scope=scope, limit=max_candidates
            )
        )
        references.extend(
            brain_synapse_reference(row)
            for row in self._query_synapses(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                scope=scope,
                limit=max_candidates,
            )
        )
        references.extend(
            final_verdict_reference(row)
            for row in self._query_terminal_traces(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                limit=max_candidates,
                final_verdict=True,
            )
        )
        references.extend(
            execution_trace_reference(row)
            for row in self._query_terminal_traces(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                limit=max_candidates,
                final_verdict=False,
            )
        )
        references.extend(
            debug_case_reference(row)
            for row in self._query_debug_cases(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                limit=max_candidates,
            )
        )
        references.extend(
            execution_trace_artifact_reference(
                row, tenant_id=tenant_id, user_id=user_id, project_id=project_id
            )
            for row in self._query_trace_artifacts(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                limit=max_candidates,
            )
        )
        return tuple(references)

    @staticmethod
    def _is_eligible(
        db: sqlite3.Connection,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        scope: SearchScope,
        reference: EngramEvidenceRef,
    ) -> bool:
        try:
            if reference.kind in {"brain_cell", "cell_edge_revision"}:
                resolved = sqlite_dependencies(
                    db,
                    subject=subject,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    linked_cell_ids=(),
                    evidence_refs=(reference,),
                    target_scope=scope,
                )
                return all(
                    scope_allows_scope_path(scope, dependency.scope_path)
                    for dependency in resolved.current_dependencies
                )
            _ = resolve_sqlite_owner_evidence(
                db,
                subject=subject,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                requested_scope=scope,
                reference=reference,
            )
        except BrainValidationError:
            return False
        return True

    @staticmethod
    def _query_cells(
        db: sqlite3.Connection, *, tenant_id: str, user_id: str, scope: SearchScope, limit: int
    ) -> list[dict[str, object]]:
        scope_sql, scope_params = _scope_sql("cell", scope)
        rows = db.execute(
            "SELECT cell.id FROM cells AS cell WHERE cell.tenant_id = ? "
            f"AND {_visibility_sql('cell')} AND {cell_currentness_sql('cell')} "
            f"AND {scope_sql} ORDER BY cell.id LIMIT ?",
            (tenant_id, user_id, *scope_params, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _query_cell_edges(
        db: sqlite3.Connection, *, tenant_id: str, user_id: str, scope: SearchScope, limit: int
    ) -> list[dict[str, object]]:
        source_scope, source_params = _scope_sql("source_cell", scope)
        target_scope, target_params = _scope_sql("target_cell", scope)
        rows = db.execute(
            "SELECT edge.edge_id, revision.revision_id, revision.content_hash "
            "FROM cell_edges AS edge JOIN cell_edge_revisions AS revision "
            "ON revision.tenant_id = edge.tenant_id AND revision.edge_id = edge.edge_id "
            "AND revision.revision_id = edge.current_revision_id "
            "JOIN cells AS source_cell ON source_cell.tenant_id = edge.tenant_id "
            "AND source_cell.id = edge.source_cell_id "
            "JOIN cells AS target_cell ON target_cell.tenant_id = edge.tenant_id "
            "AND target_cell.id = edge.target_cell_id "
            "WHERE edge.tenant_id = ? "
            f"AND {_visibility_sql('source_cell')} AND {_visibility_sql('target_cell')} "
            f"AND {cell_currentness_sql('source_cell')} AND {cell_currentness_sql('target_cell')} "
            f"AND {source_scope} AND {target_scope} ORDER BY edge.edge_id, revision.revision_id LIMIT ?",
            (tenant_id, user_id, user_id, *source_params, *target_params, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _query_synapses(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        scope: SearchScope,
        limit: int,
    ) -> list[dict[str, object]]:
        scope_sql, scope_params = _scope_sql("synapse", scope)
        rows = db.execute(
            "SELECT synapse.id FROM synapses AS synapse JOIN execution_traces AS trace "
            "ON trace.tenant_id = synapse.tenant_id AND trace.graph_run_id = synapse.graph_run_id "
            "WHERE synapse.tenant_id = ? AND synapse.status IN ('active', 'confirmed') "
            f"AND {scope_sql} AND {_terminal_trace_sql('trace')} "
            "AND trace.user_id = ? AND json_extract(trace.metadata, '$.project_id') = ? "
            "ORDER BY synapse.id LIMIT ?",
            (tenant_id, *scope_params, user_id, project_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _query_terminal_traces(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        limit: int,
        final_verdict: bool,
    ) -> list[dict[str, object]]:
        verdict_sql = (
            "AND json_type(trace.final_verdict) = 'object' AND trace.final_verdict <> '{}' "
            if final_verdict
            else ""
        )
        rows = db.execute(
            "SELECT trace.id FROM execution_traces AS trace WHERE trace.tenant_id = ? "
            f"AND {_terminal_trace_sql('trace')} AND trace.user_id = ? "
            "AND json_extract(trace.metadata, '$.project_id') = ? "
            f"{verdict_sql}ORDER BY trace.id LIMIT ?",
            (tenant_id, user_id, project_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _query_debug_cases(
        db: sqlite3.Connection, *, tenant_id: str, user_id: str, project_id: str, limit: int
    ) -> list[dict[str, object]]:
        rows = db.execute(
            "SELECT debug_case.case_id, occurrence.occurrence_id FROM debug_cases AS debug_case "
            "JOIN debug_case_occurrences AS occurrence ON occurrence.tenant_id = debug_case.tenant_id "
            "AND occurrence.case_id = debug_case.case_id JOIN execution_traces AS trace "
            "ON trace.tenant_id = occurrence.tenant_id AND trace.id = occurrence.trace_id "
            "AND trace.graph_run_id = occurrence.graph_run_id WHERE debug_case.tenant_id = ? "
            f"AND {_terminal_trace_sql('trace')} AND trace.user_id = ? "
            "AND json_extract(trace.metadata, '$.project_id') = ? "
            "ORDER BY debug_case.case_id, occurrence.occurrence_id LIMIT ?",
            (tenant_id, user_id, project_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _query_trace_artifacts(
        db: sqlite3.Connection, *, tenant_id: str, user_id: str, project_id: str, limit: int
    ) -> list[dict[str, object]]:
        rows = db.execute(
            "SELECT artifact.artifact_id, artifact.trace_id, artifact.graph_run_id, artifact.invocation_id, "
            "artifact.provider_attempt_id, artifact.storage_state, artifact.content_digest, "
            "artifact.request_bytes, artifact.response_bytes FROM execution_trace_artifacts AS artifact "
            "JOIN execution_traces AS trace ON trace.tenant_id = artifact.tenant_id "
            "AND trace.id = artifact.trace_id AND trace.graph_run_id = artifact.graph_run_id "
            "WHERE artifact.tenant_id = ? AND artifact.project_id = ? "
            "AND artifact.content_schema = 'contextunity.model-io-content/v1' "
            "AND artifact.capture_state = 'captured' "
            "AND artifact.storage_state IN ('hot', 'archiving', 'cold', 'restoring', 'purging') "
            f"AND {_terminal_trace_sql('trace')} AND trace.user_id = ? "
            "AND json_extract(trace.metadata, '$.project_id') = ? "
            "ORDER BY artifact.artifact_id LIMIT ?",
            (tenant_id, project_id, user_id, project_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]


def _visibility_sql(alias: str) -> str:
    return f"({alias}.visibility IN ('tenant', 'public') OR {alias}.user_id = ?)"


def _scope_sql(alias: str, scope: SearchScope) -> tuple[str, tuple[object, ...]]:
    if scope.mode == "tenant":
        return "1 = 1", ()
    if scope.path is None:
        return "0 = 1", ()
    if scope.mode == "exact":
        return f"{alias}.scope_path = ?", (scope.path,)
    if scope.max_depth is None:
        return "0 = 1", ()
    max_segments = len(scope.path.split(".")) + scope.max_depth
    return (
        f"({alias}.scope_path = ? OR (substr({alias}.scope_path, 1, length(?) + 1) = ? || '.' "
        f"AND length({alias}.scope_path) - length(replace({alias}.scope_path, '.', '')) + 1 <= ?))",
        (scope.path, scope.path, scope.path, max_segments),
    )


def _terminal_trace_sql(alias: str) -> str:
    return (
        f"{alias}.terminal_status IN ('succeeded', 'failed', 'cancelled') "
        f"AND length({alias}.payload_digest) = 64 AND {alias}.payload_digest NOT GLOB '*[^0-9a-f]*'"
    )


__all__ = ("SqliteConsolidationSelectionMixin",)
