"""RLS-backed persistence for disposable, parent-pinned Engram Views."""

from __future__ import annotations

from abc import ABC
from collections.abc import Sequence

from contextunity.core.engram_resolution import ResolveEngramsByEvidenceRefsMatch
from contextunity.core.engram_view import EngramViewIndex
from contextunity.core.engrams import EngramRecord
from contextunity.core.search_cells import SearchScope
from contextunity.core.toon import EncodedSection
from psycopg.types.json import Jsonb

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.provenance import scope_allows_provenance
from contextunity.brain.engrams.view import EngramViewGeneration, is_servable_engram_view

from ...engram_view_batch_sql import ENGRAM_VIEW_BATCH_DEPENDENCIES_CURRENT_SQL
from ...protocols.engrams import EngramViewBatchItem
from .engrams import EngramsMixin
from .helpers import fetch_all_normalized


class EngramViewsMixin(EngramsMixin, ABC):
    """Persist only derived views under the same tenant RLS boundary as parents."""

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
        """Read authorized current parents and valid views in two set-based selects."""
        if len(matches) > 50 or len({str(match.engram_id) for match in matches}) != len(matches):
            raise BrainValidationError(
                "Engram View batch is outside its bounded unique-parent contract"
            )
        if not matches:
            return ()
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        eligible = tuple(
            match for match in matches if match.lifecycle == "active" and match.eligibility.eligible
        )
        parents: dict[str, EngramRecord] = {}
        views: dict[str, EngramViewIndex | None] = {}
        async with await self.tenant_connection(tenant_id) as conn:
            if eligible:
                predicates = " OR ".join(
                    f"(engram.engram_id::text = %(id_{index})s AND revision.revision = %(revision_{index})s "
                    f"AND revision.source_hash = %(source_hash_{index})s AND revision.visibility = %(visibility_{index})s)"
                    for index, _ in enumerate(eligible)
                )
                parameters: dict[str, object] = {
                    "tenant_id": tenant_id,
                    "user_id": user_id,
                    "project_id": project_id,
                }
                for index, match in enumerate(eligible):
                    parameters.update(
                        {
                            f"id_{index}": str(match.engram_id),
                            f"revision_{index}": match.revision,
                            f"source_hash_{index}": match.source_hash,
                            f"visibility_{index}": match.visibility,
                        }
                    )
                rows = await fetch_all_normalized(
                    conn,
                    f"""SELECT revision.*,
                              (SELECT COALESCE(jsonb_agg(link.cell_id::text ORDER BY link.cell_id), '[]'::jsonb)
                                 FROM engram_links AS link WHERE link.engram_id = engram.engram_id
                                  AND link.revision = revision.revision) AS batch_linked_cell_ids,
                              (SELECT COALESCE(jsonb_agg(evidence.reference_json ORDER BY evidence.ordinal), '[]'::jsonb)
                                 FROM engram_evidence AS evidence WHERE evidence.engram_id = engram.engram_id
                                  AND evidence.revision = revision.revision) AS batch_evidence_refs
                           FROM engrams AS engram
                           JOIN engram_revisions AS revision
                             ON revision.tenant_id = engram.tenant_id
                            AND revision.engram_id = engram.engram_id
                            AND revision.revision = engram.current_revision
                           WHERE engram.tenant_id = %(tenant_id)s AND engram.owner_user_id = %(user_id)s
                             AND engram.project_id = %(project_id)s AND engram.lifecycle = 'active'
                             AND engram.eligibility = 'provisional'
                             AND revision.lifecycle = 'active' AND revision.eligibility = 'provisional'
                             AND {ENGRAM_VIEW_BATCH_DEPENDENCIES_CURRENT_SQL}
                             AND ({predicates})""",
                    parameters,
                )
                by_id = {str(row["engram_id"]): row for row in rows}
                for match in eligible:
                    row = by_id.get(str(match.engram_id))
                    if row is None:
                        continue
                    try:
                        record = self._record_from_batch_row(row)
                    except BrainValidationError:
                        continue
                    if (
                        record.revision == match.revision
                        and record.source_hash == match.source_hash
                        and record.visibility == match.visibility
                        and any(
                            ref.model_dump(mode="json") == match.matched_ref.model_dump(mode="json")
                            for ref in record.evidence_refs
                        )
                        and scope_allows_provenance(scope, record.provenance)
                    ):
                        parents[str(match.engram_id)] = record
            if parents:
                predicates = " OR ".join(
                    f"(view_index.engram_id::text = %(id_{index})s AND view_index.revision = %(revision_{index})s "
                    f"AND view_index.source_hash = %(source_hash_{index})s "
                    f"AND view_index.parent_content_hash = %(content_hash_{index})s)"
                    for index, _ in enumerate(parents.values())
                )
                parameters = {"tenant_id": tenant_id}
                for index, record in enumerate(parents.values()):
                    parameters.update(
                        {
                            f"id_{index}": str(record.engram_id),
                            f"revision_{index}": record.revision,
                            f"source_hash_{index}": record.source_hash,
                            f"content_hash_{index}": record.content_hash,
                        }
                    )
                rows = await fetch_all_normalized(
                    conn,
                    f"""SELECT view_index.*, section.ordinal AS section_ordinal,
                              section.codec AS section_codec, section.payload AS section_payload,
                              section.content_hash AS section_content_hash,
                              section.token_count AS section_token_count,
                              section.source_rows AS section_source_rows
                           FROM engram_view_indexes AS view_index
                           LEFT JOIN engram_view_sections AS section
                             ON section.tenant_id = view_index.tenant_id
                            AND section.engram_id = view_index.engram_id
                            AND section.revision = view_index.revision
                           WHERE view_index.tenant_id = %(tenant_id)s AND ({predicates})
                           ORDER BY view_index.engram_id, section.ordinal""",
                    parameters,
                )
                grouped: dict[str, list[dict[str, object]]] = {}
                for row in rows:
                    grouped.setdefault(str(row["engram_id"]), []).append(row)
                for parent_id, record in parents.items():
                    view = self._hydrate_batch_view_rows(record, grouped.get(parent_id, ()))
                    if (
                        view is not None
                        and view.references == record.evidence_refs
                        and is_servable_engram_view(view, record)
                    ):
                        views[parent_id] = view
                    else:
                        views[parent_id] = None
        return tuple(
            EngramViewBatchItem(
                match=match,
                record=parents.get(str(match.engram_id)),
                view=views.get(str(match.engram_id)),
            )
            for match in matches
        )

    @staticmethod
    def _hydrate_batch_view_rows(
        parent: EngramRecord, rows: Sequence[dict[str, object]]
    ) -> EngramViewIndex | None:
        """Fail closed while hydrating one joined View row group."""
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
                if section["section_ordinal"] is not None
            )
            view = EngramViewIndex.model_validate(
                {
                    "engram_id": row["engram_id"],
                    "revision": row["revision"],
                    "source_hash": row["source_hash"],
                    "parent_content_hash": row["parent_content_hash"],
                    "content_hash": row["content_hash"],
                    "prompt_cache_metadata": row["prompt_cache_metadata_json"],
                    "lines": row["lines_json"],
                    "sections": sections,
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
