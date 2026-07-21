"""Router-owned replay runner for the service-local typed UDB fault spool."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import SecurityError
from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolAcknowledgement,
    FaultSpoolBatchResult,
    FaultSpoolRecordOutcome,
    FaultSpoolStatus,
)
from contextunity.core.udb import DebugCase, FaultOccurrence, RecoveryEvidence

from contextunity.router.cortex.fault_spool_store import (
    FaultSpool,
    FaultSpoolClaim,
    FaultSpoolDelivery,
    FaultSpoolLegacyImportResult,
    FaultSpoolOccurrenceDelivery,
    FaultSpoolRecord,
    FaultSpoolRecoveryDelivery,
)

logger = get_contextunit_logger(__name__)


class RouterUdbReplayClient(Protocol):
    """The only typed Brain SDK operations a Router spool replay may invoke."""

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase: ...

    async def report_recovery_evidence(self, evidence: RecoveryEvidence) -> DebugCase: ...


class RouterUdbReplayClientFactory(Protocol):
    """Creates a tenant-attenuated Router service client for one claimed row."""

    def __call__(self, tenant_id: str) -> RouterUdbReplayClient | None: ...


_router_fault_spool: FaultSpool | None = None


def get_router_fault_spool() -> FaultSpool:
    """Resolve the one Router-instance spool from operator-only C0 config."""
    global _router_fault_spool
    if _router_fault_spool is None:
        from contextunity.router.core.config.main import get_core_config

        _router_fault_spool = FaultSpool(get_core_config().memory.udb.fault_spool)
    return _router_fault_spool


def reset_router_fault_spool() -> None:
    """Drop the config-derived local spool cache between config lifecycles/tests."""
    global _router_fault_spool
    _router_fault_spool = None


async def append_router_fault_spool_delivery(delivery: FaultSpoolDelivery) -> None:
    """Preserve a direct-UDB delivery failure in Router's own local spool only."""
    await asyncio.to_thread(get_router_fault_spool().append, delivery)


async def import_router_legacy_fault_spool() -> FaultSpoolLegacyImportResult | None:
    """Perform the explicit, bounded C0 legacy import before normal replay starts."""
    from contextunity.router.core.config.main import get_core_config

    source = get_core_config().memory.udb.fault_spool_legacy_import_path
    if source is None:
        return None
    return await asyncio.to_thread(get_router_fault_spool().import_legacy_router_udb_jsonl, source)


async def replay_router_fault_spool(
    *,
    spool: FaultSpool | None = None,
    holder_id: str | None = None,
    client_for_tenant: RouterUdbReplayClientFactory | None = None,
    delivery_timeout_seconds: int | None = None,
) -> FaultSpoolBatchResult:
    """Run one bounded Router-local replay batch without cross-service access.

    The factory must return a client scoped to the claimed row's already
    validated tenant. ``None`` is a fail-closed authorization denial, not an
    instruction to use an ambient request token.
    """
    resolved_spool = spool or get_router_fault_spool()
    resolved_holder = holder_id or _runtime_holder_id()
    resolved_factory = client_for_tenant or _router_service_client_for_tenant
    from contextunity.router.core.config.main import get_core_config

    config = get_core_config().memory.udb.fault_spool
    limit = config.replay_batch_size
    resolved_timeout = (
        delivery_timeout_seconds
        if delivery_timeout_seconds is not None
        else config.delivery_timeout_seconds
    )
    outcomes: list[FaultSpoolRecordOutcome] = []
    processed_record_ids: set[UUID] = set()
    lease_acquired = False
    for _ in range(limit):
        # A record's claim deadline is derived from the root lease. Renew before
        # every claim rather than allowing a serial replay batch to consume one
        # shared deadline.
        if not await asyncio.to_thread(resolved_spool.acquire_replay_lease, resolved_holder):
            break
        lease_acquired = True
        claims = await asyncio.to_thread(
            resolved_spool.claim_batch,
            resolved_holder,
            limit=1,
            exclude_record_ids=processed_record_ids,
        )
        if not claims:
            break
        claim = claims[0]
        processed_record_ids.add(claim.record.record_id)
        outcome = await _replay_claim(
            spool=resolved_spool,
            claim=claim,
            client_for_tenant=resolved_factory,
            delivery_timeout_seconds=resolved_timeout,
        )
        outcomes.append(outcome)
    return FaultSpoolBatchResult(
        lease_acquired=lease_acquired,
        claimed_count=len(outcomes),
        outcomes=tuple(outcomes),
        status=await asyncio.to_thread(resolved_spool.status),
    )


