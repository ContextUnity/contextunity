"""Temporal schedule lifecycle tests."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from types import SimpleNamespace

import pytest
from contextunity.core.types import ContextUnitPayload
from contextunity.worker.schedules import create_schedule, schedule_config_from_wire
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
    """Worker restart updates cron/args instead of retaining stale definitions."""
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
        overlap_skip=True,
    )

    assert result == "embedding-enrichment-tenant-a"
    schedule = handle.schedule
    assert schedule is not None
    assert schedule.spec.cron_expressions == ["*/5 * * * *"]
    assert schedule.policy.overlap is ScheduleOverlapPolicy.SKIP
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
