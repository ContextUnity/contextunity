"""Typed graph-enrichment projections for accepted source revisions."""

from __future__ import annotations

from hashlib import sha256
from uuid import UUID

from contextunity.core.cell_source import (
    BookPresentation,
    CellSourceCommand,
    CellSourceRecord,
    DocumentationPresentation,
    KnowledgePresentation,
    VideoPresentation,
    WebPresentation,
)

from contextunity.brain.graph_enrichment import ImmutableSourceRevisionSnapshot, SnapshotMember
from contextunity.brain.graph_enrichment.errors import GraphEnrichmentSnapshotRejected

type ManifestSnapshotRow = tuple[
    int, str, str, str, str | None, str | None, str | None, bytes | None
]


def record_title(*, record: CellSourceRecord) -> str | None:
    """Project the declared presentation label into the canonical Cell title."""
    presentation = record.presentation.model_dump(mode="json")
    for field in (
        "title",
        "book_title",
        "source_title",
        "session_title",
        "video_name",
        "filename",
        "symbol",
    ):
        value = presentation.get(field)
        if isinstance(value, str):
            return value
    return None


def record_reference(*, record: CellSourceRecord) -> tuple[str | None, str | None, str | None]:
    """Project closed SnapshotMember/v1 reference fields from typed presentation."""
    presentation = record.presentation
    if isinstance(presentation, DocumentationPresentation):
        return presentation.symbol, presentation.source_path, None
    if isinstance(presentation, WebPresentation):
        return presentation.title, presentation.url, None
    if isinstance(presentation, VideoPresentation):
        locator = presentation.video_url
        anchor = presentation.timestamp if locator is not None else None
        return presentation.video_name, locator, anchor
    if isinstance(presentation, KnowledgePresentation):
        return presentation.filename, None, None
    if isinstance(presentation, BookPresentation):
        return presentation.chapter, None, None
    return presentation.session_title or presentation.source_title, None, None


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
