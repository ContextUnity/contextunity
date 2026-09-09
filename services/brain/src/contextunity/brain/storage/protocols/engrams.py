"""Storage boundary for canonical revisioned Engrams."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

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


class EngramStorageProtocol(Protocol):
    """Persist and read tenant-authorized curated Engram revisions."""

    async def curate_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: EngramCommand,
    ) -> EngramRecord: ...

    async def propose_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        proposal: ProposeEngramInput,
    ) -> EngramRecord: ...

    async def get_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        scope: SearchScope,
    ) -> EngramRecord | None: ...

    async def query_engrams(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        query: EngramQuery,
    ) -> tuple[EngramRecord, ...]: ...

    async def get_engram_history(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        query: EngramHistoryQuery,
    ) -> tuple[EngramHistoryEntry, ...]: ...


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
    "EngramStorageProtocol",
    "EngramTerminalTransitionStorageProtocol",
)
