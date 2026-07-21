"""Router-local FaultSpool runtime tests: no Worker or cross-service ownership."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.udb import DebugCase, FaultOccurrence, RecoveryEvidence, UdbComparisonKey

from contextunity.router.core.config.fault_spool import FaultSpoolConfig
from contextunity.router.cortex.fault_spool import replay_router_fault_spool
from contextunity.router.cortex.fault_spool_store import (
    FaultSpool,
    FaultSpoolOccurrenceDelivery,
    FaultSpoolRecoveryDelivery,
)


class _Client:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.occurrences: list[FaultOccurrence] = []
        self.recoveries: list[RecoveryEvidence] = []

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        if self.fail:
            raise ConnectionError("brain unavailable")
        self.occurrences.append(occurrence)
        return _case(occurrence, revision=1)

    async def report_recovery_evidence(self, evidence: RecoveryEvidence) -> DebugCase:
        if self.fail:
            raise ConnectionError("brain unavailable")
        self.recoveries.append(evidence)
        occurrence = _occurrence()
        return _case(
            occurrence, revision=evidence.expected_case_revision + 1, case_id=evidence.case_id
        )


class _HangingClient:
    """A UDB SDK client that never produces the acknowledgement required by replay."""

    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")

    async def report_recovery_evidence(self, evidence: RecoveryEvidence) -> DebugCase:
        await asyncio.Event().wait()
        raise AssertionError("unreachable")


class _SecurityDeniedClient:
    async def report_fault_occurrence(self, occurrence: FaultOccurrence) -> DebugCase:
        raise SecurityError("tenant capability denied")

    async def report_recovery_evidence(self, evidence: RecoveryEvidence) -> DebugCase:
        raise SecurityError("tenant capability denied")


def _occurrence() -> FaultOccurrence:
    key = UdbComparisonKey(
        tenant_id="acme",
        operation_kind="brain_search",
        subject_ref="brain:search",
        capability_class="brain:search",
    )
    occurrence_id = uuid4()
    return FaultOccurrence(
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


def _case(occurrence: FaultOccurrence, *, revision: int, case_id=None) -> DebugCase:
    return DebugCase(
        case_id=case_id or occurrence.occurrence_id,
        tenant_id=occurrence.tenant_id,
        fingerprint_version=occurrence.fingerprint_version,
        fingerprint=occurrence.fingerprint,
        fault_class=occurrence.fault_class,
        operation_kind=occurrence.operation_kind,
        policy_version=occurrence.policy_version,
        comparison_key=occurrence.comparison_key,
        state="open",
        fault_count=1,
        success_count=0,
        q_error=2 / 3,
        case_revision=revision,
        first_occurred_at=occurrence.occurred_at,
        last_occurred_at=occurrence.occurred_at,
    )


@pytest.mark.asyncio
async def test_router_owner_replays_closed_occurrence_and_recovery_without_worker(
    tmp_path: Path,
) -> None:
    spool = FaultSpool(FaultSpoolConfig(root=tmp_path / "fault-spool", retry_backoff_seconds=0))
    occurrence = _occurrence()
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=occurrence))
    recovery = RecoveryEvidence(
        recovery_id=uuid4(),
        case_id=occurrence.occurrence_id,
        policy_version="contextunity.error-evidence/v1",
        comparison_key=occurrence.comparison_key,
        expected_case_revision=1,
        exposure_id="recovery:1",
        kind="comparable_success",
        verified_at=datetime.now(UTC),
    )
    spool.append(
        FaultSpoolRecoveryDelivery(
            tenant_id="acme", producer_id="router:brain-search", evidence=recovery
        )
    )
    client = _Client()

    result = await replay_router_fault_spool(
        spool=spool,
        holder_id="router-a",
        client_for_tenant=lambda tenant_id: client if tenant_id == "acme" else None,
    )

    assert result.lease_acquired is True
    assert result.claimed_count == 2
    assert [outcome.state for outcome in result.outcomes] == ["replayed", "replayed"]
    assert client.occurrences == [occurrence]
    assert client.recoveries == [recovery]


@pytest.mark.asyncio
async def test_router_owner_renews_the_root_lease_before_each_single_record_claim(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spool = FaultSpool(FaultSpoolConfig(root=tmp_path / "fault-spool", retry_backoff_seconds=0))
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=_occurrence()))
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=_occurrence()))
    claim_limits: list[int] = []
    lease_calls = 0
    original_claim_batch = spool.claim_batch
    original_acquire_replay_lease = spool.acquire_replay_lease

    def claim_batch(
        holder_id: str,
        *,
        limit: int,
        exclude_record_ids: set[object],
    ) -> list:
        claim_limits.append(limit)
        return original_claim_batch(holder_id, limit=limit, exclude_record_ids=exclude_record_ids)

    def acquire_replay_lease(holder_id: str) -> bool:
        nonlocal lease_calls
        lease_calls += 1
        return original_acquire_replay_lease(holder_id)

    monkeypatch.setattr(spool, "claim_batch", claim_batch)
    monkeypatch.setattr(spool, "acquire_replay_lease", acquire_replay_lease)

    result = await replay_router_fault_spool(
        spool=spool,
        holder_id="router-a",
        client_for_tenant=lambda tenant_id: _Client() if tenant_id == "acme" else None,
    )

    assert result.claimed_count == 2
    assert claim_limits == [1, 1, 1]
    assert lease_calls == len(claim_limits)


@pytest.mark.asyncio
async def test_router_owner_does_not_send_unconfigured_tenant_to_brain(tmp_path: Path) -> None:
    spool = FaultSpool(FaultSpoolConfig(root=tmp_path / "fault-spool", retry_backoff_seconds=0))
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=_occurrence()))
    client = _Client()

    result = await replay_router_fault_spool(
        spool=spool,
        holder_id="router-a",
        client_for_tenant=lambda _tenant_id: None,
    )

    assert result.claimed_count == 1
    assert result.outcomes[0].state == "poison"
    assert result.outcomes[0].last_error_code == "udb.authorization_denied"
    assert client.occurrences == []


@pytest.mark.asyncio
async def test_router_owner_keeps_backend_outage_pending(tmp_path: Path) -> None:
    spool = FaultSpool(FaultSpoolConfig(root=tmp_path / "fault-spool", retry_backoff_seconds=0))
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=_occurrence()))

    result = await replay_router_fault_spool(
        spool=spool,
        holder_id="router-a",
        client_for_tenant=lambda _tenant_id: _Client(fail=True),
    )

    assert result.outcomes[0].state == "pending"
    assert result.outcomes[0].last_error_code == "udb.delivery_failed"
    assert result.claimed_count == 1


@pytest.mark.asyncio
async def test_router_owner_poison_records_on_sdk_security_denial(tmp_path: Path) -> None:
    spool = FaultSpool(FaultSpoolConfig(root=tmp_path / "fault-spool", retry_backoff_seconds=0))
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=_occurrence()))

    result = await replay_router_fault_spool(
        spool=spool,
        holder_id="router-a",
        client_for_tenant=lambda _tenant_id: _SecurityDeniedClient(),
    )

    assert result.claimed_count == 1
    assert result.outcomes[0].state == "poison"
    assert result.outcomes[0].last_error_code == "udb.authorization_denied"


@pytest.mark.asyncio
async def test_router_owner_bounds_each_udb_delivery_by_resolved_c0_timeout(tmp_path: Path) -> None:
    """An unavailable SDK call returns the claimed row to pending within its C0 bound."""
    spool = FaultSpool(FaultSpoolConfig(root=tmp_path / "fault-spool", retry_backoff_seconds=0))
    spool.append(FaultSpoolOccurrenceDelivery(occurrence=_occurrence()))

    result = await asyncio.wait_for(
        replay_router_fault_spool(
            spool=spool,
            holder_id="router-a",
            client_for_tenant=lambda tenant_id: _HangingClient() if tenant_id == "acme" else None,
            delivery_timeout_seconds=1,
        ),
        timeout=2,
    )

    assert result.outcomes[0].state == "pending"
    assert result.outcomes[0].last_error_code == "udb.delivery_timeout"
