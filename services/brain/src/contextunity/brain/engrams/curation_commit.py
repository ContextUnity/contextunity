"""Commit canonical Engrams and retain their disposable projection outcomes."""

from __future__ import annotations

from dataclasses import dataclass

from contextunity.core.engrams import EngramCommand, EngramRecord
from contextunity.core.exceptions import SecurityError

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOperationCommit, EngramOwner
from contextunity.brain.engrams.view import (
    EngramViewGeneration,
    EngramViewPolicySettings,
    generate_engram_view,
)
from contextunity.brain.storage.protocols.engrams import (
    EngramStorageProtocol,
    EngramViewStorageProtocol,
)
from contextunity.brain.udb_reporter import BrainUdbReporter


@dataclass(frozen=True)
class EngramPolicySettings:
    """Resolved operator policy; callers cannot override this setting."""

    enabled: bool
    policy_version: str


@dataclass(frozen=True)
class CuratedEngramOutcome:
    """Brain-private curation result bound to one canonical Engram revision."""

    record: EngramRecord
    projection: EngramViewGeneration | None
    projection_error: Exception | None = None

    def unwrap_public_record(self) -> EngramRecord:
        """Return the canonical record or preserve the original projection failure.

        Returns:
            EngramRecord: The committed canonical Engram revision.

        Raises:
            Exception: The actionable projection error recorded for this outcome.
        """
        if self.projection_error is not None:
            raise self.projection_error
        return self.record


class _ProjectionGenerationFault(Exception):
    """Carry the persisted projection status without changing the public failure."""

    def __init__(
        self,
        *,
        generation: EngramViewGeneration | None,
        error: Exception,
    ) -> None:
        super().__init__(str(error))
        self.generation = generation
        self.error = error


class CuratedEngramCommitter:
    """Keep canonical commit and disposable projection orchestration in Brain."""

    def __init__(
        self,
        *,
        storage: EngramStorageProtocol,
        settings: EngramPolicySettings,
        view_settings: EngramViewPolicySettings | None,
        reporter: BrainUdbReporter | None,
    ) -> None:
        self._storage = storage
        self._settings = settings
        self._view_settings = view_settings
        self._reporter = reporter

    async def curate(
        self,
        *,
        subject: EngramVerifiedSubject,
        tenant_id: str,
        user_id: str,
        project_id: str,
        command: EngramCommand,
    ) -> CuratedEngramOutcome:
        """Commit one authorized candidate and retain its exact projection status."""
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
        except (BrainValidationError, SecurityError):
            raise
        except Exception:
            await self._report_curation_failure(
                tenant_id=tenant_id,
                operation_id=str(command.operation_id),
            )
            raise
        try:
            projection = await self._generate_disposable_view(
                tenant_id=tenant_id,
                subject=subject,
                record=record,
                operation_id=str(command.operation_id),
            )
        except _ProjectionGenerationFault as fault:
            return CuratedEngramOutcome(
                record=record,
                projection=fault.generation,
                projection_error=fault.error,
            )
        except Exception:
            await self._report_curation_failure(
                tenant_id=tenant_id,
                operation_id=str(command.operation_id),
            )
            raise
        return CuratedEngramOutcome(record=record, projection=projection)

    async def curate_owned(
        self,
        *,
        subject: EngramVerifiedSubject,
        owner: EngramOwner,
        command: EngramCommand,
        operation_commit: EngramOperationCommit,
    ) -> CuratedEngramOutcome:
        """Commit a typed-owner candidate and its running receipt atomically."""
        if owner.kind == "user":
            raise SecurityError("service Engram curation requires a project or tenant owner")
        subject.assert_owner(
            tenant_id=owner.tenant_id,
            user_id=None,
            project_id=owner.project_id,
        )
        operation_commit.validate_owner(owner)
        if operation_commit.operation_id != command.operation_id:
            raise BrainValidationError("Engram operation commit does not match its command")
        if not self._settings.enabled:
            raise BrainValidationError("Engram curation is disabled by operator policy")
        try:
            record = await self._storage.curate_owned_engram(
                subject=subject,
                owner=owner,
                command=command,
                operation_commit=operation_commit,
            )
        except (BrainValidationError, SecurityError):
            raise
        except Exception:
            await self._report_curation_failure(
                tenant_id=owner.tenant_id,
                operation_id=str(command.operation_id),
            )
            raise
        try:
            projection = await self._generate_disposable_view(
                tenant_id=owner.tenant_id,
                subject=subject,
                record=record,
                operation_id=str(command.operation_id),
            )
        except _ProjectionGenerationFault as fault:
            return CuratedEngramOutcome(
                record=record,
                projection=fault.generation,
                projection_error=fault.error,
            )
        return CuratedEngramOutcome(record=record, projection=projection)

    async def _generate_disposable_view(
        self,
        *,
        tenant_id: str,
        subject: EngramVerifiedSubject,
        record: EngramRecord,
        operation_id: str,
    ) -> EngramViewGeneration | None:
        """Persist the parent-pinned projection outcome only after canonical commit."""
        if self._view_settings is None or not self._view_settings.enabled:
            return None
        if not isinstance(self._storage, EngramViewStorageProtocol):
            return None
        try:
            edge_rows = await self._storage.materialize_engram_view_edge_rows(
                subject=subject, tenant_id=tenant_id, record=record
            )
        except BrainValidationError as error:
            generation = EngramViewGeneration.unavailable(record)
            try:
                return await self._persist_generation_outcome(
                    tenant_id=tenant_id,
                    parent=record,
                    generation=generation,
                )
            except Exception:
                await self._report_projection_failure(
                    tenant_id=tenant_id,
                    operation_id=operation_id,
                )
                raise _ProjectionGenerationFault(
                    generation=None,
                    error=error,
                ) from error
        try:
            generation = generate_engram_view(record, self._view_settings, edge_rows=edge_rows)
            return await self._persist_generation_outcome(
                tenant_id=tenant_id,
                parent=record,
                generation=generation,
            )
        except Exception as error:
            generation = EngramViewGeneration.unavailable(record)
            try:
                persisted_generation = await self._persist_generation_outcome(
                    tenant_id=tenant_id,
                    parent=record,
                    generation=generation,
                )
            except Exception:
                persisted_generation = None
            await self._report_projection_failure(
                tenant_id=tenant_id,
                operation_id=operation_id,
            )
            raise _ProjectionGenerationFault(
                generation=persisted_generation,
                error=error,
            ) from error

    async def _persist_generation_outcome(
        self,
        *,
        tenant_id: str,
        parent: EngramRecord,
        generation: EngramViewGeneration,
    ) -> EngramViewGeneration:
        """Store a result only under its exact parent pins; regeneration is idempotent."""
        if not isinstance(self._storage, EngramViewStorageProtocol):
            return generation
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
        return generation

    async def _report_projection_failure(
        self,
        *,
        tenant_id: str,
        operation_id: str,
    ) -> None:
        if self._reporter is None:
            return
        try:
            await self._reporter.report_engram_projection_failure(
                tenant_id=tenant_id,
                operation_id=operation_id,
            )
        except Exception:
            pass

    async def _report_curation_failure(
        self,
        *,
        tenant_id: str,
        operation_id: str,
    ) -> None:
        """Report direct Curator storage faults by hashed operation reference."""
        if self._reporter is None:
            return
        try:
            await self._reporter.report_engram_curation_failure(
                tenant_id=tenant_id,
                operation_id=operation_id,
            )
        except Exception:
            pass


__all__ = (
    "CuratedEngramCommitter",
    "CuratedEngramOutcome",
    "EngramPolicySettings",
)
