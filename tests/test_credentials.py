"""Tests for the unified credential manager."""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.credentials.creds import (
    cli,
    env_delete,
    env_get,
    env_set,
    get_op_accounts,
    keychain_delete,
    keychain_get,
    keychain_set,
    op_delete,
    op_get,
    op_set,
)


class TestEnvBackend:
    """Tests for .env file operations."""

    def test_env_get_from_environment(self):
        """Should get value from environment variable."""
        with patch.dict(os.environ, {"TEST_KEY": "test_value"}):
            assert env_get("TEST_KEY") == "test_value"

    def test_env_get_from_file(self, tmp_path):
        """Should get value from .env file."""
        env_file = tmp_path / ".env"
        env_file.write_text('MY_SECRET="secret123"\n')
        assert env_get("MY_SECRET", env_file) == "secret123"

    def test_env_get_unquoted_value(self, tmp_path):
        """Should handle unquoted values."""
        env_file = tmp_path / ".env"
        env_file.write_text("UNQUOTED=raw_value\n")
        assert env_get("UNQUOTED", env_file) == "raw_value"

    def test_env_get_not_found(self, tmp_path):
        """Should return None when key not found."""
        env_file = tmp_path / ".env"
        env_file.write_text("OTHER_KEY=value\n")
        assert env_get("MISSING", env_file) is None

    def test_env_set_creates_file(self, tmp_path):
        """Should create .env file if it doesn't exist."""
        env_file = tmp_path / ".env"
        env_set("NEW_KEY", "new_value", env_file)
        assert env_file.exists()
        assert 'NEW_KEY="new_value"' in env_file.read_text()

    def test_env_set_updates_existing(self, tmp_path):
        """Should update existing key."""
        env_file = tmp_path / ".env"
        env_file.write_text('EXISTING="old"\n')
        env_set("EXISTING", "new", env_file)
        content = env_file.read_text()
        assert 'EXISTING="new"' in content
        assert "old" not in content

    def test_env_delete(self, tmp_path):
        """Should delete key from .env file."""
        env_file = tmp_path / ".env"
        env_file.write_text('TO_DELETE="value"\nKEEP="this"\n')
        result = env_delete("TO_DELETE", env_file)
        assert result is True
        content = env_file.read_text()
        assert "TO_DELETE" not in content
        assert "KEEP" in content

    def test_env_delete_not_found(self, tmp_path):
        """Should return False when key not in file."""
        env_file = tmp_path / ".env"
        env_file.write_text("EXISTING=value\n")
        result = env_delete("MISSING", env_file)
        assert result is False

    def test_env_delete_file_not_exists(self, tmp_path):
        """Should return False when .env file doesn't exist."""
        env_file = tmp_path / ".env"
        result = env_delete("ANY_KEY", env_file)
        assert result is False

    def test_env_get_single_quotes(self, tmp_path):
        """Should handle single-quoted values."""
        env_file = tmp_path / ".env"
        env_file.write_text("SINGLE='single_value'\n")
        assert env_get("SINGLE", env_file) == "single_value"

    def test_env_get_with_comments(self, tmp_path):
        """Should skip comment lines."""
        env_file = tmp_path / ".env"
        env_file.write_text("# This is a comment\nKEY=value\n")
        assert env_get("KEY", env_file) == "value"

    def test_env_get_prefers_environment_over_file(self, tmp_path):
        """Should prefer environment variable over .env file."""
        env_file = tmp_path / ".env"
        env_file.write_text('KEY="file_value"\n')
        with patch.dict(os.environ, {"KEY": "env_value"}):
            assert env_get("KEY", env_file) == "env_value"


