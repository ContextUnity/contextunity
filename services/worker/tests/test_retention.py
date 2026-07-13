"""Regression tests for the removed legacy retention entrypoint."""

from __future__ import annotations

import pytest
from contextunity.worker.core.exceptions import WorkerValidationError
from contextunity.worker.jobs.retention import run_retention


@pytest.mark.asyncio
async def test_retention_entrypoint_fails_closed() -> None:
    with pytest.raises(WorkerValidationError, match="use the gated memory-synthesis workflow"):
        await run_retention()


def test_retention_not_present_in_default_schedules() -> None:
    from contextunity.worker.schedules import DEFAULT_SCHEDULES

    assert [schedule for schedule in DEFAULT_SCHEDULES if "retention" in schedule.schedule_id] == []
