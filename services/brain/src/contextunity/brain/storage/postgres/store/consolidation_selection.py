"""PostgreSQL automatic full-union evidence selection for BrainDreamer."""

from __future__ import annotations

from contextunity.core.engrams import EngramEvidenceRef
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import JsonDict
from psycopg import Error as PsycopgError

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
from contextunity.brain.engrams.edge_evidence import postgres_dependencies
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner_evidence import resolve_postgres_owner_evidence
from contextunity.brain.engrams.provenance import scope_allows_scope_path
from contextunity.brain.storage.currentness import cell_currentness_sql

from ._cell_edges_common import scope_sql, visibility_sql
from .base import PostgresStoreBase
from .helpers import PgConnection, fetch_all


class PostgresConsolidationSelectionMixin(PostgresStoreBase):
    """Select only currently resolvable evidence under the established RLS context."""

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
            async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
                references = await self._candidate_references(
                    conn,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    scope=scope,
                    max_candidates=max_candidates,
                )
                eligible = [
                    reference
                    for reference in references
                    if await self._is_eligible(
                        conn,
                        subject=subject,
                        tenant_id=tenant_id,
                        user_id=user_id,
                        project_id=project_id,
                        scope=scope,
                        reference=reference,
                    )
                ]
        except PsycopgError as exc:
            raise BrainStorageError(
                "consolidation evidence selection backend is unavailable"
            ) from exc
        return automatic_evidence_union(eligible, max_candidates=max_candidates)

    async def _candidate_references(
        self,
        conn: PgConnection,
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
            for row in await self._query_cells(
                conn, tenant_id=tenant_id, user_id=user_id, scope=scope, limit=max_candidates
            )
        )
        references.extend(
            cell_edge_revision_reference(row)
            for row in await self._query_cell_edges(
                conn, tenant_id=tenant_id, user_id=user_id, scope=scope, limit=max_candidates
            )
        )
        references.extend(
            brain_synapse_reference(row)
            for row in await self._query_synapses(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                scope=scope,
                limit=max_candidates,
            )
        )
        references.extend(
            final_verdict_reference(row)
            for row in await self._query_terminal_traces(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                limit=max_candidates,
                final_verdict=True,
            )
        )
        references.extend(
            execution_trace_reference(row)
            for row in await self._query_terminal_traces(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                limit=max_candidates,
                final_verdict=False,
            )
        )
        references.extend(
            debug_case_reference(row)
            for row in await self._query_debug_cases(
                conn,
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
            for row in await self._query_trace_artifacts(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                limit=max_candidates,
            )
        )
        return tuple(references)

    @staticmethod
    async def _is_eligible(
        conn: PgConnection,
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
                resolved = await postgres_dependencies(
                    conn,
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
            _ = await resolve_postgres_owner_evidence(
                conn,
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
    async def _query_cells(
        conn: PgConnection, *, tenant_id: str, user_id: str, scope: SearchScope, limit: int
    ) -> list[JsonDict]:
        scope_clause, scope_params = scope_sql("cell", scope, "cell_scope")
        return await fetch_all(
            conn,
            "SELECT cell.id::text AS id FROM cells AS cell "
            "WHERE cell.tenant_id = %(tenant_id)s "
            f"AND {visibility_sql('cell')} AND {cell_currentness_sql('cell')} AND {scope_clause} "
            "ORDER BY cell.id LIMIT %(limit)s",
            {"tenant_id": tenant_id, "user_id": user_id, "limit": limit, **scope_params},
        )

    @staticmethod
    async def _query_cell_edges(
        conn: PgConnection, *, tenant_id: str, user_id: str, scope: SearchScope, limit: int
    ) -> list[JsonDict]:
        source_scope, source_params = scope_sql("source_cell", scope, "source_scope")
        target_scope, target_params = scope_sql("target_cell", scope, "target_scope")
        return await fetch_all(
            conn,
            "SELECT edge.edge_id::text AS edge_id, revision.revision_id::text AS revision_id, "
            "revision.content_hash FROM cell_edges AS edge JOIN cell_edge_revisions AS revision "
            "ON revision.tenant_id = edge.tenant_id AND revision.edge_id = edge.edge_id "
            "AND revision.revision_id = edge.current_revision_id JOIN cells AS source_cell "
            "ON source_cell.tenant_id = edge.tenant_id AND source_cell.id = edge.source_cell_id "
            "JOIN cells AS target_cell ON target_cell.tenant_id = edge.tenant_id "
            "AND target_cell.id = edge.target_cell_id WHERE edge.tenant_id = %(tenant_id)s "
            f"AND {visibility_sql('source_cell')} AND {visibility_sql('target_cell')} "
            f"AND {cell_currentness_sql('source_cell')} AND {cell_currentness_sql('target_cell')} "
            f"AND {source_scope} AND {target_scope} ORDER BY edge.edge_id, revision.revision_id "
            "LIMIT %(limit)s",
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "limit": limit,
                **source_params,
                **target_params,
            },
        )

    @staticmethod
    async def _query_synapses(
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        scope: SearchScope,
        limit: int,
    ) -> list[JsonDict]:
        scope_clause, scope_params = scope_sql("synapse", scope, "synapse_scope")
        return await fetch_all(
            conn,
            "SELECT synapse.id::text AS id FROM synapses AS synapse JOIN execution_traces AS trace "
            "ON trace.tenant_id = synapse.tenant_id "
            "AND trace.graph_run_id::text = synapse.graph_run_id::text "
            "WHERE synapse.tenant_id = %(tenant_id)s AND synapse.status IN ('active', 'confirmed') "
            f"AND {scope_clause} AND {_terminal_trace_sql('trace')} "
            "AND trace.user_id = %(user_id)s AND trace.metadata ->> 'project_id' = %(project_id)s "
            "ORDER BY synapse.id LIMIT %(limit)s",
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "project_id": project_id,
                "limit": limit,
                **scope_params,
            },
        )

    @staticmethod
    async def _query_terminal_traces(
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        limit: int,
        final_verdict: bool,
    ) -> list[JsonDict]:
        verdict_clause = "AND trace.final_verdict <> '{}'::jsonb " if final_verdict else ""
        return await fetch_all(
            conn,
            "SELECT trace.id::text AS id FROM execution_traces AS trace WHERE trace.tenant_id = %(tenant_id)s "
            f"AND {_terminal_trace_sql('trace')} AND trace.user_id = %(user_id)s "
            "AND trace.metadata ->> 'project_id' = %(project_id)s "
            f"{verdict_clause}ORDER BY trace.id LIMIT %(limit)s",
            {"tenant_id": tenant_id, "user_id": user_id, "project_id": project_id, "limit": limit},
        )

    @staticmethod
    async def _query_debug_cases(
        conn: PgConnection, *, tenant_id: str, user_id: str, project_id: str, limit: int
    ) -> list[JsonDict]:
        return await fetch_all(
            conn,
            "SELECT debug_case.case_id::text AS case_id, occurrence.occurrence_id::text AS occurrence_id "
            "FROM debug_cases AS debug_case JOIN debug_case_occurrences AS occurrence "
            "ON occurrence.tenant_id = debug_case.tenant_id AND occurrence.case_id = debug_case.case_id "
            "JOIN execution_traces AS trace ON trace.tenant_id = occurrence.tenant_id "
            "AND trace.id::text = occurrence.trace_id::text "
            "AND trace.graph_run_id::text = occurrence.graph_run_id::text "
            "WHERE debug_case.tenant_id = %(tenant_id)s "
            f"AND {_terminal_trace_sql('trace')} AND trace.user_id = %(user_id)s "
            "AND trace.metadata ->> 'project_id' = %(project_id)s "
            "ORDER BY debug_case.case_id, occurrence.occurrence_id LIMIT %(limit)s",
            {"tenant_id": tenant_id, "user_id": user_id, "project_id": project_id, "limit": limit},
        )

    @staticmethod
    async def _query_trace_artifacts(
        conn: PgConnection, *, tenant_id: str, user_id: str, project_id: str, limit: int
    ) -> list[JsonDict]:
        return await fetch_all(
            conn,
            "SELECT artifact.artifact_id::text AS artifact_id, artifact.trace_id::text AS trace_id, "
            "artifact.graph_run_id::text AS graph_run_id, artifact.invocation_id::text AS invocation_id, "
            "artifact.provider_attempt_id::text AS provider_attempt_id, artifact.storage_state, "
            "artifact.content_digest, artifact.request_bytes, artifact.response_bytes "
            "FROM execution_trace_artifacts AS artifact JOIN execution_traces AS trace "
            "ON trace.tenant_id = artifact.tenant_id AND trace.id::text = artifact.trace_id::text "
            "AND trace.graph_run_id::text = artifact.graph_run_id::text "
            "WHERE artifact.tenant_id = %(tenant_id)s AND artifact.project_id = %(project_id)s "
            "AND artifact.content_schema = 'contextunity.model-io-content/v1' "
            "AND artifact.capture_state = 'captured' "
            "AND artifact.storage_state IN ('hot', 'archiving', 'cold', 'restoring', 'purging') "
            f"AND {_terminal_trace_sql('trace')} AND trace.user_id = %(user_id)s "
            "AND trace.metadata ->> 'project_id' = %(project_id)s "
            "ORDER BY artifact.artifact_id LIMIT %(limit)s",
            {"tenant_id": tenant_id, "user_id": user_id, "project_id": project_id, "limit": limit},
        )


def _terminal_trace_sql(alias: str) -> str:
    return (
        f"{alias}.terminal_status IN ('succeeded', 'failed', 'cancelled') "
        f"AND length({alias}.payload_digest) = 64 "
        f"AND {alias}.payload_digest !~ '[^0-9a-f]'"
    )


__all__ = ("PostgresConsolidationSelectionMixin",)
