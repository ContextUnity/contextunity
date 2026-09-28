"""PostgreSQL RLS-backed metadata-only internal Engram history reads."""

from __future__ import annotations

from abc import ABC

from contextunity.core.engrams import (
    EngramHistoryEntry,
    EngramHistoryQuery,
    EngramQuery,
    EngramRecord,
)
from contextunity.core.search_cells import SearchScope

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOwner
from contextunity.brain.engrams.provenance import scope_allows_provenance

from .engrams import EngramsMixin
from .helpers import fetch_all_normalized


class EngramHistoryMixin(EngramsMixin, ABC):
    """Read bounded aggregate history while retaining normal active-only reads."""

    async def get_engram_history(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        query: EngramHistoryQuery,
    ) -> tuple[EngramHistoryEntry, ...]:
        """Return metadata-only history for one exact RLS-authorized aggregate."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        async with await self.tenant_connection(tenant_id, user_id) as conn:
            aggregate = await fetch_all_normalized(
                conn,
                """SELECT 1 FROM engrams WHERE tenant_id = %(tenant_id)s
                   AND engram_id::text = %(engram_id)s AND owner_user_id = %(user_id)s
                   AND project_id = %(project_id)s""",
                {
                    "tenant_id": tenant_id,
                    "engram_id": engram_id,
                    "user_id": user_id,
                    "project_id": project_id,
                },
            )
            if not aggregate:
                return ()
            creation = await fetch_all_normalized(
                conn,
                """SELECT engram.engram_id::text AS engram_id, 1 AS aggregate_revision,
                   'create' AS transition, NULL::integer AS previous_aggregate_revision,
                   NULL::text AS previous_lifecycle, NULL::text AS previous_eligibility,
                   revision.lifecycle, revision.eligibility, NULL::uuid AS successor_engram_id,
                   replay.operation_id::text AS operation_id, replay.request_digest
                   FROM engrams AS engram
                   JOIN engram_revisions AS revision
                     ON revision.engram_id = engram.engram_id AND revision.revision = 1
                   JOIN engram_replays AS replay
                     ON replay.tenant_id = engram.tenant_id AND replay.engram_id = engram.engram_id
                     AND replay.revision = 1
                   WHERE engram.tenant_id = %(tenant_id)s AND engram.engram_id::text = %(engram_id)s""",
                {"tenant_id": tenant_id, "engram_id": engram_id},
            )
            if len(creation) != 1:
                raise BrainValidationError("persisted Engram creation history is invalid")
            transitions = await fetch_all_normalized(
                conn,
                """SELECT engram_id::text AS engram_id, revision AS aggregate_revision, transition,
                   expected_revision AS previous_aggregate_revision,
                   previous_lifecycle, previous_eligibility, lifecycle, eligibility,
                   successor_engram_id::text AS successor_engram_id,
                   operation_id::text AS operation_id, request_digest
                   FROM engram_transitions WHERE tenant_id = %(tenant_id)s
                   AND engram_id::text = %(engram_id)s ORDER BY revision ASC LIMIT %(limit)s""",
                {"tenant_id": tenant_id, "engram_id": engram_id, "limit": query.limit},
            )
            entries = [self._history_entry(creation[0])]
            entries.extend(self._history_entry(row) for row in transitions)
            return tuple(entries[: query.limit])

    async def get_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        scope: SearchScope | None = None,
    ) -> EngramRecord | None:
        """Read one authorized active/provisional Engram with current dependencies."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        async with await self.tenant_connection(tenant_id, user_id) as conn:
            row = await self._authorized_row(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                engram_id=engram_id,
            )
            if row is None:
                return None
            record = await self._record(conn, row)
            try:
                await self._validate_record(
                    conn, tenant_id=tenant_id, user_id=user_id, subject=subject, record=record
                )
            except BrainValidationError:
                return None
            if scope is not None and not scope_allows_provenance(scope, record.provenance):
                return None
            return record

    async def get_owned_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        engram_id: str,
        scope: SearchScope | None = None,
    ) -> EngramRecord | None:
        """Read one current service Engram under its exact typed owner tuple."""
        if owner.kind == "user":
            raise BrainValidationError("service Engram reads require a project or tenant owner")
        subject.assert_owner(
            tenant_id=owner.tenant_id,
            user_id=None,
            project_id=owner.project_id,
        )
        async with await self.tenant_connection(owner.tenant_id) as conn:
            row = await self._authorized_owned_row(conn, owner=owner, engram_id=engram_id)
            if row is None:
                return None
            record = await self._record(conn, row)
            try:
                await self._validate_record(
                    conn,
                    tenant_id=owner.tenant_id,
                    user_id=None,
                    subject=subject,
                    record=record,
                )
            except BrainValidationError:
                return None
            if scope is not None and not scope_allows_provenance(scope, record.provenance):
                return None
            return record

    async def query_engrams(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        query: EngramQuery,
    ) -> tuple[EngramRecord, ...]:
        """Return only current subject-authorized Engrams within the requested scope."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        async with await self.tenant_connection(tenant_id, user_id) as conn:
            accepted: list[EngramRecord] = []
            offset = 0
            while len(accepted) < query.limit:
                rows = await fetch_all_normalized(
                    conn,
                    """SELECT revision.* FROM engrams AS engram JOIN engram_revisions AS revision
                       ON revision.engram_id = engram.engram_id AND revision.revision = engram.current_revision
                       WHERE engram.tenant_id = %(tenant_id)s AND engram.owner_user_id = %(user_id)s
                         AND engram.project_id = %(project_id)s AND engram.lifecycle = 'active'
                         AND engram.eligibility = 'provisional'
                       ORDER BY engram.updated_at DESC, engram.engram_id
                       LIMIT %(batch_limit)s OFFSET %(offset)s""",
                    {
                        "tenant_id": tenant_id,
                        "user_id": user_id,
                        "project_id": project_id,
                        "batch_limit": query.limit,
                        "offset": offset,
                    },
                )
                if not rows:
                    break
                offset += len(rows)
                for row in rows:
                    record = await self._record(conn, row)
                    try:
                        await self._validate_record(
                            conn,
                            tenant_id=tenant_id,
                            user_id=user_id,
                            subject=subject,
                            record=record,
                        )
                    except BrainValidationError:
                        continue
                    if query.scope is None or scope_allows_provenance(
                        query.scope, record.provenance
                    ):
                        accepted.append(record)
                        if len(accepted) == query.limit:
                            break
            return tuple(accepted)

    def _history_entry(self, row: dict[str, object]) -> EngramHistoryEntry:
        try:
            return EngramHistoryEntry.model_validate(
                {
                    "engram_id": self._text(row, "engram_id"),
                    "aggregate_revision": self._positive_int(row, "aggregate_revision"),
                    "transition": self._text(row, "transition"),
                    "previous_aggregate_revision": row.get("previous_aggregate_revision"),
                    "previous_materialization_state": row.get("previous_lifecycle"),
                    "previous_governance_state": row.get("previous_eligibility"),
                    "materialization_state": self._text(row, "lifecycle"),
                    "governance_state": self._text(row, "eligibility"),
                    "successor_engram_id": row.get("successor_engram_id"),
                    "operation_id": self._text(row, "operation_id"),
                    "request_digest": self._text(row, "request_digest"),
                }
            )
        except (TypeError, ValueError) as exc:
            raise BrainValidationError("persisted Engram history is invalid") from exc


__all__ = ("EngramHistoryMixin",)
