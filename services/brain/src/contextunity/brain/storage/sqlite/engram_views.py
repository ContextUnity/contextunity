"""SQLite persistence for disposable, parent-pinned Engram Views."""

from __future__ import annotations

import json
import sqlite3

from contextunity.core.engram_view import EngramViewIndex
from contextunity.core.engrams import EngramRecord
from contextunity.core.toon import EncodedSection

from contextunity.brain.engrams.view import EngramViewGeneration

from .engrams import EngramsMixin


class EngramViewsMixin(EngramsMixin):
    """Persist only derived views; canonical Engram rows remain immutable here."""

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
            return tuple(
                db.execute(
                    """SELECT view_index.*, section.codec AS section_codec, section.payload AS section_payload,
                          section.content_hash AS section_content_hash,
                          section.token_count AS section_token_count,
                          section.source_rows AS section_source_rows
                   FROM engram_view_indexes AS view_index
                   LEFT JOIN engram_view_sections AS section
                     ON section.tenant_id = view_index.tenant_id
                    AND section.engram_id = view_index.engram_id
                    AND section.revision = view_index.revision
                   WHERE view_index.tenant_id = ? AND view_index.engram_id = ? AND view_index.revision = ?
                     AND view_index.source_hash = ? AND view_index.parent_content_hash = ?
                   ORDER BY section.ordinal""",
                    (
                        tenant_id,
                        engram_id,
                        expected_revision,
                        expected_source_hash,
                        expected_content_hash,
                    ),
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
                EncodedSection.model_validate(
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
                    "prompt_cache_metadata": json.loads(row["prompt_cache_metadata_json"]),
                    "lines": json.loads(row["lines_json"]),
                    "sections": sections,
                    "references": json.loads(row["references_json"]),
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
    ) -> EngramViewIndex | None:
        """Return only a view matching every caller-provided canonical parent pin."""
        rows = self.fetch_engram_view_rows(
            tenant_id=tenant_id,
            engram_id=engram_id,
            expected_revision=expected_revision,
            expected_source_hash=expected_source_hash,
            expected_content_hash=expected_content_hash,
        )
        return self.hydrate_engram_view_rows(parent=parent, rows=rows)


__all__ = ("EngramViewsMixin",)
