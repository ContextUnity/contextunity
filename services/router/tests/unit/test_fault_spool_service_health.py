"""Router FaultSpool typed service-health publication contracts."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from contextlib import suppress
from pathlib import Path
from typing import Literal

import pytest
from contextunity.core.sdk.clients.router.fault_spool_models import FaultSpoolStatus
from contextunity.core.service_health import ServiceDegradationCode

from contextunity.router import service_health as service_health_module
from contextunity.router.core.config.fault_spool import FaultSpoolConfig
from contextunity.router.core.config.main import RouterConfig, reset_core_config, set_core_config
from contextunity.router.core.config.models import MemoryConfig, UdbProducerSettings
from contextunity.router.cortex import fault_spool as fault_spool_module
from contextunity.router.cortex.fault_spool import reset_router_fault_spool
from contextunity.router.service_health import (
    fault_spool_degradation_transitions,
    publish_fault_spool_status,
)

from .fault_spool_service_health_support import (
    PollAfterFirstEvent,
    RecordingPublisher,
    ReplaySequence,
    StatusProbe,
)


def _status(
    *,
    pending_count: int = 0,
    poison_count: int = 0,
    capacity_state: Literal["drained", "available", "near_limit", "full"] = "available",
) -> FaultSpoolStatus:
    return FaultSpoolStatus(
        pending_count=pending_count,
        replayed_count=0,
        poison_count=poison_count,
        discarded_by_policy_count=0,
        oldest_pending_age_seconds=None,
        capacity_state=capacity_state,
    )


@pytest.fixture(autouse=True)
def reset_router_config() -> Generator[None]:
    reset_core_config()
    reset_router_fault_spool()
    yield
    reset_router_fault_spool()
    reset_core_config()


def _configure_loop(*, enabled: bool, root: Path) -> None:
    set_core_config(
        RouterConfig(
            memory=MemoryConfig(
                udb=UdbProducerSettings(
                    enabled=enabled,
                    fault_spool_enabled=enabled,
                    fault_spool=FaultSpoolConfig(root=root, replay_poll_seconds=1),
                )
            )
        )
    )


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (_status(), ("recovered", "recovered", "recovered", "recovered")),
        (
            _status(pending_count=1, capacity_state="near_limit"),
            ("active", "active", "recovered", "recovered"),
        ),
        (
            _status(pending_count=1, capacity_state="full"),
            ("active", "recovered", "active", "recovered"),
        ),
        (_status(poison_count=1), ("recovered", "recovered", "recovered", "active")),
        (
            _status(pending_count=1, poison_count=1, capacity_state="full"),
            ("active", "recovered", "active", "active"),
        ),
    ],
    ids=["zero", "near", "full", "poison", "all"],
)
def test_fault_spool_degradation_mapping_has_four_tenant_free_transitions(
    status: FaultSpoolStatus, expected: tuple[str, str, str, str]
) -> None:
    transitions = fault_spool_degradation_transitions(status)

    assert [transition.code for transition in transitions] == [
        ServiceDegradationCode.ROUTER_FAULT_SPOOL_BACKLOG,
        ServiceDegradationCode.ROUTER_FAULT_SPOOL_NEAR_LIMIT,
        ServiceDegradationCode.ROUTER_FAULT_SPOOL_FULL,
        ServiceDegradationCode.ROUTER_FAULT_SPOOL_POISON_PRESENT,
    ]
    assert [transition.severity for transition in transitions] == [
        "warning",
        "warning",
        "critical",
        "critical",
    ]
    assert [transition.state for transition in transitions] == list(expected)
    assert all(transition.component == "fault_spool" for transition in transitions)
    assert all(
        set(transition.model_dump()) == {"component", "code", "severity", "state"}
        for transition in transitions
    )


@pytest.mark.asyncio
async def test_publish_fault_spool_status_fails_closed_without_runtime_publisher(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def no_publisher(service: str) -> None:
        assert service == "router"
        return None

    monkeypatch.setattr(
        service_health_module, "try_get_service_degradation_publisher", no_publisher
    )

    assert await publish_fault_spool_status(_status(pending_count=1)) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("result", [True, False], ids=["accepted", "rejected"])
async def test_publish_fault_spool_status_returns_reconciliation_result(
    monkeypatch: pytest.MonkeyPatch, result: bool
) -> None:
    publisher = RecordingPublisher(result=result)

    def publisher_for_router(service: str) -> RecordingPublisher:
        assert service == "router"
        return publisher

    monkeypatch.setattr(
        service_health_module,
        "try_get_service_degradation_publisher",
        publisher_for_router,
    )

    assert await publish_fault_spool_status(_status(pending_count=1)) is result
    assert len(publisher.submissions) == 1


@pytest.mark.asyncio
async def test_publish_fault_spool_status_propagates_reconciliation_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publisher = RecordingPublisher(failure=RuntimeError("publisher unavailable"))

    def failing_publisher_for_router(service: str) -> RecordingPublisher:
        assert service == "router"
        return publisher

    monkeypatch.setattr(
        service_health_module,
        "try_get_service_degradation_publisher",
        failing_publisher_for_router,
    )

    with pytest.raises(RuntimeError, match="publisher unavailable"):
        await publish_fault_spool_status(_status())


@pytest.mark.asyncio
async def test_router_replay_loop_respects_disabled_gate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _configure_loop(enabled=False, root=tmp_path / "fault-spool")

    async def replay() -> None:
        raise AssertionError("disabled loop must not replay")

    monkeypatch.setattr(fault_spool_module, "replay_router_fault_spool", replay)

    await fault_spool_module.run_router_fault_spool_loop(asyncio.Event())


@pytest.mark.asyncio
async def test_router_replay_loop_publishes_each_enabled_poll(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _configure_loop(enabled=True, root=tmp_path / "fault-spool")
    stop_event = PollAfterFirstEvent()
    statuses = (_status(pending_count=1), _status(poison_count=1))
    replay = ReplaySequence(statuses=statuses, stop_event=stop_event)
    published: list[FaultSpoolStatus] = []

    async def publish(status: FaultSpoolStatus) -> bool:
        published.append(status)
        return True

    monkeypatch.setattr(fault_spool_module, "replay_router_fault_spool", replay.replay)
    monkeypatch.setattr(service_health_module, "publish_fault_spool_status", publish)

    await asyncio.wait_for(fault_spool_module.run_router_fault_spool_loop(stop_event), timeout=0.1)

    assert replay.calls == 2
    assert stop_event.wait_calls == 2
    assert published == list(statuses)


@pytest.mark.asyncio
async def test_router_replay_loop_publishes_fallback_status_after_replay_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _configure_loop(enabled=True, root=tmp_path / "fault-spool")
    stop_event = asyncio.Event()
    published: list[FaultSpoolStatus] = []

    async def replay() -> None:
        raise ConnectionError("spool unavailable")

    async def publish(status: FaultSpoolStatus) -> bool:
        published.append(status)
        stop_event.set()
        return True

    monkeypatch.setattr(fault_spool_module, "replay_router_fault_spool", replay)
    monkeypatch.setattr(
        fault_spool_module,
        "get_router_fault_spool",
        lambda: StatusProbe(_status(capacity_state="drained")),
    )
    monkeypatch.setattr(service_health_module, "publish_fault_spool_status", publish)

    await asyncio.wait_for(fault_spool_module.run_router_fault_spool_loop(stop_event), timeout=0.1)

    assert published == [_status(capacity_state="drained")]


@pytest.mark.asyncio
async def test_router_replay_loop_contains_publication_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _configure_loop(enabled=True, root=tmp_path / "fault-spool")
    stop_event = asyncio.Event()
    status = _status(pending_count=1)
    replay = ReplaySequence(statuses=(status,), stop_event=stop_event)

    async def publish(sample: FaultSpoolStatus) -> bool:
        assert sample is status
        raise RuntimeError("publisher unavailable")

    monkeypatch.setattr(fault_spool_module, "replay_router_fault_spool", replay.replay)
    monkeypatch.setattr(service_health_module, "publish_fault_spool_status", publish)

    await asyncio.wait_for(fault_spool_module.run_router_fault_spool_loop(stop_event), timeout=0.1)

    assert replay.calls == 1


@pytest.mark.asyncio
async def test_router_replay_loop_propagates_cancellation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _configure_loop(enabled=True, root=tmp_path / "fault-spool")
    replay_entered = asyncio.Event()
    replay_blocked = asyncio.Event()

    async def replay() -> None:
        replay_entered.set()
        await replay_blocked.wait()

    monkeypatch.setattr(fault_spool_module, "replay_router_fault_spool", replay)
    task = asyncio.create_task(fault_spool_module.run_router_fault_spool_loop(asyncio.Event()))
    try:
        await asyncio.wait_for(replay_entered.wait(), timeout=0.1)
        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task
    finally:
        if not task.done():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    assert task.cancelled()


pytestmark = pytest.mark.ordinary
