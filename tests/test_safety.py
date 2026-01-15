#!/usr/bin/env python3
"""Tests for the safety module."""

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

from ruffly_utils.safety import (
    DEFAULT_BULK_THRESHOLD,
    DEFAULT_DELETE_THRESHOLD,
    add_safety_options,
    audit_log,
    backup_state,
    check_confirmation_required,
    check_protected_resource,
    confirm_option,
    dry_run_option,
    force_option,
    format_destructive_result,
    format_dry_run_result,
    is_protected_resource,
    run_safety_checks,
    safe_command,
)


class TestConfirmationRequired:
    """Tests for check_confirmation_required."""

    def test_under_threshold_returns_none(self):
        """Should return None when under threshold."""
        result = check_confirmation_required(
            affected_count=3,
            operation="update",
            resource_type="issues",
        )
        assert result is None

    def test_over_threshold_returns_confirmation(self):
        """Should return confirmation dict when over threshold."""
        result = check_confirmation_required(
            affected_count=15,
            operation="update",
            resource_type="issues",
        )
        assert result is not None
        assert result["status"] == "confirmation_required"
        assert "15" in result["message"]
        assert result["affected_count"] == 15

    def test_delete_has_stricter_threshold(self):
        """Delete operations should have stricter threshold."""
        # 7 items - under bulk threshold (10) but over delete threshold (5)
        update_result = check_confirmation_required(7, "update", "items")
        delete_result = check_confirmation_required(7, "delete", "items")

        assert update_result is None  # 7 < 10, OK
        assert delete_result is not None  # 7 > 5, needs confirmation

    def test_custom_threshold(self):
        """Should respect custom threshold."""
        result = check_confirmation_required(
            affected_count=3,
            operation="update",
            resource_type="items",
            threshold=2,
        )
        assert result is not None
        assert result["threshold"] == 2

    def test_includes_preview(self):
        """Should include preview of affected items."""
        items = [{"id": i, "name": f"item-{i}"} for i in range(20)]
        result = check_confirmation_required(
            affected_count=20,
            operation="delete",
            resource_type="items",
            items_preview=items,
        )
        assert "preview" in result
        assert len(result["preview"]) == 10  # Capped at 10


class TestProtectedResource:
    """Tests for protected resource detection."""

    @pytest.mark.parametrize(
        "name",
        [
            "production-database",
            "prod-config",
            "master-sheet",
            "financial-reports",
            "billing-data",
            "user-passwords",
            "live-data",
        ],
    )
    def test_detects_protected_names(self, name):
        """Should detect protected resource names."""
        assert is_protected_resource(name) is True

    @pytest.mark.parametrize(
        "name",
        [
            "test-database",
            "dev-config",
            "feature-branch",
            "staging-data",
            "sandbox",
        ],
    )
    def test_allows_safe_names(self, name):
        """Should allow non-protected names."""
        assert is_protected_resource(name) is False

    def test_custom_patterns(self):
        """Should respect custom patterns."""
        assert is_protected_resource("my-special-data", ["special"]) is True
        assert is_protected_resource("production", ["special"]) is False

    def test_check_returns_block_dict(self):
        """check_protected_resource should return block dict."""
        result = check_protected_resource("production-db", "delete", force=False)
        assert result is not None
        assert result["status"] == "protected_resource"
        assert "production-db" in result["message"]

    def test_force_overrides_protection(self):
        """--force should override protection."""
        result = check_protected_resource("production-db", "delete", force=True)
        assert result is None


class TestFormatResults:
    """Tests for result formatting functions."""

    def test_format_dry_run_result(self):
        """Should format dry-run results correctly."""
        items = [{"id": 1}, {"id": 2}, {"id": 3}]
        result = format_dry_run_result("delete", "issues", items)

        assert result["dry_run"] is True
        assert result["operation"] == "delete"
        assert result["resource_type"] == "issues"
        assert result["would_affect_count"] == 3
        assert len(result["would_affect"]) == 3

    def test_format_dry_run_truncates(self):
        """Should truncate large previews."""
        items = [{"id": i} for i in range(50)]
        result = format_dry_run_result("update", "rows", items)

        assert len(result["would_affect"]) == 20
        assert result["preview_truncated"] is True
        assert result["total_count"] == 50

    def test_format_destructive_result(self):
        """Should format destructive results correctly."""
        items = [{"id": 1}, {"id": 2}]
        result = format_destructive_result(
            "delete",
            "issues",
            items,
            backup_path=Path("/tmp/backup.json"),
            undo_hint="Use 'restore' command",
        )

        assert result["operation"] == "delete"
        assert result["affected_count"] == 2
        assert result["backup"] == "/tmp/backup.json"
        assert result["undo_hint"] == "Use 'restore' command"
        assert "timestamp" in result


