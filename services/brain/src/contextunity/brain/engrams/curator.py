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
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.view import (
    EngramViewGeneration,
    EngramViewPolicySettings,
    generate_engram_view,
    is_servable_engram_view,
)
from contextunity.brain.storage.protocols.engrams import (
    EngramStorageProtocol,
    EngramTerminalTransitionStorageProtocol,
    EngramViewStorageProtocol,
)
from contextunity.brain.udb_reporter import BrainUdbReporter


@dataclass(frozen=True)
class EngramPolicySettings:
    """Resolved operator policy; callers cannot override this setting."""

    enabled: bool
    policy_version: str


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
        subject.assert_row_keys(tenant_id=tenant_id, user_id=user_id, project_id=project_id)
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        if not project_id:
            raise SecurityError("Engram curation requires an exact project-bound token")
        try:
            record = await self._storage.curate_engram(
                subject=subject,
                tenant_id=tenant_id,
                user_id=user_id,
                project_id=project_id,
                command=command,
            )
            await self._generate_disposable_view(
                tenant_id=tenant_id,
                subject=subject,
                record=record,
                operation_id=str(command.operation_id),
            )
            return record
        except (BrainValidationError, SecurityError):
            raise
        except Exception:
            if self._reporter is not None:
                try:
                    await self._reporter.report_engram_curation_failure(
                        tenant_id=tenant_id,
                        operation_id=str(command.operation_id),
                    )
                except Exception:
                    pass
            raise

    async def _generate_disposable_view(
        self,
        *,
        tenant_id: str,
        subject: EngramVerifiedSubject,
        record: EngramRecord,
        operation_id: str,
    ) -> None:
        """Persist a typed derived outcome only after canonical commit."""
        if self._view_settings is None or not self._view_settings.enabled:
            return
        if not isinstance(self._storage, EngramViewStorageProtocol):
            return
        try:
            edge_rows = await self._storage.materialize_engram_view_edge_rows(
                subject=subject, tenant_id=tenant_id, record=record
            )
        except BrainValidationError:
            try:
                await self._persist_generation_outcome(
                    tenant_id=tenant_id,
                    parent=record,
                    generation=EngramViewGeneration.unavailable(record),
                )
            except Exception:
                if self._reporter is not None:
                    await self._reporter.report_engram_projection_failure(
                        tenant_id=tenant_id, operation_id=operation_id
                    )
            return
        try:
            generation = generate_engram_view(record, self._view_settings, edge_rows=edge_rows)
            await self._persist_generation_outcome(
                tenant_id=tenant_id, parent=record, generation=generation
            )
        except Exception:
            try:
                await self._persist_generation_outcome(
                    tenant_id=tenant_id,
                    parent=record,
                    generation=EngramViewGeneration.unavailable(record),
                )
            except Exception:
                pass
            if self._reporter is not None:
                try:
                    await self._reporter.report_engram_projection_failure(
                        tenant_id=tenant_id, operation_id=operation_id
                    )
                except Exception:
                    pass
            raise

    async def _persist_generation_outcome(
        self, *, tenant_id: str, parent: EngramRecord, generation: EngramViewGeneration
    ) -> None:
        """Store a result only under its exact parent pins; regeneration is idempotent."""
        if not isinstance(self._storage, EngramViewStorageProtocol):
            return
        previous = await self._storage.get_engram_view_generation_outcome(
            tenant_id=tenant_id,
            engram_id=str(generation.engram_id),
            expected_revision=generation.revision,
            expected_source_hash=generation.source_hash,
            expected_content_hash=generation.parent_content_hash,
        )
        if generation.view is not None:
            view = generation.view
            if previous is not None:
                view = view.model_copy(
                    update={"status": "regenerated", "pin_state": "pin_refreshed"}
                )
                view = view.model_copy(update={"content_hash": view.canonical_digest()})
                generation = EngramViewGeneration.from_view(view)
            await self._storage.put_engram_view(tenant_id=tenant_id, parent=parent, view=view)
        await self._storage.put_engram_view_generation_outcome(
            tenant_id=tenant_id, outcome=generation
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
        """Bind a View read to its current canonical parent and closed reference set."""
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
