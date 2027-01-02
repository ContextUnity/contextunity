"""SQLite persistence for disposable, parent-pinned Engram Views."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence

from contextunity.core.engram_resolution import ResolveEngramsByEvidenceRefsMatch
from contextunity.core.engram_view import EngramViewIndex, EngramViewSection
from contextunity.core.engrams import EngramRecord
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.search_cells import SearchScope

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner_evidence import sqlite_current_owner_engrams
from contextunity.brain.engrams.view import EngramViewGeneration, is_receipt_bound_view
from contextunity.brain.storage.protocols.engrams import EngramViewBatchItem

from ..engram_view_batch_sql import (
    ENGRAM_VIEW_BATCH_DEPENDENCIES_CURRENT_SQL,
    EngramViewBatchSession,
    batch_edge_cells_column_sql,
    batch_edge_columns_sql,
    engram_view_rows_sql,
)
from .engrams import EngramsMixin

_VIEW_PARENT_PINS = (
    "(view_index.engram_id = ? AND view_index.revision = ? "
    "AND view_index.source_hash = ? AND view_index.parent_content_hash = ?)"
)


class EngramViewsMixin(EngramsMixin):
    """Persist only derived views; canonical Engram rows remain immutable here."""

    async def get_engram_view_batch(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        scope: SearchScope,
        matches: Sequence[ResolveEngramsByEvidenceRefsMatch],
    ) -> tuple[EngramViewBatchItem, ...]:
        """Read authorized current parents and valid Views in two set-based selects.

        Parents citing execution-owned evidence add a bounded set of owner lookups.
        """
        session = EngramViewBatchSession[sqlite3.Row].admit(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            scope=scope,
            matches=matches,
        )
        if not session.eligible:
            return session.assemble((), self._hydrate_batch_rows)
        with self._get_connection() as db:
            db.execute("BEGIN")
            predicates = " OR ".join(
                "(engram.engram_id = ? AND revision.revision = ? AND revision.source_hash = ? AND revision.visibility = ?)"
                for _ in session.eligible
            )
            parameters: list[object] = [tenant_id, user_id, project_id]
            for match in session.eligible:
                parameters.extend(
                    (str(match.engram_id), match.revision, match.source_hash, match.visibility)
                )
            rows = db.execute(
                f"""SELECT revision.*,
                          (SELECT json_group_array(cell_id) FROM (
                              SELECT cell_id FROM engram_links AS link
                              WHERE link.engram_id = engram.engram_id
                                AND link.revision = revision.revision ORDER BY cell_id
                          )) AS batch_linked_cell_ids_json,
                          (SELECT json_group_array(json(reference_json)) FROM (
                              SELECT reference_json FROM engram_evidence AS evidence
                              WHERE evidence.engram_id = engram.engram_id
                                AND evidence.revision = revision.revision ORDER BY ordinal
                          )) AS batch_evidence_refs_json,
                          {batch_edge_columns_sql("sqlite")}
                       FROM engrams AS engram
                       JOIN engram_revisions AS revision
                         ON revision.engram_id = engram.engram_id
                        AND revision.revision = engram.current_revision
                       WHERE engram.tenant_id = ? AND engram.owner_user_id = ?
                         AND engram.project_id = ? AND engram.lifecycle = 'active'
                         AND engram.eligibility = 'provisional'
                         AND revision.lifecycle = 'active' AND revision.eligibility = 'provisional'
                         AND {ENGRAM_VIEW_BATCH_DEPENDENCIES_CURRENT_SQL}
                         AND ({predicates})""",
                parameters,
            ).fetchall()
            session.stage_parents(rows, self._record_from_batch_row)
            session.retain_parents(
                sqlite_current_owner_engrams(db, subject=subject, records=session.parents)
            )
            view_rows: list[sqlite3.Row] = []
            if session.parents:
                edge_cells = batch_edge_cells_column_sql(
                    "sqlite", tenant="?", cells="cell.id IN (SELECT value FROM json_each(?))"
                )
                parameters = [tenant_id, json_dumps(session.edge_cell_ids), tenant_id]
                for record in session.parents:
                    parameters.extend(
                        (
                            str(record.engram_id),
                            record.revision,
                            record.source_hash,
                            record.content_hash,
                        )
                    )
                view_rows = db.execute(
                    engram_view_rows_sql(
                        tenant="?",
                        parents=" OR ".join(_VIEW_PARENT_PINS for _ in session.parents),
                        edge_cells=f", {edge_cells}",
                    ),
                    parameters,
                ).fetchall()
            db.commit()
        return session.assemble(view_rows, self._hydrate_batch_rows)

    def _hydrate_batch_rows(
        self, parent: EngramRecord, rows: Sequence[sqlite3.Row]
    ) -> EngramViewIndex | None:
        return self.hydrate_engram_view_rows(parent=parent, rows=tuple(rows))

    async def put_engram_view(
        self, *, tenant_id: str, parent: EngramRecord, view: EngramViewIndex
    ) -> None:
        """Replace the disposable projection for one exact parent revision."""
        if not view.matches_parent(parent):
            raise ValueError("Engram View prompt cache metadata does not match canonical parent")
        with self._get_connection() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """INSERT OR REPLACE INTO engram_view_indexes (
                    tenant_id, engram_id, revision, source_hash, parent_content_hash, content_hash, prompt_cache_metadata_json,
                    lines_json, references_json, token_estimate, token_reduction_percent,
                    codec_decision, status, pin_state
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    tenant_id,
                    str(view.engram_id),
                    view.revision,
                    view.source_hash,
                    view.parent_content_hash,
                    view.content_hash,
                    json.dumps(
                        view.prompt_cache_metadata.model_dump(mode="json"), separators=(",", ":")
                    ),
                    json.dumps(
                        [line.model_dump(mode="json") for line in view.lines], separators=(",", ":")
                    ),
                    json.dumps(
                        [reference.model_dump(mode="json") for reference in view.references],
                        separators=(",", ":"),
                    ),
                    view.token_estimate,
                    view.token_reduction_percent,
                    view.codec_decision,
                    view.status,
                    view.pin_state,
                ),
            )
            db.execute(
                "DELETE FROM engram_view_sections WHERE tenant_id = ? AND engram_id = ? AND revision = ?",
                (tenant_id, str(view.engram_id), view.revision),
            )
            db.executemany(
                """INSERT INTO engram_view_sections (
                    tenant_id, engram_id, revision, ordinal, codec, payload, content_hash, token_count, source_rows
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        tenant_id,
                        str(view.engram_id),
                        view.revision,
                        ordinal,
                        section.codec,
                        section.payload,
                        section.content_hash,
                        section.token_count,
                        section.source_rows,
                    )
                    for ordinal, section in enumerate(view.sections)
                ],
            )
            db.commit()

    async def put_engram_view_generation_outcome(
        self, *, tenant_id: str, outcome: EngramViewGeneration
    ) -> None:
        """Upsert the latest typed result for one exact immutable parent."""
        with self._get_connection() as db:
            db.execute(
                """INSERT INTO engram_view_generation_outcomes (
                    tenant_id, engram_id, revision, source_hash, parent_content_hash, status, pin_state
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (tenant_id, engram_id, revision, source_hash, parent_content_hash) DO UPDATE SET
                    status = excluded.status, pin_state = excluded.pin_state""",
                (
                    tenant_id,
                    str(outcome.engram_id),
                    outcome.revision,
                    outcome.source_hash,
                    outcome.parent_content_hash,
                    outcome.status,
                    outcome.pin_state,
                ),
            )
            db.commit()

    async def get_engram_view_generation_outcome(
        self,
        *,
        tenant_id: str,
        engram_id: str,
        expected_revision: int,
        expected_source_hash: str,
        expected_content_hash: str,
    ) -> EngramViewGeneration | None:
        """Return only the outcome matching every caller-provided parent pin."""
        with self._get_connection() as db:
            row = db.execute(
                """SELECT engram_id, revision, source_hash, parent_content_hash, status, pin_state
                   FROM engram_view_generation_outcomes WHERE tenant_id = ? AND engram_id = ?
                   AND revision = ? AND source_hash = ? AND parent_content_hash = ?""",
                (
                    tenant_id,
                    engram_id,
                    expected_revision,
                    expected_source_hash,
                    expected_content_hash,
                ),
            ).fetchone()
        if row is None:
            return None
        return EngramViewGeneration.from_persistence(dict(row))

    def fetch_engram_view_rows(
        self,
        *,
        tenant_id: str,
        engram_id: str,
        expected_revision: int,
        expected_source_hash: str,
        expected_content_hash: str,
    ) -> tuple[sqlite3.Row, ...]:
        """Fetch the exact joined durable View rows before hydration and validation."""
        with self._get_connection() as db:
            return self._view_rows(
                db,
                (
                    tenant_id,
                    engram_id,
                    expected_revision,
                    expected_source_hash,
                    expected_content_hash,
                ),
            )

    @staticmethod
    def _view_rows(
        db: sqlite3.Connection, parent_pins: tuple[str, str, int, str, str]
    ) -> tuple[sqlite3.Row, ...]:
        """Read the joined View rows for one tenant, Engram, revision, and hash pin tuple."""
        return tuple(
            db.execute(
                engram_view_rows_sql(tenant="?", parents=_VIEW_PARENT_PINS),
                parent_pins,
            ).fetchall()
        )

    @staticmethod
    def hydrate_engram_view_rows(
        *, parent: EngramRecord, rows: tuple[sqlite3.Row, ...]
    ) -> EngramViewIndex | None:
        """Fail closed while hydrating prefetched rows into an authorized View."""
        if not rows:
            return None
        row = rows[0]
        try:
            sections = tuple(
                EngramViewSection.model_validate(
                    {
                        "codec": section["section_codec"],
                        "payload": section["section_payload"],
                        "content_hash": section["section_content_hash"],
                        "token_count": section["section_token_count"],
                        "source_rows": section["section_source_rows"],
                    }
                )
                for section in rows
                if section["section_codec"] is not None
            )
            view = EngramViewIndex.model_validate(
                {
                    "engram_id": row["engram_id"],
                    "revision": row["revision"],
                    "source_hash": row["source_hash"],
                    "parent_content_hash": row["parent_content_hash"],
                    "content_hash": row["content_hash"],
                    "prompt_cache_metadata": json_loads(row["prompt_cache_metadata_json"]),
                    "lines": json_loads(row["lines_json"]),
                    "sections": sections,
                    "references": json_loads(row["references_json"]),
                    "token_estimate": row["token_estimate"],
                    "token_reduction_percent": row["token_reduction_percent"],
                    "codec_decision": row["codec_decision"],
                    "status": row["status"],
                    "pin_state": row["pin_state"],
                }
            )
            if view.references:
                if any(view.bound_section(reference) is None for reference in view.references):
                    return None
            else:
                view.decoded_sections()
            return (
                view
                if view.content_hash == view.canonical_digest() and view.matches_parent(parent)
                else None
            )
        except (TypeError, ValueError, sqlite3.Error):
            return None

    async def get_engram_view(
        self,
        *,
        tenant_id: str,
        parent: EngramRecord,
        engram_id: str,
        expected_revision: int,
        expected_source_hash: str,
        expected_content_hash: str,
        subject: EngramVerifiedSubject | None = None,
    ) -> EngramViewIndex | None:
        """Return only a view matching every parent pin and, given a subject, its receipts."""
        pins = (
            tenant_id,
            engram_id,
            expected_revision,
            expected_source_hash,
            expected_content_hash,
        )
        with self._get_connection() as db:
            db.execute("BEGIN")
            rows = self._view_rows(db, pins)
            if subject is None:
                return self.hydrate_engram_view_rows(parent=parent, rows=rows)
            if not rows:
                return None  # A purged, archived, or View-less parent has no receipts to read.
            payloads = self._receipt_payloads(db, tenant_id, subject, parent)
            try:
                resolved = self._validate_record_dependencies(
                    db,
                    tenant_id=tenant_id,
                    user_id=subject.owner_user_id,
                    subject=subject,
                    record=parent,
                )
            except BrainValidationError:
                return None
        view = self.hydrate_engram_view_rows(parent=parent, rows=rows)
        if view is None or not is_receipt_bound_view(
            view, parent, subject=subject, resolved=resolved, receipt_payloads=payloads
        ):
            return None
        return view


__all__ = ("EngramViewsMixin",)
