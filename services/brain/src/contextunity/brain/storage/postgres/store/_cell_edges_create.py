"""PostgreSQL CellEdge create transaction."""

from __future__ import annotations

from uuid import uuid4

from contextunity.core.cell_edges import (
    CELL_EDGE_FORMAT_VERSION,
    CellEdgeBatchItem,
    CellEdgeBatchResult,
    CellEdgeFaultCode,
    CellEdgeProjection,
    CellEdgeRevisionContent,
    CreateCellEdgesInput,
    cell_edge_command_bytes,
    cell_edge_command_digest,
    cell_edge_revision_content_hash,
    validate_cell_edge_command_replay,
)
from psycopg import Error as PsycopgError

from contextunity.brain.core.exceptions import (
    BrainCellDataContractError,
)

from ._cell_edges_common import (
    acquire_mutation_locks,
    reject,
    reject_faults,
)
from ._cell_edges_validation import PostgresCellEdgeValidationLayer
from .helpers import Json, execute, fetch_all, fetch_cell_edge_command


class PostgresCellEdgeCreateLayer(PostgresCellEdgeValidationLayer):
    async def create_cell_edges(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None = None,
        request: CreateCellEdgesInput,
    ) -> CellEdgeBatchResult:
        """Translate database failures into the portable batch-fault contract."""
        try:
            return await self._create_cell_edges(
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                request=request,
            )
        except PsycopgError:
            return reject(len(request.mutations), CellEdgeFaultCode.BACKEND_UNAVAILABLE)

    async def _create_cell_edges(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None,
        request: CreateCellEdgesInput,
    ) -> CellEdgeBatchResult:
        async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
            async with conn.transaction():
                lock_keys = {
                    f"cell-edge:command:{tenant_id}:{mutation.command_id}"
                    for mutation in request.mutations
                }
                lock_keys.update(
                    f"cell-edge:logical:{tenant_id}:{mutation.source_cell_id}:"
                    f"{mutation.target_cell_id}:{mutation.relation.value}"
                    for mutation in request.mutations
                )
                await acquire_mutation_locks(conn, lock_keys)
                projections: dict[int, CellEdgeProjection] = {}
                pending: list[tuple[str, str, CellEdgeRevisionContent, int]] = []
                record_commands: set[int] = set()
                faults: dict[int, CellEdgeFaultCode] = {}
                for index, mutation in enumerate(request.mutations):
                    if not await self._cell_visible(
                        conn,
                        tenant_id=tenant_id,
                        cell_id=str(mutation.source_cell_id),
                        user_id=user_id,
                        lock=True,
                    ) or not await self._cell_visible(
                        conn,
                        tenant_id=tenant_id,
                        cell_id=str(mutation.target_cell_id),
                        user_id=user_id,
                        lock=True,
                    ):
                        faults[index] = CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE
                        continue
                    owner_refs = (
                        mutation.evidence_refs
                        if mutation.review.review_ref is None
                        else (*mutation.evidence_refs, mutation.review.review_ref)
                    )
                    if owner_refs and not await self.resolve_cell_edge_evidence(
                        conn,
                        tenant_id=tenant_id,
                        user_id=user_id,
                        project_id=project_id,
                        refs=owner_refs,
                        lock=True,
                    ):
                        faults[index] = CellEdgeFaultCode.INVALID_EVIDENCE_REF
                        continue
                    command = await fetch_cell_edge_command(
                        conn, tenant_id=tenant_id, command_id=str(mutation.command_id)
                    )
                    if command is not None:
                        if command.get("semantic_digest") != cell_edge_command_digest(mutation):
                            faults[index] = CellEdgeFaultCode.IDEMPOTENCY_CONFLICT
                            continue
                        try:
                            projection = validate_cell_edge_command_replay(
                                mutation,
                                format_version=command.get("format_version"),
                                canonical_payload_bytes=command.get("canonical_payload_bytes"),
                                semantic_digest=command.get("semantic_digest"),
                                decision=command.get("decision"),
                                result_payload=command.get("result_payload"),
                            )
                        except ValueError:
                            faults[index] = CellEdgeFaultCode.INVALID_PAYLOAD
                            continue
                        if (
                            projection.tenant_id != tenant_id
                            or not await self._replay_projection_matches_revision(
                                conn,
                                tenant_id=tenant_id,
                                mutation=mutation,
                                projection=projection,
                            )
                        ):
                            faults[index] = CellEdgeFaultCode.INVALID_PAYLOAD
                            continue
                        projections[index] = projection
                        continue
                    content = CellEdgeRevisionContent(
                        source_cell_id=mutation.source_cell_id,
                        target_cell_id=mutation.target_cell_id,
                        relation=mutation.relation,
                        weight=mutation.weight,
                        evidence_refs=mutation.evidence_refs,
                        review=mutation.review,
                        origin="api",
                    )
                    existing = await fetch_all(
                        conn,
                        """
                        SELECT edge_id FROM cell_edges
                        WHERE tenant_id = %(tenant_id)s AND source_cell_id = %(source_cell_id)s
                          AND target_cell_id = %(target_cell_id)s AND relation = %(relation)s
                        """,
                        {
                            "tenant_id": tenant_id,
                            "source_cell_id": str(mutation.source_cell_id),
                            "target_cell_id": str(mutation.target_cell_id),
                            "relation": mutation.relation.value,
                        },
                    )
                    if existing:
                        current = await self._current(
                            conn, tenant_id=tenant_id, edge_id=str(existing[0]["edge_id"])
                        )
                        if current is None or current.get(
                            "content_hash"
                        ) != cell_edge_revision_content_hash(content):
                            faults[index] = CellEdgeFaultCode.LOGICAL_EDGE_EXISTS
                            continue
                        projections[index] = self._projection(current)
                        record_commands.add(index)
                        continue
                    pending.append((str(uuid4()), str(uuid4()), content, index))
                    record_commands.add(index)
                if faults:
                    return reject_faults(len(request.mutations), faults)
                for edge_id, revision_id, content, index in pending:
                    await execute(
                        conn,
                        """
                        INSERT INTO cell_edge_revisions
                          (tenant_id, edge_id, revision_id, revision_number, source_cell_id,
                           target_cell_id, relation, weight, evidence_refs, review, origin, content_hash)
                        VALUES (%(tenant_id)s, %(edge_id)s, %(revision_id)s, 1, %(source_cell_id)s,
                                %(target_cell_id)s, %(relation)s, %(weight)s, %(evidence_refs)s,
                                %(review)s, 'api', %(content_hash)s)
                        """,
                        {
                            "tenant_id": tenant_id,
                            "edge_id": edge_id,
                            "revision_id": revision_id,
                            "source_cell_id": str(content.source_cell_id),
                            "target_cell_id": str(content.target_cell_id),
                            "relation": content.relation.value,
                            "weight": content.weight,
                            "evidence_refs": Json(
                                [ref.model_dump(mode="json") for ref in content.evidence_refs]
                            ),
                            "review": Json(content.review.model_dump(mode="json")),
                            "content_hash": cell_edge_revision_content_hash(content),
                        },
                    )
                    await execute(
                        conn,
                        """
                        INSERT INTO cell_edges
                          (tenant_id, edge_id, source_cell_id, target_cell_id, relation, current_revision_id)
                        VALUES (%(tenant_id)s, %(edge_id)s, %(source_cell_id)s, %(target_cell_id)s,
                                %(relation)s, %(revision_id)s)
                        """,
                        {
                            "tenant_id": tenant_id,
                            "edge_id": edge_id,
                            "source_cell_id": str(content.source_cell_id),
                            "target_cell_id": str(content.target_cell_id),
                            "relation": content.relation.value,
                            "revision_id": revision_id,
                        },
                    )
                    current = await self._current(conn, tenant_id=tenant_id, edge_id=edge_id)
                    if current is None:
                        raise BrainCellDataContractError(
                            "CellEdge current revision disappeared after create"
                        )
                    projections[index] = self._projection(current)
                for index, mutation in enumerate(request.mutations):
                    if index not in record_commands:
                        continue
                    await execute(
                        conn,
                        """
                        INSERT INTO cell_edge_commands
                          (tenant_id, command_id, semantic_digest, format_version,
                           canonical_payload_bytes, decision, result_payload)
                        VALUES (%(tenant_id)s, %(command_id)s, %(semantic_digest)s,
                                %(format_version)s, %(canonical_payload_bytes)s, 'applied', %(result_payload)s)
                        """,
                        {
                            "tenant_id": tenant_id,
                            "command_id": str(mutation.command_id),
                            "semantic_digest": cell_edge_command_digest(mutation),
                            "format_version": CELL_EDGE_FORMAT_VERSION,
                            "canonical_payload_bytes": cell_edge_command_bytes(mutation),
                            "result_payload": Json(projections[index].model_dump(mode="json")),
                        },
                    )
        pending_indices = {entry[3] for entry in pending}
        return CellEdgeBatchResult(
            decision="applied",
            items=tuple(
                CellEdgeBatchItem(
                    input_index=index,
                    status="created" if index in pending_indices else "no_change",
                    edge=projections[index],
                )
                for index in range(len(request.mutations))
            ),
        )
