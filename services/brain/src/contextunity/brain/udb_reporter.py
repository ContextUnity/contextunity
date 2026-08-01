"""Brain-local, non-recursive UDB reporting for proven negative paths."""

from __future__ import annotations

from datetime import UTC, datetime
from hashlib import sha256
from json import dumps as canonical_dumps
from uuid import NAMESPACE_URL, uuid5

from contextunity.core import get_contextunit_logger
from contextunity.core.cell_edges import CellEdgeFaultCode
from contextunity.core.udb import FaultOccurrence, UdbComparisonKey, udb_fingerprint

from contextunity.brain.core.exceptions import UdbFeatureDisabledError
from contextunity.brain.udb_application import UdbApplication

logger = get_contextunit_logger(__name__)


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

    async def _report(self, occurrence: FaultOccurrence) -> None:
        """Deliver a fully sanitized occurrence without recursive fault handling."""
        try:
            await self._application.report_fault_occurrence(occurrence)
        except UdbFeatureDisabledError:
            return
        except Exception:
            # UDB is the failed backend; do not feed this failure back into it.
            logger.warning(
                "Brain UDB local delivery failed: producer=%s fault_code=%s",
                occurrence.producer_id,
                occurrence.fault_code,
            )


__all__ = ["BrainUdbReporter"]
