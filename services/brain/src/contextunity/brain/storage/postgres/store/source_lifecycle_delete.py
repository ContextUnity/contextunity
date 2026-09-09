"""PostgreSQL logical source deletion."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from contextunity.core.cell_source import (
    CellSourceResult,
    DeleteCellSourceCommand,
    cell_source_command_hash,
)

from contextunity.brain.core.exceptions import (
    BrainValidationError,
    SourceLifecycleStateError,
    StaleSourceRevisionError,
)
from contextunity.brain.source_lifecycle import source_identity_hash

from .helpers import fetch_all
from .source_lifecycle_common import (
    lock_source_lifecycle,
    manifest_hash,
)

if TYPE_CHECKING:
    from .source_lifecycle_common import (
        SourceLifecycleOperationProtocol as SourceLifecycleOperationBase,
    )
else:
    from .base import PostgresStoreBase as SourceLifecycleOperationBase


class SourceLifecycleDeleteMixin(SourceLifecycleOperationBase):
    async def delete_cell_source(
        self,
        *,
        command: DeleteCellSourceCommand,
        producer_source_type: str,
    ) -> CellSourceResult:
        tenant_id = command.subject.tenant_id
        operation_id = str(command.operation_id)
        command_hash = cell_source_command_hash(command)
        expected_revision_id = str(command.expected_revision_id)
        identity_hash = source_identity_hash(command)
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
                SELECT source_id, current_revision_id, revision_number, state, redaction_status, owner_source_type
                FROM cell_sources
                WHERE tenant_id = %(tenant_id)s AND identity_hash = %(identity_hash)s
                  AND current_revision_id = %(expected_revision_id)s
                FOR UPDATE
                """,
                {
                    "tenant_id": tenant_id,
                    "identity_hash": identity_hash,
                    "expected_revision_id": expected_revision_id,
                },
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
            if not sources:
                raise StaleSourceRevisionError()
            source = sources[0]
            if source.get("owner_source_type") != producer_source_type:
                raise SourceLifecycleStateError(
                    message="Source producer authority does not match the aggregate owner"
                )
            if source.get("state") != "active":
                raise SourceLifecycleStateError(message="Only an active source can be deleted")
            source_id = str(source.get("source_id"))
            revision_cell = source.get("revision_number")
            if not isinstance(revision_cell, int):
                raise SourceLifecycleStateError(message="Stored source revision is invalid")
            prior_rows = await fetch_all(
                conn,
                """
                SELECT normalization_profile_id, normalization_profile_version, redaction_status,
                       resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest
                FROM cell_source_revisions
                WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s
                """,
                {"tenant_id": tenant_id, "revision_id": expected_revision_id},
            )
            if not prior_rows:
                raise StaleSourceRevisionError()
            prior = prior_rows[0]
            revision_id = str(uuid.uuid4())
            revision_number = revision_cell + 1
            await conn.execute(
                """
                INSERT INTO cell_source_revisions (
                    revision_id, source_id, tenant_id, revision_number, operation_id,
                    command_hash, operation_kind, normalization_profile_id,
                    normalization_profile_version, producer_source_type,
                    redaction_status,
                    resolved_adapter_name, resolved_adapter_version,
                    resolved_adapter_digest, manifest_hash, applied_outcome,
                    result_state, previous_revision_id, record_count, embedding_jobs_queued
                ) VALUES (
                    %(revision_id)s, %(source_id)s, %(tenant_id)s, %(revision_number)s,
                    %(operation_id)s, %(command_hash)s, 'delete', %(profile_id)s,
                    %(profile_version)s, %(producer_source_type)s, %(redaction_status)s,
                    %(adapter_name)s, %(adapter_version)s, %(adapter_digest)s, %(manifest_hash)s,
                    'deleted', 'deleted', %(previous_revision_id)s, 0, 0
                )
                """,
                {
                    "revision_id": revision_id,
                    "source_id": source_id,
                    "tenant_id": tenant_id,
                    "revision_number": revision_number,
                    "operation_id": operation_id,
                    "command_hash": command_hash,
                    "profile_id": prior.get("normalization_profile_id"),
                    "profile_version": prior.get("normalization_profile_version"),
                    "producer_source_type": producer_source_type,
                    "redaction_status": source.get("redaction_status"),
                    "adapter_name": prior.get("resolved_adapter_name"),
                    "adapter_version": prior.get("resolved_adapter_version"),
                    "adapter_digest": prior.get("resolved_adapter_digest"),
                    "manifest_hash": manifest_hash([]),
                    "previous_revision_id": expected_revision_id,
                },
            )
            await conn.execute(
                """
                UPDATE cell_sources
                SET state = 'deleted', current_revision_id = %(revision_id)s,
                    revision_number = %(revision_number)s, deleted_at = now(), updated_at = now()
                WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                """,
                {
                    "revision_id": revision_id,
                    "revision_number": revision_number,
                    "tenant_id": tenant_id,
                    "source_id": source_id,
                },
            )
            return CellSourceResult(
                outcome="deleted",
                source_id=uuid.UUID(source_id),
                revision_id=uuid.UUID(revision_id),
                previous_revision_id=uuid.UUID(expected_revision_id),
                state="deleted",
                record_count=0,
                embedding_jobs_queued=0,
            )
