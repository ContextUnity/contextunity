"""Tests for ScheduleConfig dataclass.

Kept: default value verification (catches drift).
"""

from contextunity.worker.schedules import ScheduleConfig


class TestScheduleConfig:
    """Verify ScheduleConfig defaults to catch drift."""

    def test_defaults(self):
        config = ScheduleConfig(
            schedule_id="test-schedule",
            workflow_name="TestWorkflow",
            task_queue="test-tasks",
            cron="0 0 * * *",
        )
        assert config.args is None
        assert config.description == ""
