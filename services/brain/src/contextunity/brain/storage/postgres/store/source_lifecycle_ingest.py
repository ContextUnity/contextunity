"""PostgreSQL source revision ingestion."""

from __future__ import annotations  # noqa: I001

import uuid
from typing import TYPE_CHECKING

from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceResult,
    cell_source_command_hash,
)
from psycopg.errors import UniqueViolation

from contextunity.brain.core.config.main import get_core_config
from contextunity.brain.core.exceptions import (
    BrainValidationError,
    SourceLifecycleStateError,
    SourceOperationConflictError,
    StaleSourceRevisionError,
)
from contextunity.brain.graph_enrichment import (
    GraphEnrichmentRequest,
    graph_source_owner_eligibility,
)
from contextunity.brain.graph_enrichment.errors import GraphEnrichmentSnapshotRejected
from contextunity.brain.source_lifecycle import (
    ingestion_kind,
    resolve_normalization_evidence,
    source_family,
    source_identity_hash,
    source_key,
)
from contextunity.brain.source_lifecycle._graph_snapshot import (
    accepted_revision_snapshot,
)

from ...embedding_jobs import embedding_idempotency_key
from .helpers import fetch_all
from .source_lifecycle_common import lock_source_lifecycle, manifest_hash
from .source_lifecycle_ingest_cells import write_revision_cells

if TYPE_CHECKING:
    from .source_lifecycle_common import (
        SourceLifecycleOperationProtocol as SourceLifecycleOperationBase,
    )
else:
    from .base import PostgresStoreBase as SourceLifecycleOperationBase


