"""Router-local FaultSpool replay contracts with typed public fakes."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.core import exceptions as core_exceptions
from contextunity.core import udb

from contextunity.router.core.config.fault_spool import FaultSpoolConfig
from contextunity.router.core.config.main import RouterConfig, reset_core_config, set_core_config
from contextunity.router.core.config.models import MemoryConfig, UdbProducerSettings
from contextunity.router.cortex import fault_spool as fault_spool_module
from contextunity.router.cortex import fault_spool_store as fault_spool_store_module

Failure = Literal["backend", "rejected", "security", "timeout"]


class ReplayClient:
    def __init__(self, *, failure: Failure | None = None) -> None:
        self.failure = failure
        self.occurrences: list[udb.FaultOccurrence] = []
        self.recoveries: list[udb.RecoveryEvidence] = []

    async def report_fault_occurrence(self, occurrence: udb.FaultOccurrence) -> udb.DebugCase:
        await self._raise_selected_failure()
        self.occurrences.append(occurrence)
        return debug_case(occurrence, revision=1)

    async def report_recovery_evidence(self, evidence: udb.RecoveryEvidence) -> udb.DebugCase:
        await self._raise_selected_failure()
        self.recoveries.append(evidence)
        return debug_case(
            occurrence(), revision=evidence.expected_case_revision + 1, case_id=evidence.case_id
        )

    async def _raise_selected_failure(self) -> None:
        match self.failure:
            case "backend":
                raise ConnectionError("backend unavailable")
            case "rejected":
                raise ValueError("payload rejected")
            case "security":
                raise core_exceptions.SecurityError("tenant capability denied")
            case "timeout":
                await asyncio.Event().wait()
            case None:
                return
            case _:
                raise AssertionError("unsupported replay failure")


def occurrence() -> udb.FaultOccurrence:
    key = udb.UdbComparisonKey(
        tenant_id="acme",
        operation_kind="brain_search",
        subject_ref="brain:search",
        capability_class="brain:search",
    )
    occurrence_id = uuid4()
    return udb.FaultOccurrence(
        occurrence_id=occurrence_id,
        tenant_id="acme",
        producer_id="router:brain-search",
        idempotency_key=str(occurrence_id),
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint="a" * 64,
        fault_class="upstream_fault",
        operation_kind="brain_search",
        fault_code="brain.search.unavailable",
        comparison_key=key,
    )


def debug_case(
    item: udb.FaultOccurrence, *, revision: int, case_id: UUID | None = None
) -> udb.DebugCase:
    return udb.DebugCase(
        case_id=case_id or item.occurrence_id,
        tenant_id=item.tenant_id,
        fingerprint_version=item.fingerprint_version,
        fingerprint=item.fingerprint,
        fault_class=item.fault_class,
        operation_kind=item.operation_kind,
        policy_version=item.policy_version,
        comparison_key=item.comparison_key,
        state="open",
        fault_count=1,
        success_count=0,
        q_error=2 / 3,
        case_revision=revision,
        first_occurred_at=item.occurred_at,
        last_occurred_at=item.occurred_at,
    )


def spool_at(root: Path) -> fault_spool_store_module.FaultSpool:
    return fault_spool_store_module.FaultSpool(
        FaultSpoolConfig(
            root=root / "fault-spool",
            retry_backoff_seconds=0,
            writer_lease_seconds=2,
        )
    )


def client_factory(failure: Failure | None):
    def create(tenant_id: str) -> ReplayClient | None:
        del tenant_id
        return None if failure is None else ReplayClient(failure=failure)

    return create


@pytest.mark.asyncio
async def test_replay_uses_resolved_config_and_default_factory_for_one_delivery(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = RouterConfig(
        memory=MemoryConfig(
            udb=UdbProducerSettings(
                fault_spool=FaultSpoolConfig(
                    root=tmp_path / "configured-spool",
                    replay_batch_size=2,
                    retry_backoff_seconds=0,
                    writer_lease_seconds=2,
                )
            )
        )
    )
    client = ReplayClient()
    resolved_tenants: list[str] = []

    def client_for_tenant(tenant_id: str) -> ReplayClient:
        resolved_tenants.append(tenant_id)
        return client

    set_core_config(config)
    monkeypatch.setattr(fault_spool_module, "get_router_udb_client_for_tenant", client_for_tenant)
    try:
        spool = fault_spool_module.get_router_fault_spool()
        item = occurrence()
        occurrence_record = spool.append(
            fault_spool_store_module.FaultSpoolOccurrenceDelivery(occurrence=item)
        )
        recovery = udb.RecoveryEvidence(
            recovery_id=uuid4(),
            case_id=item.occurrence_id,
            policy_version="contextunity.error-evidence/v1",
            comparison_key=item.comparison_key,
            expected_case_revision=1,
            exposure_id="recovery:1",
            kind="comparable_success",
            verified_at=datetime.now(UTC),
        )
        recovery_record = spool.append(
            fault_spool_store_module.FaultSpoolRecoveryDelivery(
                tenant_id="acme", producer_id="router:brain-search", evidence=recovery
            )
        )
        lease_calls = 0
        acquire_replay_lease = spool.acquire_replay_lease

        def renew_lease(holder_id: str) -> bool:
            nonlocal lease_calls
            lease_calls += 1
            return acquire_replay_lease(holder_id)

        monkeypatch.setattr(spool, "acquire_replay_lease", renew_lease)

        result = await fault_spool_module.replay_router_fault_spool()

        assert config.memory.udb.fault_spool.delivery_timeout_seconds == 1
        assert result.lease_acquired is True
        assert result.claimed_count == 2
        assert lease_calls == result.claimed_count
        assert [outcome.record_id for outcome in result.outcomes] == [
            occurrence_record.record_id,
            recovery_record.record_id,
        ]
        assert [outcome.state for outcome in result.outcomes] == ["replayed", "replayed"]
        assert result.status.replayed_count == 2
        assert result.status.pending_count == 0
        assert resolved_tenants == ["acme", "acme"]
        assert client.occurrences == [item]
        assert client.recoveries == [recovery]
    finally:
        reset_core_config()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("client_for_tenant", "expected_error"),
    [
        (client_factory(None), "udb.authorization_denied"),
        (client_factory("security"), "udb.authorization_denied"),
    ],
    ids=["unconfigured-tenant", "sdk-security-denial"],
)
async def test_replay_poison_denials(
    tmp_path: Path,
    client_for_tenant: fault_spool_module.RouterUdbReplayClientFactory,
    expected_error: str,
) -> None:
    spool = spool_at(tmp_path)
    spool.append(fault_spool_store_module.FaultSpoolOccurrenceDelivery(occurrence=occurrence()))

    result = await fault_spool_module.replay_router_fault_spool(
        spool=spool,
        holder_id="router-a",
        client_for_tenant=client_for_tenant,
    )

    assert result.claimed_count == 1
    assert result.outcomes[0].state == "poison"
    assert result.outcomes[0].last_error_code == expected_error
    assert result.status.poison_count == 1


@pytest.mark.asyncio
async def test_replay_leaves_transient_backend_failure_pending(tmp_path: Path) -> None:
    spool = spool_at(tmp_path)
    spool.append(fault_spool_store_module.FaultSpoolOccurrenceDelivery(occurrence=occurrence()))

    result = await fault_spool_module.replay_router_fault_spool(
        spool=spool,
        holder_id="router-a",
        client_for_tenant=client_factory("backend"),
    )

    assert result.outcomes[0].state == "pending"
    assert result.outcomes[0].last_error_code == "udb.delivery_failed"
    assert result.status.pending_count == 1


@pytest.mark.asyncio
async def test_replay_marks_timed_out_delivery_pending(tmp_path: Path) -> None:
    spool = spool_at(tmp_path)
    spool.append(fault_spool_store_module.FaultSpoolOccurrenceDelivery(occurrence=occurrence()))

    result = await asyncio.wait_for(
        fault_spool_module.replay_router_fault_spool(
            spool=spool,
            holder_id="router-a",
            client_for_tenant=client_factory("timeout"),
            delivery_timeout_seconds=1,
        ),
        timeout=10,
    )

    assert result.outcomes[0].state == "pending"
    assert result.outcomes[0].last_error_code == "udb.delivery_timeout"


@pytest.mark.asyncio
async def test_replay_marks_rejected_delivery_poison(tmp_path: Path) -> None:
    spool = spool_at(tmp_path)
    spool.append(fault_spool_store_module.FaultSpoolOccurrenceDelivery(occurrence=occurrence()))

    result = await fault_spool_module.replay_router_fault_spool(
        spool=spool,
        holder_id="router-a",
        client_for_tenant=client_factory("rejected"),
    )

    assert result.outcomes[0].state == "poison"
    assert result.outcomes[0].last_error_code == "udb.rejected"


@pytest.mark.asyncio
async def test_replay_returns_contention_and_empty_statuses(tmp_path: Path) -> None:
    contested = spool_at(tmp_path / "contested")
    contested.append(fault_spool_store_module.FaultSpoolOccurrenceDelivery(occurrence=occurrence()))
    assert contested.acquire_replay_lease("router-holder") is True

    denied = await fault_spool_module.replay_router_fault_spool(
        spool=contested,
        holder_id="other-holder",
        client_for_tenant=client_factory("backend"),
    )
    empty = await fault_spool_module.replay_router_fault_spool(
        spool=spool_at(tmp_path / "empty"),
        holder_id="router-a",
        client_for_tenant=client_factory("backend"),
    )

    assert denied.lease_acquired is False
    assert denied.claimed_count == 0
    assert denied.outcomes == ()
    assert denied.status.pending_count == 1
    assert empty.lease_acquired is True
    assert empty.claimed_count == 0
    assert empty.outcomes == ()
    assert empty.status.pending_count == 0
    assert empty.status.replayed_count == 0
    assert empty.status.poison_count == 0
    assert empty.status.discarded_by_policy_count == 0
    assert empty.status.oldest_pending_age_seconds is None
    assert empty.status.capacity_state == "drained"
    assert empty.status.last_error_code is None


pytestmark = pytest.mark.ordinary
