"""Atomic canonical Cell-source aggregate persistence for PostgreSQL."""

from __future__ import annotations

import uuid
from abc import ABC
from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from hashlib import sha256
from typing import Literal
from uuid import UUID

from contextunity.core.cell_source import (
    CELL_SOURCE_RESULT_SCHEMA,
    CellSourceCommand,
    CellSourceResult,
    DeleteCellSourceCommand,
    cell_source_command_hash,
)
from contextunity.core.parsing import json_dumps
from contextunity.core.types import JsonDict
from psycopg import AsyncConnection
from psycopg import Error as PsycopgError
from psycopg.errors import UniqueViolation
from psycopg_pool import PoolTimeout

from contextunity.brain.core.exceptions import (
    BrainGraphError,
    BrainStorageError,
    BrainValidationError,
    SourceLifecycleStateError,
    SourceOperationConflictError,
    StaleSourceRevisionError,
)
from contextunity.brain.graph_enrichment import (
    DerivedDocumentGraphNode,
    GraphEnrichmentRequest,
    ImmutableSourceRevisionSnapshot,
    SnapshotMember,
)
from contextunity.brain.graph_enrichment.errors import (
    GraphEnrichmentSnapshotRejected,
)
from contextunity.brain.source_lifecycle import (
    cell_kind_for_command,
    cell_visibility_for_command,
    ingestion_kind,
    record_content_hash,
    record_metadata,
    record_title,
    resolve_normalization_evidence,
    source_family,
    source_identity_hash,
    source_key,
)
from contextunity.brain.storage.currentness import CELL_CURRENTNESS_SQL
from contextunity.brain.storage.source_purge_receipts import receipt_payloads_contain_cell_ids

from .base import PostgresStoreBase
from .helpers import Json, PgConnection, execute, fetch_all, fetch_all_raw

_EDGE_DEPENDENCY_CTE = """
    WITH source_cells AS (
        SELECT id
        FROM cells
        WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
    ), affected_edges AS (
        SELECT edge_id
        FROM cell_edges
        WHERE tenant_id = %(tenant_id)s AND (
            source_cell_id IN (SELECT id FROM source_cells)
            OR target_cell_id IN (SELECT id FROM source_cells)
        )
        UNION
        SELECT revision.edge_id
        FROM cell_edge_revisions AS revision
        WHERE revision.tenant_id = %(tenant_id)s AND (
            revision.source_cell_id IN (SELECT id FROM source_cells)
            OR revision.target_cell_id IN (SELECT id FROM source_cells)
            OR EXISTS (
                SELECT 1
                FROM jsonb_array_elements(revision.evidence_refs) AS evidence
                WHERE evidence->>'kind' = 'brain_cell'
                  AND evidence->>'id' IN (SELECT id FROM source_cells)
            )
        )
    )
"""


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


type ManifestRow = tuple[int, str, str, str, str | None, str | None, str | None, bytes | None]