async def run_router_fault_spool_loop(stop_event: asyncio.Event) -> None:
    """Keep Router-owned local pending rows replaying while the service runs."""
    from contextunity.router.core.config.main import get_core_config

    config = get_core_config().memory.udb
    if not config.fault_spool_enabled:
        return
    while not stop_event.is_set():
        status: FaultSpoolStatus | None = None
        try:
            status = (await replay_router_fault_spool()).status
        except Exception:  # graceful-degrade: a future loop iteration retries durable rows.
            logger.warning("Router FaultSpool replay batch did not complete")
            try:
                status = await asyncio.to_thread(get_router_fault_spool().status)
            except Exception:
                logger.warning("Router FaultSpool status sample did not complete")
        if status is not None:
            from contextunity.router.service_health import publish_fault_spool_status

            try:
                _ = await publish_fault_spool_status(status)
            except Exception:
                logger.warning("Router FaultSpool degradation sample did not publish")
        try:
            await asyncio.wait_for(
                stop_event.wait(), timeout=config.fault_spool.replay_poll_seconds
            )
        except TimeoutError:
            continue


async def _replay_claim(
    *,
    spool: FaultSpool,
    claim: FaultSpoolClaim,
    client_for_tenant: RouterUdbReplayClientFactory,
    delivery_timeout_seconds: int,
) -> FaultSpoolRecordOutcome:
    client = client_for_tenant(claim.record.tenant_id)
    if client is None:
        poisoned = await asyncio.to_thread(
            spool.poison,
            claim,
            reason_code="udb.authorization_denied",
        )
        return _outcome(poisoned)
    try:
        case = await asyncio.wait_for(
            _deliver_claim(client, claim.record.delivery),
            timeout=delivery_timeout_seconds,
        )
    except SecurityError:
        poisoned = await asyncio.to_thread(
            spool.poison,
            claim,
            reason_code="udb.authorization_denied",
        )
        return _outcome(poisoned)
    except ValueError:
        poisoned = await asyncio.to_thread(
            spool.poison,
            claim,
            reason_code="udb.rejected",
        )
        return _outcome(poisoned)
    except TimeoutError:
        pending = await asyncio.to_thread(
            spool.fail_retriable,
            claim,
            error_code="udb.delivery_timeout",
        )
        return _outcome(pending)
    except Exception:  # graceful-degrade: the exact remote error is never persisted or logged.
        pending = await asyncio.to_thread(
            spool.fail_retriable,
            claim,
            error_code="udb.delivery_failed",
        )
        return _outcome(pending)
    acknowledged = await asyncio.to_thread(
        spool.acknowledge,
        claim,
        FaultSpoolAcknowledgement(
            case_id=case.case_id,
            case_revision=case.case_revision,
            acknowledged_at=datetime.now(UTC),
        ),
    )
    return _outcome(acknowledged)


async def _deliver_claim(
    client: RouterUdbReplayClient,
    delivery: FaultSpoolDelivery,
) -> DebugCase:
    match delivery:
        case FaultSpoolOccurrenceDelivery():
            return await client.report_fault_occurrence(delivery.occurrence)
        case FaultSpoolRecoveryDelivery():
            return await client.report_recovery_evidence(delivery.evidence)


def get_router_udb_client_for_tenant(tenant_id: str) -> RouterUdbReplayClient | None:
    """Construct a per-row service token only for an explicitly configured tenant."""
    from contextunity.core.sdk import BrainClient

    from contextunity.router.core.brain_token import get_brain_service_token
    from contextunity.router.core.config.main import get_core_config

    config = get_core_config()
    if tenant_id not in config.router.tenants:
        return None
    return BrainClient(
        host=config.brain_url,
        tenant_id=tenant_id,
        token=get_brain_service_token(allowed_tenants=(tenant_id,)),
    )


def _router_service_client_for_tenant(tenant_id: str) -> RouterUdbReplayClient | None:
    """Keep the replay's default factory private while sharing its attenuation logic."""
    return get_router_udb_client_for_tenant(tenant_id)


def _runtime_holder_id() -> str:
    from contextunity.router.core.config.main import get_core_config

    return f"router:{get_core_config().router.instance_name}"


def _outcome(record: FaultSpoolRecord) -> FaultSpoolRecordOutcome:
    return FaultSpoolRecordOutcome(
        record_id=record.record_id,
        state=record.state,
        last_error_code=record.last_error_code,
    )


__all__ = [
    "RouterUdbReplayClient",
    "RouterUdbReplayClientFactory",
    "append_router_fault_spool_delivery",
    "get_router_fault_spool",
    "get_router_udb_client_for_tenant",
    "import_router_legacy_fault_spool",
    "replay_router_fault_spool",
    "reset_router_fault_spool",
    "run_router_fault_spool_loop",
]
