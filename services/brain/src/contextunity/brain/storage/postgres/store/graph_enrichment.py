"""PostgreSQL persistence for private revision-bound graph jobs."""

from __future__ import annotations

from abc import ABC
from collections.abc import Callable, Mapping
from functools import wraps
from types import CoroutineType
from typing import TYPE_CHECKING, Any, ParamSpec, TypeGuard, TypeVar, cast
from uuid import uuid4

from contextunity.core.cell_edges import CellEdgeRevisionContent, cell_edge_revision_content_hash
from contextunity.core.types import JsonDict
from psycopg import AsyncConnection, ProgrammingError
from psycopg import Error as PsycopgError
from psycopg_pool import PoolTimeout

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

from .base import PostgresStoreBase
from .helpers import PgConnection, execute, fetch_all
from .source_lifecycle import insert_derived_document_graph_cells_in_transaction

if TYPE_CHECKING:
    from contextunity.brain._cell_edge_contracts import (
        CellEdgeStoragePort,
        DocumentGraphCellEdgeAuthority,
        PreparedDocumentGraphCellEdgeCommand,
    )

_P = ParamSpec("_P")
_R = TypeVar("_R")


def _normalize_graph_storage_errors(
    message: str,
) -> Callable[
    [Callable[_P, CoroutineType[Any, Any, _R]]],
    Callable[_P, CoroutineType[Any, Any, _R]],
]:
    """Translate expected PostgreSQL availability failures at the storage boundary."""

    def decorate(
        operation: Callable[_P, CoroutineType[Any, Any, _R]],
    ) -> Callable[_P, CoroutineType[Any, Any, _R]]:
        @wraps(operation)
        async def wrapped(*args: _P.args, **kwargs: _P.kwargs) -> _R:
            try:
                return await operation(*args, **kwargs)
            except ProgrammingError:
                raise
            except (PsycopgError, PoolTimeout) as exc:
                raise BrainStorageError(message) from exc

        return wrapped

    return decorate


