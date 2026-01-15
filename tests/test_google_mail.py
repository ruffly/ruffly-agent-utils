"""Tests for ruffly-google-mail CLI."""

import base64
import json
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.google_mail.mail_utils import (
    cli,
    create_message,
    decode_body,
    error_exit,
    format_label,
    format_message,
    format_thread,
    get_header,
    output,
)

# Test account for mocked API calls
TEST_ACCOUNT = "test@example.com"


@pytest.fixture
def runner():
    """Create a CLI test runner."""
    return CliRunner()


@pytest.fixture
def mock_gmail_service():
    """Create a mock Gmail service."""
    service = MagicMock()
    return service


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

    def test_get_header(self):
        """Test getting header value by name."""
        headers = [
            {"name": "From", "value": "sender@example.com"},
            {"name": "To", "value": "recipient@example.com"},
            {"name": "Subject", "value": "Test Subject"},
        ]

        assert get_header(headers, "From") == "sender@example.com"
        assert get_header(headers, "Subject") == "Test Subject"
        assert get_header(headers, "X-Missing") == ""

    def test_get_header_case_insensitive(self):
        """Test that header lookup is case-insensitive."""
        headers = [{"name": "Content-Type", "value": "text/plain"}]

        assert get_header(headers, "content-type") == "text/plain"
        assert get_header(headers, "CONTENT-TYPE") == "text/plain"

    def test_decode_body_simple(self):
        """Test decoding simple email body."""
        body_text = "Hello, World!"
        encoded = base64.urlsafe_b64encode(body_text.encode()).decode()

        payload = {"body": {"data": encoded}}
        result = decode_body(payload)

        assert result == body_text

    def test_decode_body_multipart(self):
        """Test decoding multipart email body."""
        body_text = "Plain text content"
        encoded = base64.urlsafe_b64encode(body_text.encode()).decode()

        payload = {
            "parts": [
                {"mimeType": "text/plain", "body": {"data": encoded}},
                {"mimeType": "text/html", "body": {"data": encoded}},
            ]
        }
        result = decode_body(payload)

        assert result == body_text

    def test_create_message(self):
        """Test creating an email message."""
        result = create_message(
            to="recipient@example.com",
            subject="Test Subject",
            body="Test body"
        )

        assert "raw" in result
        # Decode and verify
        decoded = base64.urlsafe_b64decode(result["raw"]).decode()
        assert "recipient@example.com" in decoded
        assert "Test Subject" in decoded

    def test_create_message_with_cc(self):
        """Test creating an email message with CC."""
        result = create_message(
            to="recipient@example.com",
            subject="Test Subject",
            body="Test body",
            cc="cc@example.com"
        )

        decoded = base64.urlsafe_b64decode(result["raw"]).decode()
        assert "cc@example.com" in decoded

    def test_format_message(self):
        """Test message formatting."""
        message = {
            "id": "msg-123",
            "threadId": "thread-456",
            "snippet": "Email preview...",
            "labelIds": ["INBOX", "UNREAD"],
            "sizeEstimate": 1024,
            "payload": {
                "headers": [
                    {"name": "From", "value": "sender@example.com"},
                    {"name": "To", "value": "recipient@example.com"},
                    {"name": "Subject", "value": "Test Subject"},
                    {"name": "Date", "value": "Mon, 15 Jan 2025 10:00:00 +0000"},
                ]
            }
        }

        result = format_message(message)

        assert result["id"] == "msg-123"
        assert result["thread_id"] == "thread-456"
        assert result["from"] == "sender@example.com"
        assert result["subject"] == "Test Subject"
        assert "INBOX" in result["labels"]

    def test_format_thread(self):
        """Test thread formatting."""
        thread = {
            "id": "thread-123",
            "snippet": "Thread preview...",
            "historyId": "12345",
        }

        result = format_thread(thread)

        assert result["id"] == "thread-123"
        assert result["snippet"] == "Thread preview..."

    def test_format_thread_with_messages(self):
        """Test thread formatting with messages."""
        thread = {
            "id": "thread-123",
            "snippet": "Thread preview...",
            "historyId": "12345",
            "messages": [
                {
                    "id": "msg-1",
                    "threadId": "thread-123",
                    "payload": {"headers": []},
                },
                {
                    "id": "msg-2",
                    "threadId": "thread-123",
                    "payload": {"headers": []},
                }
            ]
        }

        result = format_thread(thread, include_messages=True)

        assert result["message_count"] == 2
        assert len(result["messages"]) == 2

    def test_format_label(self):
        """Test label formatting."""
        label = {
            "id": "Label_123",
            "name": "Work",
            "type": "user",
            "messageListVisibility": "show",
            "labelListVisibility": "labelShow",
            "messagesTotal": 100,
            "messagesUnread": 5,
            "threadsTotal": 50,
            "threadsUnread": 3,
        }

        result = format_label(label)

        assert result["id"] == "Label_123"
        assert result["name"] == "Work"
        assert result["messages_total"] == 100
        assert result["messages_unread"] == 5


