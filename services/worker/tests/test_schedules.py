"""
Tests for ScheduleConfig and scheduling utilities.
"""

from contextunity.worker.schedules import DEFAULT_SCHEDULES, ScheduleConfig


class TestScheduleConfig:
    """Test ScheduleConfig dataclass."""

    def test_schedule_config_creation(self):
        """Test creating a schedule config with required fields."""
        config = ScheduleConfig(
            schedule_id="test-schedule",
            workflow_name="TestWorkflow",
            workflow_class=None,
            task_queue="test-tasks",
            cron="0 0 * * *",
        )

        assert config.schedule_id == "test-schedule"
        assert config.workflow_name == "TestWorkflow"
        assert config.task_queue == "test-tasks"
        assert config.cron == "0 0 * * *"
        assert config.args is None
        assert config.description == ""

    def test_schedule_config_with_optional_fields(self):
        """Test creating a schedule config with all fields."""
        config = ScheduleConfig(
            schedule_id="test-schedule",
            workflow_name="TestWorkflow",
            workflow_class=None,
            task_queue="test-tasks",
            cron="*/5 * * * *",
            args=["arg1", "arg2"],
            description="Test description",
        )

        assert config.args == ["arg1", "arg2"]
        assert config.description == "Test description"


class TestDefaultSchedules:
    """Test DEFAULT_SCHEDULES configuration."""

    def test_default_schedules_are_empty(self):
        """Verify worker ships without domain-specific schedules."""
        assert DEFAULT_SCHEDULES == []

    def test_all_schedules_have_valid_cron(self):
        """Verify all schedules have valid cron expressions."""
        for schedule in DEFAULT_SCHEDULES:
            assert schedule.cron is not None
            assert len(schedule.cron.split()) == 5, f"Invalid cron: {schedule.cron}"