class TestKeychainBackend:
    """Tests for macOS keychain operations (mocked)."""

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_keychain_get_success(self, mock_run):
        """Should return password from keychain."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="my_password\n",
        )
        result = keychain_get("service", "account")
        assert result == "my_password"
        mock_run.assert_called_once()

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_keychain_get_not_found(self, mock_run):
        """Should return None when item not found."""
        from subprocess import CalledProcessError
        mock_run.side_effect = CalledProcessError(44, "security")
        result = keychain_get("missing", "account")
        assert result is None

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_keychain_set(self, mock_run):
        """Should store password in keychain."""
        mock_run.return_value = MagicMock(returncode=0)
        keychain_set("service", "account", "password")
        # Should call delete first, then add
        assert mock_run.call_count == 2

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_keychain_delete(self, mock_run):
        """Should delete item from keychain."""
        mock_run.return_value = MagicMock(returncode=0)
        result = keychain_delete("service", "account")
        assert result is True

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_keychain_delete_not_found(self, mock_run):
        """Should return False when item not found."""
        mock_run.return_value = MagicMock(returncode=44)
        result = keychain_delete("missing", "account")
        assert result is False

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_keychain_set_failure(self, mock_run):
        """Should raise error when add fails."""
        # First call (delete) succeeds, second call (add) fails
        mock_run.side_effect = [
            MagicMock(returncode=0),  # delete
            MagicMock(returncode=1, stderr="error message"),  # add fails
        ]
        with pytest.raises(SystemExit) as exc_info:
            keychain_set("service", "account", "password")
        assert exc_info.value.code == 1


class TestOpBackend:
    """Tests for 1Password operations (mocked)."""

    def test_get_op_accounts_default(self):
        """Should return default account order."""
        with patch.dict(os.environ, {}, clear=True):
            # Clear RUFFLY_OP_ACCOUNTS if it exists
            os.environ.pop("RUFFLY_OP_ACCOUNTS", None)
            accounts = get_op_accounts()
            assert accounts[0] == "team.1password.com"
            assert accounts[1] == "my.1password.com"

    def test_get_op_accounts_from_env(self):
        """Should respect RUFFLY_OP_ACCOUNTS env var."""
        with patch.dict(os.environ, {"RUFFLY_OP_ACCOUNTS": "custom.1password.com,other.1password.com"}):
            accounts = get_op_accounts()
            assert accounts == ["custom.1password.com", "other.1password.com"]

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_op_get_tries_accounts_in_order(self, mock_run):
        """Should try team account first, then personal."""
        from subprocess import CalledProcessError

        # First call fails (raises exception due to check=True), second succeeds
        success_mock = MagicMock()
        success_mock.stdout = "secret_value"
        mock_run.side_effect = [
            CalledProcessError(1, "op"),  # team fails
            success_mock,  # my succeeds
        ]

        value, account = op_get("test_item")

        assert value == "secret_value"
        assert account == "my.1password.com"
        assert mock_run.call_count == 2

        # Verify first call was to team
        first_call_args = mock_run.call_args_list[0][0][0]
        assert "team.1password.com" in first_call_args

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_op_get_returns_first_found(self, mock_run):
        """Should return value from first account that has it."""
        success_mock = MagicMock()
        success_mock.stdout = "team_secret"
        mock_run.return_value = success_mock

        value, account = op_get("test_item")

        assert value == "team_secret"
        assert account == "team.1password.com"
        # Should only call once since first account succeeded
        assert mock_run.call_count == 1

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_op_get_not_found(self, mock_run):
        """Should return None when item not found in any account."""
        from subprocess import CalledProcessError

        mock_run.side_effect = CalledProcessError(1, "op")

        value, account = op_get("missing_item")

        assert value is None
        assert account is None

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_op_set_uses_first_account(self, mock_run):
        """Should use first account by default for set."""
        mock_run.return_value = MagicMock(returncode=0, stdout="{}")
        op_set("item", "value")

        call_args = mock_run.call_args[0][0]
        assert "team.1password.com" in call_args

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_op_set_creates_when_edit_fails(self, mock_run):
        """Should create item when edit fails (item doesn't exist)."""
        # First call (edit) fails, second call (create) succeeds
        mock_run.side_effect = [
            MagicMock(returncode=1, stderr="item not found"),  # edit fails
            MagicMock(returncode=0, stdout="{}"),  # create succeeds
        ]
        op_set("new_item", "value")
        assert mock_run.call_count == 2
        # Second call should be create
        create_args = mock_run.call_args_list[1][0][0]
        assert "create" in create_args

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_op_set_with_vault(self, mock_run):
        """Should pass vault parameter to 1Password."""
        mock_run.return_value = MagicMock(returncode=0, stdout="{}")
        op_set("item", "value", vault="MyVault")
        call_args = mock_run.call_args[0][0]
        assert "--vault" in call_args
        assert "MyVault" in call_args

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_op_delete_success(self, mock_run):
        """Should delete item from 1Password."""
        mock_run.return_value = MagicMock(returncode=0)
        result = op_delete("item_to_delete")
        assert result is True

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_op_delete_not_found(self, mock_run):
        """Should return False when item not found in any account."""
        mock_run.return_value = MagicMock(returncode=1)
        result = op_delete("missing_item")
        assert result is False

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_op_delete_with_vault_and_account(self, mock_run):
        """Should pass vault and account parameters."""
        mock_run.return_value = MagicMock(returncode=0)
        result = op_delete("item", vault="MyVault", account="my.1password.com")
        assert result is True
        call_args = mock_run.call_args[0][0]
        assert "--vault" in call_args
        assert "my.1password.com" in call_args

    @patch("ruffly_utils.credentials.creds.subprocess.run")
    def test_op_get_with_vault(self, mock_run):
        """Should pass vault parameter when specified."""
        success_mock = MagicMock()
        success_mock.stdout = "secret"
        mock_run.return_value = success_mock
        value, account = op_get("item", vault="MyVault")
        assert value == "secret"
        call_args = mock_run.call_args[0][0]
        assert "--vault" in call_args


class TestCLI:
    """Integration tests for CLI commands."""

    def setup_method(self):
        self.runner = CliRunner()

    def test_get_from_env(self, tmp_path):
        """CLI should get credential from .env."""
        env_file = tmp_path / ".env"
        env_file.write_text('TEST_CRED="env_value"\n')

        with self.runner.isolated_filesystem(temp_dir=tmp_path):
            result = self.runner.invoke(cli, ["get", "TEST_CRED", "--store", "env", "--env-file", str(env_file)])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["value"] == "env_value"
        assert data["store"] == "env"

    def test_set_to_env(self, tmp_path):
        """CLI should set credential in .env."""
        env_file = tmp_path / ".env"

        result = self.runner.invoke(cli, ["set", "NEW_CRED", "new_value", "--store", "env", "--env-file", str(env_file)])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["saved"] is True
        assert 'NEW_CRED="new_value"' in env_file.read_text()

    @patch("ruffly_utils.credentials.creds.keychain_get")
    def test_get_from_keychain(self, mock_keychain_get):
        """CLI should get credential from keychain."""
        mock_keychain_get.return_value = "keychain_value"

        result = self.runner.invoke(cli, ["get", "MY_SECRET", "--store", "keychain"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["value"] == "keychain_value"
        assert data["store"] == "keychain"

    @patch("ruffly_utils.credentials.creds.op_get")
    def test_get_from_1password_shows_account(self, mock_op_get):
        """CLI should show which 1Password account the credential came from."""
        mock_op_get.return_value = ("op_value", "team.1password.com")

        result = self.runner.invoke(cli, ["get", "API_KEY", "--store", "1password"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["value"] == "op_value"
        assert data["account"] == "team.1password.com"

    def test_get_not_found(self, tmp_path):
        """CLI should return error when credential not found."""
        env_file = tmp_path / ".env"
        env_file.write_text("")

        result = self.runner.invoke(cli, ["get", "MISSING", "--store", "env", "--env-file", str(env_file)])

        assert result.exit_code == 1
        # Error output goes to stderr
        assert "not found" in result.output or "error" in result.output.lower()

    @patch("ruffly_utils.credentials.creds.op_get")
    @patch("ruffly_utils.credentials.creds.keychain_get")
    def test_which_shows_all_stores(self, mock_keychain_get, mock_op_get, tmp_path):
        """CLI which command should show all stores containing credential."""
        env_file = tmp_path / ".env"
        env_file.write_text('MULTI_CRED="env_value"\n')
        mock_keychain_get.return_value = "keychain_value"
        mock_op_get.return_value = ("op_value", "team.1password.com")

        with patch.dict(os.environ, {"MULTI_CRED": "env_value"}):
            result = self.runner.invoke(cli, ["which", "MULTI_CRED"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "env" in data["found_in"]
        assert "keychain" in data["found_in"]

    @patch("ruffly_utils.credentials.creds.op_get")
    @patch("ruffly_utils.credentials.creds.keychain_get")
    def test_which_shows_1password_accounts(self, mock_keychain_get, mock_op_get):
        """CLI which should show which 1Password accounts have credential."""
        mock_keychain_get.return_value = None

        # Mock op_get to return value for specific accounts
        def op_get_side_effect(name, account=None):
            if account == "team.1password.com":
                return ("value", "team.1password.com")
            return (None, None)

        mock_op_get.side_effect = op_get_side_effect

        result = self.runner.invoke(cli, ["which", "OP_CRED"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "1password" in data["found_in"]
        assert "1password_accounts" in data
        assert "team.1password.com" in data["1password_accounts"]

    def test_delete_from_env(self, tmp_path):
        """CLI should delete credential from .env file."""
        env_file = tmp_path / ".env"
        env_file.write_text('TO_DELETE="value"\n')

        result = self.runner.invoke(
            cli, ["delete", "TO_DELETE", "--store", "env", "--env-file", str(env_file)]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "env" in data["deleted_from"]
        assert "TO_DELETE" not in env_file.read_text()

    @patch("ruffly_utils.credentials.creds.keychain_delete")
    def test_delete_from_keychain(self, mock_keychain_delete):
        """CLI should delete credential from keychain."""
        mock_keychain_delete.return_value = True

        result = self.runner.invoke(cli, ["delete", "MY_SECRET", "--store", "keychain"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "keychain" in data["deleted_from"]

    @patch("ruffly_utils.credentials.creds.op_delete")
    def test_delete_from_1password(self, mock_op_delete):
        """CLI should delete credential from 1Password."""
        mock_op_delete.return_value = True

        result = self.runner.invoke(cli, ["delete", "API_KEY", "--store", "1password"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "1password" in data["deleted_from"]

    @patch("ruffly_utils.credentials.creds.op_delete")
    @patch("ruffly_utils.credentials.creds.keychain_delete")
    def test_delete_from_all_stores(self, mock_keychain_delete, mock_op_delete, tmp_path):
        """CLI should delete credential from all stores when no --store specified."""
        env_file = tmp_path / ".env"
        env_file.write_text('MULTI_CRED="value"\n')
        mock_keychain_delete.return_value = True
        mock_op_delete.return_value = True

        result = self.runner.invoke(
            cli, ["delete", "MULTI_CRED", "--env-file", str(env_file)]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "env" in data["deleted_from"]
        assert "keychain" in data["deleted_from"]
        assert "1password" in data["deleted_from"]

    def test_delete_not_found(self, tmp_path):
        """CLI should return error when credential not found in any store."""
        env_file = tmp_path / ".env"
        env_file.write_text("")

        result = self.runner.invoke(
            cli, ["delete", "MISSING", "--store", "env", "--env-file", str(env_file)]
        )

        assert result.exit_code == 1
        assert "not found" in result.output.lower()

    @patch("ruffly_utils.credentials.creds.keychain_set")
    def test_set_to_keychain(self, mock_keychain_set):
        """CLI should store credential in keychain by default."""
        result = self.runner.invoke(cli, ["set", "NEW_SECRET", "secret_value"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["saved"] is True
        assert data["store"] == "keychain"
        mock_keychain_set.assert_called_once()

    @patch("ruffly_utils.credentials.creds.op_set")
    def test_set_to_1password(self, mock_op_set):
        """CLI should store credential in 1Password with --store option."""
        result = self.runner.invoke(
            cli, ["set", "API_KEY", "key_value", "--store", "1password"]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["saved"] is True
        assert data["store"] == "1password"
        mock_op_set.assert_called_once()

    @patch("ruffly_utils.credentials.creds.op_get")
    @patch("ruffly_utils.credentials.creds.keychain_get")
    def test_get_checks_stores_in_order(self, mock_keychain_get, mock_op_get, tmp_path):
        """CLI should check stores in order: env -> keychain -> 1password."""
        env_file = tmp_path / ".env"
        env_file.write_text("")  # Empty .env - not found in env
        mock_keychain_get.return_value = None  # Not in keychain
        mock_op_get.return_value = ("op_value", "team.1password.com")  # Found in 1Password

        result = self.runner.invoke(
            cli, ["get", "API_KEY", "--env-file", str(env_file)]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["value"] == "op_value"
        assert data["store"] == "1password"

    @patch("ruffly_utils.credentials.creds.op_get")
    @patch("ruffly_utils.credentials.creds.keychain_get")
    def test_get_keychain_takes_precedence_over_1password(
        self, mock_keychain_get, mock_op_get, tmp_path
    ):
        """CLI should use keychain value when found before checking 1Password."""
        env_file = tmp_path / ".env"
        env_file.write_text("")  # Empty .env
        mock_keychain_get.return_value = "keychain_value"
        mock_op_get.return_value = ("op_value", "team.1password.com")

        result = self.runner.invoke(
            cli, ["get", "API_KEY", "--env-file", str(env_file)]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["value"] == "keychain_value"
        assert data["store"] == "keychain"
        # 1Password should not be checked since keychain had the value
        mock_op_get.assert_not_called()

    def test_which_not_found_anywhere(self):
        """CLI which should return empty found_in when credential not found."""
        with patch.dict(os.environ, {}, clear=False):
            with patch("ruffly_utils.credentials.creds.keychain_get", return_value=None):
                with patch("ruffly_utils.credentials.creds.op_get", return_value=(None, None)):
                    result = self.runner.invoke(cli, ["which", "NONEXISTENT"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["found_in"] == []