class TestAuditLog:
    """Tests for audit logging."""

    def test_creates_audit_entry(self):
        """Should create audit log entry."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ruffly_utils.safety.core.AUDIT_DIR", Path(tmpdir)):
                entry = audit_log(
                    operation="delete",
                    resource_type="issues",
                    tool="ruffly-linear",
                    details={"count": 5, "ids": [1, 2, 3, 4, 5]},
                )

                assert entry["operation"] == "delete"
                assert entry["tool"] == "ruffly-linear"
                assert entry["count"] == 5
                assert "timestamp" in entry

                # Check file was created
                log_files = list(Path(tmpdir).glob("*.jsonl"))
                assert len(log_files) == 1

    def test_marks_dry_run(self):
        """Should mark dry-run in audit entry."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ruffly_utils.safety.core.AUDIT_DIR", Path(tmpdir)):
                entry = audit_log(
                    operation="delete",
                    resource_type="issues",
                    tool="ruffly-linear",
                    details={},
                    dry_run=True,
                )
                assert entry["dry_run"] is True


class TestBackupState:
    """Tests for backup functionality."""

    def test_creates_backup_file(self):
        """Should create backup file with state."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ruffly_utils.safety.core.BACKUP_DIR", Path(tmpdir)):
                state = {"items": [1, 2, 3], "metadata": {"version": 1}}
                backup_path = backup_state(
                    resource_id="test-123",
                    resource_type="issues",
                    tool="ruffly-linear",
                    state=state,
                    operation="delete",
                )

                assert backup_path.exists()
                with open(backup_path) as f:
                    data = json.load(f)

                assert data["resource_id"] == "test-123"
                assert data["state"] == state
                assert data["operation_pending"] == "delete"

    def test_sanitizes_resource_id(self):
        """Should sanitize resource ID for filename."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ruffly_utils.safety.core.BACKUP_DIR", Path(tmpdir)):
                backup_path = backup_state(
                    resource_id="test/with:special<chars>",
                    resource_type="item",
                    tool="test",
                    state={},
                )
                # Filename should not contain special chars
                assert "/" not in backup_path.name
                assert ":" not in backup_path.name
                assert "<" not in backup_path.name


class TestCLIOptions:
    """Tests for CLI option decorators."""

    def test_dry_run_option(self):
        """dry_run_option should add --dry-run flag."""

        @click.command()
        @dry_run_option
        def cmd(dry_run):
            click.echo(f"dry_run={dry_run}")

        runner = CliRunner()
        result = runner.invoke(cmd, ["--dry-run"])
        assert "dry_run=True" in result.output

    def test_confirm_option(self):
        """confirm_option should add --confirm flag."""

        @click.command()
        @confirm_option
        def cmd(confirm):
            click.echo(f"confirm={confirm}")

        runner = CliRunner()
        result = runner.invoke(cmd, ["--confirm"])
        assert "confirm=True" in result.output

    def test_force_option(self):
        """force_option should add --force flag."""

        @click.command()
        @force_option
        def cmd(force):
            click.echo(f"force={force}")

        runner = CliRunner()
        result = runner.invoke(cmd, ["--force"])
        assert "force=True" in result.output

    def test_add_safety_options(self):
        """add_safety_options should add all four flags."""

        @click.command()
        @add_safety_options
        def cmd(dry_run, confirm, force, max_batch):
            click.echo(f"{dry_run},{confirm},{force},{max_batch}")

        runner = CliRunner()
        result = runner.invoke(cmd, ["--dry-run", "--confirm", "--force", "--max-batch", "50"])
        assert "True,True,True,50" in result.output


