"""Typed graph-enrichment projections for accepted source revisions."""

from __future__ import annotations

from hashlib import sha256
from uuid import UUID

from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
)

from contextunity.brain.graph_enrichment import ImmutableSourceRevisionSnapshot, SnapshotMember
from contextunity.brain.graph_enrichment.errors import GraphEnrichmentSnapshotRejected

type ManifestSnapshotRow = tuple[
    int, str, str, str, str | None, str | None, str | None, bytes | None
]


def record_title(*, record: CellSourceRecord) -> str | None:
    """Project the declared record title into the canonical Cell title."""
    return record.title


def record_reference(*, record: CellSourceRecord) -> tuple[str | None, str | None, str | None]:
    """Project SnapshotMember/v1 reference fields from open CellSourceRecord."""
    return record.title, record.url or record.locator, record.anchor


def accepted_revision_snapshot(
    *,
    command: CellSourceCommand,
    source_id: str,
    revision_id: str,
    manifest_hash: str,
    cell_rows: list[ManifestSnapshotRow],
) -> ImmutableSourceRevisionSnapshot:
    """Project the accepted current revision with the same closed member fields as reread."""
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
            redaction_status=command.redaction_status,
            scope_path=scope_path,
            manifest_digest=manifest_hash,
            members=tuple(
                SnapshotMember(
                    ordinal=ordinal,
                    record_key=record.record_key,
                    content="" if command.redaction_status == "redacted" else record.search_text,
                    content_hash=sha256(
                        (
                            "" if command.redaction_status == "redacted" else record.search_text
                        ).encode("utf-8")
                    ).hexdigest(),
                    manifest_cell_id=UUID(cell_id),
                    title=record_title(record=record),
                    reference_label=label,
                    reference_locator=locator,
                    reference_anchor=anchor,
                    scope_path=scope_path,
                    source_visibility=command.visibility,
                )
                for record, (
                    ordinal,
                    _key,
                    cell_id,
                    _digest,
                    *_rest,
                ) in zip(command.records, cell_rows, strict=True)
                for label, locator, anchor in (record_reference(record=record),)
            ),
        )
    except ValueError as exc:
        raise GraphEnrichmentSnapshotRejected(
            "accepted source revision cannot form a graph snapshot"
        ) from exc
