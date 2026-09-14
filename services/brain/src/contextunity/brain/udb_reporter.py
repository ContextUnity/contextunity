"""Brain-local, non-recursive UDB reporting for proven negative paths."""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from json import dumps as canonical_dumps
from typing import Literal
from uuid import NAMESPACE_URL, UUID, uuid5

from contextunity.core import get_contextunit_logger
from contextunity.core.cell_edges import CellEdgeFaultCode
from contextunity.core.udb import DebugCase, FaultOccurrence, UdbComparisonKey, udb_fingerprint

from contextunity.brain.core.exceptions import UdbFeatureDisabledError
from contextunity.brain.udb_application import UdbApplication

logger = get_contextunit_logger(__name__)

EngramCurationFaultCode = Literal[
    "brain.engram.curation.storage_failure",
    "brain.engram.projection.generation_failure",
]
ConsolidationFaultCode = Literal["brain.consolidation.projection_failure"]
ConsolidationFaultClass = Literal["infra_fault"]


class BrainUdbReporter:
    """Direct Brain-local reporter with sanitized, non-recursive failure handling."""

    def __init__(self, *, application: UdbApplication) -> None:
        self._application = application

    async def report_cell_edge_rejection(
        self,
        *,
        tenant_id: str,
        command_id: str,
        fault_code: CellEdgeFaultCode,
    ) -> None:
        """Record one public CellEdge rejection without endpoints or evidence payload."""
        identity = uuid5(
            NAMESPACE_URL,
            canonical_dumps(
                {
                    "command_id": command_id,
                    "fault_code": fault_code.value,
                    "operation_kind": "cell_edge_mutation",
                    "tenant_id": tenant_id,
                },
                sort_keys=True,
                separators=(",", ":"),
            ),
        )
        subject_ref = f"cell-edge-command:{sha256(command_id.encode('utf-8')).hexdigest()}"
        comparison_key = UdbComparisonKey(
            tenant_id=tenant_id,
            operation_kind="cell_edge_mutation",
            subject_ref=subject_ref,
            capability_class="brain:cell-edge",
        )
        occurrence = FaultOccurrence(
            occurrence_id=identity,
            tenant_id=tenant_id,
            producer_id="brain:cell-edge",
            idempotency_key=str(identity),
            fingerprint_version="contextunity.udb-fingerprint/v1",
            fingerprint=udb_fingerprint(
                fault_code=fault_code.value,
                comparison_key=comparison_key,
            ),
            fault_class=(
                "reference_fault"
                if fault_code is CellEdgeFaultCode.INVALID_EVIDENCE_REF
                else "infra_fault"
                if fault_code is CellEdgeFaultCode.BACKEND_UNAVAILABLE
                else "policy_fault"
            ),
            operation_kind="cell_edge_mutation",
            fault_code=fault_code.value,
            comparison_key=comparison_key,
            occurred_at=datetime.now(UTC),
        )
        await self._report(occurrence)

    async def report_embedding_provider_failure(
        self,
        *,
        tenant_id: str,
        job_id: str,
        lease_id: str,
    ) -> None:
        """Record one failed embedding provider attempt without embedding content."""
        identity = uuid5(
            NAMESPACE_URL,
            canonical_dumps(
                {
                    "job_id": job_id,
                    "lease_id": lease_id,
                    "operation_kind": "embedding_enrichment",
                    "tenant_id": tenant_id,
                },
                sort_keys=True,
                separators=(",", ":"),
            ),
        )
        subject_ref = f"embedding-job:{sha256(job_id.encode('utf-8')).hexdigest()}"
        comparison_key = UdbComparisonKey(
            tenant_id=tenant_id,
            operation_kind="embedding_enrichment",
            subject_ref=subject_ref,
            capability_class="brain:embed",
        )
        occurrence = FaultOccurrence(
            occurrence_id=identity,
            tenant_id=tenant_id,
            producer_id="brain:embedding-enrichment",
            idempotency_key=str(identity),
            fingerprint_version="contextunity.udb-fingerprint/v1",
            fingerprint=udb_fingerprint(
                fault_code="brain.embedding.provider_failure",
                comparison_key=comparison_key,
            ),
            fault_class="upstream_fault",
            operation_kind="embedding_enrichment",
            fault_code="brain.embedding.provider_failure",
            comparison_key=comparison_key,
            occurred_at=datetime.now(UTC),
        )
        await self._report(occurrence)

    async def report_consolidation_fault(self, *, tenant_id: str, run_id: UUID) -> UUID | None:
        """Record one run-bound projection fault without Worker content or reason text."""
        fault_code: ConsolidationFaultCode = "brain.consolidation.projection_failure"
        fault_class: ConsolidationFaultClass = "infra_fault"
        try:
            identity = uuid5(
                NAMESPACE_URL,
                canonical_dumps(
                    {
                        "fault_class": fault_class,
                        "fault_code": fault_code,
                        "run_id": str(run_id),
                        "tenant_id": tenant_id,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            )
            comparison_key = UdbComparisonKey(
                tenant_id=tenant_id,
                operation_kind="memory_synthesis",
                subject_ref=f"consolidation-run:{sha256(str(run_id).encode('utf-8')).hexdigest()}",
                capability_class="brain:consolidation",
            )
            occurrence = FaultOccurrence(
                occurrence_id=identity,
                tenant_id=tenant_id,
                producer_id="brain:consolidation",
                idempotency_key=str(identity),
                fingerprint_version="contextunity.udb-fingerprint/v1",
                fingerprint=udb_fingerprint(fault_code=fault_code, comparison_key=comparison_key),
                fault_class=fault_class,
                operation_kind="memory_synthesis",
                fault_code=fault_code,
                comparison_key=comparison_key,
                occurred_at=datetime.now(UTC),
            )
            reported = await self._report(occurrence)
            return None if reported is None else reported.case_id
        except Exception:
            logger.warning(
                "Brain UDB local occurrence construction failed: producer=%s fault_code=%s",
                "brain:consolidation",
                fault_code,
            )
            return None

    async def report_engram_curation_failure(
        self,
        *,
        tenant_id: str,
        operation_id: str,
    ) -> None:
        """Record one actionable Curator storage failure by hashed operation reference."""
        fault_code: EngramCurationFaultCode = "brain.engram.curation.storage_failure"
        try:
            identity = uuid5(
                NAMESPACE_URL,
                canonical_dumps(
                    {
                        "operation_id": operation_id,
                        "operation_kind": "memory_synthesis",
                        "tenant_id": tenant_id,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            )
            comparison_key = UdbComparisonKey(
                tenant_id=tenant_id,
                operation_kind="memory_synthesis",
                subject_ref=(
                    f"engram-curation-operation:{sha256(operation_id.encode('utf-8')).hexdigest()}"
                ),
                capability_class="brain:engram-curation",
            )
            occurrence = FaultOccurrence(
                occurrence_id=identity,
                tenant_id=tenant_id,
                producer_id="brain:engram-curator",
                idempotency_key=str(identity),
                fingerprint_version="contextunity.udb-fingerprint/v1",
                fingerprint=udb_fingerprint(
                    fault_code=fault_code,
                    comparison_key=comparison_key,
                ),
                fault_class="infra_fault",
                operation_kind="memory_synthesis",
                fault_code=fault_code,
                comparison_key=comparison_key,
                occurred_at=datetime.now(UTC),
            )
            await self._report(occurrence)
        except Exception:
            logger.warning(
                "Brain UDB local occurrence construction failed: producer=%s fault_code=%s",
                "brain:engram-curator",
                fault_code,
            )

    async def report_engram_projection_failure(
        self,
        *,
        tenant_id: str,
        operation_id: str,
    ) -> None:
        """Record an actionable post-commit projection fault without source content."""
        fault_code: EngramCurationFaultCode = "brain.engram.projection.generation_failure"
        try:
            identity = uuid5(
                NAMESPACE_URL,
                canonical_dumps(
                    {
                        "operation_id": operation_id,
                        "operation_kind": "memory_synthesis",
                        "tenant_id": tenant_id,
                    },
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            )
            comparison_key = UdbComparisonKey(
                tenant_id=tenant_id,
                operation_kind="memory_synthesis",
                subject_ref=(
                    f"engram-projection-operation:{sha256(operation_id.encode('utf-8')).hexdigest()}"
                ),
                capability_class="brain:engram-view",
            )
            occurrence = FaultOccurrence(
                occurrence_id=identity,
                tenant_id=tenant_id,
                producer_id="brain:engram-view-generator",
                idempotency_key=str(identity),
                fingerprint_version="contextunity.udb-fingerprint/v1",
                fingerprint=udb_fingerprint(
                    fault_code=fault_code,
                    comparison_key=comparison_key,
                ),
                fault_class="infra_fault",
                operation_kind="memory_synthesis",
                fault_code=fault_code,
                comparison_key=comparison_key,
                occurred_at=datetime.now(UTC),
            )
            await self._report(occurrence)
        except Exception:
            logger.warning(
                "Brain UDB local occurrence construction failed: producer=%s fault_code=%s",
                "brain:engram-view-generator",
                fault_code,
            )

    async def _report(self, occurrence: FaultOccurrence) -> DebugCase | None:
        """Deliver a fully sanitized occurrence without recursive fault handling."""
        try:
            return await self._application.report_fault_occurrence(occurrence)
        except UdbFeatureDisabledError:
            return None
        except Exception:
            # UDB is the failed backend; do not feed this failure back into it.
            logger.warning(
                "Brain UDB local delivery failed: producer=%s fault_code=%s",
                occurrence.producer_id,
                occurrence.fault_code,
            )
            return None


__all__ = ["BrainUdbReporter"]
