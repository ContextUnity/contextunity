"""SQLite source-ingestion lifecycle operation."""

from __future__ import annotations

import json
import uuid

from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceResult,
    cell_source_command_hash,
)

from contextunity.brain.core.config.main import get_core_config
from contextunity.brain.core.exceptions import (
    SourceLifecycleStateError,
    StaleSourceRevisionError,
)
from contextunity.brain.graph_enrichment import (
    GraphEnrichmentRequest,
    graph_source_owner_eligibility,
)
from contextunity.brain.graph_enrichment.errors import GraphEnrichmentSnapshotRejected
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
from contextunity.brain.source_lifecycle._graph_snapshot import (
    accepted_revision_snapshot,
    record_reference,
)

from ..embedding_jobs import embedding_idempotency_key
from ._source_lifecycle_common import ManifestRow, SourceLifecycleCommonMixin, manifest_hash


class SourceLifecycleIngestMixin(SourceLifecycleCommonMixin):
    """Persist source records, their immutable manifest, and enqueue work."""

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
        conn = self._get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("BEGIN IMMEDIATE")
            replay = self._replay(
                cursor,
                tenant_id=tenant_id,
                user_id=command.subject.user_id,
                operation_id=operation_id,
                command_hash=command_hash,
                producer_source_type=producer_source_type,
            )
            if replay is not None:
                conn.commit()
                return replay
            source = cursor.execute(
                """SELECT source_id, current_revision_id, revision_number, state, scope_path,
                   visibility, redaction_status, owner_source_type FROM cell_sources
                   WHERE tenant_id = ? AND identity_hash = ?""",
                (tenant_id, identity_hash),
            ).fetchone()
            previous_revision_id: str | None = None
            if source is None:
                if command.expected_revision_id is not None or command.reactivate_deleted:
                    raise StaleSourceRevisionError()
                source_id, revision_number, outcome = str(uuid.uuid4()), 1, "created"
                cursor.execute(
                    """INSERT INTO cell_sources (source_id, tenant_id, user_id, identity_hash,
                       source_family, ingestion_kind, source_key, scope_path, visibility,
                       redaction_status, owner_source_type, state, current_revision_id, revision_number)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', NULL, 0)""",
                    (
                        source_id,
                        tenant_id,
                        command.subject.user_id,
                        identity_hash,
                        source_family(command.source),
                        ingestion_kind(command.source),
                        source_key(command.source),
                        command.scope_path,
                        command.visibility,
                        command.redaction_status,
                        producer_source_type,
                    ),
                )
            else:
                source_id, previous_revision_id = (
                    str(source["source_id"]),
                    str(source["current_revision_id"]),
                )
                if (
                    command.expected_revision_id is None
                    or str(command.expected_revision_id) != previous_revision_id
                ):
                    raise StaleSourceRevisionError()
                if source["owner_source_type"] != producer_source_type:
                    raise SourceLifecycleStateError(
                        message="Source producer authority does not match the aggregate owner"
                    )
                if source["redaction_status"] != command.redaction_status:
                    raise SourceLifecycleStateError(message="Source redaction status is immutable")
                state = str(source["state"])
                if state == "purged":
                    raise SourceLifecycleStateError(message="Purged sources cannot be reactivated")
                if state == "deleted":
                    if not command.reactivate_deleted:
                        raise SourceLifecycleStateError(
                            message="Deleted sources require explicit reactivation"
                        )
                    if (
                        source["scope_path"] != command.scope_path
                        or source["visibility"] != command.visibility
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
                    if source["visibility"] == "user" and command.visibility == "tenant":
                        raise SourceLifecycleStateError(
                            message="Active source replacement cannot widen visibility"
                        )
                    outcome = "replaced"
                revision_number = int(source["revision_number"]) + 1
            revision_id = str(uuid.uuid4())
            cell_rows: list[ManifestRow] = []
            for ordinal, record in enumerate(command.records):
                content_hash = record_content_hash(
                    command=command, record=record, producer_source_type=producer_source_type
                )
                cell_id = str(uuid.uuid5(uuid.UUID(revision_id), record.record_key + content_hash))
                metadata = record_metadata(
                    command=command,
                    record=record,
                    source_id=source_id,
                    revision_id=revision_id,
                    ordinal=ordinal,
                )
                cursor.execute(
                    """INSERT INTO cells (id, tenant_id, user_id, cell_kind, source_type,
                       source_id, source_revision_id, source_record_key, source_ref, title,
                       content, struct_data, scope_path, content_hash, confidence, visibility,
                       updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0.8, ?, datetime('now'))""",
                    (
                        cell_id,
                        tenant_id,
                        command.subject.user_id,
                        cell_kind_for_command(command),
                        producer_source_type,
                        source_id,
                        revision_id,
                        record.record_key,
                        source_key(command.source),
                        record_title(record=record),
                        record.search_text,
                        json.dumps(metadata, ensure_ascii=False, sort_keys=True),
                        command.scope_path,
                        content_hash,
                        cell_visibility_for_command(command),
                    ),
                )
                cell_rows.append(
                    (
                        ordinal,
                        record.record_key,
                        cell_id,
                        content_hash,
                        *record_reference(record=record),
                        None,
                    )
                )
            manifest_digest = manifest_hash(cell_rows)
            embedding_jobs_queued = 0
            config = get_core_config()
            if config.embedding_enrichment.enabled:
                profile = config.embeddings.space_id
                for _ordinal, _record_key, cell_id, content_hash, *_rest in cell_rows:
                    job_id = str(uuid.uuid4())
                    key = embedding_idempotency_key(
                        tenant_id=tenant_id,
                        cell_id=cell_id,
                        content_hash=content_hash,
                        profile=profile,
                    )
                    cursor.execute(
                        """INSERT INTO cell_embedding_jobs (job_id, tenant_id, cell_id, content_hash,
                           profile, status, attempt, idempotency_key)
                           VALUES (?, ?, ?, ?, ?, 'pending', 0, ?)""",
                        (job_id, tenant_id, cell_id, content_hash, profile, key),
                    )
                    embedding_jobs_queued += 1
            cursor.execute(
                """INSERT INTO cell_source_revisions (revision_id, source_id, tenant_id,
                   revision_number, operation_id, command_hash, operation_kind,
                   normalization_profile_id, normalization_profile_version, producer_source_type,
                   redaction_status, resolved_adapter_name, resolved_adapter_version, resolved_adapter_digest,
                   manifest_hash, applied_outcome, result_state, parent_revision_id,
                   record_count, embedding_jobs_queued) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                   'active', ?, ?, ?)""",
                (
                    revision_id,
                    source_id,
                    tenant_id,
                    revision_number,
                    operation_id,
                    command_hash,
                    "reactivate" if outcome == "reactivated" else "ingest",
                    command.normalization_profile.profile_id,
                    command.normalization_profile.profile_version,
                    producer_source_type,
                    command.redaction_status,
                    adapter_evidence.name if adapter_evidence else None,
                    adapter_evidence.version if adapter_evidence else None,
                    adapter_evidence.digest if adapter_evidence else None,
                    manifest_digest,
                    outcome,
                    previous_revision_id,
                    len(cell_rows),
                    embedding_jobs_queued,
                ),
            )
            cursor.executemany(
                """INSERT INTO cell_source_revision_cells (tenant_id, source_id, revision_id,
                   ordinal, record_key, cell_id, content_hash, reference_label, reference_locator,
                   reference_anchor, adapter_detail) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [(tenant_id, source_id, revision_id, *row) for row in cell_rows],
            )
            cursor.execute(
                """UPDATE cell_sources SET state = 'active', current_revision_id = ?,
                   revision_number = ?, visibility = ?, deleted_at = NULL, updated_at = datetime('now')
                   WHERE tenant_id = ? AND source_id = ?""",
                (revision_id, revision_number, command.visibility, tenant_id, source_id),
            )
            self._remove_noncurrent_source_vectors(cursor, tenant_id=tenant_id, source_id=source_id)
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
                        manifest_hash=manifest_digest,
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
            conn.commit()
            return CellSourceResult(
                outcome=outcome,
                source_id=uuid.UUID(source_id),
                revision_id=uuid.UUID(revision_id),
                previous_revision_id=uuid.UUID(previous_revision_id)
                if previous_revision_id
                else None,
                state="active",
                record_count=len(cell_rows),
                embedding_jobs_queued=embedding_jobs_queued,
            )
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
