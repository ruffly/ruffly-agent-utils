"""Tests for ruffly-slack CLI."""

import json
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.slack.slack_utils import (
    cli,
    error_exit,
    format_channel,
    format_message,
    format_timestamp,
    format_user,
    output,
)


@pytest.fixture
def runner():
    """Create a CLI test runner."""
    return CliRunner()


@pytest.fixture
def mock_slack_client():
    """Create a mock Slack WebClient."""
    client = MagicMock()
    return client


class TestHelpers:
    """Tests for helper functions."""

    def test_output_prints_json(self, capsys):
        """Test that output prints valid JSON."""
        data = {"key": "value", "count": 42}
        output(data)
        captured = capsys.readouterr()
        assert json.loads(captured.out) == data

    def test_error_exit_raises_system_exit(self):
        """Test that error_exit raises SystemExit."""
        with pytest.raises(SystemExit) as exc_info:
            error_exit("Test error")
        assert exc_info.value.code == 1

    def test_format_timestamp(self):
        """Test timestamp formatting."""
        result = format_timestamp("1705312800.000000")
        assert "2024" in result or "2025" in result  # Depends on timezone

    def test_format_message(self):
        """Test message formatting."""
        message = {
            "ts": "1705312800.000000",
            "user": "U123",
            "text": "Hello world",
            "type": "message",
            "thread_ts": None,
            "reactions": [{"name": "thumbsup", "count": 2}],
        }

        result = format_message(message)

        assert result["ts"] == "1705312800.000000"
        assert result["user"] == "U123"
        assert result["text"] == "Hello world"
        assert result["reactions"][0]["name"] == "thumbsup"

    def test_format_channel(self):
        """Test channel formatting."""
        channel = {
            "id": "C123",
            "name": "general",
            "is_channel": True,
            "is_private": False,
            "is_member": True,
            "is_archived": False,
            "topic": {"value": "General discussion"},
            "purpose": {"value": "Company-wide announcements"},
            "num_members": 50,
            "created": 1609459200,
        }

        result = format_channel(channel)

        assert result["id"] == "C123"
        assert result["name"] == "general"
        assert result["is_private"] is False
        assert result["topic"] == "General discussion"

    def test_format_user(self):
        """Test user formatting."""
        user = {
            "id": "U123",
            "name": "johndoe",
            "real_name": "John Doe",
            "profile": {
                "display_name": "John",
                "email": "john@example.com",
                "title": "Engineer",
                "status_text": "Working",
                "status_emoji": ":computer:",
            },
            "is_admin": False,
            "is_bot": False,
            "tz": "America/New_York",
        }

        result = format_user(user)

        assert result["id"] == "U123"
        assert result["name"] == "johndoe"
        assert result["email"] == "john@example.com"
        assert result["display_name"] == "John"


