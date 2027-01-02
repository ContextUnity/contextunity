"""Shared SQL and evidence admission for authorized Engram View parents."""

from collections.abc import Callable, Collection, Sequence
from typing import Literal, Protocol, Self
from uuid import UUID

from contextunity.core.engram_resolution import ResolveEngramsByEvidenceRefsMatch
from contextunity.core.engram_view import EngramViewIndex
from contextunity.core.engrams import EngramDependencyReceipt, EngramRecord
from contextunity.core.search_cells import SearchScope

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import EngramEdgeDependencyReceipt
from contextunity.brain.engrams.edge_evidence_receipts import (
    ENGRAM_EDGE_RECEIPT_READ_LIMIT,
    ENGRAM_MAX_EDGE_RECEIPTS,
    EngramVerifiedSubject,
    dependency_receipt_from_row,
    json_object_items,
)
from contextunity.brain.engrams.edge_evidence_support import edge_dependency_from_row
from contextunity.brain.engrams.provenance import scope_allows_provenance
from contextunity.brain.engrams.view import admitted_batch_view
from contextunity.brain.storage.protocols.engrams import EngramViewBatchItem

type EngramBatchDialect = Literal["sqlite", "postgresql"]

ENGRAM_VIEW_BATCH_DEPENDENCIES_CURRENT_SQL = """
NOT EXISTS (
    SELECT 1 FROM engram_dependencies AS dependency
    WHERE dependency.tenant_id = engram.tenant_id
      AND dependency.engram_id = engram.engram_id
      AND dependency.revision = revision.revision
      AND (
        (dependency.dependency_kind = 'brain_cell' AND NOT EXISTS (
            SELECT 1 FROM cells AS checked_cell
            JOIN cell_sources AS checked_source
              ON checked_source.tenant_id = checked_cell.tenant_id
             AND checked_source.source_id = checked_cell.source_id
            JOIN cell_source_revisions AS checked_revision
              ON checked_revision.tenant_id = checked_source.tenant_id
             AND checked_revision.source_id = checked_source.source_id
             AND checked_revision.revision_id = checked_source.current_revision_id
            JOIN cell_source_revision_cells AS checked_manifest
              ON checked_manifest.tenant_id = checked_source.tenant_id
             AND checked_manifest.source_id = checked_source.source_id
             AND checked_manifest.revision_id = checked_source.current_revision_id
             AND checked_manifest.cell_id = checked_cell.id
             AND checked_manifest.record_key = checked_cell.source_record_key
             AND checked_manifest.content_hash = checked_cell.content_hash
            WHERE checked_cell.tenant_id = dependency.tenant_id
              AND checked_cell.id = dependency.dependency_id
              AND checked_source.state = 'active'
              AND checked_source.redaction_status = 'not_redacted'
              AND checked_source.visibility IN ('tenant', 'user')
              AND (
                checked_cell.user_id = checked_source.user_id
                OR (checked_cell.user_id IS NULL AND checked_source.user_id IS NULL)
              )
              AND checked_cell.visibility = CASE
                WHEN checked_source.visibility = 'user' THEN 'private' ELSE 'tenant'
              END
              AND (checked_source.user_id IS NULL OR checked_source.user_id = engram.owner_user_id)
              AND checked_cell.source_revision_id = checked_source.current_revision_id
              AND dependency.source_id = checked_cell.source_id
              AND dependency.source_revision_id = CAST(checked_cell.source_revision_id AS TEXT)
              AND dependency.source_content_hash = checked_cell.content_hash
              AND dependency.source_manifest_hash = checked_revision.manifest_hash
        ))
        OR (dependency.dependency_kind = 'cell_edge_revision' AND NOT EXISTS (
            SELECT 1 FROM cell_edges AS checked_edge
            JOIN cell_edge_revisions AS checked_edge_revision
              ON checked_edge_revision.tenant_id = checked_edge.tenant_id
             AND checked_edge_revision.edge_id = checked_edge.edge_id
             AND checked_edge_revision.revision_id = checked_edge.current_revision_id
            WHERE checked_edge.tenant_id = dependency.tenant_id
              AND CAST(checked_edge.edge_id AS TEXT) = dependency.dependency_id
              AND dependency.edge_revision_id = CAST(checked_edge_revision.revision_id AS TEXT)
              AND dependency.content_hash = checked_edge_revision.content_hash
              AND dependency.source_cell_id = checked_edge_revision.source_cell_id
              AND dependency.target_cell_id = checked_edge_revision.target_cell_id
        ))
      )
)
"""


