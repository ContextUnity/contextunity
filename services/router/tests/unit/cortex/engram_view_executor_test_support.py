"""Shared canonical Engram record fixture for Router executor tests."""

from __future__ import annotations

from hashlib import sha256
from uuid import UUID

from contextunity.core.engram_cache import engram_cache_key
from contextunity.core.engrams import (
    EngramDependencyReceipt,
    EngramEligibilityDecision,
    EngramEvidenceUuidRef,
    EngramGovernanceState,
    EngramKind,
    EngramMaterializationState,
    EngramProvenanceReceipt,
    EngramRecord,
)
from contextunity.core.search_cells import SearchScope


def engram_record(*, eligible: bool = True, reason: str = "approved") -> EngramRecord:
    """Build one canonical record with complete parent identity pins."""
    linked_cell_id = UUID("11111111-1111-4111-8111-111111111111")
    evidence_id = UUID("22222222-2222-4222-8222-222222222222")
    content_hash = sha256(b"# Authorized runbook").hexdigest()
    source_hash = "b" * 64
    dependency = EngramDependencyReceipt(
        cell_id=linked_cell_id,
        content_hash="sha256:" + content_hash,
        source_id=evidence_id,
        source_revision_id=UUID("55555555-5555-4555-8555-555555555555"),
        manifest_hash="sha256:" + source_hash,
        scope_path="system",
        visibility="tenant",
        owner_user_id="test-user",
    )
    provenance = EngramProvenanceReceipt(
        source_hash=source_hash,
        dependency_hash=source_hash,
        dependency_ids=(str(linked_cell_id),),
        dependencies=(dependency,),
        scope=SearchScope(mode="exact", path="system"),
        visibility="tenant",
    )
    return EngramRecord(
        engram_id=UUID("33333333-3333-4333-8333-333333333333"),
        revision=1,
        kind=EngramKind("runbook"),
        markdown="# Authorized runbook",
        content_hash=content_hash,
        source_hash=source_hash,
        materialization_state=EngramMaterializationState("active"),
        governance_state=EngramGovernanceState("provisional" if eligible else "blocked"),
        eligibility=EngramEligibilityDecision(
            eligible=eligible, reason=reason, policy_version="test-policy"
        ),
        submitted_confidence=0.8,
        effective_confidence=0.5,
        cap_policy_version="test-cap-policy",
        scope_path="system",
        visibility="tenant",
        cache_key=engram_cache_key(
            content_hash=content_hash,
            source_hash=source_hash,
            scope=provenance.scope,
            visibility="tenant",
            source_visibility="tenant",
            redaction_status="not_redacted",
            source_type="manual",
            reviewer_state="not_required",
        ),
        cache_scope=provenance.scope,
        linked_cell_ids=(linked_cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=evidence_id),),
        provenance=provenance,
    )
