"""Atomic canonical Cell-source aggregate persistence for PostgreSQL."""

from __future__ import annotations

import uuid
from abc import ABC
from collections.abc import Sequence
from hashlib import sha256

from contextunity.core.cell_source import (
    CELL_SOURCE_RESULT_SCHEMA,
    CellSourceCommand,
    CellSourceResult,
    DeleteCellSourceCommand,
    cell_source_command_hash,
)
from contextunity.core.parsing import json_dumps
from contextunity.core.types import JsonDict
from psycopg.errors import UniqueViolation

from contextunity.brain.core.exceptions import (
    BrainValidationError,
    SourceLifecycleStateError,
    SourceOperationConflictError,
    StaleSourceRevisionError,
)
from contextunity.brain.source_lifecycle import (
    cell_kind_for_command,
    cell_visibility_for_command,
    ingestion_kind,
    record_content_hash,
    record_metadata,
    source_family,
    source_identity_hash,
    source_key,
    validate_normalization_profile,
)
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL

from .base import PostgresStoreBase
from .helpers import Json, PgConnection, fetch_all


def _result_from_row(row: JsonDict, *, replayed: bool) -> CellSourceResult:
    return CellSourceResult.model_validate_json(
        json_dumps(
            {
                "schema": CELL_SOURCE_RESULT_SCHEMA,
                "outcome": row.get("applied_outcome"),
                "replayed": replayed,
                "source_id": row.get("source_id"),
                "revision_id": row.get("revision_id"),
                "previous_revision_id": row.get("previous_revision_id"),
                "state": row.get("result_state"),
                "record_count": row.get("record_count"),
                "embedding_jobs_queued": row.get("embedding_jobs_queued"),
            }
        )
    )


