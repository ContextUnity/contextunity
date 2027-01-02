"""PostgreSQL RLS-backed persistence for review-required Engram proposals."""

from __future__ import annotations

import hashlib
from abc import ABC
from uuid import uuid4

from contextunity.core.engram_cache import engram_cache_key
from contextunity.core.engrams import (
    EngramGovernanceState,
    EngramMaterializationState,
    EngramRecord,
    ProposeEngramInput,
)
from psycopg.types.json import Jsonb

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence import EngramVerifiedSubject, postgres_dependencies

from ._cell_edges_common import acquire_engram_identity_lock, acquire_engram_operation_lock
from .engrams import EngramsMixin
from .helpers import PgConnection, fetch_all_normalized


class EngramProposalsMixin(EngramsMixin, ABC):
    """Persist review-required drafts without changing active-only default reads."""

    async def _proposal_row(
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
            """SELECT revision.* FROM engrams AS engram
               JOIN engram_revisions AS revision
                 ON revision.engram_id = engram.engram_id AND revision.revision = engram.current_revision
               WHERE engram.tenant_id = %(tenant_id)s AND engram.engram_id::text = %(engram_id)s
                 AND engram.owner_user_id = %(user_id)s AND engram.project_id = %(project_id)s
                 AND engram.lifecycle = 'draft' AND engram.eligibility = 'review_required'""",
            {
                "tenant_id": tenant_id,
                "engram_id": engram_id,
                "user_id": user_id,
                "project_id": project_id,
            },
        )
        return rows[0] if len(rows) == 1 else None

    async def propose_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        proposal: ProposeEngramInput,
    ) -> EngramRecord:
        """Persist or replay a current-evidence-backed review-required draft."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        digest = proposal.canonical_digest()
        async with await self.tenant_connection(tenant_id, user_id) as conn:
            await acquire_engram_operation_lock(
                conn, tenant_id=tenant_id, operation_id=str(proposal.operation_id)
            )
            replay = await self._operation_replay(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                operation_id=str(proposal.operation_id),
                operation_kind="propose",
                request_digest=digest,
            )
            if replay is not None:
                row = await self._proposal_row(
                    conn,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    engram_id=self._text(replay, "engram_id"),
                )
                if row is None or self._positive_int(
                    replay, "outcome_revision"
                ) != self._positive_int(row, "revision"):
                    raise BrainValidationError("accepted Engram replay is unavailable")
                record = await self._record(conn, row)
                resolved = await self._validate_record(
                    conn, tenant_id=tenant_id, user_id=user_id, subject=subject, record=record
                )
                _ = await self._verified_edge_rows(
                    conn, tenant_id, subject, record, resolved=resolved, receipts_optional=True
                )
                return record
            await self._reject_redacted_source_content(
                conn, tenant_id=tenant_id, linked_cell_ids=proposal.linked_cell_ids
            )
            resolved = await postgres_dependencies(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                subject=subject,
                linked_cell_ids=proposal.linked_cell_ids,
                evidence_refs=proposal.evidence_refs,
            )
            provenance = resolved.provenance
            await acquire_engram_identity_lock(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                source_hash=provenance.source_hash,
            )
            if await self._archived_identity_exists(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                source_hash=provenance.source_hash,
            ):
                raise BrainValidationError("archived canonical evidence cannot generate an Engram")
            engram_id = str(uuid4())
            content_hash = hashlib.sha256(proposal.markdown.encode("utf-8")).hexdigest()
            cache_key = engram_cache_key(
                content_hash=content_hash,
                source_hash=provenance.source_hash,
                scope=provenance.scope,
                visibility=provenance.visibility,
                source_visibility=provenance.source_visibility,
                redaction_status=provenance.redaction_status,
                source_type=provenance.source_type,
                reviewer_state="pending",
            )
            confidence = min(proposal.submitted_confidence, 0.5)
            lifecycle = EngramMaterializationState.DRAFT
            governance = EngramGovernanceState.REVIEW_REQUIRED
            _ = await conn.execute(
                "INSERT INTO engrams (engram_id, tenant_id, owner_kind, owner_id, owner_user_id, project_id, current_revision, lifecycle, eligibility) VALUES (%s, %s, 'user', %s, %s, %s, 1, %s, %s)",
                (
                    engram_id,
                    tenant_id,
                    user_id,
                    user_id,
                    project_id,
                    lifecycle.value,
                    governance.value,
                ),
            )
            _ = await conn.execute(
                "INSERT INTO engram_revisions (engram_id, revision, tenant_id, kind, markdown, content_hash, source_hash, lifecycle, eligibility, submitted_confidence, confidence, cap_policy_version, scope_path, visibility, source_visibility, redaction_status, source_type, reviewer_state, cache_key, cache_scope_mode, cache_scope_path, cache_stability, provenance) VALUES (%s, 1, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::ltree, %s, %s, %s, %s, %s, %s, %s, %s::ltree, %s, %s)",
                (
                    engram_id,
                    tenant_id,
                    proposal.kind.value,
                    proposal.markdown,
                    content_hash,
                    provenance.source_hash,
                    lifecycle.value,
                    governance.value,
                    proposal.submitted_confidence,
                    confidence,
                    "contextunity.engram-curation/v1",
                    provenance.scope.path,
                    provenance.visibility,
                    provenance.source_visibility,
                    provenance.redaction_status,
                    provenance.source_type,
                    "pending",
                    cache_key,
                    provenance.scope.mode,
                    provenance.scope.path,
                    "source_bound",
                    Jsonb([provenance.model_dump(mode="json")]),
                ),
            )
            for cell_id in sorted(proposal.linked_cell_ids, key=str):
                _ = await conn.execute(
                    "INSERT INTO engram_links (engram_id, revision, tenant_id, cell_id) VALUES (%s, 1, %s, %s)",
                    (engram_id, tenant_id, str(cell_id)),
                )
            for ordinal, reference in enumerate(proposal.evidence_refs):
                _ = await conn.execute(
                    "INSERT INTO engram_evidence (engram_id, revision, tenant_id, ordinal, reference_json) VALUES (%s, 1, %s, %s, %s)",
                    (engram_id, tenant_id, ordinal, Jsonb(reference.model_dump(mode="json"))),
                )
            await self._persist_engram_dependencies(
                conn,
                tenant_id=tenant_id,
                project_id=project_id,
                engram_id=engram_id,
                revision=1,
                resolved=resolved,
                subject=subject,
            )
            _ = await conn.execute(
                "INSERT INTO engram_replays (tenant_id, owner_user_id, project_id, operation_id, request_digest, engram_id, revision) VALUES (%s, %s, %s, %s, %s, %s, 1)",
                (tenant_id, user_id, project_id, str(proposal.operation_id), digest, engram_id),
            )
            await self._record_operation(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                operation_id=str(proposal.operation_id),
                operation_kind="propose",
                request_digest=digest,
                engram_id=engram_id,
                outcome_revision=1,
            )
            row = await self._proposal_row(
                conn,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                engram_id=engram_id,
            )
            if row is None:
                raise BrainValidationError("Engram proposal did not produce a readable draft")
            return await self._record(conn, row)


__all__ = ("EngramProposalsMixin",)