class TestAuthCommands:
    """Tests for auth CLI commands."""

    @patch("ruffly_utils.google_mail.mail_utils.list_accounts")
    def test_auth_status_no_accounts(self, mock_list_accounts, runner):
        """Test auth status when no accounts configured."""
        mock_list_accounts.return_value = []

        result = runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["logged_in"] is False

    @patch("ruffly_utils.google_mail.mail_utils.list_accounts")
    def test_auth_status_with_accounts(self, mock_list_accounts, runner):
        """Test auth status with configured accounts."""
        mock_list_accounts.return_value = [
            {"email": "user1@example.com"},
            {"email": "user2@example.com"},
        ]

        result = runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["logged_in"] is True
        assert data["count"] == 2

    def test_auth_login_redirects(self, runner):
        """Test auth login redirects to ruffly-google-auth."""
        result = runner.invoke(cli, ["auth", "login"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ruffly-google-auth" in data["message"]

    def test_auth_logout_redirects(self, runner):
        """Test auth logout redirects to ruffly-google-auth."""
        result = runner.invoke(cli, ["auth", "logout"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ruffly-google-auth" in data["message"]


class TestMessagesCommands:
    """Tests for messages CLI commands."""

    def test_messages_list(self, runner, mock_gmail_service):
        """Test messages list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "messages": [{"id": "msg-123", "threadId": "thread-456"}],
            "resultSizeEstimate": 1
        }
        mock_gmail_service.users.return_value.messages.return_value.list.return_value = mock_list

        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "msg-123",
            "threadId": "thread-456",
            "snippet": "Preview...",
            "payload": {
                "headers": [
                    {"name": "From", "value": "sender@example.com"},
                    {"name": "Subject", "value": "Test"},
                ]
            }
        }
        mock_gmail_service.users.return_value.messages.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["messages", "list", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "messages" in data
        assert data["count"] == 1

    def test_messages_get(self, runner, mock_gmail_service):
        """Test messages get command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "msg-123",
            "threadId": "thread-456",
            "snippet": "Preview...",
            "payload": {
                "headers": [
                    {"name": "From", "value": "sender@example.com"},
                    {"name": "Subject", "value": "Test Subject"},
                ],
                "body": {"data": base64.urlsafe_b64encode(b"Body text").decode()}
            }
        }
        mock_gmail_service.users.return_value.messages.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["messages", "get", "msg-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "msg-123"
        assert data["subject"] == "Test Subject"

    def test_messages_send(self, runner, mock_gmail_service):
        """Test messages send command."""
        mock_send = MagicMock()
        mock_send.execute.return_value = {
            "id": "sent-msg-123",
            "threadId": "thread-789"
        }
        mock_gmail_service.users.return_value.messages.return_value.send.return_value = mock_send

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, [
                "messages", "send",
                "recipient@example.com",
                "Test Subject",
                "Test body",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["sent"] is True
        assert data["to"] == "recipient@example.com"

    def test_messages_trash(self, runner, mock_gmail_service):
        """Test messages trash command."""
        mock_trash = MagicMock()
        mock_trash.execute.return_value = {}
        mock_gmail_service.users.return_value.messages.return_value.trash.return_value = mock_trash

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["messages", "trash", "msg-123", "--confirm", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "trash"
        assert data["resource_type"] == "message"

    def test_messages_mark_read(self, runner, mock_gmail_service):
        """Test messages mark-read command."""
        mock_modify = MagicMock()
        mock_modify.execute.return_value = {"id": "msg-123", "labelIds": ["INBOX"]}
        mock_gmail_service.users.return_value.messages.return_value.modify.return_value = mock_modify

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["messages", "mark-read", "msg-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["marked_read"] is True

    def test_messages_star(self, runner, mock_gmail_service):
        """Test messages star command."""
        mock_modify = MagicMock()
        mock_modify.execute.return_value = {"id": "msg-123", "labelIds": ["STARRED"]}
        mock_gmail_service.users.return_value.messages.return_value.modify.return_value = mock_modify

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["messages", "star", "msg-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["starred"] is True

    def test_messages_archive(self, runner, mock_gmail_service):
        """Test messages archive command."""
        mock_modify = MagicMock()
        mock_modify.execute.return_value = {"id": "msg-123", "labelIds": []}
        mock_gmail_service.users.return_value.messages.return_value.modify.return_value = mock_modify

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["messages", "archive", "msg-123", "--confirm", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "archive"
        assert data["resource_type"] == "message"


class TestThreadsCommands:
    """Tests for threads CLI commands."""

    def test_threads_list(self, runner, mock_gmail_service):
        """Test threads list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "threads": [{"id": "thread-123", "snippet": "Preview..."}]
        }
        mock_gmail_service.users.return_value.threads.return_value.list.return_value = mock_list

        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "thread-123",
            "snippet": "Preview...",
            "historyId": "12345"
        }
        mock_gmail_service.users.return_value.threads.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["threads", "list", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "threads" in data
        assert data["count"] == 1

    def test_threads_get(self, runner, mock_gmail_service):
        """Test threads get command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "thread-123",
            "snippet": "Preview...",
            "historyId": "12345",
            "messages": [
                {"id": "msg-1", "threadId": "thread-123", "payload": {"headers": []}},
                {"id": "msg-2", "threadId": "thread-123", "payload": {"headers": []}},
            ]
        }
        mock_gmail_service.users.return_value.threads.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["threads", "get", "thread-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "thread-123"
        assert data["message_count"] == 2

    def test_threads_trash(self, runner, mock_gmail_service):
        """Test threads trash command."""
        mock_trash = MagicMock()
        mock_trash.execute.return_value = {}
        mock_gmail_service.users.return_value.threads.return_value.trash.return_value = mock_trash

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["threads", "trash", "thread-123", "--confirm", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "trash"
        assert data["resource_type"] == "thread"


class TestLabelsCommands:
    """Tests for labels CLI commands."""

    def test_labels_list(self, runner, mock_gmail_service):
        """Test labels list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "labels": [
                {"id": "INBOX", "name": "INBOX", "type": "system"},
                {"id": "Label_1", "name": "Work", "type": "user"},
            ]
        }
        mock_gmail_service.users.return_value.labels.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["labels", "list", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "labels" in data
        assert data["count"] == 2

    def test_labels_create(self, runner, mock_gmail_service):
        """Test labels create command."""
        mock_create = MagicMock()
        mock_create.execute.return_value = {
            "id": "Label_new",
            "name": "New Label",
            "type": "user"
        }
        mock_gmail_service.users.return_value.labels.return_value.create.return_value = mock_create

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["labels", "create", "New Label", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["label"]["name"] == "New Label"


class TestDraftsCommands:
    """Tests for drafts CLI commands."""

    def test_drafts_list(self, runner, mock_gmail_service):
        """Test drafts list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "drafts": [{"id": "draft-123", "message": {"id": "msg-123"}}]
        }
        mock_gmail_service.users.return_value.drafts.return_value.list.return_value = mock_list

        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "draft-123",
            "message": {
                "id": "msg-123",
                "payload": {"headers": [{"name": "Subject", "value": "Draft Subject"}]}
            }
        }
        mock_gmail_service.users.return_value.drafts.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["drafts", "list", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "drafts" in data
        assert data["count"] == 1

    def test_drafts_create(self, runner, mock_gmail_service):
        """Test drafts create command."""
        mock_create = MagicMock()
        mock_create.execute.return_value = {"id": "draft-new"}
        mock_gmail_service.users.return_value.drafts.return_value.create.return_value = mock_create

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, [
                "drafts", "create",
                "recipient@example.com",
                "Draft Subject",
                "Draft body",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True

    def test_drafts_send(self, runner, mock_gmail_service):
        """Test drafts send command."""
        mock_send = MagicMock()
        mock_send.execute.return_value = {
            "id": "sent-msg-123",
            "threadId": "thread-456"
        }
        mock_gmail_service.users.return_value.drafts.return_value.send.return_value = mock_send

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["drafts", "send", "draft-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["sent"] is True


class TestSearchCommand:
    """Tests for search command."""

    def test_search_messages(self, runner, mock_gmail_service):
        """Test search command for messages."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "messages": [{"id": "msg-123"}]
        }
        mock_gmail_service.users.return_value.messages.return_value.list.return_value = mock_list

        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "msg-123",
            "payload": {"headers": [{"name": "Subject", "value": "Meeting"}]}
        }
        mock_gmail_service.users.return_value.messages.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["search", "subject:meeting", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["query"] == "subject:meeting"
        assert data["type"] == "messages"


class TestShortcutCommands:
    """Tests for shortcut commands."""

    def test_inbox_command(self, runner, mock_gmail_service):
        """Test inbox command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "messages": [{"id": "msg-123"}]
        }
        mock_gmail_service.users.return_value.messages.return_value.list.return_value = mock_list

        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "msg-123",
            "payload": {"headers": []}
        }
        mock_gmail_service.users.return_value.messages.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["inbox", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["label"] == "INBOX"

    def test_unread_command(self, runner, mock_gmail_service):
        """Test unread command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "messages": [{"id": "msg-123"}]
        }
        mock_gmail_service.users.return_value.messages.return_value.list.return_value = mock_list

        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "msg-123",
            "payload": {"headers": []}
        }
        mock_gmail_service.users.return_value.messages.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["unread", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["filter"] == "unread"


class TestTestCommand:
    """Tests for test command."""

    def test_test_connection_success(self, runner, mock_gmail_service):
        """Test successful connection test."""
        mock_profile = MagicMock()
        mock_profile.execute.return_value = {
            "emailAddress": "user@example.com",
            "messagesTotal": 1000,
            "threadsTotal": 500,
        }
        mock_gmail_service.users.return_value.getProfile.return_value = mock_profile

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["test", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["status"] == "connected"
        assert data["email"] == "user@example.com"


class TestBatchCommands:
    """Tests for batch operations."""

    def test_batch_trash_no_matches(self, runner, mock_gmail_service):
        """Test batch trash when no messages match query."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {"messages": []}
        mock_gmail_service.users.return_value.messages.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["batch", "trash", "-q", "from:nonexistent@example.com", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["trashed"] is False
        assert data["count"] == 0

    def test_batch_trash_with_matches(self, runner, mock_gmail_service):
        """Test batch trash with matching messages."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "messages": [{"id": "msg-1"}, {"id": "msg-2"}]
        }
        mock_gmail_service.users.return_value.messages.return_value.list.return_value = mock_list

        mock_batch_modify = MagicMock()
        mock_batch_modify.execute.return_value = {}
        mock_gmail_service.users.return_value.messages.return_value.batchModify.return_value = mock_batch_modify

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["batch", "trash", "-q", "from:test@example.com", "--confirm", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "trash"

    def test_batch_delete_dry_run(self, runner, mock_gmail_service):
        """Test batch delete with dry-run flag."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "messages": [{"id": "msg-1"}, {"id": "msg-2"}, {"id": "msg-3"}]
        }
        mock_gmail_service.users.return_value.messages.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["batch", "delete", "-q", "label:temp", "--dry-run", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True


class TestFiltersCommands:
    """Tests for filters commands."""

    def test_filters_list(self, runner, mock_gmail_service):
        """Test filters list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "filter": [
                {
                    "id": "filter-1",
                    "criteria": {"from": "sender@example.com"},
                    "action": {"addLabelIds": ["Label_1"]}
                }
            ]
        }
        mock_gmail_service.users.return_value.settings.return_value.filters.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["filters", "list", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "filters" in data
        assert data["count"] == 1

    def test_filters_create(self, runner, mock_gmail_service):
        """Test filters create command."""
        mock_create = MagicMock()
        mock_create.execute.return_value = {
            "id": "filter-new",
            "criteria": {"from": "test@example.com"},
            "action": {"addLabelIds": ["Work"]}
        }
        mock_gmail_service.users.return_value.settings.return_value.filters.return_value.create.return_value = mock_create

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, [
                "filters", "create",
                "--from", "test@example.com",
                "--add-label", "Work",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True

    def test_filters_create_missing_criteria(self, runner, mock_gmail_service):
        """Test filters create without criteria fails."""
        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, [
                "filters", "create",
                "--add-label", "Work",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 1


class TestSettingsCommands:
    """Tests for settings commands."""

    def test_settings_vacation_get(self, runner, mock_gmail_service):
        """Test getting vacation settings."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "enableAutoReply": True,
            "responseSubject": "Out of Office",
            "responseBodyPlainText": "I'm away",
        }
        mock_gmail_service.users.return_value.settings.return_value.getVacation.return_value = mock_get

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["settings", "vacation", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["enabled"] is True
        assert data["subject"] == "Out of Office"

    def test_settings_signature_get(self, runner, mock_gmail_service):
        """Test getting email signature."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "sendAs": [
                {"sendAsEmail": "user@example.com", "isPrimary": True, "signature": "Best regards"}
            ]
        }
        mock_gmail_service.users.return_value.settings.return_value.sendAs.return_value.list.return_value = mock_list

        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "sendAsEmail": "user@example.com",
            "signature": "Best regards",
            "displayName": "John Doe",
            "isPrimary": True,
        }
        mock_gmail_service.users.return_value.settings.return_value.sendAs.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["settings", "signature", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["signature"] == "Best regards"


class TestHistoryCommands:
    """Tests for history commands."""

    def test_history_start_id(self, runner, mock_gmail_service):
        """Test getting start history ID."""
        mock_profile = MagicMock()
        mock_profile.execute.return_value = {
            "historyId": "12345",
            "emailAddress": "user@example.com",
        }
        mock_gmail_service.users.return_value.getProfile.return_value = mock_profile

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["history", "start-id", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["history_id"] == "12345"

    def test_history_list(self, runner, mock_gmail_service):
        """Test listing history."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "history": [
                {
                    "id": "12346",
                    "messagesAdded": [{"message": {"id": "msg-new"}}]
                }
            ],
            "historyId": "12350",
        }
        mock_gmail_service.users.return_value.history.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["history", "list", "12345", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "history" in data
        assert data["count"] == 1


class TestAttachmentsCommands:
    """Tests for attachments commands."""

    def test_attachments_list(self, runner, mock_gmail_service):
        """Test listing attachments."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "msg-123",
            "payload": {
                "parts": [
                    {
                        "filename": "report.pdf",
                        "mimeType": "application/pdf",
                        "body": {"attachmentId": "att-123", "size": 1024}
                    }
                ]
            }
        }
        mock_gmail_service.users.return_value.messages.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["attachments", "list", "msg-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 1
        assert data["attachments"][0]["filename"] == "report.pdf"


class TestProfileCommand:
    """Tests for profile command."""

    def test_profile(self, runner, mock_gmail_service):
        """Test profile command."""
        mock_profile = MagicMock()
        mock_profile.execute.return_value = {
            "emailAddress": "user@example.com",
            "messagesTotal": 1000,
            "threadsTotal": 500,
            "historyId": "12345",
        }
        mock_gmail_service.users.return_value.getProfile.return_value = mock_profile

        mock_send_as = MagicMock()
        mock_send_as.execute.return_value = {
            "sendAs": [{"isPrimary": True, "displayName": "Test User"}]
        }
        mock_gmail_service.users.return_value.settings.return_value.sendAs.return_value.list.return_value = mock_send_as

        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["profile", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["email"] == "user@example.com"
        assert data["display_name"] == "Test User"


class TestMessagesDryRun:
    """Tests for dry-run mode on destructive operations."""

    def test_messages_delete_dry_run(self, runner, mock_gmail_service):
        """Test messages delete with dry-run."""
        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["messages", "delete", "msg-123", "--dry-run", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True

    def test_threads_delete_dry_run(self, runner, mock_gmail_service):
        """Test threads delete with dry-run."""
        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["threads", "delete", "thread-123", "--dry-run", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True

    def test_labels_delete_dry_run(self, runner, mock_gmail_service):
        """Test labels delete with dry-run."""
        with patch(
            "ruffly_utils.google_mail.mail_utils.get_gmail_service",
            return_value=mock_gmail_service
        ):
            result = runner.invoke(cli, ["labels", "delete", "Label_123", "--dry-run", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True


class TestErrorHandling:
    """Tests for error handling."""

    def test_create_message_with_attachments(self):
        """Test creating message with attachments."""
        from ruffly_utils.google_mail.mail_utils import create_message
        import tempfile
        import os

        # Create a temp file to test attachment
        with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
            f.write("test content")
            temp_path = f.name

        try:
            result = create_message(
                to="test@example.com",
                subject="Test",
                body="Body",
                attachments=[temp_path]
            )
            assert "raw" in result
        finally:
            os.unlink(temp_path)

    def test_create_message_missing_attachment(self):
        """Test creating message with missing attachment raises error."""
        from ruffly_utils.google_mail.mail_utils import create_message

        with pytest.raises(FileNotFoundError):
            create_message(
                to="test@example.com",
                subject="Test",
                body="Body",
                attachments=["/nonexistent/file.pdf"]
            )

    def test_decode_body_empty(self):
        """Test decoding empty payload."""
        from ruffly_utils.google_mail.mail_utils import decode_body

        result = decode_body({})
        assert result == ""

    def test_decode_body_nested_multipart(self):
        """Test decoding nested multipart email."""
        from ruffly_utils.google_mail.mail_utils import decode_body

        body_text = "Nested content"
        encoded = base64.urlsafe_b64encode(body_text.encode()).decode()

        payload = {
            "parts": [
                {
                    "mimeType": "multipart/alternative",
                    "parts": [
                        {"mimeType": "text/plain", "body": {"data": encoded}}
                    ]
                }
            ]
        }
        result = decode_body(payload)
        assert result == body_text
