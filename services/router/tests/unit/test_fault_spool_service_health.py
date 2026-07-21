"""CU-455 Router typed FaultSpool degradation adapter."""

import asyncio
from types import SimpleNamespace

import pytest
from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolBatchResult,
    FaultSpoolStatus,
)
from contextunity.core.service_health import ServiceDegradationCode

from contextunity.router import service_health as service_health_module
from contextunity.router.cortex import fault_spool as fault_spool_module
from contextunity.router.service_health import fault_spool_degradation_transitions


def test_fault_spool_degradation_mapping_is_closed_and_tenant_free() -> None:
    transitions = fault_spool_degradation_transitions(
        FaultSpoolStatus(
            pending_count=3,
            replayed_count=1,
            poison_count=1,
            discarded_by_policy_count=0,
            oldest_pending_age_seconds=12,
            capacity_state="near_limit",
        )
    )
    states = {transition.code: transition.state for transition in transitions}
    assert states == {
        ServiceDegradationCode.ROUTER_FAULT_SPOOL_BACKLOG: "active",
        ServiceDegradationCode.ROUTER_FAULT_SPOOL_NEAR_LIMIT: "active",
        ServiceDegradationCode.ROUTER_FAULT_SPOOL_FULL: "recovered",
        ServiceDegradationCode.ROUTER_FAULT_SPOOL_POISON_PRESENT: "active",
    }
    assert all("error" not in transition.model_dump() for transition in transitions)


@pytest.mark.asyncio
async def test_router_replay_loop_publishes_status_without_operator_query(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    status = FaultSpoolStatus(
        pending_count=1,
        replayed_count=0,
        poison_count=0,
        discarded_by_policy_count=0,
        oldest_pending_age_seconds=1,
        capacity_state="available",
    )
    batch = FaultSpoolBatchResult(
        lease_acquired=True,
        claimed_count=0,
        outcomes=(),
        status=status,
    )
    stop = asyncio.Event()
    published: list[FaultSpoolStatus] = []

    async def _replay() -> FaultSpoolBatchResult:
        return batch

    async def _publish(sample: FaultSpoolStatus) -> bool:
        published.append(sample)
        stop.set()
        return True

    config = SimpleNamespace(
        memory=SimpleNamespace(
            udb=SimpleNamespace(
                fault_spool_enabled=True,
                fault_spool=SimpleNamespace(replay_poll_seconds=1),
            )
        )
    )
    monkeypatch.setattr(fault_spool_module, "replay_router_fault_spool", _replay)
    monkeypatch.setattr(service_health_module, "publish_fault_spool_status", _publish)
    monkeypatch.setattr(
        "contextunity.router.core.config.main.get_core_config",
        lambda: config,
    )

    await fault_spool_module.run_router_fault_spool_loop(stop)
    assert published == [status]