class TestAuthCommands:
    """Tests for auth CLI commands.

    Note: Auth commands were refactored to support multi-workspace.
    Commands are now: auth add, auth list, auth use, auth remove, auth status.
    """

    @patch("ruffly_utils.slack.slack_utils.get_workspace_list")
    def test_auth_list(self, mock_list, runner):
        """Test auth list command."""
        mock_list.return_value = [
            {"team_id": "T123", "team_name": "Team 1", "is_default": True},
        ]

        result = runner.invoke(cli, ["auth", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 1

    @patch("ruffly_utils.slack.slack_utils.get_active_workspace_id")
    def test_auth_status_no_workspaces(self, mock_active, runner):
        """Test auth status when no workspaces configured."""
        mock_active.return_value = None

        result = runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["configured"] is False


class TestChannelsCommands:
    """Tests for channels CLI commands."""

    def test_channels_list(self, runner, mock_slack_client):
        """Test channels list command with pagination."""
        # Mock returns channels with empty next_cursor to stop pagination
        mock_slack_client.conversations_list.return_value = {
            "channels": [
                {
                    "id": "C123",
                    "name": "general",
                    "is_channel": True,
                    "is_private": False,
                }
            ],
            "response_metadata": {"next_cursor": ""},
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            # Use --no-cache to avoid stale cache data
            result = runner.invoke(cli, ["channels", "list", "--no-cache"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "channels" in data
        assert data["count"] == 1
        assert data["paginated"] is True

    def test_channels_list_with_all_flag(self, runner, mock_slack_client):
        """Test channels list with --all flag for full pagination."""
        # Simulate two pages of results
        mock_slack_client.conversations_list.side_effect = [
            {
                "channels": [{"id": "C1", "name": "channel1", "is_channel": True, "is_private": False}],
                "response_metadata": {"next_cursor": "cursor_page2"},
            },
            {
                "channels": [{"id": "C2", "name": "channel2", "is_channel": True, "is_private": False}],
                "response_metadata": {"next_cursor": ""},
            },
        ]

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "list", "--all", "--no-cache"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 2
        assert data["paginated"] is True

    def test_channels_info(self, runner, mock_slack_client):
        """Test channels info command."""
        mock_slack_client.conversations_info.return_value = {
            "channel": {
                "id": "C123",
                "name": "general",
                "is_channel": True,
                "is_private": False,
                "topic": {"value": "General discussion"},
            }
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "info", "C123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "C123"
        assert data["name"] == "general"

    def test_channels_history(self, runner, mock_slack_client):
        """Test channels history command."""
        mock_slack_client.conversations_history.return_value = {
            "messages": [
                {
                    "ts": "1705312800.000000",
                    "user": "U123",
                    "text": "Hello",
                    "type": "message",
                }
            ],
            "has_more": False,
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "history", "C123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "messages" in data
        assert data["count"] == 1

    def test_channels_join(self, runner, mock_slack_client):
        """Test channels join command."""
        mock_slack_client.conversations_join.return_value = {
            "channel": {"id": "C123", "name": "general"}
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "join", "C123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["joined"] is True


class TestMessagesCommands:
    """Tests for messages CLI commands."""

    def test_messages_send(self, runner, mock_slack_client):
        """Test messages send command."""
        mock_slack_client.chat_postMessage.return_value = {
            "channel": "C123",
            "ts": "1705312800.000000",
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["messages", "send", "C123", "Hello world"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["sent"] is True
        assert data["text"] == "Hello world"

    def test_messages_update(self, runner, mock_slack_client):
        """Test messages update command."""
        mock_slack_client.chat_update.return_value = {
            "channel": "C123",
            "ts": "1705312800.000000",
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, [
                "messages", "update", "C123", "1705312800.000000", "Updated text"
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["updated"] is True

    def test_messages_delete(self, runner, mock_slack_client):
        """Test messages delete command."""
        mock_slack_client.chat_delete.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, [
                "messages", "delete", "C123", "1705312800.000000", "--confirm"
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "message"

    def test_messages_thread(self, runner, mock_slack_client):
        """Test messages thread command."""
        mock_slack_client.conversations_replies.return_value = {
            "messages": [
                {"ts": "1705312800.000000", "text": "Parent", "user": "U123"},
                {"ts": "1705312801.000000", "text": "Reply", "user": "U456"},
            ]
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, [
                "messages", "thread", "C123", "1705312800.000000"
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 2


class TestReactionsCommands:
    """Tests for reactions CLI commands."""

    def test_reactions_add(self, runner, mock_slack_client):
        """Test reactions add command."""
        mock_slack_client.reactions_add.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, [
                "reactions", "add", "C123", "1705312800.000000", "thumbsup"
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["added"] is True
        assert data["emoji"] == "thumbsup"

    def test_reactions_remove(self, runner, mock_slack_client):
        """Test reactions remove command."""
        mock_slack_client.reactions_remove.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, [
                "reactions", "remove", "C123", "1705312800.000000", ":thumbsup:", "--confirm"
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "remove"
        assert data["resource_type"] == "reaction"


class TestUsersCommands:
    """Tests for users CLI commands."""

    def test_users_list(self, runner, mock_slack_client):
        """Test users list command."""
        mock_slack_client.users_list.return_value = {
            "members": [
                {
                    "id": "U123",
                    "name": "johndoe",
                    "real_name": "John Doe",
                    "deleted": False,
                    "is_bot": False,
                    "profile": {"email": "john@example.com"},
                }
            ]
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            # Use --no-cache to avoid stale cache data
            result = runner.invoke(cli, ["users", "list", "--no-cache"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "users" in data
        assert data["count"] == 1

    def test_users_info(self, runner, mock_slack_client):
        """Test users info command."""
        mock_slack_client.users_info.return_value = {
            "user": {
                "id": "U123",
                "name": "johndoe",
                "real_name": "John Doe",
                "profile": {"email": "john@example.com"},
            }
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["users", "info", "U123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "U123"

    def test_users_lookup(self, runner, mock_slack_client):
        """Test users lookup command."""
        mock_slack_client.users_lookupByEmail.return_value = {
            "user": {
                "id": "U123",
                "name": "johndoe",
                "profile": {"email": "john@example.com"},
            }
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["users", "lookup", "john@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "U123"


class TestStatusCommands:
    """Tests for status CLI commands."""

    def test_status_set(self, runner, mock_slack_client):
        """Test status set command."""
        mock_slack_client.users_profile_set.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, [
                "status", "set", "Working from home", "--emoji", ":house:"
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["set"] is True
        assert data["status_text"] == "Working from home"

    def test_status_clear(self, runner, mock_slack_client):
        """Test status clear command."""
        mock_slack_client.users_profile_set.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["status", "clear", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "clear"
        assert data["resource_type"] == "status"


class TestSearchCommand:
    """Tests for search command."""

    def test_search_messages(self, runner, mock_slack_client):
        """Test search messages command."""
        mock_slack_client.search_messages.return_value = {
            "messages": {
                "matches": [
                    {
                        "channel": {"id": "C123", "name": "general"},
                        "user": "U123",
                        "text": "Hello world",
                        "ts": "1705312800.000000",
                    }
                ],
                "total": 1,
            }
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["search", "hello"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["query"] == "hello"
        assert data["count"] == 1


class TestDMCommands:
    """Tests for DM CLI commands."""

    def test_dm_send(self, runner, mock_slack_client):
        """Test dm send command."""
        mock_slack_client.conversations_open.return_value = {
            "channel": {"id": "D123"}
        }
        mock_slack_client.chat_postMessage.return_value = {
            "channel": "D123",
            "ts": "1705312800.000000",
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["dm", "send", "U123", "Hello"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["sent"] is True


class TestTestCommand:
    """Tests for test command."""

    def test_test_connection_success(self, runner, mock_slack_client):
        """Test successful connection test."""
        mock_slack_client.auth_test.return_value = {
            "user": "johndoe",
            "user_id": "U123",
            "team": "My Team",
            "team_id": "T123",
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["test"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["status"] == "connected"
        assert data["user"] == "johndoe"


class TestChannelManagementCommands:
    """Tests for channel management commands."""

    def test_channels_create(self, runner, mock_slack_client):
        """Test channels create command."""
        mock_slack_client.conversations_create.return_value = {
            "channel": {"id": "C789", "name": "new-channel"}
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "create", "new-channel"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True

    def test_channels_create_private(self, runner, mock_slack_client):
        """Test creating a private channel."""
        mock_slack_client.conversations_create.return_value = {
            "channel": {"id": "G789", "name": "private-channel", "is_private": True}
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "create", "private-channel", "--private"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True

    def test_channels_archive(self, runner, mock_slack_client):
        """Test channels archive command."""
        mock_slack_client.conversations_archive.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "archive", "C123", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "archive"
        assert data["resource_type"] == "channel"

    def test_channels_unarchive(self, runner, mock_slack_client):
        """Test channels unarchive command."""
        mock_slack_client.conversations_unarchive.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "unarchive", "C123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["unarchived"] is True

    def test_channels_rename(self, runner, mock_slack_client):
        """Test channels rename command."""
        mock_slack_client.conversations_rename.return_value = {
            "channel": {"id": "C123", "name": "new-name"}
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "rename", "C123", "new-name"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["renamed"] is True

    def test_channels_set_topic(self, runner, mock_slack_client):
        """Test channels set-topic command."""
        mock_slack_client.conversations_setTopic.return_value = {"topic": "New topic"}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "set-topic", "C123", "New topic"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["set"] is True

    def test_channels_set_purpose(self, runner, mock_slack_client):
        """Test channels set-purpose command."""
        mock_slack_client.conversations_setPurpose.return_value = {"purpose": "New purpose"}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "set-purpose", "C123", "New purpose"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["set"] is True

    def test_channels_invite(self, runner, mock_slack_client):
        """Test channels invite command."""
        mock_slack_client.conversations_invite.return_value = {
            "channel": {"id": "C123", "name": "general"}
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "invite", "C123", "U456"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["invited"] is True
        assert data["user"] == "U456"

    def test_channels_kick(self, runner, mock_slack_client):
        """Test channels kick command."""
        mock_slack_client.conversations_kick.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "kick", "C123", "U456"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["kicked"] is True
        assert data["user"] == "U456"

    def test_channels_leave(self, runner, mock_slack_client):
        """Test channels leave command."""
        mock_slack_client.conversations_leave.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "leave", "C123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["left"] is True

    def test_channels_members(self, runner, mock_slack_client):
        """Test channels members command."""
        mock_slack_client.conversations_members.return_value = {
            "members": ["U123", "U456"]
        }
        mock_slack_client.users_info.side_effect = [
            {"user": {"id": "U123", "name": "user1", "profile": {}}},
            {"user": {"id": "U456", "name": "user2", "profile": {}}},
        ]

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "members", "C123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 2

    def test_channels_mark(self, runner, mock_slack_client):
        """Test channels mark command."""
        mock_slack_client.conversations_mark.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "mark", "C123", "1705312800.000000"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["marked"] is True


class TestFilesCommands:
    """Tests for files CLI commands."""

    def test_files_list(self, runner, mock_slack_client):
        """Test files list command."""
        mock_slack_client.files_list.return_value = {
            "files": [
                {
                    "id": "F123",
                    "name": "document.pdf",
                    "title": "Document",
                    "mimetype": "application/pdf",
                    "size": 102400,
                }
            ]
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["files", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 1
        assert data["files"][0]["id"] == "F123"

    def test_files_info(self, runner, mock_slack_client):
        """Test files info command."""
        mock_slack_client.files_info.return_value = {
            "file": {
                "id": "F123",
                "name": "document.pdf",
                "title": "Document",
                "mimetype": "application/pdf",
                "size": 102400,
                "user": "U123",
            }
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["files", "info", "F123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "F123"
        assert data["name"] == "document.pdf"

    def test_files_delete(self, runner, mock_slack_client):
        """Test files delete command."""
        mock_slack_client.files_delete.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["files", "delete", "F123", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "file"


class TestRemindersCommands:
    """Tests for reminders CLI commands."""

    def test_reminders_list(self, runner, mock_slack_client):
        """Test reminders list command."""
        mock_slack_client.reminders_list.return_value = {
            "reminders": [
                {"id": "Rm123", "text": "Review PR", "time": 1705320000}
            ]
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["reminders", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 1
        assert data["reminders"][0]["id"] == "Rm123"

    def test_reminders_add(self, runner, mock_slack_client):
        """Test reminders add command."""
        mock_slack_client.reminders_add.return_value = {
            "reminder": {"id": "Rm123", "text": "Review PR", "time": 1705320000}
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["reminders", "add", "Review PR", "in 2 hours"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["reminder_id"] == "Rm123"

    def test_reminders_delete(self, runner, mock_slack_client):
        """Test reminders delete command."""
        mock_slack_client.reminders_delete.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["reminders", "delete", "Rm123", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "reminder"


class TestScheduledMessagesCommands:
    """Tests for scheduled messages CLI commands."""

    def test_scheduled_list(self, runner, mock_slack_client):
        """Test scheduled list command."""
        mock_slack_client.chat_scheduledMessages_list.return_value = {
            "scheduled_messages": [
                {"id": "Q123", "channel_id": "C123", "post_at": 1705395600, "text": "Good morning"}
            ]
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["scheduled", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 1
        assert data["scheduled_messages"][0]["id"] == "Q123"

    def test_scheduled_send(self, runner, mock_slack_client):
        """Test scheduled send command."""
        mock_slack_client.chat_scheduleMessage.return_value = {
            "scheduled_message_id": "Q123",
            "channel": "C123",
            "post_at": 1705395600,
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["scheduled", "send", "C123", "Hello", "1705395600"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["scheduled"] is True
        assert data["scheduled_message_id"] == "Q123"

    def test_scheduled_delete(self, runner, mock_slack_client):
        """Test scheduled delete command."""
        mock_slack_client.chat_deleteScheduledMessage.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["scheduled", "delete", "C123", "Q123", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "scheduled_message"


class TestPinsCommands:
    """Tests for pins CLI commands."""

    def test_pins_add(self, runner, mock_slack_client):
        """Test pins add command."""
        mock_slack_client.pins_add.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["pins", "add", "C123", "1705312800.000000"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["pinned"] is True

    def test_pins_remove(self, runner, mock_slack_client):
        """Test pins remove command."""
        mock_slack_client.pins_remove.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["pins", "remove", "C123", "1705312800.000000", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "remove"
        assert data["resource_type"] == "pin"

    def test_pins_list(self, runner, mock_slack_client):
        """Test pins list command."""
        mock_slack_client.pins_list.return_value = {
            "items": [
                {
                    "type": "message",
                    "created": 1705312800,
                    "created_by": "U123",
                    "message": {"ts": "1705312800.000000", "text": "Important", "user": "U123"}
                }
            ]
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["pins", "list", "C123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 1
        assert data["pins"][0]["type"] == "message"


class TestStarsCommands:
    """Tests for stars CLI commands."""

    def test_stars_add_message(self, runner, mock_slack_client):
        """Test stars add for a message."""
        mock_slack_client.stars_add.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["stars", "add", "-c", "C123", "-t", "1705312800.000000"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["starred"] is True

    def test_stars_add_file(self, runner, mock_slack_client):
        """Test stars add for a file."""
        mock_slack_client.stars_add.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["stars", "add", "-f", "F123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["starred"] is True

    def test_stars_remove(self, runner, mock_slack_client):
        """Test stars remove command."""
        mock_slack_client.stars_remove.return_value = {}

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, [
                "stars", "remove", "-c", "C123", "-t", "1705312800.000000", "--confirm"
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "remove"
        assert data["resource_type"] == "star"

    def test_stars_list(self, runner, mock_slack_client):
        """Test stars list command."""
        mock_slack_client.stars_list.return_value = {
            "items": [
                {
                    "type": "message",
                    "channel": "C123",
                    "message": {"ts": "1705312800.000000", "text": "Important", "user": "U123"}
                }
            ]
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["stars", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 1


class TestBlockKitCommands:
    """Tests for Block Kit message commands."""

    def test_send_blocks(self, runner, mock_slack_client):
        """Test messages send-blocks command."""
        mock_slack_client.chat_postMessage.return_value = {
            "channel": "C123",
            "ts": "1705312800.000000",
        }

        blocks = '[{"type":"section","text":{"type":"mrkdwn","text":"Hello"}}]'
        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["messages", "send-blocks", "C123", "-b", blocks])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["sent"] is True

    def test_send_blocks_invalid_json(self, runner, mock_slack_client):
        """Test send-blocks with invalid JSON."""
        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["messages", "send-blocks", "C123", "-b", "not-json"])

        assert result.exit_code == 1

    def test_update_blocks(self, runner, mock_slack_client):
        """Test messages update-blocks command."""
        mock_slack_client.chat_update.return_value = {
            "channel": "C123",
            "ts": "1705312800.000000",
        }

        blocks = '[{"type":"section","text":{"type":"mrkdwn","text":"Updated"}}]'
        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, [
                "messages", "update-blocks", "C123", "1705312800.000000", "-b", blocks
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["updated"] is True


class TestPaginationCommands:
    """Tests for pagination commands."""

    def test_page_channels(self, runner, mock_slack_client):
        """Test page channels command."""
        mock_slack_client.conversations_list.return_value = {
            "channels": [{"id": "C123", "name": "general"}],
            "response_metadata": {"next_cursor": "abc123"},
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["page", "channels"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["has_more"] is True
        assert data["next_cursor"] == "abc123"

    def test_page_users(self, runner, mock_slack_client):
        """Test page users command."""
        mock_slack_client.users_list.return_value = {
            "members": [{"id": "U123", "name": "user1", "deleted": False, "is_bot": False, "profile": {}}],
            "response_metadata": {"next_cursor": "xyz789"},
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["page", "users"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["has_more"] is True

    def test_page_messages(self, runner, mock_slack_client):
        """Test page messages command."""
        mock_slack_client.conversations_history.return_value = {
            "messages": [{"ts": "1705312800.000000", "text": "Hello", "user": "U123"}],
            "response_metadata": {"next_cursor": "cursor123"},
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["page", "messages", "C123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["has_more"] is True

    def test_page_files(self, runner, mock_slack_client):
        """Test page files command."""
        mock_slack_client.files_list.return_value = {
            "files": [{"id": "F123", "name": "file.pdf"}],
            "paging": {"page": 1, "pages": 3, "total": 50},
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["page", "files"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["has_more"] is True
        assert data["pages"] == 3


class TestDMAdditionalCommands:
    """Additional tests for DM commands."""

    def test_dm_open(self, runner, mock_slack_client):
        """Test dm open command."""
        mock_slack_client.conversations_open.return_value = {
            "channel": {"id": "D123"}
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["dm", "open", "U123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["opened"] is True
        assert data["channel_id"] == "D123"

    def test_dm_history(self, runner, mock_slack_client):
        """Test dm history command."""
        mock_slack_client.conversations_open.return_value = {
            "channel": {"id": "D123"}
        }
        mock_slack_client.conversations_history.return_value = {
            "messages": [
                {"ts": "1705312800.000000", "text": "Hello", "user": "U123"}
            ]
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["dm", "history", "U123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 1


class TestStatusAdditionalCommands:
    """Additional tests for status commands."""

    def test_status_get(self, runner, mock_slack_client):
        """Test status get command."""
        mock_slack_client.auth_test.return_value = {"user_id": "U123"}
        mock_slack_client.users_info.return_value = {
            "user": {
                "profile": {
                    "status_text": "Working",
                    "status_emoji": ":computer:",
                    "status_expiration": 0,
                }
            }
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["status", "get"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["status_text"] == "Working"
        assert data["status_emoji"] == ":computer:"


class TestSearchAdditionalCommands:
    """Additional tests for search command."""

    def test_search_files(self, runner, mock_slack_client):
        """Test search files command."""
        mock_slack_client.search_files.return_value = {
            "files": {
                "matches": [
                    {
                        "id": "F123",
                        "name": "report.pdf",
                        "title": "Quarterly Report",
                        "filetype": "pdf",
                    }
                ],
                "total": 1,
            }
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["search", "report", "--type", "files"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["type"] == "files"
        assert data["count"] == 1


class TestReactionsListCommand:
    """Test for reactions list command."""

    def test_reactions_list(self, runner, mock_slack_client):
        """Test reactions list command."""
        mock_slack_client.reactions_get.return_value = {
            "message": {
                "ts": "1705312800.000000",
                "reactions": [
                    {"name": "thumbsup", "count": 3, "users": ["U1", "U2", "U3"]},
                    {"name": "heart", "count": 1, "users": ["U4"]},
                ]
            }
        }

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["reactions", "list", "C123", "1705312800.000000"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 2
        assert data["reactions"][0]["name"] == "thumbsup"


class TestSafetyDryRun:
    """Tests for safety dry-run functionality."""

    def test_messages_delete_dry_run(self, runner, mock_slack_client):
        """Test messages delete with dry-run."""
        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, [
                "messages", "delete", "C123", "1705312800.000000", "--dry-run"
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True
        assert data["operation"] == "delete"

    def test_files_delete_dry_run(self, runner, mock_slack_client):
        """Test files delete with dry-run."""
        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["files", "delete", "F123", "--dry-run"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True

    def test_channels_archive_dry_run(self, runner, mock_slack_client):
        """Test channels archive with dry-run."""
        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "archive", "C123", "--dry-run"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True


class TestErrorHandling:
    """Tests for error handling."""

    def test_handle_channel_not_found(self, runner, mock_slack_client):
        """Test handling channel_not_found error."""
        from slack_sdk.errors import SlackApiError
        mock_slack_client.conversations_info.side_effect = SlackApiError(
            message="channel_not_found",
            response={"ok": False, "error": "channel_not_found"}
        )

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["channels", "info", "C999"])

        assert result.exit_code == 1
        assert "channel" in result.output.lower() or "not found" in result.output.lower()

    def test_handle_invalid_auth(self, runner, mock_slack_client):
        """Test handling invalid_auth error."""
        from slack_sdk.errors import SlackApiError
        mock_slack_client.auth_test.side_effect = SlackApiError(
            message="invalid_auth",
            response={"ok": False, "error": "invalid_auth"}
        )

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            result = runner.invoke(cli, ["test"])

        assert result.exit_code == 1

    def test_handle_rate_limit(self, runner, mock_slack_client):
        """Test handling ratelimited error."""
        from slack_sdk.errors import SlackApiError
        mock_slack_client.conversations_list.side_effect = SlackApiError(
            message="ratelimited",
            response={"ok": False, "error": "ratelimited"}
        )

        with patch(
            "ruffly_utils.slack.slack_utils.get_slack_client",
            return_value=mock_slack_client
        ):
            # Use --no-cache to bypass cache and trigger the API call
            result = runner.invoke(cli, ["channels", "list", "--no-cache"])

        assert result.exit_code == 1
        # Click mixes stderr into output by default
        assert "rate" in result.output.lower() or "limit" in result.output.lower()