def _manifest_hash(rows: list[ManifestRow]) -> str:
    payload = [
        {
            "ordinal": ordinal,
            "record_key": record_key,
            "cell_id": cell_id,
            "content_hash": digest,
            "reference_label": label,
            "reference_locator": locator,
            "reference_anchor": anchor,
            "adapter_detail_hex": detail.hex() if detail is not None else None,
        }
        for ordinal, record_key, cell_id, digest, label, locator, anchor, detail in rows
    ]
    return (
        "sha256:"
        + sha256(
            json_dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
    )


def _accepted_snapshot(
    *,
    command: CellSourceCommand,
    source_id: str,
    revision_id: str,
    manifest_hash: str,
    cell_rows: list[ManifestRow],
) -> ImmutableSourceRevisionSnapshot:
    """Materialize the just-written current revision before its transaction commits."""
    scope_path = command.scope_path
    if scope_path is None:
        raise GraphEnrichmentSnapshotRejected(
            "accepted source revision cannot form a graph snapshot"
        )
    try:
        return ImmutableSourceRevisionSnapshot(
            tenant_id=command.subject.tenant_id,
            source_id=UUID(source_id),
            source_revision_id=UUID(revision_id),
            source_owner_user_id=command.subject.user_id,
            source_visibility=command.visibility,
            scope_path=scope_path,
            manifest_digest=manifest_hash,
            members=tuple(
                SnapshotMember(
                    ordinal=ordinal,
                    record_key=record.record_key,
                    content=record.search_text,
                    content_hash=sha256(record.search_text.encode("utf-8")).hexdigest(),
                    manifest_cell_id=UUID(cell_id),
                    scope_path=scope_path,
                    source_visibility=command.visibility,
                )
                for record, (
                    ordinal,
                    _key,
                    cell_id,
                    _digest,
                    _label,
                    _locator,
                    _anchor,
                    _detail,
                ) in zip(command.records, cell_rows, strict=True)
            ),
        )
    except ValueError as exc:
        raise GraphEnrichmentSnapshotRejected(
            "accepted source revision cannot form a graph snapshot"
        ) from exc


def _snapshot_required_str(value: object, *, field: str) -> str:
    if isinstance(value, str):
        return value
    raise BrainGraphError(message=f"Source snapshot has an invalid {field}")


def _snapshot_optional_str(value: object, *, field: str) -> str | None:
    if value is None or isinstance(value, str):
        return value
    raise BrainGraphError(message=f"Source snapshot has an invalid {field}")


def _snapshot_ordinal(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raise BrainGraphError(message="Source snapshot has an invalid manifest ordinal")


def _snapshot_visibility(value: object) -> Literal["user", "tenant"]:
    if value == "user":
        return "user"
    if value == "tenant":
        return "tenant"
    raise BrainGraphError(message="Source snapshot has an invalid visibility")


async def _lock_source_lifecycle(conn: PgConnection, *, tenant_id: str, source_id: str) -> None:
    """Serialize lifecycle replacement with source-backed CellEdge mutation."""
    await execute(
        conn,
        "SELECT pg_advisory_xact_lock(hashtextextended(%(lock_key)s, 0))",
        {"lock_key": f"source-lifecycle:{tenant_id}:{source_id}"},
    )


class SourceLifecycleMixin(PostgresStoreBase, ABC):
    """PostgreSQL implementation of source revision CAS, replay, and currentness."""

    async def enqueue_graph_enrichment_in_transaction(
        self,
        *,
        transaction: PgConnection,
        request: GraphEnrichmentRequest,
        retry_limit: int,
    ) -> object: ...

    @asynccontextmanager
    async def _source_lifecycle_connection(
        self, tenant_id: str, *, user_id: str | None
    ) -> AsyncGenerator[PgConnection]:
        """Use the DSN owner only for the canonical aggregate writer transaction."""
        pool = await self._get_pool()
        async with pool.connection() as conn:
            quoted_schema = '"' + self._schema.replace('"', '""') + '"'
            actual_user = user_id if user_id is not None else "*"
            _ = await conn.execute(
                """
                SELECT
                    set_config('app.current_tenant', %s, true),
                    set_config('app.current_user', %s, true),
                    set_config('search_path', %s, true)
                """,
                (tenant_id, actual_user, f"{quoted_schema}, public"),
            )
            try:
                yield conn
                if not conn.closed:
                    await conn.commit()
            except Exception:
                if not conn.closed:
                    await conn.rollback()
                raise

    @staticmethod
    async def _replay(
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str | None,
        operation_id: str,
        command_hash: str,
        producer_source_type: str,
    ) -> CellSourceResult | None:
        rows = await fetch_all(
            conn,
            """
            SELECT revision.revision_id, revision.source_id, revision.previous_revision_id,
                   revision.command_hash, revision.producer_source_type,
                   revision.applied_outcome, revision.result_state, revision.record_count,
                   revision.embedding_jobs_queued
            FROM cell_source_revisions AS revision
            JOIN cell_sources AS source
              ON source.tenant_id = revision.tenant_id
              AND source.source_id = revision.source_id
            WHERE revision.tenant_id = %(tenant_id)s
              AND revision.operation_id = %(operation_id)s
              AND source.user_id IS NOT DISTINCT FROM %(user_id)s
            """,
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "operation_id": operation_id,
            },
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
                user_id=user_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )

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
            tenant_id,
            user_id=command.subject.user_id,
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
                       scope_path::text AS scope_path, visibility, owner_source_type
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
                await _lock_source_lifecycle(conn, tenant_id=tenant_id, source_id=source_id_value)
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
            cell_rows: list[ManifestRow] = []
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
                        source_revision_id, source_record_key, source_ref, title, content,
                        struct_data, scope_path, content_hash, confidence, visibility,
                        updated_at
                    ) VALUES (
                        %(id)s, %(tenant_id)s, %(user_id)s, %(cell_kind)s,
                        %(source_type)s, %(source_id)s, %(source_revision_id)s,
                        %(source_record_key)s, %(source_ref)s, %(title)s, %(content)s,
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
                        "title": record_title(record=record),
                        "content": record.search_text,
                        "struct_data": Json(metadata),
                        "scope_path": command.scope_path,
                        "content_hash": content_hash,
                        "visibility": visibility,
                    },
                )
                cell_rows.append(
                    (
                        ordinal,
                        record.record_key,
                        cell_id,
                        content_hash,
                        None,
                        None,
                        None,
                        None,
                    )
                )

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
                    %(adapter_name)s, %(adapter_version)s, %(adapter_digest)s,
                    %(manifest_hash)s, %(outcome)s, 'active',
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
                            "adapter_name": (
                                adapter_evidence.name if adapter_evidence is not None else None
                            ),
                            "adapter_version": (
                                adapter_evidence.version if adapter_evidence is not None else None
                            ),
                            "adapter_digest": (
                                adapter_evidence.digest if adapter_evidence is not None else None
                            ),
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
            if graph_enrichment_retry_limit is not None:
                snapshot = _accepted_snapshot(
                    command=command,
                    source_id=source_id,
                    revision_id=revision_id,
                    manifest_hash=_manifest_hash(cell_rows),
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
                previous_revision_id=(
                    uuid.UUID(previous_revision_id) if previous_revision_id is not None else None
                ),
                state="active",
                record_count=len(cell_rows),
                embedding_jobs_queued=0,
            )

    async def read_immutable_source_revision(
        self,
        *,
        tenant_id: str,
        source_id: UUID,
        source_revision_id: UUID,
    ) -> ImmutableSourceRevisionSnapshot:
        """Read the exact active head and its immutable manifest projection."""
        try:
            async with await self.tenant_connection(tenant_id) as conn:
                sources = await fetch_all(
                    conn,
                    """
                    SELECT user_id, visibility, scope_path, state, current_revision_id
                    FROM cell_sources
                    WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                    """,
                    {"tenant_id": tenant_id, "source_id": str(source_id)},
                )

                if not sources:
                    raise BrainGraphError(message="Source snapshot was not found")
                source = sources[0]
                if source["state"] != "active" or str(source["current_revision_id"]) != str(
                    source_revision_id
                ):
                    raise StaleSourceRevisionError()
                revisions = await fetch_all(
                    conn,
                    """
                    SELECT manifest_hash
                    FROM cell_source_revisions
                    WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                      AND revision_id = %(revision_id)s
                    """,
                    {
                        "tenant_id": tenant_id,
                        "source_id": str(source_id),
                        "revision_id": source_revision_id,
                    },
                )
                if not revisions:
                    raise BrainGraphError(message="Source revision snapshot was not found")
                rows = await fetch_all(
                    conn,
                    """
                    SELECT manifest.ordinal, manifest.record_key, manifest.cell_id,
                           manifest.reference_label, manifest.reference_locator,
                           manifest.reference_anchor, cells.title, cells.content
                    FROM cell_source_revision_cells AS manifest
                    JOIN cells
                      ON cells.tenant_id = manifest.tenant_id
                     AND cells.id = manifest.cell_id
                     AND cells.source_id = manifest.source_id
                     AND cells.source_revision_id = manifest.revision_id
                     AND cells.source_record_key = manifest.record_key
                     AND cells.content_hash = manifest.content_hash
                    WHERE manifest.tenant_id = %(tenant_id)s
                      AND manifest.source_id = %(source_id)s
                      AND manifest.revision_id = %(revision_id)s
                    ORDER BY manifest.ordinal
                    """,
                    {
                        "tenant_id": tenant_id,
                        "source_id": str(source_id),
                        "revision_id": source_revision_id,
                    },
                )
                if not rows:
                    raise BrainGraphError(
                        message="Source revision snapshot has no immutable members"
                    )
                visibility = _snapshot_visibility(source["visibility"])
                scope_path = _snapshot_required_str(source["scope_path"], field="scope path")
                return ImmutableSourceRevisionSnapshot(
                    tenant_id=tenant_id,
                    source_id=source_id,
                    source_revision_id=source_revision_id,
                    source_owner_user_id=_snapshot_optional_str(source["user_id"], field="owner"),
                    source_visibility=visibility,
                    scope_path=scope_path,
                    manifest_digest=_snapshot_required_str(
                        revisions[0]["manifest_hash"], field="manifest hash"
                    ),
                    members=tuple(
                        SnapshotMember(
                            ordinal=_snapshot_ordinal(row["ordinal"]),
                            record_key=_snapshot_required_str(
                                row["record_key"], field="record key"
                            ),
                            content=content,
                            content_hash=sha256(content.encode("utf-8")).hexdigest(),
                            manifest_cell_id=UUID(
                                _snapshot_required_str(row["cell_id"], field="cell id")
                            ),
                            title=_snapshot_optional_str(row["title"], field="title"),
                            reference_label=_snapshot_optional_str(
                                row["reference_label"], field="reference label"
                            ),
                            reference_locator=_snapshot_optional_str(
                                row["reference_locator"], field="reference locator"
                            ),
                            reference_anchor=_snapshot_optional_str(
                                row["reference_anchor"], field="reference anchor"
                            ),
                            scope_path=scope_path,
                            source_visibility=visibility,
                        )
                        for row in rows
                        for content in (_snapshot_required_str(row["content"], field="content"),)
                    ),
                )
        except (PsycopgError, PoolTimeout) as exc:
            raise BrainStorageError("Source snapshot backend is unavailable") from exc

    async def insert_derived_document_graph_cells_in_transaction(
        self,
        *,
        transaction: object,
        snapshot: ImmutableSourceRevisionSnapshot,
        nodes: tuple[DerivedDocumentGraphNode, ...],
    ) -> None:
        """Persist graph-owned Cells without changing immutable source manifests."""
        if not isinstance(transaction, AsyncConnection):
            raise BrainValidationError("document graph transaction is not a PostgreSQL connection")
        for node in nodes:
            if (
                node.tenant_id != snapshot.tenant_id
                or node.source_id != snapshot.source_id
                or node.source_revision_id != snapshot.source_revision_id
                or node.scope_path != snapshot.scope_path
            ):
                raise BrainValidationError("derived Cell does not match its locked source")
            await transaction.execute(
                "INSERT INTO cells (id, tenant_id, user_id, cell_kind, source_type, source_id, "
                "source_revision_id, source_record_key, source_ref, title, "
                "content, struct_data, scope_path, content_hash, confidence, visibility, updated_at) "
                "VALUES (%(id)s, %(tenant_id)s, %(user_id)s, %(cell_kind)s, 'document_graph', "
                "%(source_id)s, %(source_revision_id)s, %(source_record_key)s, %(source_ref)s, %(title)s, "
                "%(content)s, %(struct_data)s, %(scope_path)s::ltree, "
                "%(content_hash)s, 1.0, %(visibility)s, now())",
                {
                    "id": str(node.cell_id),
                    "tenant_id": node.tenant_id,
                    "user_id": snapshot.source_owner_user_id,
                    "cell_kind": node.cell_kind,
                    "source_id": str(node.source_id),
                    "source_revision_id": str(node.source_revision_id),
                    "source_record_key": node.record_key,
                    "source_ref": str(snapshot.source_revision_id),
                    "title": node.title,
                    "content": node.content,
                    "struct_data": Json(
                        {
                            "source_id": str(node.source_id),
                            "source_revision_id": str(node.source_revision_id),
                            "source_record_key": node.record_key,
                            "source_local_node_key": node.source_local_node_key,
                            "manifest_cell_id": str(node.manifest_cell_id),
                            "title": node.title,
                            "reference_label": node.reference_label,
                            "reference_locator": node.reference_locator,
                            "reference_anchor": node.reference_anchor,
                        }
                    ),
                    "scope_path": node.scope_path,
                    "content_hash": node.content_hash,
                    "visibility": node.visibility,
                },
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
        identity_hash = source_identity_hash(command)
        async with self._source_lifecycle_connection(
            tenant_id,
            user_id=command.subject.user_id,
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
                       owner_source_type
                FROM cell_sources
                WHERE tenant_id = %(tenant_id)s
                  AND identity_hash = %(identity_hash)s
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
                await _lock_source_lifecycle(conn, tenant_id=tenant_id, source_id=source_id_value)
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
        identity_hash = source_identity_hash(command)
        async with self._source_lifecycle_connection(
            tenant_id,
            user_id=command.subject.user_id,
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
                SELECT source_id, current_revision_id, revision_number, state, owner_source_type
                FROM cell_sources
                WHERE tenant_id = %(tenant_id)s
                  AND identity_hash = %(identity_hash)s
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
                await _lock_source_lifecycle(conn, tenant_id=tenant_id, source_id=source_id_value)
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
            _ = await conn.execute(
                "SELECT set_config('app.source_purge_authorized', 'allow', true)"
            )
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
                     + (SELECT COUNT(*) FROM graph_enrichment_heads
                         WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                     + (SELECT COUNT(*) FROM graph_enrichment_jobs
                         WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                     + (SELECT COUNT(*) FROM graph_enrichment_batches
                        WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)
                     + (SELECT COUNT(*) FROM graph_enrichment_batch_cells graph_cell
                         JOIN graph_enrichment_batches batch ON batch.batch_id = graph_cell.batch_id
                         WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s)
                     + (SELECT COUNT(*) FROM cells
                        WHERE tenant_id = %(tenant_id)s AND id IN (
                            SELECT DISTINCT graph_cell.cell_id
                            FROM graph_enrichment_batch_cells graph_cell
                            JOIN graph_enrichment_batches batch ON batch.batch_id = graph_cell.batch_id
                            WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s
                        ) AND (source_id IS NULL OR source_id <> %(source_id)s))
                     + (SELECT COUNT(*) FROM graph_enrichment_batch_edges graph_edge
                         JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id
                         WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s)
                     + (SELECT COUNT(*) FROM cell_edges
                        WHERE tenant_id = %(tenant_id)s AND edge_id IN (
                            SELECT DISTINCT graph_edge.edge_id
                            FROM graph_enrichment_batch_edges graph_edge
                            JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id
                            WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s
                        ))
                     + (SELECT COUNT(*) FROM cell_edge_revisions
                        WHERE tenant_id = %(tenant_id)s AND edge_id IN (
                            SELECT DISTINCT graph_edge.edge_id
                            FROM graph_enrichment_batch_edges graph_edge
                            JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id
                            WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s
                        ))
                    AS dependency_count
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
            source_cell_rows = await fetch_all(
                conn,
                """
                SELECT id
                FROM cells
                WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s
                """,
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            source_cell_ids = frozenset(
                str(row.get("id")) for row in source_cell_rows if isinstance(row.get("id"), str)
            )
            graph_rows = await fetch_all_raw(
                conn,
                """
                SELECT graph_cell.cell_id, graph_edge.edge_id
                FROM graph_enrichment_batches batch
                LEFT JOIN graph_enrichment_batch_cells graph_cell ON graph_cell.batch_id = batch.batch_id
                LEFT JOIN graph_enrichment_batch_edges graph_edge ON graph_edge.batch_id = batch.batch_id
                WHERE batch.tenant_id = %(tenant_id)s AND batch.source_id = %(source_id)s
                """,
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            graph_cell_ids = frozenset(
                str(row["cell_id"]) for row in graph_rows if isinstance(row.get("cell_id"), str)
            )
            graph_edge_ids = frozenset(
                str(row["edge_id"]) for row in graph_rows if isinstance(row.get("edge_id"), UUID)
            )
            # CellEdge replay receipts are durable dependents when their
            # canonical command/result names one of these source Cells.
            edge_command_rows = await fetch_all_raw(
                conn,
                """
                SELECT command_id, canonical_payload_bytes, result_payload
                FROM cell_edge_commands
                WHERE tenant_id = %(tenant_id)s
                """,
                {"tenant_id": tenant_id},
            )
            edge_command_ids = [
                str(row.get("command_id"))
                for row in edge_command_rows
                if receipt_payloads_contain_cell_ids(
                    (row.get("canonical_payload_bytes"), row.get("result_payload")),
                    source_cell_ids,
                )
            ]
            edge_ingestion_rows = await fetch_all_raw(
                conn,
                """
                SELECT ingestion_id, result_payload
                FROM cell_edge_ingestions
                WHERE tenant_id = %(tenant_id)s
                """,
                {"tenant_id": tenant_id},
            )
            edge_ingestion_ids = [
                str(row.get("ingestion_id"))
                for row in edge_ingestion_rows
                if receipt_payloads_contain_cell_ids((row.get("result_payload"),), source_cell_ids)
            ]
            dependency_count += len(edge_command_ids) + len(edge_ingestion_ids)
            edge_dependency_rows = await fetch_all(
                conn,
                _EDGE_DEPENDENCY_CTE
                + """
                SELECT
                    (SELECT COUNT(*)::integer FROM cell_edges
                     WHERE tenant_id = %(tenant_id)s
                       AND edge_id IN (SELECT edge_id FROM affected_edges)
                       AND edge_id NOT IN (
                           SELECT graph_edge.edge_id
                           FROM graph_enrichment_batch_edges graph_edge
                           JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id
                           WHERE batch.tenant_id = %(tenant_id)s
                             AND batch.source_id = %(source_id)s
                       ))
                    + (SELECT COUNT(*)::integer FROM cell_edge_revisions
                       WHERE tenant_id = %(tenant_id)s
                         AND edge_id IN (SELECT edge_id FROM affected_edges)
                         AND edge_id NOT IN (
                             SELECT graph_edge.edge_id
                             FROM graph_enrichment_batch_edges graph_edge
                             JOIN graph_enrichment_batches batch ON batch.batch_id = graph_edge.batch_id
                             WHERE batch.tenant_id = %(tenant_id)s
                               AND batch.source_id = %(source_id)s
                         ))
                    AS dependency_count
                """,
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            edge_dependency_count = (
                edge_dependency_rows[0].get("dependency_count") if edge_dependency_rows else None
            )
            if not isinstance(edge_dependency_count, int):
                raise SourceLifecycleStateError(
                    message="Stored CellEdge purge dependency inventory is invalid"
                )
            dependency_count += edge_dependency_count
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
                _EDGE_DEPENDENCY_CTE
                + """
                DELETE FROM cell_edges
                WHERE tenant_id = %(tenant_id)s
                  AND edge_id IN (SELECT edge_id FROM affected_edges)
                """,
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            if graph_edge_ids:
                await conn.execute(
                    "DELETE FROM cell_edges WHERE tenant_id = %(tenant_id)s AND edge_id = ANY(%(edge_ids)s::uuid[])",
                    {"tenant_id": tenant_id, "edge_ids": list(graph_edge_ids)},
                )
            await conn.execute(
                "DELETE FROM graph_enrichment_heads WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            await conn.execute(
                "DELETE FROM graph_enrichment_batch_edges WHERE tenant_id = %(tenant_id)s AND batch_id IN (SELECT batch_id FROM graph_enrichment_batches WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            await conn.execute(
                "DELETE FROM graph_enrichment_batch_cells WHERE tenant_id = %(tenant_id)s AND batch_id IN (SELECT batch_id FROM graph_enrichment_batches WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s)",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            await conn.execute(
                "DELETE FROM graph_enrichment_batches WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            await conn.execute(
                "DELETE FROM graph_enrichment_jobs WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s",
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            if graph_edge_ids:
                await conn.execute(
                    "DELETE FROM cell_edge_revisions WHERE tenant_id = %(tenant_id)s AND edge_id = ANY(%(edge_ids)s::uuid[])",
                    {"tenant_id": tenant_id, "edge_ids": list(graph_edge_ids)},
                )
            await conn.execute(
                _EDGE_DEPENDENCY_CTE
                + """
                DELETE FROM cell_edge_revisions
                WHERE tenant_id = %(tenant_id)s
                  AND edge_id IN (SELECT edge_id FROM affected_edges)
                """,
                {"tenant_id": tenant_id, "source_id": source_id},
            )
            if graph_cell_ids:
                await conn.execute(
                    "DELETE FROM cells WHERE tenant_id = %(tenant_id)s AND id = ANY(%(cell_ids)s::text[])",
                    {"tenant_id": tenant_id, "cell_ids": list(graph_cell_ids)},
                )
            if edge_command_ids:
                await conn.execute(
                    """
                    DELETE FROM cell_edge_commands
                    WHERE tenant_id = %(tenant_id)s
                      AND command_id = ANY(%(command_ids)s::uuid[])
                    """,
                    {"tenant_id": tenant_id, "command_ids": edge_command_ids},
                )
            if edge_ingestion_ids:
                await conn.execute(
                    """
                    DELETE FROM cell_edge_ingestions
                    WHERE tenant_id = %(tenant_id)s
                      AND ingestion_id = ANY(%(ingestion_ids)s::uuid[])
                    """,
                    {"tenant_id": tenant_id, "ingestion_ids": edge_ingestion_ids},
                )
            cell_scope = (
                "SELECT id FROM cells WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s"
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


async def insert_derived_document_graph_cells_in_transaction(
    *,
    transaction: AsyncConnection[object],
    snapshot: ImmutableSourceRevisionSnapshot,
    nodes: tuple[DerivedDocumentGraphNode, ...],
) -> None:
    """Persist graph-owned Cells through the canonical source-lifecycle adapter."""
    for node in nodes:
        if (
            node.tenant_id != snapshot.tenant_id
            or node.source_id != snapshot.source_id
            or node.source_revision_id != snapshot.source_revision_id
            or node.scope_path != snapshot.scope_path
        ):
            raise BrainValidationError("derived Cell does not match its locked source")
        await transaction.execute(
            "INSERT INTO cells (id, tenant_id, user_id, cell_kind, source_type, source_id, "
            "source_revision_id, source_record_key, source_ref, title, "
            "content, struct_data, scope_path, content_hash, confidence, visibility, updated_at) "
            "VALUES (%(id)s, %(tenant_id)s, %(user_id)s, %(cell_kind)s, 'document_graph', "
            "%(source_id)s, %(source_revision_id)s, %(source_record_key)s, %(source_ref)s, %(title)s, "
            "%(content)s, %(struct_data)s, %(scope_path)s::ltree, "
            "%(content_hash)s, 1.0, %(visibility)s, now())",
            {
                "id": str(node.cell_id),
                "tenant_id": node.tenant_id,
                "user_id": snapshot.source_owner_user_id,
                "cell_kind": node.cell_kind,
                "source_id": str(node.source_id),
                "source_revision_id": str(node.source_revision_id),
                "source_record_key": node.record_key,
                "source_ref": str(snapshot.source_revision_id),
                "title": node.title,
                "content": node.content,
                "struct_data": Json(
                    {
                        "source_id": str(node.source_id),
                        "source_revision_id": str(node.source_revision_id),
                        "source_record_key": node.record_key,
                        "source_local_node_key": node.source_local_node_key,
                        "manifest_cell_id": str(node.manifest_cell_id),
                        "title": node.title,
                        "reference_label": node.reference_label,
                        "reference_locator": node.reference_locator,
                        "reference_anchor": node.reference_anchor,
                    }
                ),
                "scope_path": node.scope_path,
                "content_hash": node.content_hash,
                "visibility": node.visibility,
            },
        )


__all__ = ["SourceLifecycleMixin", "insert_derived_document_graph_cells_in_transaction"]
