"""Tests for the 1Password CLI wrapper."""

import json
from subprocess import CalledProcessError
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.onepassword.op_utils import cli, output, run_op


class TestRunOp:
    """Tests for the run_op helper function."""

    @patch("ruffly_utils.onepassword.op_utils.subprocess.run")
    def test_run_op_success_json(self, mock_run):
        """Should parse JSON output from op command."""
        mock_run.return_value = MagicMock(
            stdout='{"id": "abc123", "title": "Test Item"}',
            returncode=0,
        )

        result = run_op(["item", "get", "test"])

        assert result == {"id": "abc123", "title": "Test Item"}
        # Verify --format json was added
        call_args = mock_run.call_args[0][0]
        assert "--format" in call_args
        assert "json" in call_args

    @patch("ruffly_utils.onepassword.op_utils.subprocess.run")
    def test_run_op_success_no_json(self, mock_run):
        """Should return None when format_json=False."""
        mock_run.return_value = MagicMock(
            stdout="plain text output",
            returncode=0,
        )

        result = run_op(["item", "delete", "test"], format_json=False)

        assert result is None

    @patch("ruffly_utils.onepassword.op_utils.subprocess.run")
    def test_run_op_command_failure(self, mock_run):
        """Should exit with error JSON on command failure."""
        mock_run.side_effect = CalledProcessError(
            1, "op", stderr="item not found"
        )

        with pytest.raises(SystemExit) as exc_info:
            run_op(["item", "get", "missing"])

        assert exc_info.value.code == 1


class TestCLI:
    """Integration tests for 1Password CLI commands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.onepassword.op_utils.run_op")
    def test_get_item(self, mock_run_op):
        """Should get an item by name."""
        mock_run_op.return_value = {"id": "abc", "title": "Test"}

        result = self.runner.invoke(cli, ["get", "Test"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["title"] == "Test"

    @patch("ruffly_utils.onepassword.op_utils.subprocess.run")
    def test_get_field(self, mock_run):
        """Should get a specific field from an item."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="secret_password\n",
        )

        result = self.runner.invoke(cli, ["get", "Test", "--field", "password"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["field"] == "password"
        assert data["value"] == "secret_password"

    @patch("ruffly_utils.onepassword.op_utils.run_op")
    def test_list_items(self, mock_run_op):
        """Should list items with filters."""
        mock_run_op.return_value = [
            {"id": "1", "title": "Item 1"},
            {"id": "2", "title": "Item 2"},
        ]

        result = self.runner.invoke(cli, ["list", "--vault", "Personal"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2

    @patch("ruffly_utils.onepassword.op_utils.run_op")
    def test_vaults(self, mock_run_op):
        """Should list all vaults."""
        mock_run_op.return_value = [
            {"id": "v1", "name": "Personal"},
            {"id": "v2", "name": "Work"},
        ]

        result = self.runner.invoke(cli, ["vaults"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2

    @patch("ruffly_utils.onepassword.op_utils.subprocess.run")
    def test_read_reference(self, mock_run):
        """Should read a secret reference."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="secret_value\n",
        )

        result = self.runner.invoke(cli, ["read", "op://vault/item/field"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["value"] == "secret_value"

    @patch("ruffly_utils.onepassword.op_utils.run_op")
    def test_whoami(self, mock_run_op):
        """Should return account info."""
        mock_run_op.return_value = {
            "url": "team.1password.com",
            "email": "user@example.com",
        }

        result = self.runner.invoke(cli, ["whoami"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["email"] == "user@example.com"

    @patch("ruffly_utils.onepassword.op_utils.run_op")
    def test_create_item(self, mock_run_op):
        """Should create a new item."""
        mock_run_op.return_value = {"id": "new123", "title": "New Item"}

        result = self.runner.invoke(
            cli, ["create", "New Item", "-f", "credential=secret", "-t", "api"]
        )

        assert result.exit_code == 0
        # Verify the args passed to run_op
        call_args = mock_run_op.call_args[0][0]
        assert "item" in call_args
        assert "create" in call_args
        assert "--title" in call_args

    @patch("ruffly_utils.onepassword.op_utils.run_op")
    def test_edit_item(self, mock_run_op):
        """Should edit an existing item."""
        mock_run_op.return_value = {"id": "abc", "title": "Updated"}

        result = self.runner.invoke(
            cli, ["edit", "Test Item", "-f", "credential=new_secret"]
        )

        assert result.exit_code == 0

    @patch("ruffly_utils.onepassword.op_utils.subprocess.run")
    def test_delete_item(self, mock_run):
        """Should delete an item with safety module output format."""
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")

        result = self.runner.invoke(cli, ["delete", "Old Item"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "item"
        assert data["affected_count"] == 1
        assert data["affected"][0]["name"] == "Old Item"

    @patch("ruffly_utils.onepassword.op_utils.subprocess.run")
    def test_delete_item_archive(self, mock_run):
        """Should archive instead of delete when --archive flag is used."""
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")

        result = self.runner.invoke(cli, ["delete", "Old Item", "--archive"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "archive"
        assert data["undo_hint"] is not None
        # Verify --archive was passed
        call_args = mock_run.call_args[0][0]
        assert "--archive" in call_args

    def test_delete_dry_run(self):
        """Should preview delete operation with --dry-run."""
        result = self.runner.invoke(cli, ["delete", "Test Item", "--dry-run"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True
        assert data["operation"] == "delete"
        assert data["would_affect_count"] == 1

    def test_delete_protected_resource(self):
        """Should block delete on protected resource names without --force."""
        result = self.runner.invoke(cli, ["delete", "Production API Key"])

        assert result.exit_code == 2
        data = json.loads(result.output)
        assert data["status"] == "protected_resource"
        assert "Production API Key" in data["message"]

    @patch("ruffly_utils.onepassword.op_utils.subprocess.run")
    def test_delete_protected_resource_force(self, mock_run):
        """Should allow delete on protected resource with --force."""
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")

        result = self.runner.invoke(
            cli, ["delete", "Production API Key", "--force"]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"


class TestErrorHandling:
    """Tests for error handling scenarios."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.onepassword.op_utils.subprocess.run")
    def test_get_field_error(self, mock_run):
        """Should handle field retrieval errors gracefully."""
        mock_run.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="field not found",
        )

        result = self.runner.invoke(cli, ["get", "Test", "--field", "missing"])

        assert result.exit_code == 1
        data = json.loads(result.output)
        assert "error" in data

    @patch("ruffly_utils.onepassword.op_utils.subprocess.run")
    def test_read_reference_error(self, mock_run):
        """Should handle invalid secret references."""
        mock_run.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="invalid secret reference",
        )

        result = self.runner.invoke(cli, ["read", "invalid://ref"])

        assert result.exit_code == 1
        data = json.loads(result.output)
        assert "error" in data

    @patch("ruffly_utils.onepassword.op_utils.subprocess.run")
    def test_delete_error(self, mock_run):
        """Should handle delete failures."""
        mock_run.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="item not found",
        )

        result = self.runner.invoke(cli, ["delete", "Nonexistent"])

        assert result.exit_code == 1
        data = json.loads(result.output)
        assert "error" in data
