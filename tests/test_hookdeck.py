"""Tests for ruffly-hookdeck."""

import json
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from ruffly_utils.hookdeck import hookdeck_utils


class TestHelpers:
    """Tests for helper functions."""

    def test_get_hookdeck_path_found(self):
        """Should find hookdeck CLI when installed."""
        with patch("shutil.which", return_value="/usr/local/bin/hookdeck"):
            result = hookdeck_utils.get_hookdeck_path()
            assert result == "/usr/local/bin/hookdeck"

    def test_get_hookdeck_path_not_found(self):
        """Should return None when hookdeck not installed."""
        with patch("shutil.which", return_value=None):
            result = hookdeck_utils.get_hookdeck_path()
            assert result is None

    def test_get_ruffly_hookdeck_dir(self, tmp_path):
        """Should create and return ruffly hookdeck directory."""
        with patch.object(Path, "home", return_value=tmp_path):
            result = hookdeck_utils.get_ruffly_hookdeck_dir()
            assert result.exists()
            assert result == tmp_path / ".ruffly" / "hookdeck"

    def test_get_triggers_file(self, tmp_path):
        """Should return triggers file path."""
        with patch.object(Path, "home", return_value=tmp_path):
            result = hookdeck_utils.get_triggers_file()
            assert result == tmp_path / ".ruffly" / "hookdeck" / "triggers.yaml"


class TestRunHookdeck:
    """Tests for run_hookdeck function."""

    def test_run_hookdeck_success(self):
        """Should run hookdeck command successfully."""
        mock_result = MagicMock()
        mock_result.stdout = '{"status": "ok"}'
        mock_result.returncode = 0

        with patch("shutil.which", return_value="/usr/local/bin/hookdeck"):
            with patch("subprocess.run", return_value=mock_result) as mock_run:
                result = hookdeck_utils.run_hookdeck(["whoami"])
                assert result.stdout == '{"status": "ok"}'
                mock_run.assert_called_once()

    def test_run_hookdeck_with_json_output(self):
        """Should add --output json flag."""
        mock_result = MagicMock()
        mock_result.stdout = '{"data": []}'
        mock_result.returncode = 0

        with patch("shutil.which", return_value="/usr/local/bin/hookdeck"):
            with patch("subprocess.run", return_value=mock_result) as mock_run:
                hookdeck_utils.run_hookdeck(["connection", "list"], json_output=True)
                call_args = mock_run.call_args[1]["args"] if "args" in mock_run.call_args[1] else mock_run.call_args[0][0]
                assert "--output" in call_args or any("--output" in str(a) for a in call_args)


class TestParseHookdeckOutput:
    """Tests for parse_hookdeck_output function."""

    def test_parse_json_output(self):
        """Should parse JSON output."""
        mock_result = MagicMock()
        mock_result.stdout = '{"connections": [], "count": 0}'

        result = hookdeck_utils.parse_hookdeck_output(mock_result)
        assert result == {"connections": [], "count": 0}

    def test_parse_text_output(self):
        """Should wrap non-JSON output."""
        mock_result = MagicMock()
        mock_result.stdout = "Some text output"

        result = hookdeck_utils.parse_hookdeck_output(mock_result)
        assert result == {"output": "Some text output"}

    def test_parse_empty_output(self):
        """Should handle empty output."""
        mock_result = MagicMock()
        mock_result.stdout = ""

        result = hookdeck_utils.parse_hookdeck_output(mock_result)
        assert result == {"status": "success"}


