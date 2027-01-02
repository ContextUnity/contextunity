"""SQLite persistence for review-required Engram proposals."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from uuid import uuid4

from contextunity.core.engram_cache import engram_cache_key
from contextunity.core.engrams import (
    EngramGovernanceState,
    EngramMaterializationState,
    EngramRecord,
    ProposeEngramInput,
)

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence import EngramVerifiedSubject, sqlite_dependencies

from .engrams import EngramsMixin


class EngramProposalsMixin(EngramsMixin):
    """Persist drafts while preserving the active-only default read boundary."""

    @staticmethod
    def _proposal_row(
        db: sqlite3.Connection,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
    ) -> sqlite3.Row | None:
        return db.execute(
            """
            SELECT revision.* FROM engrams AS engram
            JOIN engram_revisions AS revision
              ON revision.engram_id = engram.engram_id AND revision.revision = engram.current_revision
            WHERE engram.tenant_id = ? AND engram.engram_id = ?
              AND engram.owner_user_id = ? AND engram.project_id = ?
              AND engram.lifecycle = 'draft' AND engram.eligibility = 'review_required'
            """,
            (tenant_id, engram_id, user_id, project_id),
        ).fetchone()

    async def propose_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        proposal: ProposeEngramInput,
    ) -> EngramRecord:
        """Persist or replay one immutable draft after current evidence resolution."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        digest = proposal.canonical_digest()
        with self._get_connection() as db:
            db.execute("BEGIN IMMEDIATE")
            replay = self._operation_replay(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                operation_id=str(proposal.operation_id),
                operation_kind="propose",
                request_digest=digest,
            )
            if replay is not None:
                row = self._proposal_row(
                    db,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    engram_id=self._required_text(replay, "engram_id"),
                )
                if row is None or self._required_revision(
                    replay, "outcome_revision"
                ) != self._required_revision(row, "revision"):
                    raise BrainValidationError("accepted Engram replay is unavailable")
                record = self._record_from_row(db, row)
                resolved = self._validate_record_dependencies(
                    db, tenant_id=tenant_id, user_id=user_id, subject=subject, record=record
                )
                _ = self._verified_edge_rows(
                    db, tenant_id, subject, record, resolved=resolved, receipts_optional=True
                )
                return record
            self._reject_redacted_source_content(
                db, tenant_id=tenant_id, linked_cell_ids=proposal.linked_cell_ids
            )
            resolved = sqlite_dependencies(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                subject=subject,
                linked_cell_ids=proposal.linked_cell_ids,
                evidence_refs=proposal.evidence_refs,
            )
            provenance = resolved.provenance
            if self._archived_identity_exists(
                db,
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
            db.execute(
                "INSERT INTO engrams (engram_id, tenant_id, owner_kind, owner_id, owner_user_id, project_id, current_revision, lifecycle, eligibility) VALUES (?, ?, 'user', ?, ?, ?, 1, ?, ?)",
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
            db.execute(
                """INSERT INTO engram_revisions (
                    engram_id, revision, tenant_id, kind, markdown, content_hash, source_hash,
                    lifecycle, eligibility, submitted_confidence, confidence, cap_policy_version, scope_path, visibility, source_visibility, redaction_status, source_type, reviewer_state, cache_key, cache_scope_mode, cache_scope_path, cache_stability, provenance
                ) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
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
                    json.dumps(
                        [provenance.model_dump(mode="json")], sort_keys=True, separators=(",", ":")
                    ),
                ),
            )
            db.executemany(
                "INSERT INTO engram_links (engram_id, revision, tenant_id, cell_id) VALUES (?, 1, ?, ?)",
                [
                    (engram_id, tenant_id, str(cell_id))
                    for cell_id in sorted(proposal.linked_cell_ids, key=str)
                ],
            )
            db.executemany(
                "INSERT INTO engram_evidence (engram_id, revision, tenant_id, ordinal, reference_json) VALUES (?, 1, ?, ?, ?)",
                [
                    (
                        engram_id,
                        tenant_id,
                        ordinal,
                        json.dumps(reference.model_dump(mode="json"), sort_keys=True),
                    )
                    for ordinal, reference in enumerate(proposal.evidence_refs)
                ],
            )
            self._persist_engram_dependencies(
                db,
                tenant_id=tenant_id,
                project_id=project_id,
                engram_id=engram_id,
                revision=1,
                resolved=resolved,
                subject=subject,
            )
            db.execute(
                "INSERT INTO engram_replays (tenant_id, owner_user_id, project_id, operation_id, request_digest, engram_id, revision) VALUES (?, ?, ?, ?, ?, ?, 1)",
                (tenant_id, user_id, project_id, str(proposal.operation_id), digest, engram_id),
            )
            self._record_operation(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                operation_id=str(proposal.operation_id),
                operation_kind="propose",
                request_digest=digest,
                engram_id=engram_id,
                outcome_revision=1,
            )
            row = self._proposal_row(
                db,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                engram_id=engram_id,
            )
            if row is None:
                raise BrainValidationError("Engram proposal did not produce a readable draft")
            return self._record_from_row(db, row)


__all__ = ("EngramProposalsMixin",)
