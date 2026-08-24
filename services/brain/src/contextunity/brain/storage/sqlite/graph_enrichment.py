"""SQLite persistence for the private, revision-bound graph job ledger."""

from __future__ import annotations

import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, cast
from uuid import uuid4

from contextunity.core.cell_edges import CellEdgeRevisionContent, cell_edge_revision_content_hash

from contextunity.brain.core.exceptions import BrainStorageError
from contextunity.brain.graph_enrichment import (
    GRAPH_ENRICHMENT_MAX_ATTEMPTS,
    GRAPH_ENRICHMENT_MAX_CONCURRENCY,
    GRAPH_ENRICHMENT_MAX_LEASE_TTL_SECONDS,
    DerivedDocumentGraphBatch,
    GraphEnrichmentClaim,
    GraphEnrichmentJob,
    GraphEnrichmentJobRef,
    GraphEnrichmentLease,
    GraphEnrichmentRequest,
    GraphEnrichmentTransition,
    ImmutableSourceRevisionSnapshot,
    graph_enrichment_semantic_digest,
    has_concrete_graph_tenant,
    has_valid_graph_enrichment_semantic_identity,
)
from contextunity.brain.graph_enrichment.errors import (
    DocumentGraphAuthorityRejected,
    GraphEnrichmentLeaseLost,
    GraphEnrichmentOperationConflict,
    GraphEnrichmentRetryExhausted,
    GraphEnrichmentSemanticConflict,
    GraphEnrichmentSourceNotCurrent,
    durable_graph_enrichment_error_code,
)

from .connection import SqliteConnectionMixin
from .source_lifecycle import insert_derived_document_graph_cells_in_transaction

if TYPE_CHECKING:
    from contextunity.brain._cell_edge_contracts import (
        CellEdgeStoragePort,
        DocumentGraphCellEdgeAuthority,
        PreparedDocumentGraphCellEdgeCommand,
    )


def _reject_generic_published_transition(state: object) -> None:
    if state == "published":
        raise GraphEnrichmentSemanticConflict(
            "graph publication transaction owns the published state"
        )


