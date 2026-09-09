"""PostgreSQL owner for internal terminal Engram lifecycle transitions."""

from __future__ import annotations

from abc import ABC

from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramGovernanceState,
    EngramMaterializationState,
    EngramRecord,
    RejectEngramInput,
)

from contextunity.brain.core.exceptions import BrainValidationError

from ._cell_edges_common import (
    acquire_engram_identity_lock,
    acquire_engram_operation_lock,
    acquire_mutation_locks,
)
from .engram_history import EngramHistoryMixin
from .helpers import PgConnection, fetch_all_normalized


class EngramTransitionsMixin(EngramHistoryMixin, ABC):
    """Persist closed terminal operations while retaining immutable content rows."""

    async def archive_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: ArchiveEngramInput,
    ) -> EngramRecord:
        """Archive only an active/provisional or draft/review-required aggregate."""
        return await self._transition(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=command,
            transition="archive",
            lifecycle=EngramMaterializationState.ARCHIVED,
            allowed_states=frozenset(
                {
                    (
                        EngramMaterializationState.ACTIVE.value,
                        EngramGovernanceState.PROVISIONAL.value,
                    ),
                    (
                        EngramMaterializationState.DRAFT.value,
                        EngramGovernanceState.REVIEW_REQUIRED.value,
                    ),
                }
            ),
        )

    async def reject_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: RejectEngramInput,
    ) -> EngramRecord:
        """Reject only a draft/review-required aggregate."""
        return await self._transition(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=command,
            transition="reject",
            lifecycle=EngramMaterializationState.REJECTED,
            allowed_states=frozenset(
                {
                    (
                        EngramMaterializationState.DRAFT.value,
                        EngramGovernanceState.REVIEW_REQUIRED.value,
                    )
                }
            ),
        )

    async def _transition(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: ArchiveEngramInput | RejectEngramInput,
        transition: str,
        lifecycle: EngramMaterializationState,
        allowed_states: frozenset[tuple[str, str]],
    ) -> EngramRecord:
        digest = command.canonical_digest()
        async with await self.tenant_connection(tenant_id, user_id) as conn:
            await acquire_engram_operation_lock(
                conn, tenant_id=tenant_id, operation_id=str(command.operation_id)
            )
            replay = await self._operation_replay(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                operation_id=str(command.operation_id),
                operation_kind=transition,
                request_digest=digest,
            )
            if replay is not None:
                row = await self._admin_row(
                    conn,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    engram_id=self._text(replay, "engram_id"),
                )
                if row is None or self._positive_int(
                    replay, "outcome_revision"
                ) != self._positive_int(row, "aggregate_revision"):
                    raise BrainValidationError("accepted Engram transition replay is unavailable")
                return await self._terminal_record(conn, row)
            identity = await fetch_all_normalized(
                conn,
                """
                SELECT revision.source_hash FROM engrams AS engram
                JOIN engram_revisions AS revision ON revision.engram_id = engram.engram_id
                  AND revision.revision = engram.current_revision
                WHERE engram.tenant_id = %(tenant_id)s AND engram.engram_id::text = %(engram_id)s
                  AND owner_user_id = %(user_id)s AND project_id = %(project_id)s
                """,
                {
                    "tenant_id": tenant_id,
                    "engram_id": str(command.engram_id),
                    "user_id": user_id,
                    "project_id": project_id,
                },
            )
            if len(identity) != 1:
                raise BrainValidationError("Engram terminal transition is unavailable")
            source_hash = self._text(identity[0], "source_hash")
            await acquire_engram_identity_lock(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                source_hash=source_hash,
            )
            await acquire_mutation_locks(
                conn, {f"engram-aggregate:{tenant_id}:{command.engram_id}"}
            )
            aggregate = await fetch_all_normalized(
                conn,
                """
                SELECT engram.aggregate_revision, engram.lifecycle, engram.eligibility,
                       revision.source_hash FROM engrams AS engram
                JOIN engram_revisions AS revision ON revision.engram_id = engram.engram_id
                  AND revision.revision = engram.current_revision
                WHERE engram.tenant_id = %(tenant_id)s AND engram.engram_id::text = %(engram_id)s
                  AND owner_user_id = %(user_id)s AND project_id = %(project_id)s FOR UPDATE
                """,
                {
                    "tenant_id": tenant_id,
                    "engram_id": str(command.engram_id),
                    "user_id": user_id,
                    "project_id": project_id,
                },
            )
            if not aggregate:
                raise BrainValidationError("Engram terminal transition is unavailable")
            if self._text(aggregate[0], "source_hash") != source_hash:
                raise BrainValidationError("Engram terminal transition is unavailable")
            expected_revision = self._positive_int(aggregate[0], "aggregate_revision")
            previous_lifecycle = self._text(aggregate[0], "lifecycle")
            previous_eligibility = self._text(aggregate[0], "eligibility")
            if expected_revision != command.expected_revision:
                raise BrainValidationError("Engram terminal transition revision conflict")
            if (previous_lifecycle, previous_eligibility) not in allowed_states:
                raise BrainValidationError("Engram terminal transition is unavailable")
            revision = expected_revision + 1
            _ = await conn.execute(
                """UPDATE engrams SET aggregate_revision = %(revision)s, lifecycle = %(lifecycle)s,
                   active_content_hash = NULL,
                   updated_at = now() WHERE tenant_id = %(tenant_id)s AND engram_id = %(engram_id)s
                   AND aggregate_revision = %(expected_revision)s""",
                {
                    "revision": revision,
                    "lifecycle": lifecycle.value,
                    "tenant_id": tenant_id,
                    "engram_id": str(command.engram_id),
                    "expected_revision": expected_revision,
                },
            )
            _ = await conn.execute(
                """INSERT INTO engram_transitions (
                    engram_id, revision, tenant_id, operation_id, request_digest, transition,
                    expected_revision, previous_lifecycle, previous_eligibility, lifecycle, eligibility
                ) VALUES (%(engram_id)s, %(revision)s, %(tenant_id)s, %(operation_id)s, %(request_digest)s,
                          %(transition)s, %(expected_revision)s, %(previous_lifecycle)s,
                          %(previous_eligibility)s, %(lifecycle)s, %(eligibility)s)""",
                {
                    "engram_id": str(command.engram_id),
                    "revision": revision,
                    "tenant_id": tenant_id,
                    "operation_id": str(command.operation_id),
                    "request_digest": digest,
                    "transition": transition,
                    "expected_revision": expected_revision,
                    "previous_lifecycle": previous_lifecycle,
                    "previous_eligibility": previous_eligibility,
                    "lifecycle": lifecycle.value,
                    "eligibility": previous_eligibility,
                },
            )
            row = await self._admin_row(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                engram_id=str(command.engram_id),
            )
            if row is None:
                raise BrainValidationError("Engram terminal transition did not produce a receipt")
            await self._record_operation(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                operation_id=str(command.operation_id),
                operation_kind=transition,
                request_digest=digest,
                engram_id=str(command.engram_id),
                outcome_revision=revision,
            )
            return await self._terminal_record(conn, row)

    async def _terminal_record(self, conn: PgConnection, row: dict[str, object]) -> EngramRecord:
        record = await self._record(conn, row)
        lifecycle = self._text(row, "aggregate_lifecycle")
        eligibility = self._text(row, "aggregate_eligibility")
        return record.model_copy(
            update={
                "revision": self._positive_int(row, "aggregate_revision"),
                "materialization_state": EngramMaterializationState(lifecycle),
                "governance_state": EngramGovernanceState(eligibility),
                "eligibility": record.eligibility.model_copy(
                    update={"eligible": False, "reason": eligibility}
                ),
            }
        )

    async def _admin_row(
        self,
        conn: PgConnection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
    ) -> dict[str, object] | None:
        rows = await fetch_all_normalized(
            conn,
            """
            SELECT revision.*, engram.aggregate_revision,
                   engram.lifecycle AS aggregate_lifecycle,
                   engram.eligibility AS aggregate_eligibility
            FROM engrams AS engram
            JOIN engram_revisions AS revision
              ON revision.engram_id = engram.engram_id AND revision.revision = engram.current_revision
            WHERE engram.tenant_id = %(tenant_id)s AND engram.engram_id::text = %(engram_id)s
              AND engram.owner_user_id = %(user_id)s AND engram.project_id = %(project_id)s
            """,
            {
                "tenant_id": tenant_id,
                "engram_id": engram_id,
                "user_id": user_id,
                "project_id": project_id,
            },
        )
        return rows[0] if len(rows) == 1 else None


__all__ = ("EngramTransitionsMixin",)
