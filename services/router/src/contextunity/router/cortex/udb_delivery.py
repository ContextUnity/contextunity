"""Router-local durable delivery fallback for UDB evidence."""

from __future__ import annotations

from uuid import UUID

from contextunity.core import get_contextunit_logger
from contextunity.core.udb import DebugCase, FaultOccurrence, RecoveryEvidence

from contextunity.router.core.config.main import get_core_config
from contextunity.router.cortex.fault_spool import append_router_fault_spool_delivery
from contextunity.router.cortex.fault_spool_store import (
    FaultSpoolOccurrenceDelivery,
    FaultSpoolRecoveryDelivery,
)
from contextunity.router.cortex.udb_client import UdbBrainClient, UdbFaultOccurrenceReporter
from contextunity.router.modules.observability.run_evidence import FaultRef

logger = get_contextunit_logger(__name__)


async def report_or_spool_occurrence_delivery(
    client: UdbFaultOccurrenceReporter | None,
    occurrence: FaultOccurrence,
) -> tuple[DebugCase | None, bool]:
    """Return the direct case and whether UDB now has a durable occurrence reference."""
    if client is not None:
        try:
            return await client.report_fault_occurrence(occurrence), True
        except Exception:  # graceful-degrade: fall back to durable local FaultSpool.
            pass
    if get_core_config().memory.udb.fault_spool_enabled:
        try:
            await append_router_fault_spool_delivery(
                FaultSpoolOccurrenceDelivery(occurrence=occurrence)
            )
            return None, True
        except Exception:  # graceful-degrade: preserve the original operation failure.
            logger.warning("Router FaultSpool could not preserve UDB occurrence delivery")
    return None, False


def fault_ref_from_delivery(
    *,
    occurrence_id: UUID,
    case: DebugCase | None,
    durable: bool,
    secured_attempt_id: UUID | None,
) -> FaultRef | None:
    """Create a reference only after UDB or the local spool accepted delivery."""
    if not durable:
        return None
    return FaultRef(
        ref_id=occurrence_id,
        case_ref_id=case.case_id if case is not None else None,
        attempt_id=secured_attempt_id,
    )


async def report_recovery_or_spool(
    client: UdbBrainClient,
    occurrence: FaultOccurrence,
    evidence: RecoveryEvidence,
) -> None:
    """Preserve a successful retry when its observation delivery is unavailable."""
    try:
        await client.report_recovery_evidence(evidence)
    except Exception:
        if get_core_config().memory.udb.fault_spool_enabled:
            try:
                await append_router_fault_spool_delivery(
                    FaultSpoolRecoveryDelivery(
                        tenant_id=occurrence.tenant_id,
                        producer_id=occurrence.producer_id,
                        evidence=evidence,
                    )
                )
            except Exception:  # graceful-degrade: preserve successful user-visible recovery.
                logger.warning("Router FaultSpool could not preserve UDB recovery delivery")