def _json_array(dialect: EngramBatchDialect, rows: str) -> str:
    """Aggregate one ordered ``item`` subquery into a JSON array."""
    if dialect == "sqlite":
        return f"(SELECT json_group_array(item) FROM ({rows}))"
    return f"to_jsonb(ARRAY({rows}))"


def _json_object(dialect: EngramBatchDialect, fields: str) -> str:
    return f"{'json_object' if dialect == 'sqlite' else 'jsonb_build_object'}({fields})"


def batch_edge_columns_sql(dialect: EngramBatchDialect) -> str:
    """Select each parent's bounded receipts and current CellEdge evidence rows."""
    receipt = _json_object(
        dialect, "'edge_id', receipt.edge_id, 'receipt_json', receipt.receipt_json"
    )
    receipts = f"""SELECT {receipt} AS item
        FROM engram_edge_subject_receipts AS receipt
        WHERE receipt.tenant_id = engram.tenant_id AND receipt.engram_id = engram.engram_id
          AND receipt.revision = revision.revision
        ORDER BY receipt.edge_id LIMIT {ENGRAM_EDGE_RECEIPT_READ_LIMIT}"""
    edge = _json_object(
        dialect,
        """'edge_id', edge.edge_id, 'revision_id', edge_revision.revision_id,
           'content_hash', edge_revision.content_hash,
           'source_cell_id', edge_revision.source_cell_id,
           'target_cell_id', edge_revision.target_cell_id, 'relation', edge_revision.relation,
           'evidence_refs', edge_revision.evidence_refs, 'review', edge_revision.review""",
    )
    edges = f"""SELECT {edge} AS item
        FROM engram_dependencies AS cited
        JOIN cell_edges AS edge
          ON edge.tenant_id = cited.tenant_id
         AND CAST(edge.edge_id AS TEXT) = cited.dependency_id
        JOIN cell_edge_revisions AS edge_revision
          ON edge_revision.tenant_id = edge.tenant_id AND edge_revision.edge_id = edge.edge_id
         AND edge_revision.revision_id = edge.current_revision_id
        WHERE cited.tenant_id = engram.tenant_id AND cited.engram_id = engram.engram_id
          AND cited.revision = revision.revision AND cited.dependency_kind = 'cell_edge_revision'
        ORDER BY edge.edge_id LIMIT {ENGRAM_EDGE_RECEIPT_READ_LIMIT}"""
    return f"""{_json_array(dialect, receipts)} AS batch_edge_receipts,
        {_json_array(dialect, edges)} AS batch_edge_evidence"""