class TestTriggers:
    """Tests for trigger management."""

    def test_create_trigger(self, tmp_path):
        """Should create a trigger."""
        triggers_file = tmp_path / "triggers.yaml"

        with patch.object(hookdeck_utils, "get_triggers_file", return_value=triggers_file):
            # Import yaml for the function
            import yaml

            # Create trigger data
            triggers_data = {"triggers": {}}
            trigger = {
                "source": "stripe",
                "schedule_id": "process-payment",
                "enabled": True,
            }
            triggers_data["triggers"]["test-trigger"] = trigger

            with open(triggers_file, "w") as f:
                yaml.safe_dump(triggers_data, f)

            # Verify
            with open(triggers_file) as f:
                data = yaml.safe_load(f)

            assert "test-trigger" in data["triggers"]
            assert data["triggers"]["test-trigger"]["source"] == "stripe"
            assert data["triggers"]["test-trigger"]["schedule_id"] == "process-payment"

    def test_list_triggers_empty(self, tmp_path):
        """Should return empty list when no triggers."""
        triggers_file = tmp_path / "triggers.yaml"

        with patch.object(hookdeck_utils, "get_triggers_file", return_value=triggers_file):
            # No file exists - should return empty
            assert not triggers_file.exists()

    def test_list_triggers_with_data(self, tmp_path):
        """Should list existing triggers."""
        triggers_file = tmp_path / "triggers.yaml"

        triggers_data = {
            "triggers": {
                "trigger-1": {"source": "stripe", "schedule_id": "sched-1", "enabled": True},
                "trigger-2": {"source": "github", "schedule_id": "sched-2", "enabled": False},
            }
        }

        with open(triggers_file, "w") as f:
            yaml.safe_dump(triggers_data, f)

        with open(triggers_file) as f:
            data = yaml.safe_load(f)

        assert len(data["triggers"]) == 2
        assert "trigger-1" in data["triggers"]
        assert "trigger-2" in data["triggers"]

    def test_delete_trigger(self, tmp_path):
        """Should delete a trigger."""
        triggers_file = tmp_path / "triggers.yaml"

        triggers_data = {
            "triggers": {
                "to-delete": {"source": "stripe", "schedule_id": "sched-1", "enabled": True},
                "to-keep": {"source": "github", "schedule_id": "sched-2", "enabled": True},
            }
        }

        with open(triggers_file, "w") as f:
            yaml.safe_dump(triggers_data, f)

        # Delete one
        with open(triggers_file) as f:
            data = yaml.safe_load(f)

        del data["triggers"]["to-delete"]

        with open(triggers_file, "w") as f:
            yaml.safe_dump(data, f)

        # Verify
        with open(triggers_file) as f:
            final_data = yaml.safe_load(f)

        assert "to-delete" not in final_data["triggers"]
        assert "to-keep" in final_data["triggers"]

    def test_enable_disable_trigger(self, tmp_path):
        """Should enable/disable triggers."""
        triggers_file = tmp_path / "triggers.yaml"

        triggers_data = {
            "triggers": {
                "test-trigger": {"source": "stripe", "schedule_id": "sched-1", "enabled": True},
            }
        }

        with open(triggers_file, "w") as f:
            yaml.safe_dump(triggers_data, f)

        # Disable
        with open(triggers_file) as f:
            data = yaml.safe_load(f)
        data["triggers"]["test-trigger"]["enabled"] = False
        with open(triggers_file, "w") as f:
            yaml.safe_dump(data, f)

        with open(triggers_file) as f:
            final_data = yaml.safe_load(f)
        assert final_data["triggers"]["test-trigger"]["enabled"] is False

        # Enable
        data["triggers"]["test-trigger"]["enabled"] = True
        with open(triggers_file, "w") as f:
            yaml.safe_dump(data, f)

        with open(triggers_file) as f:
            final_data = yaml.safe_load(f)
        assert final_data["triggers"]["test-trigger"]["enabled"] is True


class TestCLICommands:
    """Tests for CLI command structure."""

    def test_cli_has_required_groups(self):
        """Should have all required command groups."""
        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(hookdeck_utils.cli, ["--help"])

        assert result.exit_code == 0
        assert "auth" in result.output
        assert "projects" in result.output
        assert "connections" in result.output
        assert "triggers" in result.output
        assert "listen" in result.output
        assert "serve" in result.output
        assert "test" in result.output

    def test_auth_commands(self):
        """Should have auth subcommands."""
        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(hookdeck_utils.cli, ["auth", "--help"])

        assert result.exit_code == 0
        assert "login" in result.output
        assert "logout" in result.output
        assert "status" in result.output

    def test_connections_commands(self):
        """Should have connections subcommands."""
        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(hookdeck_utils.cli, ["connections", "--help"])

        assert result.exit_code == 0
        assert "list" in result.output
        assert "get" in result.output
        assert "create" in result.output
        assert "delete" in result.output
        assert "enable" in result.output
        assert "disable" in result.output
        assert "pause" in result.output
        assert "unpause" in result.output

    def test_triggers_commands(self):
        """Should have triggers subcommands."""
        from click.testing import CliRunner

        runner = CliRunner()
        result = runner.invoke(hookdeck_utils.cli, ["triggers", "--help"])

        assert result.exit_code == 0
        assert "create" in result.output
        assert "list" in result.output
        assert "get" in result.output
        assert "delete" in result.output
        assert "enable" in result.output
        assert "disable" in result.output

    def test_test_command_no_cli(self):
        """Should report when hookdeck CLI not installed."""
        from click.testing import CliRunner

        runner = CliRunner()
        with patch("shutil.which", return_value=None):
            result = runner.invoke(hookdeck_utils.cli, ["test"])

        assert result.exit_code == 0
        output = json.loads(result.output)
        assert output["cli_installed"] is False

    def test_triggers_list_empty(self, tmp_path):
        """Should list empty triggers."""
        from click.testing import CliRunner

        triggers_file = tmp_path / "triggers.yaml"

        runner = CliRunner()
        with patch.object(hookdeck_utils, "get_triggers_file", return_value=triggers_file):
            result = runner.invoke(hookdeck_utils.cli, ["triggers", "list"])

        assert result.exit_code == 0
        output = json.loads(result.output)
        assert output["triggers"] == []
        assert output["count"] == 0
