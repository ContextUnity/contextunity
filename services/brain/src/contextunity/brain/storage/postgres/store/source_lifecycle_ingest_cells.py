"""Cell-row writes for PostgreSQL source-revision ingestion."""

from __future__ import annotations

import uuid

from contextunity.core.cell_source import CellSourceCommand

from contextunity.brain.source_lifecycle import (
    cell_kind_for_command,
    cell_visibility_for_command,
    record_content_hash,
    record_metadata,
    record_title,
)
from contextunity.brain.source_lifecycle._graph_snapshot import record_reference

from .helpers import Json, PgConnection
from .source_lifecycle_common import ManifestRow


async def write_revision_cells(
    conn: PgConnection,
    *,
    command: CellSourceCommand,
    producer_source_type: str,
    source_id: str,
    revision_id: str,
    stable_key: str,
) -> list[ManifestRow]:
    """Persist source-owned cells and return their immutable manifest rows."""
    cell_rows: list[ManifestRow] = []
    cell_kind = cell_kind_for_command(command)
    visibility = cell_visibility_for_command(command)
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
                "tenant_id": command.subject.tenant_id,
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
                *record_reference(record=record),
                None,
            )
        )
    return cell_rows