def batch_edge_cells_column_sql(dialect: EngramBatchDialect, *, tenant: str, cells: str) -> str:
    """Select every cited live Cell once, on the first ordered View row only.

    ``tenant`` is the bound tenant placeholder and ``cells`` the Cell membership predicate.
    """
    cell = _json_object(
        dialect,
        """'cell_id', cell.id, 'content_hash', cell.content_hash,
           'scope_path', CAST(cell.scope_path AS TEXT), 'source_type', cell.source_type,
           'visibility', cell.visibility, 'cell_owner_user_id', cell.user_id,
           'source_id', source.source_id, 'source_revision_id', source.current_revision_id,
           'source_owner_user_id', source.user_id, 'source_visibility', source.visibility,
           'redaction_status', source.redaction_status,
           'manifest_hash', source_revision.manifest_hash""",
    )
    rows = f"""SELECT {cell} AS item
        FROM cells AS cell
        JOIN cell_sources AS source
          ON source.tenant_id = cell.tenant_id AND source.source_id = cell.source_id
         AND source.current_revision_id = cell.source_revision_id
        JOIN cell_source_revisions AS source_revision
          ON source_revision.tenant_id = source.tenant_id
         AND source_revision.source_id = source.source_id
         AND source_revision.revision_id = source.current_revision_id
        JOIN cell_source_revision_cells AS manifest
          ON manifest.tenant_id = source.tenant_id AND manifest.source_id = source.source_id
         AND manifest.revision_id = source.current_revision_id AND manifest.cell_id = cell.id
         AND manifest.record_key = cell.source_record_key
         AND manifest.content_hash = cell.content_hash
        WHERE cell.tenant_id = {tenant} AND source.state = 'active' AND {cells}"""
    return f"""CASE WHEN ROW_NUMBER() OVER (ORDER BY view_index.engram_id, section.ordinal) = 1
        THEN {_json_array(dialect, rows)} END AS batch_edge_cells"""


def engram_view_rows_sql(*, tenant: str, parents: str, edge_cells: str = "") -> str:
    """Select each pinned View and its ordered sections while its exact parent is still current.

    The parent is admitted in the statement that reads the View, so both share one snapshot.
    """
    return f"""SELECT view_index.*, section.ordinal AS section_ordinal,
           section.codec AS section_codec, section.payload AS section_payload,
           section.content_hash AS section_content_hash,
           section.token_count AS section_token_count,
           section.source_rows AS section_source_rows{edge_cells}
        FROM engram_view_indexes AS view_index
        JOIN engrams AS engram
          ON engram.tenant_id = view_index.tenant_id AND engram.engram_id = view_index.engram_id
         AND engram.current_revision = view_index.revision
         AND engram.lifecycle = 'active' AND engram.eligibility = 'provisional'
        JOIN engram_revisions AS revision
          ON revision.tenant_id = engram.tenant_id AND revision.engram_id = engram.engram_id
         AND revision.revision = view_index.revision
         AND revision.source_hash = view_index.source_hash
         AND revision.content_hash = view_index.parent_content_hash
        LEFT JOIN engram_view_sections AS section
          ON section.tenant_id = view_index.tenant_id
         AND section.engram_id = view_index.engram_id
         AND section.revision = view_index.revision
        WHERE view_index.tenant_id = {tenant} AND ({parents})
        ORDER BY view_index.engram_id, section.ordinal"""


class _BatchRow(Protocol):
    """Column access shared by SQLite rows and normalized PostgreSQL rows."""

    def __getitem__(self, key: str, /) -> object: ...


