"""Commit canonical Engrams and retain their disposable projection outcomes."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from contextunity.core.engrams import EngramCommand, EngramRecord
from contextunity.core.exceptions import SecurityError

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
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
    consolidation_case_id: UUID | None = None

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


@dataclass(frozen=True)
class ConsolidationFaultContext:
    """Run identity admitted to private projection diagnostics without Worker payloads."""

    run_id: UUID


class _ProjectionGenerationFault(Exception):
    """Carry the persisted projection status without changing the public failure."""

    def __init__(
        self,
        *,
        generation: EngramViewGeneration | None,
        error: Exception,
        consolidation_case_id: UUID | None,
    ) -> None:
        super().__init__(str(error))
        self.generation = generation
        self.error = error
        self.consolidation_case_id = consolidation_case_id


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
        consolidation_fault_context: ConsolidationFaultContext | None = None,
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
                consolidation_fault_context=consolidation_fault_context,
            )
            raise
        try:
            projection = await self._generate_disposable_view(
                tenant_id=tenant_id,
                subject=subject,
                record=record,
                operation_id=str(command.operation_id),
                consolidation_fault_context=consolidation_fault_context,
            )
        except _ProjectionGenerationFault as fault:
            return CuratedEngramOutcome(
                record=record,
                projection=fault.generation,
                projection_error=fault.error,
                consolidation_case_id=fault.consolidation_case_id,
            )
        except Exception:
            await self._report_curation_failure(
                tenant_id=tenant_id,
                operation_id=str(command.operation_id),
                consolidation_fault_context=consolidation_fault_context,
            )
            raise
        return CuratedEngramOutcome(record=record, projection=projection)

    async def _generate_disposable_view(
        self,
        *,
        tenant_id: str,
        subject: EngramVerifiedSubject,
        record: EngramRecord,
        operation_id: str,
        consolidation_fault_context: ConsolidationFaultContext | None,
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
                consolidation_case_id = await self._report_projection_failure(
                    tenant_id=tenant_id,
                    operation_id=operation_id,
                    consolidation_fault_context=consolidation_fault_context,
                )
                raise _ProjectionGenerationFault(
                    generation=None,
                    error=error,
                    consolidation_case_id=consolidation_case_id,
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
            consolidation_case_id = await self._report_projection_failure(
                tenant_id=tenant_id,
                operation_id=operation_id,
                consolidation_fault_context=consolidation_fault_context,
            )
            raise _ProjectionGenerationFault(
                generation=persisted_generation,
                error=error,
                consolidation_case_id=consolidation_case_id,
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
        consolidation_fault_context: ConsolidationFaultContext | None,
    ) -> UUID | None:
        if self._reporter is None:
            return None
        try:
            if consolidation_fault_context is not None:
                return await self._reporter.report_consolidation_fault(
                    tenant_id=tenant_id,
                    run_id=consolidation_fault_context.run_id,
                )
            await self._reporter.report_engram_projection_failure(
                tenant_id=tenant_id,
                operation_id=operation_id,
            )
        except Exception:
            pass
        return None

    async def _report_curation_failure(
        self,
        *,
        tenant_id: str,
        operation_id: str,
        consolidation_fault_context: ConsolidationFaultContext | None,
    ) -> None:
        """Report direct Curator storage faults, leaving run-bound faults to Coordinator."""
        if self._reporter is None or consolidation_fault_context is not None:
            return
        try:
            await self._reporter.report_engram_curation_failure(
                tenant_id=tenant_id,
                operation_id=operation_id,
            )
        except Exception:
            pass


__all__ = (
    "ConsolidationFaultContext",
    "CuratedEngramCommitter",
    "CuratedEngramOutcome",
    "EngramPolicySettings",
)
