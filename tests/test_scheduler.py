"""Tests for ruffly-scheduler."""

import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from ruffly_utils.scheduler.models import (
    DEFAULT_ALLOWED_TOOLS,
    RunRecord,
    RunStatus,
    Schedule,
    ScheduleType,
)
from ruffly_utils.scheduler.cron import (
    cron_to_launchd_intervals,
    describe_cron,
    get_next_run,
    validate_cron_expression,
)
from ruffly_utils.scheduler.manifest import (
    validate_schedule_id,
)


class TestScheduleModel:
    """Tests for Schedule model."""

    def test_schedule_creation(self):
        """Should create schedule with required fields."""
        schedule = Schedule(
            id="test-schedule",
            schedule_type=ScheduleType.CRON,
            schedule="0 8 * * *",
            workspace_path="/tmp/test",
            prompt_file="prompts/test.md",
        )

        assert schedule.id == "test-schedule"
        assert schedule.schedule_type == ScheduleType.CRON
        assert schedule.schedule == "0 8 * * *"
        assert schedule.name == "test-schedule"  # Defaults to id
        assert schedule.enabled is True
        assert schedule.max_turns == 10
        assert schedule.timeout_minutes == 30
        assert schedule.catch_up_window_hours == 6

    def test_schedule_with_custom_options(self):
        """Should accept custom options."""
        schedule = Schedule(
            id="custom",
            schedule_type=ScheduleType.ONCE,
            schedule="2025-02-01T08:00:00",
            workspace_path="/tmp/test",
            prompt_file="prompts/custom.md",
            name="Custom Schedule",
            description="A custom schedule",
            allowed_tools=["Read", "Edit"],
            max_turns=20,
            timeout_minutes=60,
            catch_up_window_hours=12,
            enabled=False,
        )

        assert schedule.name == "Custom Schedule"
        assert schedule.description == "A custom schedule"
        assert schedule.allowed_tools == ["Read", "Edit"]
        assert schedule.max_turns == 20
        assert schedule.timeout_minutes == 60
        assert schedule.catch_up_window_hours == 12
        assert schedule.enabled is False

    def test_schedule_to_dict_and_back(self):
        """Should serialize and deserialize correctly."""
        schedule = Schedule(
            id="roundtrip",
            schedule_type=ScheduleType.CRON,
            schedule="0 9 * * 1-5",
            workspace_path="/tmp/test",
            prompt_file="prompts/test.md",
            name="Roundtrip Test",
        )

        data = schedule.to_dict()
        restored = Schedule.from_dict(data)

        assert restored.id == schedule.id
        assert restored.schedule_type == schedule.schedule_type
        assert restored.schedule == schedule.schedule
        assert restored.name == schedule.name

    def test_schedule_type_from_string(self):
        """Should handle schedule_type as string."""
        schedule = Schedule(
            id="string-type",
            schedule_type="cron",  # type: ignore
            schedule="0 8 * * *",
            workspace_path="/tmp",
            prompt_file="test.md",
        )

        assert schedule.schedule_type == ScheduleType.CRON


class TestRunRecordModel:
    """Tests for RunRecord model."""

    def test_run_record_create(self):
        """Should create run record from schedule."""
        schedule = Schedule(
            id="test",
            schedule_type=ScheduleType.CRON,
            schedule="0 8 * * *",
            workspace_path="/tmp",
            prompt_file="test.md",
        )

        # Mock the prompt file
        with patch.object(schedule, "get_prompt", return_value="test prompt"):
            run = RunRecord.create(
                schedule=schedule,
                scheduled_time=datetime.now(),
                was_catch_up=False,
            )

        assert run.schedule_id == "test"
        assert run.status == RunStatus.RUNNING
        assert run.was_catch_up is False
        assert len(run.run_id) == 36  # UUID format

    def test_run_record_complete_success(self):
        """Should mark run as successful."""
        run = RunRecord(
            schedule_id="test",
            run_id="abc123",
            scheduled_time=datetime.now(),
            actual_start_time=datetime.now(),
        )

        run.complete(exit_code=0, output="Success!", session_id="sess-123")

        assert run.status == RunStatus.SUCCESS
        assert run.exit_code == 0
        assert run.output_summary == "Success!"
        assert run.session_id == "sess-123"
        assert run.end_time is not None
        assert run.duration_seconds is not None

    def test_run_record_complete_error(self):
        """Should mark run as error."""
        run = RunRecord(
            schedule_id="test",
            run_id="abc123",
            scheduled_time=datetime.now(),
            actual_start_time=datetime.now(),
        )

        run.complete(exit_code=1, error_message="Failed!")

        assert run.status == RunStatus.ERROR
        assert run.exit_code == 1
        assert run.error_message == "Failed!"

    def test_run_record_timeout(self):
        """Should mark run as timed out."""
        run = RunRecord(
            schedule_id="test",
            run_id="abc123",
            scheduled_time=datetime.now(),
            actual_start_time=datetime.now(),
        )

        run.timeout()

        assert run.status == RunStatus.TIMEOUT
        assert "timed out" in run.error_message.lower()

    def test_run_record_skip(self):
        """Should mark run as skipped."""
        run = RunRecord(
            schedule_id="test",
            run_id="abc123",
            scheduled_time=datetime.now(),
            actual_start_time=datetime.now(),
        )

        run.skip("missed_window_8h_late")

        assert run.status == RunStatus.SKIPPED
        assert run.error_message == "missed_window_8h_late"
        assert run.duration_seconds == 0


