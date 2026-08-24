"""SQLite CellEdge create and revise transactions."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING
from uuid import uuid4

from contextunity.core.cell_edges import (
    CellEdgeBatchResult,
    CellEdgeFaultCode,
    CellEdgeProjection,
    CellEdgeRevisionContent,
    CellGraphEdge,
    CellGraphNode,
    CellRelation,
    CreateCellEdgesInput,
    ReviseCellEdgesInput,
    UuidCellEdgeEvidenceRef,
    cell_edge_command_digest,
)
from pydantic import TypeAdapter

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.graph_enrichment._models import DerivedDocumentGraphCellReceipt

from ._cell_edges_common import (
    encode_json,
    reject,
    reject_faults,
    utc_now,
)
from ._cell_edges_mutation_results import (
    applied_mutation_result,
    cell_edge_owner_refs,
    record_applied_command,
)
from ._cell_edges_validation import SqliteCellEdgeValidationLayer

_CELL_GRAPH_EDGE_BATCH = TypeAdapter(tuple[CellGraphEdge, ...])
_CELL_GRAPH_NODE_BATCH = TypeAdapter(tuple[CellGraphNode, ...])

if TYPE_CHECKING:
    from contextunity.brain._cell_edge_contracts import PreparedDocumentGraphCellEdgeCommand


class SqliteCellEdgeMutationLayer(SqliteCellEdgeValidationLayer):
    async def create_prepared_document_graph_cell_edges_in_transaction(
        self,
        *,
        transaction: object,
        prepared: PreparedDocumentGraphCellEdgeCommand,
        receipt: DerivedDocumentGraphCellReceipt,
    ) -> CellEdgeBatchResult:
        """Create prepared derived edges against canonical SQLite insertion results."""
        if not isinstance(transaction, sqlite3.Connection):
            raise BrainValidationError("document graph transaction is not a SQLite connection")
        authority = prepared.authority
        request = prepared.request
        if authority.tenant_id != request.tenant_id or authority.project_id is not None:
            return reject(len(request.mutations), CellEdgeFaultCode.PERMISSION_DENIED)
        if (
            receipt.tenant_id != authority.tenant_id
            or receipt.source_id != authority.source_id
            or receipt.source_revision_id != authority.source_revision_id
        ):
            return reject(len(request.mutations), CellEdgeFaultCode.PERMISSION_DENIED)
        if frozenset(item.cell_id for item in receipt.cells) != prepared.endpoint_ids:
            return reject(len(request.mutations), CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE)
        pending: list[tuple[str, str, CellEdgeRevisionContent, int]] = []
        projections: dict[int, CellEdgeProjection] = {}
        faults: dict[int, CellEdgeFaultCode] = {}
        for index, mutation in enumerate(request.mutations):
            if (
                mutation.relation is not CellRelation.RELATED_TO
                or len(mutation.evidence_refs) != 1
                or mutation.review.review_state != "not_required"
                or mutation.review.review_ref is not None
            ):
                faults[index] = CellEdgeFaultCode.INVALID_RELATION
                continue
            evidence = mutation.evidence_refs[0]
            if not isinstance(evidence, UuidCellEdgeEvidenceRef):
                faults[index] = CellEdgeFaultCode.INVALID_EVIDENCE_REF
                continue
            endpoints = (str(mutation.source_cell_id), str(mutation.target_cell_id))
            if any(
                transaction.execute(
                    "SELECT 1 FROM cells WHERE tenant_id = ? AND id = ? "
                    "AND user_id = ? AND source_type = 'document_graph' "
                    "AND source_id = ? AND source_revision_id = ? "
                    "AND source_record_key IS NOT NULL AND scope_path = ? AND visibility = ?",
                    (
                        authority.tenant_id,
                        cell_id,
                        authority.user_id,
                        str(authority.source_id),
                        str(authority.source_revision_id),
                        authority.source_scope_path,
                        authority.cell_visibility,
                    ),
                ).fetchone()
                is None
                for cell_id in endpoints
            ):
                faults[index] = CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE
                continue
            owner_refs = cell_edge_owner_refs(mutation.evidence_refs, mutation.review.review_ref)
            manifest = transaction.execute(
                "SELECT 1 FROM cell_source_revision_cells AS manifest "
                "JOIN cells AS cell ON cell.tenant_id = manifest.tenant_id "
                "AND cell.id = manifest.cell_id "
                "WHERE manifest.tenant_id = ? AND manifest.source_id = ? "
                "AND manifest.revision_id = ? AND manifest.cell_id = ? "
                "AND cell.user_id = ?",
                (
                    authority.tenant_id,
                    str(authority.source_id),
                    str(authority.source_revision_id),
                    str(evidence.id),
                    authority.user_id,
                ),
            ).fetchone()
            if (
                not self.resolve_cell_edge_evidence(
                    transaction,
                    tenant_id=authority.tenant_id,
                    user_id=authority.user_id,
                    project_id=None,
                    refs=owner_refs,
                )
                or manifest is None
            ):
                faults[index] = CellEdgeFaultCode.INVALID_EVIDENCE_REF
                continue
            command = transaction.execute(
                "SELECT semantic_digest, format_version, canonical_payload_bytes, decision, result_payload "
                "FROM cell_edge_commands WHERE tenant_id = ? AND command_id = ?",
                (authority.tenant_id, str(mutation.command_id)),
            ).fetchone()
            if command is not None:
                if command["semantic_digest"] != cell_edge_command_digest(mutation):
                    faults[index] = CellEdgeFaultCode.IDEMPOTENCY_CONFLICT
                    continue
                try:
                    projections[index] = self._command_projection(
                        transaction, command, tenant_id=authority.tenant_id, mutation=mutation
                    )
                except (TypeError, ValueError):
                    faults[index] = CellEdgeFaultCode.INVALID_PAYLOAD
                continue
            content = CellEdgeRevisionContent(
                source_cell_id=mutation.source_cell_id,
                target_cell_id=mutation.target_cell_id,
                relation=mutation.relation,
                weight=mutation.weight,
                evidence_refs=mutation.evidence_refs,
                review=mutation.review,
                origin="ingestion",
            )
            existing = transaction.execute(
                "SELECT edge_id FROM cell_edges WHERE tenant_id = ? AND source_cell_id = ? "
                "AND target_cell_id = ? AND relation = ?",
                (authority.tenant_id, *endpoints, mutation.relation.value),
            ).fetchone()
            if existing is not None:
                current = self._load_current_edge(
                    transaction, tenant_id=authority.tenant_id, edge_id=str(existing["edge_id"])
                )
                if current is None or current["content_hash"] != self._state_digest(content):
                    faults[index] = CellEdgeFaultCode.LOGICAL_EDGE_EXISTS
                    continue
                projections[index] = self._projection_from_row(current)
                continue
            pending.append((str(uuid4()), str(uuid4()), content, index))
        if faults:
            return reject_faults(len(request.mutations), faults)
        now = utc_now()
        for edge_id, revision_id, content, index in pending:
            evidence = encode_json([ref.model_dump(mode="json") for ref in content.evidence_refs])
            review = encode_json(content.review.model_dump(mode="json"))
            transaction.execute(
                "INSERT INTO cell_edge_revisions "
                "(tenant_id, edge_id, revision_id, revision_number, source_cell_id, target_cell_id, "
                "relation, weight, evidence_refs, review, origin, content_hash, created_at) "
                "VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, 'ingestion', ?, ?)",
                (
                    authority.tenant_id,
                    edge_id,
                    revision_id,
                    str(content.source_cell_id),
                    str(content.target_cell_id),
                    content.relation.value,
                    content.weight,
                    evidence,
                    review,
                    self._state_digest(content),
                    now.isoformat(),
                ),
            )
            transaction.execute(
                "INSERT INTO cell_edges (tenant_id, edge_id, source_cell_id, target_cell_id, relation, "
                "current_revision_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    authority.tenant_id,
                    edge_id,
                    str(content.source_cell_id),
                    str(content.target_cell_id),
                    content.relation.value,
                    revision_id,
                    now.isoformat(),
                    now.isoformat(),
                ),
            )
            current = self._load_current_edge(
                transaction, tenant_id=authority.tenant_id, edge_id=edge_id
            )
            if current is None:
                raise BrainValidationError("document graph edge was not persisted")
            projections[index] = self._projection_from_row(current)
        for index, mutation in enumerate(request.mutations):
            record_applied_command(
                transaction,
                tenant_id=authority.tenant_id,
                mutation=mutation,
                projection=projections[index],
            )
        pending_indices = {entry[3] for entry in pending}
        return applied_mutation_result(
            count=len(request.mutations),
            changed_indices=pending_indices,
            projections=projections,
            changed_status="created",
        )

    async def create_cell_edges(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None = None,
        request: CreateCellEdgesInput,
        _reconcile_unique_conflict: bool = True,
    ) -> CellEdgeBatchResult:
        now = utc_now()
        with self._get_connection() as db:
            try:
                db.execute("BEGIN IMMEDIATE")
            except sqlite3.Error:
                return reject(len(request.mutations), CellEdgeFaultCode.BACKEND_UNAVAILABLE)
            pending: list[tuple[str, str, CellEdgeRevisionContent, int]] = []
            no_change: dict[int, CellEdgeProjection] = {}
            record_commands: set[int] = set()
            faults: dict[int, CellEdgeFaultCode] = {}
            for index, mutation in enumerate(request.mutations):
                source = str(mutation.source_cell_id)
                target = str(mutation.target_cell_id)
                if not self._endpoint_is_visible(
                    db, tenant_id=tenant_id, cell_id=source, user_id=user_id
                ) or not self._endpoint_is_visible(
                    db, tenant_id=tenant_id, cell_id=target, user_id=user_id
                ):
                    faults[index] = CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE
                    continue
                owner_refs = cell_edge_owner_refs(
                    mutation.evidence_refs, mutation.review.review_ref
                )
                if owner_refs and not self.resolve_cell_edge_evidence(
                    db,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    refs=owner_refs,
                ):
                    faults[index] = CellEdgeFaultCode.INVALID_EVIDENCE_REF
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
                digest = self._state_digest(content)
                command_id = str(mutation.command_id)
                command = db.execute(
                    "SELECT semantic_digest, format_version, canonical_payload_bytes, "
                    "decision, result_payload FROM cell_edge_commands "
                    "WHERE tenant_id = ? AND command_id = ?",
                    (tenant_id, command_id),
                ).fetchone()
                if command is not None:
                    if command["semantic_digest"] != cell_edge_command_digest(mutation):
                        faults[index] = CellEdgeFaultCode.IDEMPOTENCY_CONFLICT
                        continue
                    try:
                        no_change[index] = self._command_projection(
                            db, command, tenant_id=tenant_id, mutation=mutation
                        )
                    except (TypeError, ValueError):
                        faults[index] = CellEdgeFaultCode.INVALID_PAYLOAD
                    continue
                existing = db.execute(
                    "SELECT edge_id FROM cell_edges "
                    "WHERE tenant_id = ? AND source_cell_id = ? AND target_cell_id = ? AND relation = ?",
                    (tenant_id, source, target, mutation.relation.value),
                ).fetchone()
                if existing is not None:
                    current = self._load_current_edge(
                        db, tenant_id=tenant_id, edge_id=str(existing["edge_id"])
                    )
                    if current is None or current["content_hash"] != digest:
                        faults[index] = CellEdgeFaultCode.LOGICAL_EDGE_EXISTS
                        continue
                    no_change[index] = self._projection_from_row(current)
                    record_commands.add(index)
                    continue
                pending.append((str(uuid4()), str(uuid4()), content, index))
                record_commands.add(index)

            if faults:
                db.rollback()
                return reject_faults(len(request.mutations), faults)
            try:
                for edge_id, revision_id, content, index in pending:
                    evidence = encode_json(
                        [ref.model_dump(mode="json") for ref in content.evidence_refs]
                    )
                    review = encode_json(content.review.model_dump(mode="json"))
                    db.execute(
                        "INSERT INTO cell_edge_revisions "
                        "(tenant_id, edge_id, revision_id, revision_number, source_cell_id, target_cell_id, relation, weight, evidence_refs, review, origin, content_hash, created_at) "
                        "VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, 'api', ?, ?)",
                        (
                            tenant_id,
                            edge_id,
                            revision_id,
                            str(content.source_cell_id),
                            str(content.target_cell_id),
                            content.relation.value,
                            content.weight,
                            evidence,
                            review,
                            self._state_digest(content),
                            now.isoformat(),
                        ),
                    )
                    db.execute(
                        "INSERT INTO cell_edges "
                        "(tenant_id, edge_id, source_cell_id, target_cell_id, relation, current_revision_id, created_at, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            tenant_id,
                            edge_id,
                            str(content.source_cell_id),
                            str(content.target_cell_id),
                            content.relation.value,
                            revision_id,
                            now.isoformat(),
                            now.isoformat(),
                        ),
                    )
                    no_change[index] = self._projection(
                        tenant_id=tenant_id,
                        edge_id=edge_id,
                        revision_id=revision_id,
                        revision_number=1,
                        source_cell_id=str(content.source_cell_id),
                        target_cell_id=str(content.target_cell_id),
                        relation=content.relation.value,
                        weight=content.weight,
                        evidence_refs=evidence,
                        review=review,
                        origin="api",
                        created_at=now,
                        updated_at=now,
                    )
                for index, mutation in enumerate(request.mutations):
                    if index not in record_commands:
                        continue
                    record_applied_command(
                        db,
                        tenant_id=tenant_id,
                        mutation=mutation,
                        projection=no_change[index],
                    )
                db.commit()
            except sqlite3.IntegrityError:
                db.rollback()
                if _reconcile_unique_conflict:
                    # A competing writer won the logical-edge or command key.
                    # Re-read once to return the normal typed outcome.
                    return await self.create_cell_edges(
                        tenant_id=tenant_id,
                        user_id=user_id,
                        project_id=project_id,
                        request=request,
                        _reconcile_unique_conflict=False,
                    )
                return reject(len(request.mutations), CellEdgeFaultCode.BACKEND_UNAVAILABLE)
            except sqlite3.Error:
                db.rollback()
                return reject(len(request.mutations), CellEdgeFaultCode.BACKEND_UNAVAILABLE)
        pending_indices = {entry[3] for entry in pending}
        return applied_mutation_result(
            count=len(request.mutations),
            changed_indices=pending_indices,
            projections=no_change,
            changed_status="created",
        )

    async def revise_cell_edges(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        project_id: str | None = None,
        request: ReviseCellEdgesInput,
        allowed_relations: tuple[CellRelation, ...],
    ) -> CellEdgeBatchResult:
        """Append full immutable revisions and advance every head by CAS."""
        now = utc_now()
        with self._get_connection() as db:
            try:
                db.execute("BEGIN IMMEDIATE")
            except sqlite3.Error:
                return reject(len(request.mutations), CellEdgeFaultCode.BACKEND_UNAVAILABLE)
            no_change: dict[int, CellEdgeProjection] = {}
            record_commands: set[int] = set()
            pending: list[tuple[sqlite3.Row, str, CellEdgeRevisionContent, int]] = []
            faults: dict[int, CellEdgeFaultCode] = {}
            for index, mutation in enumerate(request.mutations):
                current = self._load_current_edge(
                    db, tenant_id=tenant_id, edge_id=str(mutation.edge_id)
                )
                if current is None:
                    faults[index] = CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE
                    continue
                if not self._endpoint_is_visible(
                    db,
                    tenant_id=tenant_id,
                    cell_id=str(current["source_cell_id"]),
                    user_id=user_id,
                ) or not self._endpoint_is_visible(
                    db,
                    tenant_id=tenant_id,
                    cell_id=str(current["target_cell_id"]),
                    user_id=user_id,
                ):
                    faults[index] = CellEdgeFaultCode.ENDPOINT_NOT_VISIBLE
                    continue
                try:
                    current_relation = CellRelation(str(current["relation"]))
                except (KeyError, ValueError):
                    db.rollback()
                    return reject(
                        len(request.mutations),
                        CellEdgeFaultCode.BACKEND_UNAVAILABLE,
                    )
                owner_refs = cell_edge_owner_refs(
                    mutation.evidence_refs, mutation.review.review_ref
                )
                if owner_refs and not self.resolve_cell_edge_evidence(
                    db,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    refs=owner_refs,
                ):
                    faults[index] = CellEdgeFaultCode.INVALID_EVIDENCE_REF
                    continue
                if current_relation not in allowed_relations:
                    faults[index] = CellEdgeFaultCode.INVALID_RELATION
                    continue
                command = db.execute(
                    "SELECT semantic_digest, format_version, canonical_payload_bytes, "
                    "decision, result_payload FROM cell_edge_commands "
                    "WHERE tenant_id = ? AND command_id = ?",
                    (tenant_id, str(mutation.command_id)),
                ).fetchone()
                if command is not None:
                    if command["semantic_digest"] != cell_edge_command_digest(mutation):
                        faults[index] = CellEdgeFaultCode.IDEMPOTENCY_CONFLICT
                        continue
                    try:
                        no_change[index] = self._command_projection(
                            db, command, tenant_id=tenant_id, mutation=mutation
                        )
                    except (TypeError, ValueError):
                        faults[index] = CellEdgeFaultCode.INVALID_PAYLOAD
                    continue
                if current["current_revision_id"] != str(mutation.expected_revision_id):
                    faults[index] = CellEdgeFaultCode.REVISION_CONFLICT
                    continue
                try:
                    content = CellEdgeRevisionContent.model_validate(
                        {
                            "source_cell_id": current["source_cell_id"],
                            "target_cell_id": current["target_cell_id"],
                            "relation": current["relation"],
                            "weight": mutation.weight,
                            "evidence_refs": mutation.evidence_refs,
                            "review": mutation.review,
                            "origin": "api",
                        }
                    )
                except ValueError:
                    faults[index] = CellEdgeFaultCode.INVALID_PAYLOAD
                    continue
                if self._state_digest(content) == current["content_hash"]:
                    no_change[index] = self._projection_from_row(current)
                    record_commands.add(index)
                    continue
                pending.append((current, str(uuid4()), content, index))
                record_commands.add(index)
            if faults:
                db.rollback()
                return reject_faults(len(request.mutations), faults)
            try:
                for current, revision_id, content, index in pending:
                    evidence = encode_json(
                        [ref.model_dump(mode="json") for ref in content.evidence_refs]
                    )
                    review = encode_json(content.review.model_dump(mode="json"))
                    revision_number = int(current["revision_number"]) + 1
                    db.execute(
                        "INSERT INTO cell_edge_revisions "
                        "(tenant_id, edge_id, revision_id, revision_number, source_cell_id, target_cell_id, relation, weight, evidence_refs, review, origin, content_hash, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'api', ?, ?)",
                        (
                            tenant_id,
                            str(current["edge_id"]),
                            revision_id,
                            revision_number,
                            str(content.source_cell_id),
                            str(content.target_cell_id),
                            content.relation.value,
                            content.weight,
                            evidence,
                            review,
                            self._state_digest(content),
                            now.isoformat(),
                        ),
                    )
                    advanced = db.execute(
                        "UPDATE cell_edges SET current_revision_id = ?, updated_at = ? "
                        "WHERE tenant_id = ? AND edge_id = ? AND current_revision_id = ?",
                        (
                            revision_id,
                            now.isoformat(),
                            tenant_id,
                            str(current["edge_id"]),
                            str(current["current_revision_id"]),
                        ),
                    )
                    if advanced.rowcount != 1:
                        db.rollback()
                        return reject(
                            len(request.mutations), CellEdgeFaultCode.REVISION_CONFLICT, index
                        )
                    no_change[index] = self._projection(
                        tenant_id=tenant_id,
                        edge_id=str(current["edge_id"]),
                        revision_id=revision_id,
                        revision_number=revision_number,
                        source_cell_id=str(content.source_cell_id),
                        target_cell_id=str(content.target_cell_id),
                        relation=content.relation.value,
                        weight=content.weight,
                        evidence_refs=evidence,
                        review=review,
                        origin="api",
                        created_at=now,
                        updated_at=now,
                    )
                for index, mutation in enumerate(request.mutations):
                    if index not in record_commands:
                        continue
                    record_applied_command(
                        db,
                        tenant_id=tenant_id,
                        mutation=mutation,
                        projection=no_change[index],
                    )
                db.commit()
            except sqlite3.Error:
                db.rollback()
                return reject(len(request.mutations), CellEdgeFaultCode.BACKEND_UNAVAILABLE)
        pending_indices = {entry[3] for entry in pending}
        return applied_mutation_result(
            count=len(request.mutations),
            changed_indices=pending_indices,
            projections=no_change,
            changed_status="revised",
        )