class DocumentGraphStorageMixin(SqliteConnectionMixin):
    """Implement replay-safe enqueue and lease-fenced graph job transitions."""

    @staticmethod
    def _finalize_graph_connection(
        conn: sqlite3.Connection | None, *, backend_message: str
    ) -> None:
        """Attempt all cleanup without replacing an in-flight primary failure."""
        if conn is None:
            return
        primary = sys.exception()
        failures: list[BaseException] = []
        if primary is not None:
            try:
                conn.rollback()
            except BaseException as exc:
                failures.append(exc)
        try:
            conn.close()
        except BaseException as exc:
            failures.append(exc)
        if not failures:
            return
        translated: list[BaseException] = []
        for failure in failures:
            if isinstance(failure, sqlite3.ProgrammingError):
                translated.append(failure)
            elif isinstance(failure, sqlite3.Error):
                storage_error = BrainStorageError(backend_message)
                storage_error.__cause__ = failure
                translated.append(storage_error)
            else:
                translated.append(failure)
        cleanup_failures = translated
        if primary is not None:
            original_cause = primary.__cause__
            if original_cause is not None:
                cleanup_failures = [original_cause, *cleanup_failures]
        cleanup: BaseException = (
            cleanup_failures[0]
            if len(cleanup_failures) == 1
            else BaseExceptionGroup("Graph enrichment secondary failures", cleanup_failures)
        )
        if primary is not None:
            raise primary.with_traceback(primary.__traceback__) from cleanup
        raise cleanup

    @staticmethod
    def _job_from_row(row: sqlite3.Row) -> GraphEnrichmentJob:
        job = GraphEnrichmentJob.model_validate(
            {
                "ref": {
                    "job_id": row["job_id"],
                    "tenant_id": row["tenant_id"],
                    "source_id": row["source_id"],
                    "source_revision_id": row["source_revision_id"],
                    "extractor_id": row["extractor_id"],
                    "snapshot_digest": row["snapshot_digest"],
                    "semantic_digest": row["semantic_digest"],
                },
                "operation_id": row["operation_id"],
                "state": row["state"],
                "retry_limit": row["retry_limit"],
                "attempt": row["attempt"],
                "lease_epoch": row["lease_epoch"],
                "claimant_id": row["claimant_id"],
                "lease_expires_at": row["lease_expires_at"],
                "error_code": row["error_code"],
            }
        )
        if not has_valid_graph_enrichment_semantic_identity(job.ref):
            raise GraphEnrichmentSemanticConflict(
                "graph job receipt has a divergent semantic identity"
            )
        return job

    @staticmethod
    def _lease_from_job(job: GraphEnrichmentJob) -> GraphEnrichmentLease:
        if job.claimant_id is None or job.lease_expires_at is None:
            raise GraphEnrichmentLeaseLost("graph job has no active lease")
        if job.state == "claimed":
            return GraphEnrichmentLease(
                job_id=job.ref.job_id,
                tenant_id=job.ref.tenant_id,
                source_id=job.ref.source_id,
                source_revision_id=job.ref.source_revision_id,
                state="claimed",
                lease_epoch=job.lease_epoch,
                claimant_id=job.claimant_id,
                expires_at=job.lease_expires_at,
            )
        if job.state == "publishing":
            return GraphEnrichmentLease(
                job_id=job.ref.job_id,
                tenant_id=job.ref.tenant_id,
                source_id=job.ref.source_id,
                source_revision_id=job.ref.source_revision_id,
                state="publishing",
                lease_epoch=job.lease_epoch,
                claimant_id=job.claimant_id,
                expires_at=job.lease_expires_at,
            )
        raise GraphEnrichmentLeaseLost("graph job is not in a leased state")

    @staticmethod
    def _validate_claim_request(*, limit: int, lease_ttl_seconds: int) -> None:
        if not 1 <= limit <= GRAPH_ENRICHMENT_MAX_CONCURRENCY:
            raise GraphEnrichmentLeaseLost(
                "graph claim limit is outside the closed concurrency bound"
            )
        if not 1 <= lease_ttl_seconds <= GRAPH_ENRICHMENT_MAX_LEASE_TTL_SECONDS:
            raise GraphEnrichmentLeaseLost("graph lease ttl is outside the closed bound")

    async def enqueue_graph_enrichment(
        self, *, request: GraphEnrichmentRequest, retry_limit: int
    ) -> GraphEnrichmentJobRef:
        """Append one strict semantic identity or return its exact replay receipt."""
        if not 0 <= retry_limit < GRAPH_ENRICHMENT_MAX_ATTEMPTS:
            raise GraphEnrichmentRetryExhausted("graph retry limit is outside the closed bound")
        if not has_concrete_graph_tenant(request.tenant_id):
            raise GraphEnrichmentSemanticConflict("graph request tenant is not concrete")
        semantic_digest = graph_enrichment_semantic_digest(request=request)
        conn: sqlite3.Connection | None = None
        try:
            conn = self._get_connection()
            conn.execute("BEGIN IMMEDIATE")
            operation = conn.execute(
                "SELECT * FROM graph_enrichment_jobs WHERE tenant_id = ? AND operation_id = ?",
                (request.tenant_id, str(request.operation_id)),
            ).fetchone()
            if operation is not None:
                job = self._job_from_row(operation)
                if job.ref.semantic_digest != semantic_digest:
                    raise GraphEnrichmentOperationConflict(
                        "graph operation replay has divergent semantic input"
                    )
                conn.commit()
                return job.ref
            existing = conn.execute(
                "SELECT * FROM graph_enrichment_jobs WHERE tenant_id = ? AND source_id = ? "
                "AND source_revision_id = ? AND extractor_id = ? AND snapshot_digest = ?",
                (
                    request.tenant_id,
                    str(request.source_id),
                    str(request.source_revision_id),
                    request.extractor_id,
                    request.snapshot_digest,
                ),
            ).fetchone()
            if existing is not None:
                conn.commit()
                return self._job_from_row(existing).ref
            job_id = uuid4()
            conn.execute(
                "INSERT INTO graph_enrichment_jobs "
                "(job_id, tenant_id, source_id, source_revision_id, operation_id, semantic_digest, "
                "extractor_id, snapshot_digest, retry_limit, state) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued')",
                (
                    str(job_id),
                    request.tenant_id,
                    str(request.source_id),
                    str(request.source_revision_id),
                    str(request.operation_id),
                    semantic_digest,
                    request.extractor_id,
                    request.snapshot_digest,
                    retry_limit,
                ),
            )
            row = conn.execute(
                "SELECT * FROM graph_enrichment_jobs WHERE job_id = ?", (str(job_id),)
            ).fetchone()
            if row is None:
                raise GraphEnrichmentSemanticConflict("graph job enqueue did not persist a receipt")
            conn.commit()
            return self._job_from_row(row).ref
        except sqlite3.ProgrammingError:
            raise
        except sqlite3.Error as exc:
            raise BrainStorageError("Graph enrichment enqueue backend is unavailable") from exc
        finally:
            self._finalize_graph_connection(
                conn, backend_message="Graph enrichment enqueue backend is unavailable"
            )

    async def enqueue_graph_enrichment_in_transaction(
        self,
        *,
        transaction: object,
        request: GraphEnrichmentRequest,
        retry_limit: int,
    ) -> GraphEnrichmentJobRef:
        """Append one semantic job in the caller-owned source transaction."""
        if not isinstance(transaction, sqlite3.Connection):
            raise GraphEnrichmentSemanticConflict(
                "graph enqueue transaction is not a SQLite connection"
            )
        if not 0 <= retry_limit < GRAPH_ENRICHMENT_MAX_ATTEMPTS:
            raise GraphEnrichmentRetryExhausted("graph retry limit is outside the closed bound")
        if not has_concrete_graph_tenant(request.tenant_id):
            raise GraphEnrichmentSemanticConflict("graph request tenant is not concrete")
        semantic_digest = graph_enrichment_semantic_digest(request=request)
        try:
            operation = transaction.execute(
                "SELECT * FROM graph_enrichment_jobs WHERE tenant_id = ? AND operation_id = ?",
                (request.tenant_id, str(request.operation_id)),
            ).fetchone()
            if operation is not None:
                job = self._job_from_row(operation)
                if job.ref.semantic_digest != semantic_digest:
                    raise GraphEnrichmentOperationConflict(
                        "graph operation replay has divergent semantic input"
                    )
                return job.ref
            existing = transaction.execute(
                "SELECT * FROM graph_enrichment_jobs WHERE tenant_id = ? AND source_id = ? "
                "AND source_revision_id = ? AND extractor_id = ? AND snapshot_digest = ?",
                (
                    request.tenant_id,
                    str(request.source_id),
                    str(request.source_revision_id),
                    request.extractor_id,
                    request.snapshot_digest,
                ),
            ).fetchone()
            if existing is not None:
                return self._job_from_row(existing).ref
            job_id = uuid4()
            transaction.execute(
                "INSERT INTO graph_enrichment_jobs "
                "(job_id, tenant_id, source_id, source_revision_id, operation_id, semantic_digest, "
                "extractor_id, snapshot_digest, retry_limit, state) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued')",
                (
                    str(job_id),
                    request.tenant_id,
                    str(request.source_id),
                    str(request.source_revision_id),
                    str(request.operation_id),
                    semantic_digest,
                    request.extractor_id,
                    request.snapshot_digest,
                    retry_limit,
                ),
            )
            row = transaction.execute(
                "SELECT * FROM graph_enrichment_jobs WHERE job_id = ?", (str(job_id),)
            ).fetchone()
            if row is None:
                raise GraphEnrichmentSemanticConflict("graph job enqueue did not persist a receipt")
            return self._job_from_row(row).ref
        except sqlite3.ProgrammingError:
            raise
        except sqlite3.Error as exc:
            raise BrainStorageError("Graph enrichment enqueue backend is unavailable") from exc

    async def claim_graph_enrichment_jobs(
        self, *, tenant_id: str, limit: int, claimant_id: str, lease_ttl_seconds: int
    ) -> tuple[GraphEnrichmentClaim, ...]:
        """Reap expired fences deterministically then claim a bounded ordered batch."""
        self._validate_claim_request(limit=limit, lease_ttl_seconds=lease_ttl_seconds)
        if not has_concrete_graph_tenant(tenant_id):
            raise GraphEnrichmentSemanticConflict("graph claim tenant is not concrete")
        retry_exhausted_code = durable_graph_enrichment_error_code(GraphEnrichmentRetryExhausted())
        lease_lost_code = durable_graph_enrichment_error_code(GraphEnrichmentLeaseLost())
        now = datetime.now(UTC)
        conn: sqlite3.Connection | None = None
        try:
            conn = self._get_connection()
            conn.execute("BEGIN IMMEDIATE")
            now_value = now.isoformat()
            conn.execute(
                "UPDATE graph_enrichment_jobs SET state = 'failed', claimant_id = NULL, "
                "lease_expires_at = NULL, error_code = ?, updated_at = datetime('now') "
                "WHERE tenant_id = ? AND state IN ('claimed', 'publishing') "
                "AND julianday(lease_expires_at) <= julianday(?) AND attempt >= retry_limit",
                (retry_exhausted_code, tenant_id, now_value),
            )
            conn.execute(
                "UPDATE graph_enrichment_jobs SET state = 'queued', attempt = attempt + 1, claimant_id = NULL, "
                "lease_expires_at = NULL, error_code = ?, updated_at = datetime('now') "
                "WHERE tenant_id = ? AND state IN ('claimed', 'publishing') "
                "AND julianday(lease_expires_at) <= julianday(?) AND attempt < retry_limit",
                (lease_lost_code, tenant_id, now_value),
            )
            rows = conn.execute(
                "SELECT job_id FROM graph_enrichment_jobs WHERE tenant_id = ? AND state = 'queued' "
                "AND attempt <= retry_limit ORDER BY created_at, job_id LIMIT ?",
                (tenant_id, limit),
            ).fetchall()
            claims: list[GraphEnrichmentClaim] = []
            expires_at = now + timedelta(seconds=lease_ttl_seconds)
            for row in rows:
                updated = conn.execute(
                    "UPDATE graph_enrichment_jobs SET state = 'claimed', "
                    "lease_epoch = lease_epoch + 1, claimant_id = ?, lease_expires_at = ?, "
                    "error_code = NULL, updated_at = datetime('now') "
                    "WHERE job_id = ? AND state = 'queued' RETURNING *",
                    (claimant_id, expires_at.isoformat(), row["job_id"]),
                ).fetchone()
                if updated is not None:
                    job = self._job_from_row(updated)
                    claims.append(GraphEnrichmentClaim(job=job, lease=self._lease_from_job(job)))
            conn.commit()
            return tuple(claims)
        except sqlite3.ProgrammingError:
            raise
        except sqlite3.Error as exc:
            raise BrainStorageError("Graph enrichment claim backend is unavailable") from exc
        finally:
            self._finalize_graph_connection(
                conn, backend_message="Graph enrichment claim backend is unavailable"
            )

    async def transition_graph_enrichment_job(
        self, *, transition: GraphEnrichmentTransition
    ) -> GraphEnrichmentJob:
        """Apply a compare-and-swap transition under its unexpired lease fence."""
        _reject_generic_published_transition(transition.state)
        conn: sqlite3.Connection | None = None
        try:
            conn = self._get_connection()
            conn.execute("BEGIN IMMEDIATE")
            clears_lease = transition.state in {"queued", "skipped", "failed"}
            claimant_id = None if clears_lease else transition.claimant_id
            expires_at = (
                None
                if clears_lease
                else conn.execute(
                    "SELECT lease_expires_at FROM graph_enrichment_jobs WHERE tenant_id = ? AND job_id = ?",
                    (transition.tenant_id, str(transition.job_id)),
                ).fetchone()
            )
            lease_expires_at = None if expires_at is None else expires_at["lease_expires_at"]
            row = conn.execute(
                "UPDATE graph_enrichment_jobs SET state = ?, attempt = attempt + CASE WHEN ? = 'queued' THEN 1 ELSE 0 END, claimant_id = ?, lease_expires_at = ?, "
                "error_code = ?, updated_at = datetime('now') "
                "WHERE tenant_id = ? AND job_id = ? AND state = ? AND claimant_id = ? "
                "AND lease_epoch = ? AND julianday(lease_expires_at) > julianday(?) RETURNING *",
                (
                    transition.state,
                    transition.state,
                    claimant_id,
                    lease_expires_at,
                    transition.error_code,
                    transition.tenant_id,
                    str(transition.job_id),
                    transition.expected_state,
                    transition.claimant_id,
                    transition.lease_epoch,
                    datetime.now(UTC).isoformat(),
                ),
            ).fetchone()
            if row is None:
                raise GraphEnrichmentLeaseLost("graph job transition lost its lease fence")
            conn.commit()
            return self._job_from_row(row)
        except sqlite3.ProgrammingError:
            raise
        except sqlite3.Error as exc:
            raise BrainStorageError("Graph enrichment transition backend is unavailable") from exc
        finally:
            self._finalize_graph_connection(
                conn, backend_message="Graph enrichment transition backend is unavailable"
            )

    async def renew_graph_enrichment_lease(
        self, *, lease: GraphEnrichmentLease, lease_ttl_seconds: int
    ) -> GraphEnrichmentLease:
        """Extend only the current unexpired claimant fence."""
        self._validate_claim_request(limit=1, lease_ttl_seconds=lease_ttl_seconds)
        conn: sqlite3.Connection | None = None
        try:
            conn = self._get_connection()
            conn.execute("BEGIN IMMEDIATE")
            expires_at = datetime.now(UTC) + timedelta(seconds=lease_ttl_seconds)
            row = conn.execute(
                "UPDATE graph_enrichment_jobs SET lease_expires_at = ?, updated_at = datetime('now') "
                "WHERE tenant_id = ? AND job_id = ? AND state = ? AND claimant_id = ? "
                "AND lease_epoch = ? AND julianday(lease_expires_at) > julianday(?) RETURNING *",
                (
                    expires_at.isoformat(),
                    lease.tenant_id,
                    str(lease.job_id),
                    lease.state,
                    lease.claimant_id,
                    lease.lease_epoch,
                    datetime.now(UTC).isoformat(),
                ),
            ).fetchone()
            if row is None:
                raise GraphEnrichmentLeaseLost("graph lease renewal lost its fence")
            conn.commit()
            return self._lease_from_job(self._job_from_row(row))
        except sqlite3.ProgrammingError:
            raise
        except sqlite3.Error as exc:
            raise BrainStorageError("Graph enrichment lease backend is unavailable") from exc
        finally:
            self._finalize_graph_connection(
                conn, backend_message="Graph enrichment lease backend is unavailable"
            )

    async def publish_fenced_in_transaction(
        self,
        *,
        snapshot: ImmutableSourceRevisionSnapshot,
        batch: DerivedDocumentGraphBatch,
        lease: GraphEnrichmentLease,
        authority: "DocumentGraphCellEdgeAuthority",
        prepared_edges: "PreparedDocumentGraphCellEdgeCommand | None",
    ) -> None:
        """Atomically fence, persist, and publish one exact private graph batch."""
        if (
            lease.tenant_id != snapshot.tenant_id
            or lease.source_id != snapshot.source_id
            or lease.source_revision_id != snapshot.source_revision_id
        ):
            raise GraphEnrichmentLeaseLost(
                "document graph publication lease does not match its source snapshot"
            )
        conn: sqlite3.Connection | None = None
        try:
            conn = self._get_connection()
            conn.execute("BEGIN IMMEDIATE")
            job = conn.execute(
                "SELECT 1 FROM graph_enrichment_jobs WHERE tenant_id = ? AND job_id = ? "
                "AND source_id = ? AND source_revision_id = ? AND state = 'publishing' "
                "AND claimant_id = ? AND lease_epoch = ? AND julianday(lease_expires_at) > julianday(?)",
                (
                    snapshot.tenant_id,
                    str(lease.job_id),
                    str(snapshot.source_id),
                    str(snapshot.source_revision_id),
                    lease.claimant_id,
                    lease.lease_epoch,
                    datetime.now(UTC).isoformat(),
                ),
            ).fetchone()
            source = conn.execute(
                "SELECT user_id, visibility, scope_path, state, current_revision_id "
                "FROM cell_sources WHERE tenant_id = ? AND source_id = ?",
                (snapshot.tenant_id, str(snapshot.source_id)),
            ).fetchone()
            if job is None:
                raise GraphEnrichmentLeaseLost("document graph publication lost its lease")
            if source is None:
                raise DocumentGraphAuthorityRejected(
                    "document graph source is unavailable to its locked owner"
                )
            if source["state"] != "active" or str(source["current_revision_id"]) != str(
                snapshot.source_revision_id
            ):
                raise GraphEnrichmentSourceNotCurrent("document graph publication lost its fence")
            if (
                source["user_id"] != authority.user_id
                or source["visibility"] != authority.source_visibility
                or source["scope_path"] != authority.source_scope_path
            ):
                raise DocumentGraphAuthorityRejected(
                    "document graph source authority changed before publication"
                )
            if prepared_edges is not None and prepared_edges.authority != authority:
                raise DocumentGraphAuthorityRejected(
                    "prepared document graph edge command does not match source authority"
                )
            existing = conn.execute(
                "SELECT batch_id FROM graph_enrichment_batches WHERE tenant_id = ? AND source_id = ? "
                "AND source_revision_id = ? AND batch_digest = ?",
                (
                    snapshot.tenant_id,
                    str(snapshot.source_id),
                    str(snapshot.source_revision_id),
                    batch.batch_digest(),
                ),
            ).fetchone()
            if existing is None:
                receipt = insert_derived_document_graph_cells_in_transaction(
                    transaction=conn, snapshot=snapshot, nodes=batch.nodes
                )
                result = None
                if prepared_edges is not None:
                    edge_storage = cast("CellEdgeStoragePort", self)
                    result = (
                        await edge_storage.create_prepared_document_graph_cell_edges_in_transaction(
                            transaction=conn,
                            prepared=prepared_edges,
                            receipt=receipt,
                        )
                    )
                    if result.decision != "applied" or any(
                        item.edge is None for item in result.items
                    ):
                        raise DocumentGraphAuthorityRejected(
                            "document graph edge publication was rejected"
                        )
                batch_id = str(uuid4())
                conn.execute(
                    "INSERT INTO graph_enrichment_batches (batch_id, tenant_id, source_id, "
                    "source_revision_id, job_id, batch_digest, canonical_bytes, extractor_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        batch_id,
                        snapshot.tenant_id,
                        str(snapshot.source_id),
                        str(snapshot.source_revision_id),
                        str(lease.job_id),
                        batch.batch_digest(),
                        batch.canonical_bytes(),
                        batch.extractor_id,
                    ),
                )
                nodes = {node.source_local_node_key: node for node in batch.nodes}
                edge_mappings: list[tuple[str, str, str, str, str, str, str, str, str, str]] = []
                for index, edge in enumerate(batch.edges):
                    if result is None:
                        raise DocumentGraphAuthorityRejected(
                            "document graph edge publication has no prepared command"
                        )
                    projection = result.items[index].edge
                    if projection is None:
                        raise DocumentGraphAuthorityRejected(
                            "document graph edge publication was rejected"
                        )
                    edge_mappings.append(
                        (
                            snapshot.tenant_id,
                            str(snapshot.source_id),
                            str(snapshot.source_revision_id),
                            batch_id,
                            edge.source_local_node_key,
                            edge.target_local_node_key,
                            edge.relation.value,
                            str(projection.edge_id),
                            str(projection.revision_id),
                            cell_edge_revision_content_hash(
                                CellEdgeRevisionContent(
                                    source_cell_id=nodes[edge.source_local_node_key].cell_id,
                                    target_cell_id=nodes[edge.target_local_node_key].cell_id,
                                    relation=edge.relation,
                                    weight=edge.weight,
                                    evidence_refs=(edge.evidence_ref,),
                                    review=edge.review,
                                    origin="ingestion",
                                )
                            ),
                        )
                    )
                conn.executemany(
                    "INSERT INTO graph_enrichment_batch_cells (tenant_id, source_id, source_revision_id, "
                    "batch_id, source_local_node_key, cell_id, content_hash) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    [
                        (
                            snapshot.tenant_id,
                            str(snapshot.source_id),
                            str(snapshot.source_revision_id),
                            batch_id,
                            node.source_local_node_key,
                            str(node.cell_id),
                            node.content_hash,
                        )
                        for node in batch.nodes
                    ],
                )
                conn.executemany(
                    "INSERT INTO graph_enrichment_batch_edges (tenant_id, source_id, source_revision_id, "
                    "batch_id, source_local_node_key, target_local_node_key, relation, edge_id, revision_id, "
                    "content_hash) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    edge_mappings,
                )
            else:
                batch_id = str(existing["batch_id"])
            conn.execute(
                "INSERT INTO graph_enrichment_heads (tenant_id, source_id, source_revision_id, batch_id, updated_at) "
                "VALUES (?, ?, ?, ?, datetime('now')) ON CONFLICT (tenant_id, source_id) DO UPDATE SET "
                "source_revision_id = excluded.source_revision_id, batch_id = excluded.batch_id, "
                "updated_at = excluded.updated_at",
                (
                    snapshot.tenant_id,
                    str(snapshot.source_id),
                    str(snapshot.source_revision_id),
                    batch_id,
                ),
            )
            published = conn.execute(
                "UPDATE graph_enrichment_jobs SET state = 'published', claimant_id = NULL, "
                "lease_expires_at = NULL, error_code = NULL, updated_at = datetime('now') "
                "WHERE tenant_id = ? AND job_id = ? AND state = 'publishing' AND claimant_id = ? "
                "AND lease_epoch = ? AND julianday(lease_expires_at) > julianday(?)",
                (
                    lease.tenant_id,
                    str(lease.job_id),
                    lease.claimant_id,
                    lease.lease_epoch,
                    datetime.now(UTC).isoformat(),
                ),
            )
            if published.rowcount != 1:
                raise GraphEnrichmentLeaseLost("document graph publication lost its lease")
            conn.commit()
        except sqlite3.ProgrammingError:
            raise
        except sqlite3.Error as exc:
            raise BrainStorageError("Graph enrichment publication backend is unavailable") from exc
        finally:
            self._finalize_graph_connection(
                conn, backend_message="Graph enrichment publication backend is unavailable"
            )


__all__ = ["DocumentGraphStorageMixin"]
