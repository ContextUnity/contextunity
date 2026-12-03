"""Temporal schedule lifecycle tests."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from types import SimpleNamespace

import pytest
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.schedules import ScheduleOverlap, create_schedule, schedule_config_from_wire
from temporalio.client import (
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleAlreadyRunningError,
    ScheduleOverlapPolicy,
    ScheduleUpdate,
)


def _schedule_factory() -> Callable[..., Awaitable[str]]:
    return create_schedule


class _ObservableScheduleHandle:
    """Applies updates and exposes the reconciled schedule state."""

    def __init__(self) -> None:
        self.schedule: Schedule | None = None

    async def update(self, callback: Callable[..., ScheduleUpdate]) -> None:
        self.schedule = callback(object()).schedule


@pytest.mark.asyncio
async def test_existing_running_schedule_is_reconciled() -> None:
    """Worker restart updates cron and arguments from current definitions."""
    handle = _ObservableScheduleHandle()

    async def reject_existing_schedule(_schedule_id: str, _schedule: Schedule) -> None:
        raise ScheduleAlreadyRunningError()

    def get_schedule_handle(_schedule_id: str) -> _ObservableScheduleHandle:
        return handle

    client = SimpleNamespace(
        create_schedule=reject_existing_schedule,
        get_schedule_handle=get_schedule_handle,
    )

    result = await _schedule_factory()(
        client,
        "embedding-enrichment-tenant-a",
        "EmbeddingEnrichmentSweepWorkflow",
        "embedding-enrichment",
        "*/5 * * * *",
        overlap=ScheduleOverlap.BUFFER_ONE,
        timezone="Europe/Kyiv",
    )

    assert result == "embedding-enrichment-tenant-a"
    schedule = handle.schedule
    assert schedule is not None
    assert schedule.spec.cron_expressions == ["*/5 * * * *"]
    assert schedule.spec.time_zone_name == "Europe/Kyiv"
    assert schedule.policy.overlap is ScheduleOverlapPolicy.BUFFER_ONE
    assert isinstance(schedule.action, ScheduleActionStartWorkflow)
    assert schedule.action.workflow == "EmbeddingEnrichmentSweepWorkflow"
    assert schedule.action.task_queue == "embedding-enrichment"
    assert schedule.action.args == []


def test_schedule_config_accepts_json_workflow_args() -> None:
    wire: ContextUnitPayload = {
        "schedule_id": "schedule-1",
        "workflow_name": "MemorySynthesisWorkflow",
        "task_queue": "memory-synthesis",
        "cron": "0 * * * *",
        "args": [{"tenant_id": "tenant-a"}],
    }
    config = schedule_config_from_wire(wire)

    assert config.args == [{"tenant_id": "tenant-a"}]


def test_schedule_config_rejects_non_json_workflow_args() -> None:
    with pytest.raises(ValueError, match="JSON-compatible array"):
        schedule_config_from_wire(
            {
                "schedule_id": "schedule-1",
                "workflow_name": "MemorySynthesisWorkflow",
                "task_queue": "memory-synthesis",
                "cron": "0 * * * *",
                "args": [object()],
            }
        )


_BASE_WIRE: ContextUnitPayload = {
    "schedule_id": "schedule-1",
    "workflow_name": "MemorySynthesisWorkflow",
    "cron": "0 * * * *",
}


@pytest.mark.parametrize(
    ("override", "expected"),
    [
        ({}, (None, None, ScheduleOverlap.SKIP)),
        ({"cron": "*/5 * * * *"}, (None, None, ScheduleOverlap.SKIP)),
        ({"cron": "0,30 9-17 * * 1-5"}, (None, None, ScheduleOverlap.SKIP)),
        ({"overlap": "buffer_one"}, (None, None, ScheduleOverlap.BUFFER_ONE)),
        ({"timezone": "Europe/Kyiv"}, (None, "Europe/Kyiv", ScheduleOverlap.SKIP)),
        ({"task_queue": "memory-synthesis"}, ("memory-synthesis", None, ScheduleOverlap.SKIP)),
        ({"cron": "* * * * *"}, "more often than every 5 minutes"),
        ({"cron": "*/4 * * * *"}, "more often than every 5 minutes"),
        ({"cron": "0,58 * * * *"}, "more often than every 5 minutes"),
        ({"cron": "0,59 0,23 1 * *"}, (None, None, ScheduleOverlap.SKIP)),
        ({"cron": "58 23 * * 6", "timezone": "Europe/Kyiv"}, (None, "Europe/Kyiv", ScheduleOverlap.SKIP)),
        ({"cron": "0,58 0,23 * * *"}, "more often than every 5 minutes"),
        ({"cron": "0,58 0,23 31 * 0"}, "more often than every 5 minutes"),
        ({"cron": "0,59 1,3 * * *"}, (None, None, ScheduleOverlap.SKIP)),
        ({"cron": "0,59 1,3 * * *", "timezone": "America/New_York"}, "more often than every 5 minutes"),
        ({"cron": "0,59 1 * * *", "timezone": "America/Los_Angeles"}, "more often than every 5 minutes"),
        ({"cron": "0 * * * *", "timezone": "America/Los_Angeles"}, (None, "America/Los_Angeles", ScheduleOverlap.SKIP)),
        ({"cron": "30,59 1,2 * * *", "timezone": "Australia/Lord_Howe"}, "more often than every 5 minutes"),
        ({"cron": "0 * * * *", "timezone": "Australia/Lord_Howe"}, (None, "Australia/Lord_Howe", ScheduleOverlap.SKIP)),
        ({"cron": "0,59 2 * * *", "timezone": "Australia/Sydney"}, "more often than every 5 minutes"),
        ({"cron": "0 * * * *", "timezone": "Australia/Sydney"}, (None, "Australia/Sydney", ScheduleOverlap.SKIP)),
        ({"cron": "0 * * *"}, "five fields"),
        ({"cron": "@hourly"}, "five fields"),
        ({"cron": "60 * * * *"}, "not a valid input"),
        ({"cron": "0 * * JAN *"}, "not a valid input"),
        ({"overlap": "allow_all"}, "not a valid ScheduleOverlap"),
        ({"overlap": 1}, "overlap must be a string"),
        ({"timezone": "Mars/Olympus"}, "not a known IANA time zone"),
        ({"timezone": ""}, "timezone must be a nonempty string"),
        ({"task_queue": ""}, "task_queue must be a nonempty string"),
    ],
)
def test_schedule_config_enforces_cron_floor_overlap_timezone_and_queue(
    override: ContextUnitPayload, expected: tuple[str | None, str | None, ScheduleOverlap] | str
) -> None:
    wire: ContextUnitPayload = {**_BASE_WIRE, **override}
    if isinstance(expected, str):
        with pytest.raises(ValueError, match=expected):
            schedule_config_from_wire(wire)
        return

    config = schedule_config_from_wire(wire)

    assert (config.task_queue, config.timezone, config.overlap) == expected