class EngramViewBatchSession[Row: _BatchRow]:
    """Own one batch from admitted matches through validated Views, independent of SQL dialect."""

    def __init__(
        self,
        subject: EngramVerifiedSubject,
        scope: SearchScope,
        matches: Sequence[ResolveEngramsByEvidenceRefsMatch],
    ) -> None:
        self._subject = subject
        self._scope = scope
        self._matches = matches
        self._parents: dict[str, EngramRecord] = {}
        self._receipts: dict[str, object] = {}
        self._edges: dict[str, tuple[EngramEdgeDependencyReceipt, ...] | None] = {}

    @classmethod
    def admit(
        cls,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        scope: SearchScope,
        matches: Sequence[ResolveEngramsByEvidenceRefsMatch],
    ) -> Self:
        """Admit a bounded unique-parent batch whose row keys equal the verified subject's."""
        if len(matches) > 50 or len({str(match.engram_id) for match in matches}) != len(matches):
            raise BrainValidationError(
                "Engram View batch is outside its bounded unique-parent contract"
            )
        if matches:
            subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        return cls(subject, scope, matches)

    @property
    def eligible(self) -> tuple[ResolveEngramsByEvidenceRefsMatch, ...]:
        """Return the active, eligible matches whose parents may be read."""
        return tuple(
            match
            for match in self._matches
            if match.lifecycle == "active" and match.eligibility.eligible
        )

    @property
    def parents(self) -> tuple[EngramRecord, ...]:
        """Return the staged parents whose Views may be read."""
        return tuple(self._parents.values())

    @property
    def edge_cell_ids(self) -> list[str]:
        """Return every distinct Cell the staged CellEdges need, in a stable order."""
        edges = (edge for key in self._parents for edge in self._edges[key] or ())
        return sorted({str(cell_id) for edge in edges for cell_id in edge.cell_ids})

    def stage_parents(self, rows: Sequence[Row], decode: Callable[[Row], EngramRecord]) -> None:
        """Stage each row that decodes to its exact match, with its raw evidence."""
        by_id = {str(row["engram_id"]): row for row in rows}
        for match in self.eligible:
            key = str(match.engram_id)
            row = by_id.get(key)
            if row is None:
                continue
            try:
                record = decode(row)
            except BrainValidationError:
                continue
            if (
                (record.revision, record.source_hash, record.visibility)
                == (match.revision, match.source_hash, match.visibility)
                and match.matched_ref.model_dump(mode="json")
                in [ref.model_dump(mode="json") for ref in record.evidence_refs]
                and scope_allows_provenance(self._scope, record.provenance)
            ):
                self._parents[key] = record
                self._receipts[key] = row["batch_edge_receipts"]
                self._edges[key] = _decode_edges(row["batch_edge_evidence"])

    def retain_parents(self, current: Collection[UUID]) -> None:
        """Drop every staged parent whose owner evidence is not current."""
        self._parents = {
            key: record for key, record in self._parents.items() if record.engram_id in current
        }

    def assemble(
        self,
        rows: Sequence[Row],
        hydrate: Callable[[EngramRecord, Sequence[Row]], EngramViewIndex | None],
    ) -> tuple[EngramViewBatchItem, ...]:
        """Return one item per match, serving only Views bound to their persisted receipts."""
        live_cells = (
            _decode_cells(rows[0]["batch_edge_cells"], subject=self._subject)
            if rows and self.edge_cell_ids
            else {}
        )
        grouped: dict[str, list[Row]] = {}
        for row in rows:
            grouped.setdefault(str(row["engram_id"]), []).append(row)
        views = {
            key: admitted_batch_view(
                hydrate(record, grouped.get(key, [])),
                record,
                subject=self._subject,
                edges=self._edges[key],
                live_cells=live_cells,
                receipt_payloads=self._receipts[key],
            )
            for key, record in self._parents.items()
        }
        return tuple(
            EngramViewBatchItem(
                match=match,
                record=self._parents.get(str(match.engram_id)),
                view=views.get(str(match.engram_id)),
            )
            for match in self._matches
        )


def _decode_edges(payloads: object) -> tuple[EngramEdgeDependencyReceipt, ...] | None:
    """Decode one parent's bounded edges, or ``None`` so only its View is unavailable."""
    try:
        rows = json_object_items(payloads, bound=ENGRAM_MAX_EDGE_RECEIPTS)
        return tuple(edge_dependency_from_row(row) for row in rows)
    except (BrainValidationError, ValueError):
        return None


def _decode_cells(
    payloads: object, *, subject: EngramVerifiedSubject
) -> dict[UUID, EngramDependencyReceipt]:
    """Decode current Cells, omitting any invalid Cell so only its parents fail closed."""
    try:
        rows = json_object_items(payloads)
    except ValueError as exc:
        raise BrainValidationError("persisted Engram Cell dependencies are invalid") from exc
    receipts: dict[UUID, EngramDependencyReceipt] = {}
    for row in rows:
        try:
            receipt = dependency_receipt_from_row(row, subject=subject)
        except BrainValidationError:
            continue
        receipts[receipt.cell_id] = receipt
    return receipts


__all__ = (
    "ENGRAM_VIEW_BATCH_DEPENDENCIES_CURRENT_SQL",
    "EngramViewBatchSession",
    "batch_edge_cells_column_sql",
    "batch_edge_columns_sql",
    "engram_view_rows_sql",
)
