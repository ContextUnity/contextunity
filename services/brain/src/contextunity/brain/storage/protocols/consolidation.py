"""Durable Brain-owned ledger for resumable consolidation runs."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable
from uuid import UUID

from contextunity.core.engrams import EngramEvidenceRef
from contextunity.core.search_cells import SearchScope

if TYPE_CHECKING:
    from contextunity.core.consolidation import ConsolidationEvidenceSnapshot

    from contextunity.brain.consolidation.models import StoredConsolidationRun
    from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject


@runtime_checkable
class ConsolidationAdmissionStorageProtocol(Protocol):
    """Resolve automatic BrainDreamer candidates without exposing storage rows."""

    async def select_consolidation_evidence(
        self,
        *,
        subject: EngramVerifiedSubject,
        scope: SearchScope,
        max_candidates: int,
    ) -> tuple[EngramEvidenceRef, ...]: ...


@runtime_checkable
class ConsolidationRunStorageProtocol(Protocol):
    """Persist owner-bound run state independently of Worker execution state."""

    async def create_or_get_consolidation_run(
        self,
        record: StoredConsolidationRun,
    ) -> StoredConsolidationRun: ...

    async def get_consolidation_run(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        run_id: UUID,
    ) -> StoredConsolidationRun | None: ...

    async def update_consolidation_run(self, record: StoredConsolidationRun) -> None: ...

    async def claim_consolidation_dispatch(self, record: StoredConsolidationRun) -> UUID | None:
        """Atomically lease one dispatch-pending ledger run."""
        ...

    async def claim_consolidation_reconciliation(
        self, record: StoredConsolidationRun
    ) -> UUID | None:
        """Atomically lease one running ledger run for Worker-result reconciliation."""
        ...

    def consolidation_claim_renewal_interval_seconds(self) -> float:
        """Return a bounded heartbeat interval for an active private claim."""
        ...

    async def renew_consolidation_claim(
        self, record: StoredConsolidationRun, *, claim_id: UUID
    ) -> bool:
        """Extend only a still-live claim held by this exact immutable ledger owner."""
        ...

    async def update_claimed_consolidation_run(
        self, record: StoredConsolidationRun, *, claim_id: UUID, release_claim: bool = True
    ) -> bool:
        """Advance one run only if the caller owns its active dispatch lease."""
        ...

    async def create_or_get_consolidation_evidence_snapshot(
        self,
        *,
        run: StoredConsolidationRun,
        snapshot: ConsolidationEvidenceSnapshot,
    ) -> ConsolidationEvidenceSnapshot: ...

    async def materialize_consolidation_evidence_snapshot(
        self,
        *,
        subject: EngramVerifiedSubject,
        run: StoredConsolidationRun,
        snapshot_id: UUID,
    ) -> ConsolidationEvidenceSnapshot: ...

    async def get_consolidation_evidence_snapshot(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        run_id: UUID,
    ) -> ConsolidationEvidenceSnapshot | None: ...


__all__ = ("ConsolidationAdmissionStorageProtocol", "ConsolidationRunStorageProtocol")
