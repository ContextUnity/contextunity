"""Storage boundary for canonical revisioned Engrams."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable
from uuid import UUID

from contextunity.core.engram_operations import (
    EngramOperationReceipt,
    EngramServiceAudience,
    FinishEngramConsolidation,
    RecordEngramOperationAttemptRequest,
)
from contextunity.core.engram_resolution import (
    ResolveEngramsByEvidenceRefsMatch,
    ResolveEngramsByEvidenceRefsRequest,
    ResolveEngramsByEvidenceRefsResult,
)
from contextunity.core.engram_sources import (
    EngramServiceAudience as EngramEligibilityAudience,
)
from contextunity.core.engram_sources import (
    EngramSourceGrantReceipt,
    GrantEngramSourceInput,
    RevokeEngramSourceGrantInput,
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
    SetTenantEngramAuthorityInput,
    TenantEngramAuthorityReceipt,
)
from contextunity.core.engram_view import EngramViewEvidenceCellEdge, EngramViewIndex
from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramCommand,
    EngramHistoryEntry,
    EngramHistoryQuery,
    EngramQuery,
    EngramRecord,
    ProposeEngramInput,
    RejectEngramInput,
)
from contextunity.core.search_cells import SearchScope

from contextunity.brain.engrams.dependency_index import (
    EngramDependencyLookup,
    EngramDependencyTarget,
)
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOperationCommit, EngramOwner
from contextunity.brain.engrams.view import EngramViewGeneration


class EngramStorageProtocol(Protocol):
    """Persist and read tenant-authorized curated Engram revisions."""

    async def curate_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: EngramCommand,
    ) -> EngramRecord: ...

    async def curate_owned_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        command: EngramCommand,
        operation_commit: EngramOperationCommit,
    ) -> EngramRecord: ...

    async def get_owned_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        engram_id: str,
        scope: SearchScope | None = None,
    ) -> EngramRecord | None: ...

    async def propose_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        proposal: ProposeEngramInput,
    ) -> EngramRecord: ...

    async def get_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        scope: SearchScope,
    ) -> EngramRecord | None: ...

    async def query_engrams(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        query: EngramQuery,
    ) -> tuple[EngramRecord, ...]: ...

    async def resolve_engrams_by_evidence_refs(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        request: ResolveEngramsByEvidenceRefsRequest,
    ) -> ResolveEngramsByEvidenceRefsResult: ...

    async def resolve_owned_engrams_by_evidence_refs(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        request: ResolveEngramsByEvidenceRefsRequest,
    ) -> ResolveEngramsByEvidenceRefsResult: ...

    async def get_engram_history(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        query: EngramHistoryQuery,
    ) -> tuple[EngramHistoryEntry, ...]: ...


@runtime_checkable
class EngramOperationReceiptStorageProtocol(Protocol):
    """Persist service operation receipts under the full typed owner identity."""

    async def record_engram_operation_attempt(
        self, *, owner: EngramOwner, request: RecordEngramOperationAttemptRequest
    ) -> EngramOperationReceipt: ...

    async def get_engram_operation_receipt(
        self,
        *,
        owner: EngramOwner,
        operation_id: UUID,
        audience: EngramServiceAudience,
        expected_input_digest: str | None = None,
        expected_selection: SelectEngramSourcesReceipt | None = None,
    ) -> EngramOperationReceipt | None: ...

    async def finish_engram_operation(
        self, *, owner: EngramOwner, request: FinishEngramConsolidation
    ) -> EngramOperationReceipt: ...


@runtime_checkable
class EngramSourceGrantStorageProtocol(Protocol):
    """Persist exact source grants and their tenant publisher authority."""

    async def set_tenant_engram_authority(
        self,
        *,
        command: SetTenantEngramAuthorityInput,
        actor_user_id: str,
        actor_project_id: str,
    ) -> TenantEngramAuthorityReceipt: ...

    async def grant_engram_source(
        self,
        *,
        command: GrantEngramSourceInput,
        actor_user_id: str,
        actor_project_id: str,
    ) -> EngramSourceGrantReceipt: ...

    async def revoke_engram_source_grant(
        self,
        *,
        command: RevokeEngramSourceGrantInput,
        actor_user_id: str,
        actor_project_id: str,
    ) -> EngramSourceGrantReceipt: ...

    async def check_engram_source_eligibility(
        self, *, audience: EngramEligibilityAudience, producer_project_id: str
    ) -> bool: ...

    async def select_engram_sources(
        self, *, request: SelectEngramSourcesRequest, producer_project_id: str
    ) -> SelectEngramSourcesReceipt: ...


@dataclass(frozen=True)
class EngramViewBatchItem:
    """One resolved candidate and its same-parent fallback/projection read."""

    match: ResolveEngramsByEvidenceRefsMatch
    record: EngramRecord | None
    view: EngramViewIndex | None


@runtime_checkable
class EngramViewStorageProtocol(Protocol):
    """Optional derived-view storage seam; canonical Engram storage stays compatible."""

    async def put_engram_view(
        self, *, tenant_id: str, parent: EngramRecord, view: EngramViewIndex
    ) -> None: ...

    async def put_engram_view_generation_outcome(
        self, *, tenant_id: str, outcome: EngramViewGeneration
    ) -> None: ...

    async def get_engram_view_generation_outcome(
        self,
        *,
        tenant_id: str,
        engram_id: str,
        expected_revision: int,
        expected_source_hash: str,
        expected_content_hash: str,
    ) -> EngramViewGeneration | None: ...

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
    ) -> EngramViewIndex | None: ...

    async def get_engram_view_batch(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        scope: SearchScope,
        matches: Sequence[ResolveEngramsByEvidenceRefsMatch],
    ) -> tuple[EngramViewBatchItem, ...]: ...

    async def materialize_engram_view_edge_rows(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        record: EngramRecord,
    ) -> tuple[EngramViewEvidenceCellEdge, ...]: ...


@runtime_checkable
class EngramTerminalTransitionStorageProtocol(Protocol):
    """Internal-only storage port for closed terminal curation operations."""

    async def archive_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: ArchiveEngramInput,
    ) -> EngramRecord: ...

    async def reject_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: RejectEngramInput,
    ) -> EngramRecord: ...


@runtime_checkable
class EngramDependencyLookupStorageProtocol(Protocol):
    """Brain-private bounded lookup scoped by tenant argument and lookup project identity."""

    async def find_engram_dependents(
        self, *, tenant_id: str, lookup: EngramDependencyLookup, limit: int = 100
    ) -> tuple[EngramDependencyTarget, ...]: ...


__all__ = (
    "EngramDependencyLookupStorageProtocol",
    "EngramOperationReceiptStorageProtocol",
    "EngramStorageProtocol",
    "EngramSourceGrantStorageProtocol",
    "EngramTerminalTransitionStorageProtocol",
    "EngramViewStorageProtocol",
)