class DocumentGraphStorageMixin(PostgresStoreBase, ABC):
    """Implement replay-safe enqueue and lease-fenced lifecycle mutations."""

    @staticmethod
    def _is_pg_connection(value: object) -> TypeGuard[PgConnection]:
        return isinstance(value, AsyncConnection)

    @staticmethod
    def _first_row(rows: list[JsonDict]) -> JsonDict | None:
        return rows[0] if rows else None

    @staticmethod
    def _job_from_row(row: Mapping[str, object]) -> GraphEnrichmentJob:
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
        values = {
            "job_id": job.ref.job_id,
            "tenant_id": job.ref.tenant_id,
            "source_id": job.ref.source_id,
            "source_revision_id": job.ref.source_revision_id,
            "lease_epoch": job.lease_epoch,
            "claimant_id": job.claimant_id,
            "expires_at": job.lease_expires_at,
        }
        if job.state == "claimed":
            return GraphEnrichmentLease.model_validate({**values, "state": "claimed"})
        if job.state == "publishing":
            return GraphEnrichmentLease.model_validate({**values, "state": "publishing"})
        raise GraphEnrichmentLeaseLost("graph job is not in a leased state")

    @staticmethod
    def _validate_claim_request(*, limit: int, lease_ttl_seconds: int) -> None:
        if not 1 <= limit <= GRAPH_ENRICHMENT_MAX_CONCURRENCY:
            raise GraphEnrichmentLeaseLost(
                "graph claim limit is outside the closed concurrency bound"
            )
        if not 1 <= lease_ttl_seconds <= GRAPH_ENRICHMENT_MAX_LEASE_TTL_SECONDS:
            raise GraphEnrichmentLeaseLost("graph lease ttl is outside the closed bound")

    @_normalize_graph_storage_errors("Graph enrichment enqueue backend is unavailable")
    async def enqueue_graph_enrichment(
        self, *, request: GraphEnrichmentRequest, retry_limit: int
    ) -> GraphEnrichmentJobRef:
        """Append the exact semantic job or return its deterministic receipt."""
        if not 0 <= retry_limit < GRAPH_ENRICHMENT_MAX_ATTEMPTS:
            raise GraphEnrichmentRetryExhausted("graph retry limit is outside the closed bound")
        if not has_concrete_graph_tenant(request.tenant_id):
            raise GraphEnrichmentSemanticConflict("graph request tenant is not concrete")
        semantic_digest = graph_enrichment_semantic_digest(request=request)
        params = {
            "tenant_id": request.tenant_id,
            "source_id": str(request.source_id),
            "source_revision_id": str(request.source_revision_id),
            "operation_id": str(request.operation_id),
            "extractor_id": request.extractor_id,
            "snapshot_digest": request.snapshot_digest,
            "semantic_digest": semantic_digest,
            "retry_limit": retry_limit,
        }
        async with await self.tenant_connection(request.tenant_id) as conn:
            operation = self._first_row(
                await fetch_all(
                    conn,
                    "SELECT * FROM graph_enrichment_jobs WHERE tenant_id = %(tenant_id)s "
                    "AND operation_id = %(operation_id)s FOR UPDATE",
                    params,
                )
            )
            if operation is not None:
                job = self._job_from_row(operation)
                if job.ref.semantic_digest != semantic_digest:
                    raise GraphEnrichmentOperationConflict(
                        "graph operation replay has divergent semantic input"
                    )
                return job.ref
            existing = self._first_row(
                await fetch_all(
                    conn,
                    "SELECT * FROM graph_enrichment_jobs WHERE tenant_id = %(tenant_id)s "
                    "AND source_id = %(source_id)s AND source_revision_id = %(source_revision_id)s "
                    "AND extractor_id = %(extractor_id)s AND snapshot_digest = %(snapshot_digest)s FOR UPDATE",
                    params,
                )
            )
            if existing is not None:
                return self._job_from_row(existing).ref
            params["job_id"] = str(uuid4())
            row = self._first_row(
                await fetch_all(
                    conn,
                    "INSERT INTO graph_enrichment_jobs "
                    "(job_id, tenant_id, source_id, source_revision_id, operation_id, semantic_digest, "
                    "extractor_id, snapshot_digest, retry_limit, state) VALUES "
                    "(%(job_id)s, %(tenant_id)s, %(source_id)s, %(source_revision_id)s, %(operation_id)s, "
                    "%(semantic_digest)s, %(extractor_id)s, %(snapshot_digest)s, %(retry_limit)s, 'queued') RETURNING *",
                    params,
                )
            )
            if row is None:
                raise GraphEnrichmentSemanticConflict("graph job enqueue did not persist a receipt")
            return self._job_from_row(row).ref

    @_normalize_graph_storage_errors("Graph enrichment enqueue backend is unavailable")
    async def enqueue_graph_enrichment_in_transaction(
        self,
        *,
        transaction: object,
        request: GraphEnrichmentRequest,
        retry_limit: int,
    ) -> GraphEnrichmentJobRef:
        """Append one semantic job in the caller-owned source transaction."""
        if not self._is_pg_connection(transaction):
            raise GraphEnrichmentSemanticConflict(
                "graph enqueue transaction is not a PostgreSQL connection"
            )
        connection = transaction
        if not 0 <= retry_limit < GRAPH_ENRICHMENT_MAX_ATTEMPTS:
            raise GraphEnrichmentRetryExhausted("graph retry limit is outside the closed bound")
        if not has_concrete_graph_tenant(request.tenant_id):
            raise GraphEnrichmentSemanticConflict("graph request tenant is not concrete")
        semantic_digest = graph_enrichment_semantic_digest(request=request)
        params = {
            "tenant_id": request.tenant_id,
            "source_id": str(request.source_id),
            "source_revision_id": str(request.source_revision_id),
            "operation_id": str(request.operation_id),
            "extractor_id": request.extractor_id,
            "snapshot_digest": request.snapshot_digest,
            "semantic_digest": semantic_digest,
            "retry_limit": retry_limit,
        }
        operation = self._first_row(
            await fetch_all(
                connection,
                "SELECT * FROM graph_enrichment_jobs WHERE tenant_id = %(tenant_id)s "
                "AND operation_id = %(operation_id)s FOR UPDATE",
                params,
            )
        )
        if operation is not None:
            job = self._job_from_row(operation)
            if job.ref.semantic_digest != semantic_digest:
                raise GraphEnrichmentOperationConflict(
                    "graph operation replay has divergent semantic input"
                )
            return job.ref
        existing = self._first_row(
            await fetch_all(
                connection,
                "SELECT * FROM graph_enrichment_jobs WHERE tenant_id = %(tenant_id)s "
                "AND source_id = %(source_id)s AND source_revision_id = %(source_revision_id)s "
                "AND extractor_id = %(extractor_id)s AND snapshot_digest = %(snapshot_digest)s FOR UPDATE",
                params,
            )
        )
        if existing is not None:
            return self._job_from_row(existing).ref
        row = self._first_row(
            await fetch_all(
                connection,
                "INSERT INTO graph_enrichment_jobs "
                "(job_id, tenant_id, source_id, source_revision_id, operation_id, semantic_digest, "
                "extractor_id, snapshot_digest, retry_limit, state) VALUES "
                "(%(job_id)s, %(tenant_id)s, %(source_id)s, %(source_revision_id)s, %(operation_id)s, "
                "%(semantic_digest)s, %(extractor_id)s, %(snapshot_digest)s, %(retry_limit)s, 'queued') "
                "RETURNING *",
                {**params, "job_id": str(uuid4())},
            )
        )
        if row is None:
            raise GraphEnrichmentSemanticConflict("graph job enqueue did not persist a receipt")
        return self._job_from_row(row).ref

    @_normalize_graph_storage_errors("Graph enrichment claim backend is unavailable")
    async def claim_graph_enrichment_jobs(
        self, *, tenant_id: str, limit: int, claimant_id: str, lease_ttl_seconds: int
    ) -> tuple[GraphEnrichmentClaim, ...]:
        """Reap expired leases before deterministically claiming queued jobs."""
        self._validate_claim_request(limit=limit, lease_ttl_seconds=lease_ttl_seconds)
        if not has_concrete_graph_tenant(tenant_id):
            raise GraphEnrichmentSemanticConflict("graph claim tenant is not concrete")
        params = {
            "tenant_id": tenant_id,
            "limit": limit,
            "claimant_id": claimant_id,
            "seconds": lease_ttl_seconds,
            "retry_exhausted_code": durable_graph_enrichment_error_code(
                GraphEnrichmentRetryExhausted()
            ),
            "lease_lost_code": durable_graph_enrichment_error_code(GraphEnrichmentLeaseLost()),
        }
        async with await self.tenant_connection(tenant_id) as conn:
            await execute(
                conn,
                "UPDATE graph_enrichment_jobs SET state = CASE "
                "WHEN attempt >= retry_limit THEN 'failed' ELSE 'queued' END, "
                "attempt = attempt + CASE WHEN attempt < retry_limit THEN 1 ELSE 0 END, "
                "claimant_id = NULL, lease_expires_at = NULL, error_code = CASE "
                "WHEN attempt >= retry_limit THEN %(retry_exhausted_code)s ELSE %(lease_lost_code)s END, "
                "updated_at = now() WHERE tenant_id = %(tenant_id)s AND state IN ('claimed', 'publishing') "
                "AND lease_expires_at <= now()",
                params,
            )
            rows = await fetch_all(
                conn,
                "WITH candidates AS (SELECT job_id FROM graph_enrichment_jobs "
                "WHERE tenant_id = %(tenant_id)s AND state = 'queued' AND attempt <= retry_limit "
                "ORDER BY created_at, job_id FOR UPDATE SKIP LOCKED LIMIT %(limit)s) "
                "UPDATE graph_enrichment_jobs AS job SET state = 'claimed', "
                "lease_epoch = lease_epoch + 1, claimant_id = %(claimant_id)s, "
                "lease_expires_at = now() + make_interval(secs => %(seconds)s), error_code = NULL, updated_at = now() "
                "FROM candidates WHERE job.job_id = candidates.job_id RETURNING job.*",
                params,
            )
            claims: list[GraphEnrichmentClaim] = []
            for row in rows:
                job = self._job_from_row(row)
                claims.append(GraphEnrichmentClaim(job=job, lease=self._lease_from_job(job)))
            return tuple(claims)

    @_normalize_graph_storage_errors("Graph enrichment transition backend is unavailable")
    async def transition_graph_enrichment_job(
        self, *, transition: GraphEnrichmentTransition
    ) -> GraphEnrichmentJob:
        """Compare-and-swap a state under its exact active lease fence."""
        params = transition.model_dump(mode="json")
        if params["state"] == "published":
            raise GraphEnrichmentSemanticConflict(
                "graph publication transaction owns the successful terminal state"
            )
        clears_lease = transition.state in {"queued", "skipped", "failed"}
        params["claimant_value"] = None if clears_lease else transition.claimant_id
        async with await self.tenant_connection(transition.tenant_id) as conn:
            row = self._first_row(
                await fetch_all(
                    conn,
                    "UPDATE graph_enrichment_jobs SET state = %(state)s, "
                    "attempt = attempt + CASE WHEN %(state)s = 'queued' THEN 1 ELSE 0 END, "
                    "claimant_id = %(claimant_value)s, lease_expires_at = CASE WHEN %(claimant_value)s IS NULL "
                    "THEN NULL ELSE lease_expires_at END, error_code = %(error_code)s, updated_at = now() "
                    "WHERE tenant_id = %(tenant_id)s AND job_id = %(job_id)s AND state = %(expected_state)s "
                    "AND claimant_id = %(claimant_id)s AND lease_epoch = %(lease_epoch)s "
                    "AND lease_expires_at > now() RETURNING *",
                    params,
                )
            )
            if row is None:
                raise GraphEnrichmentLeaseLost("graph job transition lost its lease fence")
            return self._job_from_row(row)

    @_normalize_graph_storage_errors("Graph enrichment lease backend is unavailable")
    async def renew_graph_enrichment_lease(
        self, *, lease: GraphEnrichmentLease, lease_ttl_seconds: int
    ) -> GraphEnrichmentLease:
        """Renew only the current, unexpired lease epoch."""
        self._validate_claim_request(limit=1, lease_ttl_seconds=lease_ttl_seconds)
        params = lease.model_dump(mode="json")
        params["seconds"] = lease_ttl_seconds
        async with await self.tenant_connection(lease.tenant_id) as conn:
            row = self._first_row(
                await fetch_all(
                    conn,
                    "UPDATE graph_enrichment_jobs SET "
                    "lease_expires_at = now() + make_interval(secs => %(seconds)s), updated_at = now() "
                    "WHERE tenant_id = %(tenant_id)s AND job_id = %(job_id)s AND state = %(state)s "
                    "AND claimant_id = %(claimant_id)s AND lease_epoch = %(lease_epoch)s "
                    "AND lease_expires_at > now() RETURNING *",
                    params,
                )
            )
            if row is None:
                raise GraphEnrichmentLeaseLost("graph lease renewal lost its fence")
            return self._lease_from_job(self._job_from_row(row))

    @_normalize_graph_storage_errors("Document graph publication backend is unavailable")
    async def publish_fenced_in_transaction(
        self,
        *,
        snapshot: ImmutableSourceRevisionSnapshot,
        batch: DerivedDocumentGraphBatch,
        lease: GraphEnrichmentLease,
        authority: "DocumentGraphCellEdgeAuthority",
        prepared_edges: "PreparedDocumentGraphCellEdgeCommand | None",
    ) -> None:
        """Atomically commit only a current-source batch under its active lease fence."""
        if (
            lease.tenant_id != snapshot.tenant_id
            or lease.source_id != snapshot.source_id
            or lease.source_revision_id != snapshot.source_revision_id
        ):
            raise GraphEnrichmentLeaseLost(
                "document graph publication lease does not match its source snapshot"
            )
        params = {
            "tenant_id": snapshot.tenant_id,
            "source_id": str(snapshot.source_id),
            "revision_id": str(snapshot.source_revision_id),
            "job_id": str(lease.job_id),
            "claimant_id": lease.claimant_id,
            "lease_epoch": lease.lease_epoch,
        }
        async with await self.tenant_connection(
            snapshot.tenant_id, user_id=authority.user_id
        ) as conn:
            async with conn.transaction():
                job = self._first_row(
                    await fetch_all(
                        conn,
                        "SELECT 1 FROM graph_enrichment_jobs WHERE tenant_id = %(tenant_id)s "
                        "AND job_id = %(job_id)s AND source_id = %(source_id)s "
                        "AND source_revision_id = %(revision_id)s AND state = 'publishing' "
                        "AND claimant_id = %(claimant_id)s AND lease_epoch = %(lease_epoch)s "
                        "AND lease_expires_at > now() FOR UPDATE",
                        params,
                    )
                )
                source = self._first_row(
                    await fetch_all(
                        conn,
                        "SELECT user_id, visibility, scope_path, state, current_revision_id "
                        "FROM cell_sources WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s "
                        "FOR SHARE",
                        params,
                    )
                )
                if job is None:
                    raise GraphEnrichmentLeaseLost("document graph publication lost its lease")
                if source is None:
                    raise DocumentGraphAuthorityRejected(
                        "document graph source is unavailable to its locked owner"
                    )
                if (
                    source["state"] != "active"
                    or str(source["current_revision_id"]) != params["revision_id"]
                ):
                    raise GraphEnrichmentSourceNotCurrent(
                        "document graph publication lost its fence"
                    )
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
                digest = batch.batch_digest()
                existing = self._first_row(
                    await fetch_all(
                        conn,
                        "SELECT batch_id FROM graph_enrichment_batches WHERE tenant_id = %(tenant_id)s "
                        "AND source_id = %(source_id)s AND source_revision_id = %(revision_id)s "
                        "AND batch_digest = %(batch_digest)s FOR UPDATE",
                        {**params, "batch_digest": digest},
                    )
                )
                if existing is None:
                    receipt = await insert_derived_document_graph_cells_in_transaction(
                        transaction=conn, snapshot=snapshot, nodes=batch.nodes
                    )
                    result = None
                    if prepared_edges is not None:
                        edge_storage = cast("CellEdgeStoragePort", self)
                        result = await edge_storage.create_prepared_document_graph_cell_edges_in_transaction(
                            transaction=conn,
                            prepared=prepared_edges,
                            receipt=receipt,
                        )
                        if result.decision != "applied" or any(
                            item.edge is None for item in result.items
                        ):
                            raise DocumentGraphAuthorityRejected(
                                "document graph edge publication was rejected"
                            )
                    batch_id = str(uuid4())
                    await conn.execute(
                        "INSERT INTO graph_enrichment_batches (batch_id, tenant_id, source_id, "
                        "source_revision_id, job_id, batch_digest, canonical_bytes, extractor_id) "
                        "VALUES (%(batch_id)s, %(tenant_id)s, %(source_id)s, %(revision_id)s, "
                        "%(job_id)s, %(batch_digest)s, %(canonical_bytes)s, %(extractor_id)s)",
                        {
                            **params,
                            "batch_id": batch_id,
                            "batch_digest": digest,
                            "canonical_bytes": batch.canonical_bytes(),
                            "extractor_id": batch.extractor_id,
                        },
                    )
                    for node in batch.nodes:
                        await conn.execute(
                            "INSERT INTO graph_enrichment_batch_cells (tenant_id, source_id, source_revision_id, "
                            "batch_id, source_local_node_key, cell_id, content_hash) VALUES "
                            "(%(tenant_id)s, %(source_id)s, %(revision_id)s, %(batch_id)s, %(node_key)s, "
                            "%(cell_id)s, %(content_hash)s)",
                            {
                                **params,
                                "batch_id": batch_id,
                                "node_key": node.source_local_node_key,
                                "cell_id": str(node.cell_id),
                                "content_hash": node.content_hash,
                            },
                        )
                    nodes = {node.source_local_node_key: node for node in batch.nodes}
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
                        content_hash = cell_edge_revision_content_hash(
                            CellEdgeRevisionContent(
                                source_cell_id=nodes[edge.source_local_node_key].cell_id,
                                target_cell_id=nodes[edge.target_local_node_key].cell_id,
                                relation=edge.relation,
                                weight=edge.weight,
                                evidence_refs=(edge.evidence_ref,),
                                review=edge.review,
                                origin="ingestion",
                            )
                        )
                        await conn.execute(
                            "INSERT INTO graph_enrichment_batch_edges (tenant_id, source_id, source_revision_id, "
                            "batch_id, source_local_node_key, target_local_node_key, relation, edge_id, "
                            "revision_id, content_hash) VALUES (%(tenant_id)s, %(source_id)s, %(revision_id)s, "
                            "%(batch_id)s, %(source_key)s, %(target_key)s, %(relation)s, %(edge_id)s, "
                            "%(edge_revision_id)s, %(content_hash)s)",
                            {
                                **params,
                                "batch_id": batch_id,
                                "source_key": edge.source_local_node_key,
                                "target_key": edge.target_local_node_key,
                                "relation": edge.relation.value,
                                "edge_id": str(projection.edge_id),
                                "edge_revision_id": str(projection.revision_id),
                                "content_hash": content_hash,
                            },
                        )
                else:
                    batch_id = str(existing["batch_id"])
                await conn.execute(
                    "INSERT INTO graph_enrichment_heads (tenant_id, source_id, source_revision_id, batch_id) "
                    "VALUES (%(tenant_id)s, %(source_id)s, %(revision_id)s, %(batch_id)s) "
                    "ON CONFLICT (tenant_id, source_id) DO UPDATE SET source_revision_id = excluded.source_revision_id, "
                    "batch_id = excluded.batch_id, updated_at = now()",
                    {**params, "batch_id": batch_id},
                )
                published = self._first_row(
                    await fetch_all(
                        conn,
                        "UPDATE graph_enrichment_jobs SET state = 'published', claimant_id = NULL, "
                        "lease_expires_at = NULL, error_code = NULL, updated_at = now() "
                        "WHERE tenant_id = %(tenant_id)s AND job_id = %(job_id)s AND state = 'publishing' "
                        "AND claimant_id = %(claimant_id)s AND lease_epoch = %(lease_epoch)s "
                        "AND lease_expires_at > now() RETURNING job_id",
                        params,
                    )
                )
                if published is None:
                    raise GraphEnrichmentLeaseLost("document graph publication lost its lease")


__all__ = ["DocumentGraphStorageMixin"]
