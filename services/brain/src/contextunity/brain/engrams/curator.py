"""Policy owner for manual Markdown Engram curation."""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.core.engram_resolution import (
    ResolveEngramsByEvidenceRefsRequest,
    ResolveEngramsByEvidenceRefsResult,
)
from contextunity.core.engram_view import EngramViewIndex, EngramViewRequest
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
from contextunity.brain.engrams.curation_commit import (
    CuratedEngramCommitter,
    CuratedEngramOutcome,
    EngramPolicySettings,
)
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOperationCommit, EngramOwner
from contextunity.brain.engrams.view import EngramViewPolicySettings, is_servable_engram_view
from contextunity.brain.storage.protocols.engrams import (
    EngramStorageProtocol,
    EngramTerminalTransitionStorageProtocol,
    EngramViewStorageProtocol,
)
from contextunity.brain.udb_reporter import BrainUdbReporter


@dataclass(frozen=True)
class AuthorizedEngramView:
    """One View coupled to its current authorized canonical Engram record."""

    record: EngramRecord
    view: EngramViewIndex


class EngramCurator:
    """Apply authorization-derived Engram policy before durable storage."""

    def __init__(
        self,
        *,
        storage: EngramStorageProtocol,
        settings: EngramPolicySettings,
        view_settings: EngramViewPolicySettings | None = None,
        reporter: BrainUdbReporter | None = None,
    ) -> None:
        self._storage = storage
        self._settings = settings
        self._view_settings = view_settings
        self._reporter = reporter
        self._candidate_committer = CuratedEngramCommitter(
            storage=storage,
            settings=settings,
            view_settings=view_settings,
            reporter=reporter,
        )

    async def curate_engram_candidate(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: EngramCommand,
    ) -> EngramRecord:
        """Create an active/provisional revision after the default-off policy gate."""
        outcome = await self.curate_engram_candidate_with_outcome(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=command,
        )
        return outcome.unwrap_public_record()

    async def curate_engram_candidate_with_outcome(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: EngramCommand,
    ) -> CuratedEngramOutcome:
        """Curate one candidate and retain its projection result for Brain-only callers.

        Args:
            subject: Verified subject bound to the target tenant, user, and project.
            tenant_id: Authorized tenant receiving the canonical Engram.
            user_id: Authorized subject row key.
            project_id: Exact project row key required for curation.
            command: Immutable canonical Engram candidate and operation digest input.

        Returns:
            CuratedEngramOutcome: Committed Engram plus its exact projection result.

        Raises:
            BrainValidationError: Curation policy or subject binding rejects the candidate.
            SecurityError: The subject lacks an exact project binding.
        """
        return await self._candidate_committer.curate(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            command=command,
        )

    async def curate_owned_engram_candidate_with_outcome(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        command: EngramCommand,
        operation_commit: EngramOperationCommit,
    ) -> CuratedEngramOutcome:
        """Commit a service-owned candidate through the canonical policy path."""
        return await self._candidate_committer.curate_owned(
            subject=subject,
            owner=owner,
            command=command,
            operation_commit=operation_commit,
        )

    async def get_owned_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        engram_id: str,
        scope: SearchScope | None = None,
    ) -> EngramRecord | None:
        """Read one current service Engram by its exact Project/Tenant owner."""
        if owner.kind == "user":
            raise SecurityError("service Engram reads require a project or tenant owner")
        subject.assert_owner(
            tenant_id=owner.tenant_id,
            user_id=None,
            project_id=owner.project_id,
        )
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        return await self._storage.get_owned_engram(
            subject=subject,
            owner=owner,
            engram_id=engram_id,
            scope=scope,
        )

    async def propose_engram(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        proposal: ProposeEngramInput,
    ) -> EngramRecord:
        """Create only a review-required draft after the default-off policy gate."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        if not project_id:
            raise SecurityError("Engram curation requires an exact project-bound token")
        return await self._storage.propose_engram(
            subject=subject,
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
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        engram_id: str,
        scope: SearchScope,
    ) -> EngramRecord | None:
        """Read one current tenant-authorized Engram."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        return await self._storage.get_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            engram_id=engram_id,
            scope=scope,
        )

    async def get_engram_view(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        request: EngramViewRequest,
    ) -> EngramViewIndex | None:
        """Read a view only after a current authorized canonical parent recheck."""
        authorized = await self.get_authorized_engram_view(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            request=request,
        )
        return authorized.view if authorized is not None else None

    async def get_authorized_engram_view(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        request: EngramViewRequest,
    ) -> AuthorizedEngramView | None:
        """Bind a View read to its verified subject, current parent, and persisted receipts."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        if self._view_settings is None or not self._view_settings.enabled:
            return None
        if not isinstance(self._storage, EngramViewStorageProtocol):
            return None
        record = await self.get_engram(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            engram_id=str(request.engram_id),
            scope=request.scope,
        )
        if record is None:
            return None
        if (
            record.revision != request.expected_revision
            or record.source_hash != request.expected_source_hash
            or record.content_hash != request.expected_content_hash
        ):
            outcome = await self._storage.get_engram_view_generation_outcome(
                tenant_id=tenant_id,
                engram_id=str(request.engram_id),
                expected_revision=request.expected_revision,
                expected_source_hash=request.expected_source_hash,
                expected_content_hash=request.expected_content_hash,
            )
            if outcome is not None:
                await self._storage.put_engram_view_generation_outcome(
                    tenant_id=tenant_id, outcome=outcome.pin_stale()
                )
            return None
        view = await self._storage.get_engram_view(
            subject=subject,
            tenant_id=tenant_id,
            parent=record,
            engram_id=str(request.engram_id),
            expected_revision=request.expected_revision,
            expected_source_hash=request.expected_source_hash,
            expected_content_hash=request.expected_content_hash,
        )
        if (
            view is None
            or view.references != record.evidence_refs
            or not is_servable_engram_view(view, record)
        ):
            return None
        return AuthorizedEngramView(record=record, view=view)

    async def query_engrams(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        query: EngramQuery,
    ) -> tuple[EngramRecord, ...]:
        """Read one bounded tenant-authorized Engram page."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        return await self._storage.query_engrams(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            query=query,
        )

    async def resolve_engrams_by_evidence_refs(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        request: ResolveEngramsByEvidenceRefsRequest,
    ) -> ResolveEngramsByEvidenceRefsResult:
        """Resolve only active, current, scope-authorized Engrams in one bounded backend call."""
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        return await self._storage.resolve_engrams_by_evidence_refs(
            subject=subject,
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=project_id,
            request=request,
        )

    async def resolve_owned_engrams_by_evidence_refs(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        request: ResolveEngramsByEvidenceRefsRequest,
    ) -> ResolveEngramsByEvidenceRefsResult:
        """Resolve current canonical matches within one exact service owner."""
        if owner.kind == "user":
            raise SecurityError("service Engram resolution requires a project or tenant owner")
        subject.assert_owner(
            tenant_id=owner.tenant_id,
            user_id=None,
            project_id=owner.project_id,
        )
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        return await self._storage.resolve_owned_engrams_by_evidence_refs(
            subject=subject,
            owner=owner,
            request=request,
        )
