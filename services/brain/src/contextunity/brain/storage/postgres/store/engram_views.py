"""RLS-backed persistence for disposable, parent-pinned Engram Views."""

from __future__ import annotations

from abc import ABC

from contextunity.core.engram_view import EngramViewIndex
from contextunity.core.engrams import EngramRecord
from contextunity.core.toon import EncodedSection
from psycopg.types.json import Jsonb

from contextunity.brain.engrams.view import EngramViewGeneration

from .engrams import EngramsMixin
from .helpers import fetch_all_normalized


class EngramViewsMixin(EngramsMixin, ABC):
    """Persist only derived views under the same tenant RLS boundary as parents."""

    async def put_engram_view(
        self, *, tenant_id: str, parent: EngramRecord, view: EngramViewIndex
    ) -> None:
        """Replace a disposable view after the canonical Engram transaction committed."""
        if not view.matches_parent(parent):
            raise ValueError("Engram View prompt cache metadata does not match canonical parent")
        async with await self.tenant_connection(tenant_id) as conn:
            _ = await conn.execute(
                """INSERT INTO engram_view_indexes (
                    tenant_id, engram_id, revision, source_hash, parent_content_hash, content_hash, prompt_cache_metadata_json,
                    lines_json, references_json, token_estimate, token_reduction_percent,
                    codec_decision, status, pin_state
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, engram_id, revision) DO UPDATE SET
                    source_hash = EXCLUDED.source_hash, parent_content_hash = EXCLUDED.parent_content_hash,
                    content_hash = EXCLUDED.content_hash, prompt_cache_metadata_json = EXCLUDED.prompt_cache_metadata_json, lines_json = EXCLUDED.lines_json,
                    references_json = EXCLUDED.references_json, token_estimate = EXCLUDED.token_estimate,
                    token_reduction_percent = EXCLUDED.token_reduction_percent,
                    codec_decision = EXCLUDED.codec_decision, status = EXCLUDED.status, pin_state = EXCLUDED.pin_state""",
                (
                    tenant_id,
                    str(view.engram_id),
                    view.revision,
                    view.source_hash,
                    view.parent_content_hash,
                    view.content_hash,
                    Jsonb(view.prompt_cache_metadata.model_dump(mode="json")),
                    Jsonb([line.model_dump(mode="json") for line in view.lines]),
                    Jsonb([reference.model_dump(mode="json") for reference in view.references]),
                    view.token_estimate,
                    view.token_reduction_percent,
                    view.codec_decision,
                    view.status,
                    view.pin_state,
                ),
            )
            _ = await conn.execute(
                "DELETE FROM engram_view_sections WHERE tenant_id = %s AND engram_id = %s AND revision = %s",
                (tenant_id, str(view.engram_id), view.revision),
            )
            for ordinal, section in enumerate(view.sections):
                _ = await conn.execute(
                    """INSERT INTO engram_view_sections (
                        tenant_id, engram_id, revision, ordinal, codec, payload, content_hash, token_count, source_rows
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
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
                    ),
                )

    async def put_engram_view_generation_outcome(
        self, *, tenant_id: str, outcome: EngramViewGeneration
    ) -> None:
        """Upsert the latest typed result for one exact immutable parent."""
        async with await self.tenant_connection(tenant_id) as conn:
            _ = await conn.execute(
                """INSERT INTO engram_view_generation_outcomes (
                    tenant_id, engram_id, revision, source_hash, parent_content_hash, status, pin_state
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (tenant_id, engram_id, revision, source_hash, parent_content_hash) DO UPDATE SET
                    status = EXCLUDED.status, pin_state = EXCLUDED.pin_state""",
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
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all_normalized(
                conn,
                """SELECT engram_id, revision, source_hash, parent_content_hash, status, pin_state
                   FROM engram_view_generation_outcomes WHERE tenant_id = %(tenant_id)s
                   AND engram_id::text = %(engram_id)s AND revision = %(revision)s
                   AND source_hash = %(source_hash)s AND parent_content_hash = %(content_hash)s""",
                {
                    "tenant_id": tenant_id,
                    "engram_id": engram_id,
                    "revision": expected_revision,
                    "source_hash": expected_source_hash,
                    "content_hash": expected_content_hash,
                },
            )
        if len(rows) != 1:
            return None
        return EngramViewGeneration.from_persistence(rows[0])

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
        """Return a view only when every current canonical parent pin matches."""
        async with await self.tenant_connection(tenant_id) as conn:
            rows = await fetch_all_normalized(
                conn,
                """SELECT * FROM engram_view_indexes WHERE tenant_id = %(tenant_id)s
                   AND engram_id::text = %(engram_id)s AND revision = %(revision)s
                   AND source_hash = %(source_hash)s AND parent_content_hash = %(content_hash)s""",
                {
                    "tenant_id": tenant_id,
                    "engram_id": engram_id,
                    "revision": expected_revision,
                    "source_hash": expected_source_hash,
                    "content_hash": expected_content_hash,
                },
            )
            if len(rows) != 1:
                return None
            sections = await fetch_all_normalized(
                conn,
                """SELECT codec, payload, content_hash, token_count, source_rows FROM engram_view_sections
                   WHERE tenant_id = %(tenant_id)s AND engram_id::text = %(engram_id)s
                   AND revision = %(revision)s ORDER BY ordinal""",
                {"tenant_id": tenant_id, "engram_id": engram_id, "revision": expected_revision},
            )
        row = rows[0]
        try:
            view = EngramViewIndex.model_validate(
                {
                    "engram_id": row["engram_id"],
                    "revision": row["revision"],
                    "source_hash": row["source_hash"],
                    "parent_content_hash": row["parent_content_hash"],
                    "content_hash": row["content_hash"],
                    "prompt_cache_metadata": row["prompt_cache_metadata_json"],
                    "lines": row["lines_json"],
                    "sections": [EncodedSection.model_validate(section) for section in sections],
                    "references": row["references_json"],
                    "token_estimate": row["token_estimate"],
                    "token_reduction_percent": row["token_reduction_percent"],
                    "codec_decision": row["codec_decision"],
                    "status": row["status"],
                    "pin_state": row["pin_state"],
                }
            )
            view.decoded_sections()
            if any(view.bound_section(reference) is None for reference in view.references):
                return None
            return (
                view
                if view.content_hash == view.canonical_digest() and view.matches_parent(parent)
                else None
            )
        except (TypeError, ValueError):
            return None


__all__ = ("EngramViewsMixin",)
