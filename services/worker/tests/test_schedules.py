"""Temporal schedule lifecycle tests."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from contextunity.worker.schedules import create_schedule, schedule_config_from_wire
from temporalio.client import ScheduleAlreadyRunningError


@pytest.mark.asyncio
async def test_existing_running_schedule_is_reconciled() -> None:
    """Worker restart updates cron/args instead of retaining stale definitions."""
    handle = SimpleNamespace(update=AsyncMock())
    client = SimpleNamespace(
        create_schedule=AsyncMock(side_effect=ScheduleAlreadyRunningError()),
        get_schedule_handle=lambda _schedule_id: handle,
    )

    result = await create_schedule(
        client,
        "embedding-enrichment-tenant-a",
        "EmbeddingEnrichmentSweepWorkflow",
        "embedding-enrichment",
        "*/5 * * * *",
        overlap_skip=True,
    )

    assert result == "embedding-enrichment-tenant-a"
    client.create_schedule.assert_awaited_once()
    handle.update.assert_awaited_once()


def test_schedule_config_accepts_json_workflow_args() -> None:
    config = schedule_config_from_wire(
        {
            "schedule_id": "schedule-1",
            "workflow_name": "MemorySynthesisWorkflow",
            "task_queue": "memory-synthesis",
            "cron": "0 * * * *",
            "args": [{"tenant_id": "tenant-a"}],
        }
    )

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