class TestCronParsing:
    """Tests for cron expression parsing."""

    def test_validate_simple_cron(self):
        """Should validate simple cron expressions."""
        valid, error = validate_cron_expression("0 8 * * *")
        assert valid is True
        assert error is None

    def test_validate_complex_cron(self):
        """Should validate complex cron expressions."""
        valid, error = validate_cron_expression("30 */4 1-15 * 1-5")
        assert valid is True

    def test_validate_invalid_cron(self):
        """Should reject invalid cron expressions."""
        valid, error = validate_cron_expression("invalid")
        assert valid is False
        assert error is not None

    def test_get_next_run(self):
        """Should calculate next run time."""
        # Daily at 8am
        next_run = get_next_run("0 8 * * *")
        assert next_run > datetime.now()
        assert next_run.hour == 8
        assert next_run.minute == 0

    def test_cron_to_launchd_daily(self):
        """Should convert daily cron to launchd format."""
        intervals = cron_to_launchd_intervals("0 8 * * *")

        assert len(intervals) == 1
        assert intervals[0]["Hour"] == 8
        assert intervals[0]["Minute"] == 0
        assert "Weekday" not in intervals[0]

    def test_cron_to_launchd_weekdays(self):
        """Should convert weekday cron to launchd format."""
        intervals = cron_to_launchd_intervals("0 8 * * 1-5")

        assert len(intervals) == 5  # Monday through Friday
        for interval in intervals:
            assert interval["Hour"] == 8
            assert interval["Minute"] == 0
            assert "Weekday" in interval

    def test_cron_to_launchd_multiple_hours(self):
        """Should handle multiple hours."""
        intervals = cron_to_launchd_intervals("0 8,12,17 * * *")

        assert len(intervals) == 3
        hours = [i["Hour"] for i in intervals]
        assert 8 in hours
        assert 12 in hours
        assert 17 in hours

    def test_describe_cron_daily(self):
        """Should describe daily cron."""
        desc = describe_cron("0 8 * * *")
        assert "8" in desc or "Daily" in desc

    def test_describe_cron_weekdays(self):
        """Should describe weekday cron."""
        desc = describe_cron("0 8 * * 1-5")
        assert "Weekdays" in desc or "Mon" in desc


class TestScheduleIdValidation:
    """Tests for schedule ID validation."""

    def test_valid_ids(self):
        """Should accept valid schedule IDs."""
        assert validate_schedule_id("test") is True
        assert validate_schedule_id("my-schedule") is True
        assert validate_schedule_id("weekly-report-v2") is True
        assert validate_schedule_id("a") is True
        assert validate_schedule_id("test123") is True

    def test_invalid_ids(self):
        """Should reject invalid schedule IDs."""
        assert validate_schedule_id("") is False
        assert validate_schedule_id("-test") is False
        assert validate_schedule_id("test-") is False
        assert validate_schedule_id("Test") is False  # Uppercase
        assert validate_schedule_id("test_schedule") is False  # Underscore
        assert validate_schedule_id("test schedule") is False  # Space


class TestDefaultTools:
    """Tests for default allowed tools."""

    def test_default_tools_exist(self):
        """Should have reasonable default tools."""
        assert "Read" in DEFAULT_ALLOWED_TOOLS
        assert "Edit" in DEFAULT_ALLOWED_TOOLS
        assert "Bash" in DEFAULT_ALLOWED_TOOLS

    def test_default_tools_copy(self):
        """Should return a copy, not the original list."""
        tools1 = DEFAULT_ALLOWED_TOOLS.copy()
        tools2 = DEFAULT_ALLOWED_TOOLS.copy()
        tools1.append("NewTool")
        assert "NewTool" not in tools2
        assert "NewTool" not in DEFAULT_ALLOWED_TOOLS


class TestIntegration:
    """Integration tests (may require mocking)."""

    def test_full_schedule_lifecycle(self, tmp_path):
        """Test creating, updating, and deleting a schedule."""
        from ruffly_utils.scheduler import manifest

        # Override paths for testing
        test_ruffly_dir = tmp_path / ".ruffly"
        test_ruffly_dir.mkdir()

        with patch.object(manifest, "get_ruffly_dir", return_value=test_ruffly_dir):
            # Create workspace and prompt
            workspace = tmp_path / "workspace"
            workspace.mkdir()
            prompts = workspace / "prompts"
            prompts.mkdir()
            prompt_file = prompts / "test.md"
            prompt_file.write_text("Test prompt")

            # Create schedule
            schedule = Schedule(
                id="integration-test",
                schedule_type=ScheduleType.CRON,
                schedule="0 8 * * *",
                workspace_path=str(workspace),
                prompt_file="prompts/test.md",
            )

            created = manifest.create_schedule(schedule)
            assert created.id == "integration-test"

            # List schedules
            schedules = manifest.list_schedules()
            assert len(schedules) == 1
            assert schedules[0].id == "integration-test"

            # Get schedule
            fetched = manifest.get_schedule("integration-test")
            assert fetched is not None
            assert fetched.schedule == "0 8 * * *"

            # Update schedule
            updated = manifest.update_schedule("integration-test", {"name": "Updated Name"})
            assert updated.name == "Updated Name"

            # Disable schedule
            disabled = manifest.disable_schedule("integration-test")
            assert disabled.enabled is False

            # Enable schedule
            enabled = manifest.enable_schedule("integration-test")
            assert enabled.enabled is True

            # Delete schedule
            deleted = manifest.delete_schedule("integration-test")
            assert deleted is True

            # Verify deleted
            assert manifest.get_schedule("integration-test") is None