class TestRunSafetyChecks:
    """Tests for run_safety_checks function."""

    def test_blocks_protected_resource(self):
        """Should block operations on protected resources."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ruffly_utils.safety.core.AUDIT_DIR", Path(tmpdir)):
                result = run_safety_checks(
                    operation="delete",
                    resource_type="sheet",
                    tool="ruffly-sheets",
                    affected_items=[{"id": 1}],
                    resource_name="production-data",
                )
                assert result is not None
                assert result["status"] == "protected_resource"

    def test_returns_dry_run_result(self):
        """Should return dry-run result when dry_run=True."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ruffly_utils.safety.core.AUDIT_DIR", Path(tmpdir)):
                items = [{"id": 1}, {"id": 2}]
                result = run_safety_checks(
                    operation="delete",
                    resource_type="issues",
                    tool="ruffly-linear",
                    affected_items=items,
                    dry_run=True,
                )
                assert result is not None
                assert result["dry_run"] is True
                assert result["would_affect_count"] == 2

    def test_requires_confirmation_for_bulk(self):
        """Should require confirmation for bulk operations."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ruffly_utils.safety.core.AUDIT_DIR", Path(tmpdir)):
                items = [{"id": i} for i in range(15)]  # Under max_batch but over threshold
                result = run_safety_checks(
                    operation="update",
                    resource_type="rows",
                    tool="ruffly-sheets",
                    affected_items=items,
                    confirm=False,
                )
                assert result is not None
                assert result["status"] == "confirmation_required"

    def test_passes_with_confirm(self):
        """Should pass when confirm=True for bulk operations."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ruffly_utils.safety.core.AUDIT_DIR", Path(tmpdir)):
                with patch("ruffly_utils.safety.core.BACKUP_DIR", Path(tmpdir)):
                    items = [{"id": i} for i in range(15)]  # Under max_batch
                    result = run_safety_checks(
                        operation="update",
                        resource_type="rows",
                        tool="ruffly-sheets",
                        affected_items=items,
                        confirm=True,
                    )
                    assert result is None  # Passed all checks

    def test_blocks_over_max_batch(self):
        """Should block operations over max_batch limit."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ruffly_utils.safety.core.AUDIT_DIR", Path(tmpdir)):
                items = [{"id": i} for i in range(25)]  # Over default max_batch of 20
                result = run_safety_checks(
                    operation="update",
                    resource_type="rows",
                    tool="ruffly-sheets",
                    affected_items=items,
                    confirm=True,  # Even with confirm, should be blocked
                )
                assert result is not None
                assert result["status"] == "batch_limit_exceeded"

    def test_max_batch_override(self):
        """Should allow operations when max_batch is explicitly set."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ruffly_utils.safety.core.AUDIT_DIR", Path(tmpdir)):
                with patch("ruffly_utils.safety.core.BACKUP_DIR", Path(tmpdir)):
                    items = [{"id": i} for i in range(25)]
                    result = run_safety_checks(
                        operation="update",
                        resource_type="rows",
                        tool="ruffly-sheets",
                        affected_items=items,
                        confirm=True,
                        max_batch=30,  # Explicitly allow larger batch
                    )
                    assert result is None  # Passed all checks

    def test_creates_backup_when_state_provided(self):
        """Should create backup when current_state is provided."""
        with tempfile.TemporaryDirectory() as tmpdir:
            with patch("ruffly_utils.safety.core.AUDIT_DIR", Path(tmpdir)):
                with patch("ruffly_utils.safety.core.BACKUP_DIR", Path(tmpdir)):
                    items = [{"id": 1}]
                    result = run_safety_checks(
                        operation="delete",
                        resource_type="item",
                        tool="test",
                        affected_items=items,
                        confirm=True,
                        current_state={"original": "data"},
                    )
                    assert result is None

                    # Check backup was created
                    backups = list(Path(tmpdir).glob("*.json"))
                    assert len(backups) == 1


class TestSafeCommandDecorator:
    """Tests for safe_command decorator."""

    def test_adds_safety_options(self):
        """Decorator should add safety options."""

        @click.command()
        @safe_command(operation="delete", resource_type="items", tool="test")
        def cmd(dry_run, confirm, force, max_batch, safety_check):
            click.echo(f"{dry_run},{confirm},{force},{max_batch}")

        runner = CliRunner()
        result = runner.invoke(cmd, ["--help"])
        assert "--dry-run" in result.output
        assert "--confirm" in result.output
        assert "--force" in result.output
        assert "--max-batch" in result.output

    def test_provides_safety_check_function(self):
        """Decorator should provide safety_check function."""

        @click.command()
        @safe_command(operation="delete", resource_type="items", tool="test")
        def cmd(dry_run, confirm, force, max_batch, safety_check):
            # safety_check should be callable
            assert callable(safety_check)
            click.echo("OK")

        runner = CliRunner()
        result = runner.invoke(cmd, [])
        assert result.exit_code == 0
        assert "OK" in result.output


class TestItemSummary:
    """Tests for format_item_summary function."""

    def test_formats_dict_with_id_and_title(self):
        """Should format dict with id and title."""
        from ruffly_utils.safety import format_item_summary

        item = {"id": "TEAM-123", "title": "Fix login bug", "status": "Done"}
        summary = format_item_summary(item, "issue")
        assert "[TEAM-123]" in summary
        assert "Fix login bug" in summary
        assert "status: Done" in summary

    def test_truncates_long_titles(self):
        """Should truncate long titles."""
        from ruffly_utils.safety import format_item_summary

        item = {"id": "1", "title": "A" * 100}
        summary = format_item_summary(item, "issue")
        assert "..." in summary
        assert len(summary) < 150

    def test_handles_primitives(self):
        """Should handle primitive values."""
        from ruffly_utils.safety import format_item_summary

        assert format_item_summary("simple-id", "issue") == "simple-id"
        assert format_item_summary(123, "issue") == "123"

    def test_includes_created_date(self):
        """Should include created date if present."""
        from ruffly_utils.safety import format_item_summary

        item = {"id": "1", "title": "Test", "createdAt": "2024-01-15T10:00:00Z"}
        summary = format_item_summary(item, "issue")
        assert "created: 2024-01-15" in summary


class TestThresholdBoundary:
    """Tests for threshold boundary behavior."""

    def test_threshold_is_inclusive(self):
        """Threshold of 5 should require confirmation at exactly 5."""
        # With threshold=5, exactly 5 items should require confirmation (< not <=)
        result = check_confirmation_required(5, "delete", "items", threshold=5)
        assert result is not None
        assert result["status"] == "confirmation_required"

    def test_under_threshold_passes(self):
        """Under threshold should not require confirmation."""
        result = check_confirmation_required(4, "delete", "items", threshold=5)
        assert result is None