class SourceLifecycleIngestMixin(SourceLifecycleOperationBase):
    async def apply_cell_source_command(
        self,
        *,
        command: CellSourceCommand,
        producer_source_type: str,
        graph_enrichment_retry_limit: int | None = None,
    ) -> CellSourceResult:
        adapter_evidence = resolve_normalization_evidence(command)
        tenant_id = command.subject.tenant_id
        operation_id = str(command.operation_id)
        command_hash = cell_source_command_hash(command)
        identity_hash = source_identity_hash(command)
        family = source_family(command.source)
        kind = ingestion_kind(command.source)
        stable_key = source_key(command.source)
        async with self._source_lifecycle_connection(
            tenant_id, user_id=command.subject.user_id
        ) as conn:
            replay = await self._replay(
                conn,
                tenant_id=tenant_id,
                user_id=command.subject.user_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )
            if replay is not None:
                return replay
            sources = await fetch_all(
                conn,
                """
                SELECT source_id, current_revision_id, revision_number, state,
                       scope_path::text AS scope_path, visibility, redaction_status, owner_source_type
                FROM cell_sources
                WHERE tenant_id = %(tenant_id)s AND identity_hash = %(identity_hash)s
                FOR UPDATE
                """,
                {"tenant_id": tenant_id, "identity_hash": identity_hash},
            )
            if sources:
                source_id_value = sources[0].get("source_id")
                if not isinstance(source_id_value, str):
                    raise BrainValidationError(message="Stored source_id is invalid")
                await lock_source_lifecycle(conn, tenant_id=tenant_id, source_id=source_id_value)
                replay = await self._replay(
                    conn,
                    tenant_id=tenant_id,
                    user_id=command.subject.user_id,
                    operation_id=operation_id,
                    command_hash=command_hash,
                    producer_source_type=producer_source_type,
                )
                if replay is not None:
                    return replay
            previous_revision_id: str | None = None
            if not sources:
                if command.expected_revision_id is not None or command.reactivate_deleted:
                    raise StaleSourceRevisionError()
                source_id = str(uuid.uuid4())
                revision_number = 1
                outcome = "created"
                try:
                    async with conn.transaction():
                        await conn.execute(
                            """
                            INSERT INTO cell_sources (
                                source_id, tenant_id, user_id, identity_hash, source_family,
                                ingestion_kind, source_key, scope_path, visibility, redaction_status,
                                owner_source_type, state, current_revision_id, revision_number
                            ) VALUES (
                                %(source_id)s, %(tenant_id)s, %(user_id)s, %(identity_hash)s,
                                %(source_family)s, %(ingestion_kind)s, %(source_key)s,
                                %(scope_path)s::ltree, %(visibility)s, %(redaction_status)s, %(owner_source_type)s,
                                'active', NULL, 0
                            )
                            """,
                            {
                                "source_id": source_id,
                                "tenant_id": tenant_id,
                                "user_id": command.subject.user_id,
                                "identity_hash": identity_hash,
                                "source_family": family,
                                "ingestion_kind": kind,
                                "source_key": stable_key,
                                "scope_path": command.scope_path,
                                "visibility": command.visibility,
                                "redaction_status": command.redaction_status,
                                "owner_source_type": producer_source_type,
                            },
                        )
                except UniqueViolation as error:
                    replay = await self._replay(
                        conn,
                        tenant_id=tenant_id,
                        user_id=command.subject.user_id,
                        operation_id=operation_id,
                        command_hash=command_hash,
                        producer_source_type=producer_source_type,
                    )
                    if replay is not None:
                        return replay
                    raise StaleSourceRevisionError() from error
            else:
                source = sources[0]
                source_id = str(source.get("source_id"))
                previous_revision_id = str(source.get("current_revision_id"))
                if (
                    command.expected_revision_id is None
                    or str(command.expected_revision_id) != previous_revision_id
                ):
                    raise StaleSourceRevisionError()
                if source.get("owner_source_type") != producer_source_type:
                    raise SourceLifecycleStateError(
                        message="Source producer authority does not match the aggregate owner"
                    )
                if source.get("redaction_status") != command.redaction_status:
                    raise SourceLifecycleStateError(message="Source redaction status is immutable")
                state = str(source.get("state"))
                if state == "purged":
                    raise SourceLifecycleStateError(message="Purged sources cannot be reactivated")
                if state == "deleted":
                    if not command.reactivate_deleted:
                        raise SourceLifecycleStateError(
                            message="Deleted sources require explicit reactivation"
                        )
                    if (
                        source.get("scope_path") != command.scope_path
                        or source.get("visibility") != command.visibility
                    ):
                        raise SourceLifecycleStateError(
                            message="Source reactivation cannot widen scope or visibility"
                        )
                    outcome = "reactivated"
                else:
                    if command.reactivate_deleted:
                        raise SourceLifecycleStateError(
                            message="Reactivation is valid only for a deleted source"
                        )
                    if source.get("visibility") == "user" and command.visibility == "tenant":
                        raise SourceLifecycleStateError(
                            message="Active source replacement cannot widen visibility"
                        )
                    outcome = "replaced"
                revision_cell = source.get("revision_number")
                if not isinstance(revision_cell, int):
                    raise SourceLifecycleStateError(message="Stored source revision is invalid")
                revision_number = revision_cell + 1

            revision_id = str(uuid.uuid4())
            cell_rows = await write_revision_cells(
                conn,
                command=command,
                producer_source_type=producer_source_type,
                source_id=source_id,
                revision_id=revision_id,
                stable_key=stable_key,
            )

            embedding_jobs_queued = 0
            config = get_core_config()
            if config.embedding_enrichment.enabled:
                profile = config.embeddings.space_id
                for _ordinal, _record_key, cell_id, digest, *_rest in cell_rows:
                    job_id = str(uuid.uuid4())
                    key = embedding_idempotency_key(
                        tenant_id=tenant_id,
                        cell_id=cell_id,
                        content_hash=digest,
                        profile=profile,
                    )
                    await conn.execute(
                        """
                        INSERT INTO cell_embedding_jobs (
                            job_id, tenant_id, cell_id, content_hash, profile, status, attempt, idempotency_key
                        ) VALUES (
                            %(job_id)s, %(tenant_id)s, %(cell_id)s, %(content_hash)s, %(profile)s, 'pending', 0, %(idempotency_key)s
                        )
                        """,
                        {
                            "job_id": job_id,
                            "tenant_id": tenant_id,
                            "cell_id": cell_id,
                            "content_hash": digest,
                            "profile": profile,
                            "idempotency_key": key,
                        },
                    )
                    embedding_jobs_queued += 1

            try:
                async with conn.transaction():
                    await conn.execute(
                        """
                INSERT INTO cell_source_revisions (
                    revision_id, source_id, tenant_id, revision_number, operation_id,
                    command_hash, operation_kind, normalization_profile_id,
                    normalization_profile_version, producer_source_type,
                    redaction_status,
                    resolved_adapter_name, resolved_adapter_version,
                    resolved_adapter_digest, manifest_hash, applied_outcome,
                    result_state, previous_revision_id, record_count,
                    embedding_jobs_queued
                ) VALUES (
                    %(revision_id)s, %(source_id)s, %(tenant_id)s, %(revision_number)s,
                    %(operation_id)s, %(command_hash)s, %(operation_kind)s,
                    %(profile_id)s, %(profile_version)s, %(producer_source_type)s,
                    %(redaction_status)s,
                    %(adapter_name)s, %(adapter_version)s, %(adapter_digest)s,
                    %(manifest_hash)s, %(outcome)s, 'active',
                    %(previous_revision_id)s, %(record_count)s, %(embedding_jobs_queued)s
                )
                        """,
                        {
                            "revision_id": revision_id,
                            "source_id": source_id,
                            "tenant_id": tenant_id,
                            "revision_number": revision_number,
                            "operation_id": operation_id,
                            "command_hash": command_hash,
                            "operation_kind": "reactivate"
                            if outcome == "reactivated"
                            else "ingest",
                            "profile_id": command.normalization_profile.profile_id,
                            "profile_version": command.normalization_profile.profile_version,
                            "producer_source_type": producer_source_type,
                            "redaction_status": command.redaction_status,
                            "adapter_name": adapter_evidence.name
                            if adapter_evidence is not None
                            else None,
                            "adapter_version": adapter_evidence.version
                            if adapter_evidence is not None
                            else None,
                            "adapter_digest": adapter_evidence.digest
                            if adapter_evidence is not None
                            else None,
                            "manifest_hash": manifest_hash(cell_rows),
                            "outcome": outcome,
                            "previous_revision_id": previous_revision_id,
                            "record_count": len(cell_rows),
                            "embedding_jobs_queued": embedding_jobs_queued,
                        },
                    )
            except UniqueViolation as error:
                replay = await self._replay(
                    conn,
                    tenant_id=tenant_id,
                    user_id=command.subject.user_id,
                    operation_id=operation_id,
                    command_hash=command_hash,
                    producer_source_type=producer_source_type,
                )
                if replay is not None:
                    return replay
                raise SourceOperationConflictError() from error
            for ordinal, record_key, cell_id, digest, label, locator, anchor, detail in cell_rows:
                await conn.execute(
                    """
                    INSERT INTO cell_source_revision_cells (
                        tenant_id, source_id, revision_id, ordinal, record_key,
                        cell_id, content_hash, reference_label, reference_locator,
                        reference_anchor, adapter_detail
                    ) VALUES (
                        %(tenant_id)s, %(source_id)s, %(revision_id)s, %(ordinal)s,
                        %(record_key)s, %(cell_id)s, %(content_hash)s, %(reference_label)s,
                        %(reference_locator)s, %(reference_anchor)s, %(adapter_detail)s
                    )
                    """,
                    {
                        "tenant_id": tenant_id,
                        "source_id": source_id,
                        "revision_id": revision_id,
                        "ordinal": ordinal,
                        "record_key": record_key,
                        "cell_id": cell_id,
                        "content_hash": digest,
                        "reference_label": label,
                        "reference_locator": locator,
                        "reference_anchor": anchor,
                        "adapter_detail": detail,
                    },
                )
            await conn.execute(
                """
                UPDATE cell_sources
                SET state = 'active', current_revision_id = %(revision_id)s,
                    revision_number = %(revision_number)s, visibility = %(visibility)s,
                    deleted_at = NULL, updated_at = now()
                WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                """,
                {
                    "revision_id": revision_id,
                    "revision_number": revision_number,
                    "visibility": command.visibility,
                    "tenant_id": tenant_id,
                    "source_id": source_id,
                },
            )
            if graph_enrichment_retry_limit is not None:
                owner_eligibility = graph_source_owner_eligibility(command.subject.user_id)
                if owner_eligibility == "invalid":
                    raise GraphEnrichmentSnapshotRejected(
                        "source graph trigger requires a concrete source owner"
                    )
                if owner_eligibility == "eligible":
                    snapshot = accepted_revision_snapshot(
                        command=command,
                        source_id=source_id,
                        revision_id=revision_id,
                        manifest_hash=manifest_hash(cell_rows),
                        cell_rows=cell_rows,
                    )
                    await self.enqueue_graph_enrichment_in_transaction(
                        transaction=conn,
                        request=GraphEnrichmentRequest(
                            tenant_id=snapshot.tenant_id,
                            source_id=snapshot.source_id,
                            source_revision_id=snapshot.source_revision_id,
                            operation_id=command.operation_id,
                            snapshot_digest=snapshot.snapshot_digest(),
                        ),
                        retry_limit=graph_enrichment_retry_limit,
                    )
            return CellSourceResult(
                outcome=outcome,
                source_id=uuid.UUID(source_id),
                revision_id=uuid.UUID(revision_id),
                previous_revision_id=uuid.UUID(previous_revision_id)
                if previous_revision_id is not None
                else None,
                state="active",
                record_count=len(cell_rows),
                embedding_jobs_queued=embedding_jobs_queued,
            )
