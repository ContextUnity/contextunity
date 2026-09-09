"""Policy owner for manual Markdown Engram curation."""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.core.engrams import (
    ArchiveEngramInput,
    EngramCommand,
    EngramQuery,
    EngramRecord,
    ProposeEngramInput,
    RejectEngramInput,
)
from contextunity.core.exceptions import SecurityError
from contextunity.core.search_cells import SearchScope

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.storage.protocols.engrams import (
    EngramStorageProtocol,
    EngramTerminalTransitionStorageProtocol,
)
from contextunity.brain.udb_reporter import BrainUdbReporter


@dataclass(frozen=True)
class EngramPolicySettings:
    """Resolved operator policy; callers cannot override this setting."""

    enabled: bool
    policy_version: str


class EngramCurator:
    """Apply authorization-derived Engram policy before durable storage."""

    def __init__(
        self,
        *,
        storage: EngramStorageProtocol,
        settings: EngramPolicySettings,
        reporter: BrainUdbReporter | None = None,
    ) -> None:
        self._storage = storage
        self._settings = settings
        self._reporter = reporter

    async def curate_engram_candidate(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: EngramCommand,
    ) -> EngramRecord:
        """Create an active/provisional revision after the default-off policy gate."""
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        if not project_id:
            raise SecurityError("Engram curation requires an exact project-bound token")
        try:
            return await self._storage.curate_engram(
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                command=command,
            )
        except (BrainValidationError, SecurityError):
            raise
        except Exception:
            if self._reporter is not None:
                await self._reporter.report_engram_curation_failure(
                    tenant_id=tenant_id,
                    operation_id=str(command.operation_id),
                )
            raise

    async def propose_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        proposal: ProposeEngramInput,
    ) -> EngramRecord:
        """Create only a review-required draft after the default-off policy gate."""
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        if not project_id:
            raise SecurityError("Engram curation requires an exact project-bound token")
        return await self._storage.propose_engram(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            proposal=proposal,
        )

    async def archive_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: ArchiveEngramInput,
    ) -> EngramRecord:
        """Apply the internal, terminal archive action through Curator."""
        self._require_internal_admin_binding(project_id)
        return await self._terminal_storage().archive_engram(
            tenant_id=tenant_id, user_id=user_id, project_id=project_id, command=command
        )

    async def reject_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: RejectEngramInput,
    ) -> EngramRecord:
        """Apply the internal, terminal draft-rejection action through Curator."""
        self._require_internal_admin_binding(project_id)
        return await self._terminal_storage().reject_engram(
            tenant_id=tenant_id, user_id=user_id, project_id=project_id, command=command
        )

    def _require_internal_admin_binding(self, project_id: str) -> None:
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        if not project_id:
            raise SecurityError("Engram curation requires an exact project-bound token")

    def _terminal_storage(self) -> EngramTerminalTransitionStorageProtocol:
        if not isinstance(self._storage, EngramTerminalTransitionStorageProtocol):
            raise BrainValidationError("Engram terminal transitions are unavailable")
        return self._storage

    async def get_engram(
        self,
        *,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        scope: SearchScope,
    ) -> EngramRecord | None:
        """Read one current tenant-authorized Engram."""
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        return await self._storage.get_engram(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            engram_id=engram_id,
            scope=scope,
        )

    async def query_engrams(
        self, *, tenant_id: str, user_id: str, project_id: str, query: EngramQuery
    ) -> tuple[EngramRecord, ...]:
        """Read one bounded tenant-authorized Engram page."""
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        return await self._storage.query_engrams(
            tenant_id=tenant_id, user_id=user_id, project_id=project_id, query=query
        )