def _manifest_hash(rows: list[tuple[int, str, str, str]]) -> str:
    payload = [
        {"ordinal": ordinal, "record_key": record_key, "cell_id": cell_id, "content_hash": digest}
        for ordinal, record_key, cell_id, digest in rows
    ]
    return (
        "sha256:"
        + sha256(
            json_dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
    )


class SourceLifecycleMixin(PostgresStoreBase, ABC):
    """PostgreSQL implementation of source revision CAS, replay, and currentness."""

    @staticmethod
    async def _replay(
        conn: PgConnection,
        *,
        tenant_id: str,
        operation_id: str,
        command_hash: str,
        producer_source_type: str,
    ) -> CellSourceResult | None:
        rows = await fetch_all(
            conn,
            """
            SELECT revision_id, source_id, previous_revision_id, command_hash,
                   producer_source_type, applied_outcome, result_state, record_count,
                   embedding_jobs_queued
            FROM cell_source_revisions
            WHERE tenant_id = %(tenant_id)s AND operation_id = %(operation_id)s
            """,
            {"tenant_id": tenant_id, "operation_id": operation_id},
        )
        if not rows:
            return None
        row = rows[0]
        if (
            row.get("command_hash") != command_hash
            or row.get("producer_source_type") != producer_source_type
        ):
            raise SourceOperationConflictError()
        return _result_from_row(row, replayed=True)

    async def get_cell_source_replay(
        self,
        *,
        tenant_id: str,
        user_id: str | None,
        operation_id: str,
        command_hash: str,
        producer_source_type: str,
    ) -> CellSourceResult | None:
        """Read one exact durable receipt before applying mutable C0 bounds."""
        async with await self.tenant_connection(tenant_id, user_id=user_id) as conn:
            return await self._replay(
                conn,
                tenant_id=tenant_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )

    async def apply_cell_source_command(
        self,
        *,
        command: CellSourceCommand,
        producer_source_type: str,
    ) -> CellSourceResult:
        validate_normalization_profile(command)
        tenant_id = command.subject.tenant_id
        operation_id = str(command.operation_id)
        command_hash = cell_source_command_hash(command)
        identity_hash = source_identity_hash(command)
        family = source_family(command.source)
        kind = ingestion_kind(command.source)
        stable_key = source_key(command.source)
        async with await self.tenant_connection(
            tenant_id,
            user_id=command.subject.user_id,
        ) as conn:
            replay = await self._replay(
                conn,
                tenant_id=tenant_id,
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
                       scope_path::text AS scope_path, visibility, owner_source_type
                FROM cell_sources
                WHERE tenant_id = %(tenant_id)s AND identity_hash = %(identity_hash)s
                FOR UPDATE
                """,
                {"tenant_id": tenant_id, "identity_hash": identity_hash},
            )
            if sources:
                replay = await self._replay(
                    conn,
                    tenant_id=tenant_id,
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
                                ingestion_kind, source_key, scope_path, visibility,
                                owner_source_type, state, current_revision_id, revision_number
                            ) VALUES (
                                %(source_id)s, %(tenant_id)s, %(user_id)s, %(identity_hash)s,
                                %(source_family)s, %(ingestion_kind)s, %(source_key)s,
                                %(scope_path)s::ltree, %(visibility)s, %(owner_source_type)s,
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
                                "owner_source_type": producer_source_type,
                            },
                        )
                except UniqueViolation as error:
                    replay = await self._replay(
                        conn,
                        tenant_id=tenant_id,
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
            cell_rows: list[tuple[int, str, str, str]] = []
            cell_kind = cell_kind_for_command(command)
            visibility = cell_visibility_for_command(command)
            for ordinal, record in enumerate(command.records):
                content_hash = record_content_hash(
                    command=command,
                    record=record,
                    producer_source_type=producer_source_type,
                )
                cell_id = str(
                    uuid.uuid5(
                        uuid.UUID(revision_id),
                        record.record_key + content_hash,
                    )
                )
                metadata = record_metadata(
                    command=command,
                    record=record,
                    source_id=source_id,
                    revision_id=revision_id,
                )
                await conn.execute(
                    """
                    INSERT INTO cells (
                        id, tenant_id, user_id, cell_kind, source_type, source_id,
                        source_revision_id, source_record_key, source_ref, content,
                        struct_data, scope_path, content_hash, confidence, visibility,
                        updated_at
                    ) VALUES (
                        %(id)s, %(tenant_id)s, %(user_id)s, %(cell_kind)s,
                        %(source_type)s, %(source_id)s, %(source_revision_id)s,
                        %(source_record_key)s, %(source_ref)s, %(content)s,
                        %(struct_data)s, %(scope_path)s::ltree, %(content_hash)s,
                        0.8, %(visibility)s, now()
                    )
                    """,
                    {
                        "id": cell_id,
                        "tenant_id": tenant_id,
                        "user_id": command.subject.user_id,
                        "cell_kind": cell_kind,
                        "source_type": producer_source_type,
                        "source_id": source_id,
                        "source_revision_id": revision_id,
                        "source_record_key": record.record_key,
                        "source_ref": stable_key,
                        "content": record.search_text,
                        "struct_data": Json(metadata),
                        "scope_path": command.scope_path,
                        "content_hash": content_hash,
                        "visibility": visibility,
                    },
                )
                cell_rows.append((ordinal, record.record_key, cell_id, content_hash))

            try:
                async with conn.transaction():
                    await conn.execute(
                        """
                INSERT INTO cell_source_revisions (
                    revision_id, source_id, tenant_id, revision_number, operation_id,
                    command_hash, operation_kind, normalization_profile_id,
                    normalization_profile_version, producer_source_type,
                    resolved_adapter_name, resolved_adapter_version,
                    resolved_adapter_digest, manifest_hash, applied_outcome,
                    result_state, previous_revision_id, record_count,
                    embedding_jobs_queued
                ) VALUES (
                    %(revision_id)s, %(source_id)s, %(tenant_id)s, %(revision_number)s,
                    %(operation_id)s, %(command_hash)s, %(operation_kind)s,
                    %(profile_id)s, %(profile_version)s, %(producer_source_type)s,
                    NULL, NULL, NULL, %(manifest_hash)s, %(outcome)s, 'active',
                    %(previous_revision_id)s, %(record_count)s, 0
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
                            "manifest_hash": _manifest_hash(cell_rows),
                            "outcome": outcome,
                            "previous_revision_id": previous_revision_id,
                            "record_count": len(cell_rows),
                        },
                    )
            except UniqueViolation as error:
                replay = await self._replay(
                    conn,
                    tenant_id=tenant_id,
                    operation_id=operation_id,
                    command_hash=command_hash,
                    producer_source_type=producer_source_type,
                )
                if replay is not None:
                    return replay
                raise SourceOperationConflictError() from error
            for ordinal, record_key, cell_id, digest in cell_rows:
                await conn.execute(
                    """
                    INSERT INTO cell_source_revision_cells (
                        tenant_id, source_id, revision_id, ordinal, record_key,
                        cell_id, content_hash
                    ) VALUES (
                        %(tenant_id)s, %(source_id)s, %(revision_id)s, %(ordinal)s,
                        %(record_key)s, %(cell_id)s, %(content_hash)s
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
                    },
                )
            await conn.execute(
                """
                UPDATE cell_sources
                SET state = 'active', current_revision_id = %(revision_id)s,
                    revision_number = %(revision_number)s, visibility = %(visibility)s,
                    deleted_at = NULL,
                    updated_at = now()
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
            return CellSourceResult(
                outcome=outcome,
                source_id=uuid.UUID(source_id),
                revision_id=uuid.UUID(revision_id),
                previous_revision_id=(
                    uuid.UUID(previous_revision_id) if previous_revision_id is not None else None
                ),
                state="active",
                record_count=len(cell_rows),
                embedding_jobs_queued=0,
            )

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
        family = source_family(command.source)
        kind = ingestion_kind(command.source)
        stable_key = source_key(command.source)
        async with await self.tenant_connection(
            tenant_id,
            user_id=command.subject.user_id,
        ) as conn:
            replay = await self._replay(
                conn,
                tenant_id=tenant_id,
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
                       owner_source_type
                FROM cell_sources
                WHERE tenant_id = %(tenant_id)s
                  AND user_id IS NOT DISTINCT FROM %(user_id)s
                  AND source_family = %(source_family)s
                  AND ingestion_kind IS NOT DISTINCT FROM %(ingestion_kind)s
                  AND source_key = %(source_key)s
                  AND current_revision_id = %(expected_revision_id)s
                FOR UPDATE
                """,
                {
                    "tenant_id": tenant_id,
                    "user_id": command.subject.user_id,
                    "source_family": family,
                    "ingestion_kind": kind,
                    "source_key": stable_key,
                    "expected_revision_id": expected_revision_id,
                },
            )
            replay = await self._replay(
                conn,
                tenant_id=tenant_id,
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
            revision_number = revision_cell + 1
            revision_id = str(uuid.uuid4())
            prior_rows = await fetch_all(
                conn,
                """
                SELECT normalization_profile_id, normalization_profile_version,
                       resolved_adapter_name, resolved_adapter_version,
                       resolved_adapter_digest
                FROM cell_source_revisions
                WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s
                """,
                {"tenant_id": tenant_id, "revision_id": expected_revision_id},
            )
            if not prior_rows:
                raise StaleSourceRevisionError()
            prior = prior_rows[0]
            await conn.execute(
                """
                INSERT INTO cell_source_revisions (
                    revision_id, source_id, tenant_id, revision_number, operation_id,
                    command_hash, operation_kind, normalization_profile_id,
                    normalization_profile_version, producer_source_type,
                    resolved_adapter_name, resolved_adapter_version,
                    resolved_adapter_digest, manifest_hash, applied_outcome,
                    result_state, previous_revision_id, record_count,
                    embedding_jobs_queued
                ) VALUES (
                    %(revision_id)s, %(source_id)s, %(tenant_id)s, %(revision_number)s,
                    %(operation_id)s, %(command_hash)s, 'delete', %(profile_id)s,
                    %(profile_version)s, %(producer_source_type)s, %(adapter_name)s,
                    %(adapter_version)s, %(adapter_digest)s, %(manifest_hash)s,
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
                    "adapter_name": prior.get("resolved_adapter_name"),
                    "adapter_version": prior.get("resolved_adapter_version"),
                    "adapter_digest": prior.get("resolved_adapter_digest"),
                    "manifest_hash": _manifest_hash([]),
                    "previous_revision_id": expected_revision_id,
                },
            )
            await conn.execute(
                """
                UPDATE cell_sources
                SET state = 'deleted', current_revision_id = %(revision_id)s,
                    revision_number = %(revision_number)s, deleted_at = now(),
                    updated_at = now()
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

    async def purge_cell_source(
        self,
        *,
        command: DeleteCellSourceCommand,
        producer_source_type: str,
        max_dependency_rows: int,
    ) -> CellSourceResult:
        """Physically erase bounded Brain-owned source data and retain a purge receipt."""
        if not command.purge:
            raise BrainValidationError(message="Source purge requires a purge command")
        tenant_id = command.subject.tenant_id
        operation_id = str(command.operation_id)
        command_hash = cell_source_command_hash(command)
        expected_revision_id = str(command.expected_revision_id)
        family = source_family(command.source)
        kind = ingestion_kind(command.source)
        stable_key = source_key(command.source)
        async with await self.tenant_connection(
            tenant_id,
            user_id=command.subject.user_id,
        ) as conn:
            replay = await self._replay(
                conn,
                tenant_id=tenant_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )
            if replay is not None:
                return replay
            sources = await fetch_all(
                conn,
                """
                SELECT source_id, current_revision_id, revision_number, state, owner_source_type
                FROM cell_sources
                WHERE tenant_id = %(tenant_id)s
                  AND user_id IS NOT DISTINCT FROM %(user_id)s
                  AND source_family = %(source_family)s
                  AND ingestion_kind IS NOT DISTINCT FROM %(ingestion_kind)s
                  AND source_key = %(source_key)s
                  AND current_revision_id = %(expected_revision_id)s
                FOR UPDATE
                """,
                {
                    "tenant_id": tenant_id,
                    "user_id": command.subject.user_id,
                    "source_family": family,
                    "ingestion_kind": kind,
                    "source_key": stable_key,
                    "expected_revision_id": expected_revision_id,
                },
            )
            replay = await self._replay(
                conn,
                tenant_id=tenant_id,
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
            if source.get("state") == "purged":
                raise SourceLifecycleStateError(message="Source is already purged")
            source_id = str(source.get("source_id"))
            revision_cell = source.get("revision_number")
            if not isinstance(revision_cell, int):
                raise SourceLifecycleStateError(message="Stored source revision is invalid")
            prior_rows = await fetch_all(
                conn,
                """
                SELECT normalization_profile_id, normalization_profile_version,
                       resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest
                FROM cell_source_revisions
                WHERE tenant_id = %(tenant_id)s AND revision_id = %(revision_id)s
                """,
                {"tenant_id": tenant_id, "revision_id": expected_revision_id},
            )
            if not prior_rows:
                raise StaleSourceRevisionError()
            dependency_rows = await fetch_all(
                conn,
                """
                SELECT
                    (SELECT COUNT(*) FROM cells
                     WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                    + (SELECT COUNT(*) FROM cell_source_revision_cells
                       WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                    + (SELECT COUNT(*) FROM cell_source_revisions
                       WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                    + (SELECT COUNT(*) FROM cell_embedding_jobs
                       WHERE tenant_id = %(tenant_id)s AND cell_id IN (
                           SELECT id FROM cells
                           WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                       ))
                    + (SELECT COUNT(*) FROM cell_aliases
                       WHERE tenant_id = %(tenant_id)s AND node_id IN (
                           SELECT id FROM cells
                           WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                       ))
                    + (SELECT COUNT(*) FROM cell_edges
                       WHERE tenant_id = %(tenant_id)s AND (
                           source_cell_id IN (SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                           OR target_cell_id IN (SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                       ))
                    + (SELECT COUNT(*) FROM cell_edge_revisions
                       WHERE tenant_id = %(tenant_id)s AND (
                           source_cell_id IN (SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                           OR target_cell_id IN (SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                       )) AS dependency_count
                """,
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            dependency_count = (
                dependency_rows[0].get("dependency_count") if dependency_rows else None
            )
            if not isinstance(dependency_count, int):
                raise SourceLifecycleStateError(
                    message="Stored purge dependency inventory is invalid"
                )
            if dependency_count > max_dependency_rows:
                raise BrainValidationError(
                    message="Source purge exceeds the configured dependency bound"
                )
            prior = prior_rows[0]
            revision_id = str(uuid.uuid4())
            revision_number = revision_cell + 1
            await conn.execute(
                """
                INSERT INTO cell_source_revisions (
                    revision_id, source_id, tenant_id, revision_number, operation_id,
                    command_hash, operation_kind, normalization_profile_id,
                    normalization_profile_version, producer_source_type,
                    resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest,
                    manifest_hash, applied_outcome, result_state, previous_revision_id,
                    record_count, embedding_jobs_queued
                ) VALUES (
                    %(revision_id)s, %(source_id)s, %(tenant_id)s, %(revision_number)s,
                    %(operation_id)s, %(command_hash)s, 'purge', %(profile_id)s,
                    %(profile_version)s, %(producer_source_type)s, %(adapter_name)s,
                    %(adapter_version)s, %(adapter_digest)s, %(manifest_hash)s,
                    'purged', 'purged', %(previous_revision_id)s, 0, 0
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
                    "adapter_name": prior.get("resolved_adapter_name"),
                    "adapter_version": prior.get("resolved_adapter_version"),
                    "adapter_digest": prior.get("resolved_adapter_digest"),
                    "manifest_hash": _manifest_hash([]),
                    "previous_revision_id": expected_revision_id,
                },
            )
            await conn.execute(
                """
                UPDATE cell_sources
                SET state = 'purged', current_revision_id = %(revision_id)s,
                    revision_number = %(revision_number)s, purged_at = now(), updated_at = now()
                WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                """,
                {
                    "revision_id": revision_id,
                    "revision_number": revision_number,
                    "tenant_id": tenant_id,
                    "source_id": source_id,
                },
            )
            _ = await conn.execute(
                "SELECT set_config('app.source_purge_authorized', 'allow', true)"
            )
            cell_scope = (
                "SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s"
            )
            await conn.execute(
                f"""
                DELETE FROM cell_edges WHERE tenant_id = %(tenant_id)s AND (
                    source_cell_id IN ({cell_scope}) OR target_cell_id IN ({cell_scope})
                )
                """,
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            await conn.execute(
                f"""
                DELETE FROM cell_edge_revisions WHERE tenant_id = %(tenant_id)s AND (
                    source_cell_id IN ({cell_scope}) OR target_cell_id IN ({cell_scope})
                )
                """,
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            await conn.execute(
                f"DELETE FROM cell_aliases WHERE tenant_id = %(tenant_id)s AND node_id IN ({cell_scope})",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            await conn.execute(
                f"DELETE FROM cell_embedding_jobs WHERE tenant_id = %(tenant_id)s AND cell_id IN ({cell_scope})",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            await conn.execute(
                "DELETE FROM cell_source_revision_cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            await conn.execute(
                "DELETE FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            await conn.execute(
                """
                DELETE FROM cell_source_revisions
                WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                  AND revision_id <> %(purge_revision_id)s
                """,
                {
                    "tenant_id": tenant_id,
                    "source_id": source_id,
                    "purge_revision_id": revision_id,
                },
            )
            return CellSourceResult(
                outcome="purged",
                source_id=uuid.UUID(source_id),
                revision_id=uuid.UUID(revision_id),
                previous_revision_id=uuid.UUID(expected_revision_id),
                state="purged",
                record_count=0,
                embedding_jobs_queued=0,
            )

    async def current_cell_ids(
        self,
        *,
        tenant_id: str,
        cell_ids: Sequence[str],
    ) -> frozenset[str]:
        if not cell_ids:
            return frozenset()
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all(
                conn,
                f"""
                SELECT cells.id FROM cells
                WHERE cells.tenant_id = %(tenant_id)s
                  AND cells.id = ANY(%(cell_ids)s::text[])
                  AND {CELL_CURRENTNESS_SQL}
                """,
                {"tenant_id": tenant_id, "cell_ids": list(cell_ids)},
            )
            return frozenset(str(row.get("id")) for row in rows)


__all__ = ["SourceLifecycleMixin"]
