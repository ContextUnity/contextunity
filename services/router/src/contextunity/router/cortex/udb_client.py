"""Typed Router ports for tenant-scoped UDB delivery."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from contextunity.core.search_cells import SearchCellsResult, SearchScope
from contextunity.core.udb import DebugCase, FaultOccurrence, RecoveryEvidence


class UdbFaultOccurrenceReporter(Protocol):
    """Minimum UDB capability required to persist one fault occurrence."""

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase: ...


class UdbBrainClient(UdbFaultOccurrenceReporter, Protocol):
    """Narrow SDK surface required by Router UDB recovery behavior."""

    async def search_cells(
        self,
        *,
        tenant_id: str,
        query_text: str,
        scope: SearchScope,
        source_types: tuple[str, ...] = (),
        limit: int = 10,
    ) -> SearchCellsResult: ...

    async def report_recovery_evidence(self, evidence: RecoveryEvidence) -> DebugCase: ...


type TenantUdbFaultReporterFactory = Callable[[str], UdbFaultOccurrenceReporter | None]


__all__ = [
    "TenantUdbFaultReporterFactory",
    "UdbBrainClient",
    "UdbFaultOccurrenceReporter",
]
