"""Tests for ruffly-google-drive CLI."""

import json
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.google_drive.drive_utils import (
    cli,
    error_exit,
    format_file,
    get_file_url,
    get_folder_url,
    output,
)


@pytest.fixture
def runner():
    """Create a CLI test runner."""
    return CliRunner()


@pytest.fixture
def mock_drive_service():
    """Create a mock Google Drive service."""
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

    def test_get_file_url(self):
        """Test file URL generation."""
        url = get_file_url("abc123")
        assert url == "https://drive.google.com/file/d/abc123/view"

    def test_get_folder_url(self):
        """Test folder URL generation."""
        url = get_folder_url("folder123")
        assert url == "https://drive.google.com/drive/folders/folder123"

    def test_format_file(self):
        """Test file formatting."""
        file = {
            "id": "file-123",
            "name": "document.pdf",
            "mimeType": "application/pdf",
            "size": "1024",
            "createdTime": "2025-01-15T10:00:00Z",
            "modifiedTime": "2025-01-16T10:00:00Z",
            "parents": ["folder-456"],
            "webViewLink": "https://drive.google.com/file/d/file-123/view",
            "owners": [{"emailAddress": "owner@example.com"}],
            "shared": True,
            "starred": False,
            "trashed": False,
        }

        result = format_file(file)

        assert result["id"] == "file-123"
        assert result["name"] == "document.pdf"
        assert result["is_folder"] is False
        assert result["shared"] is True
        assert "owner@example.com" in result["owners"]

    def test_format_folder(self):
        """Test folder formatting."""
        folder = {
            "id": "folder-123",
            "name": "My Folder",
            "mimeType": "application/vnd.google-apps.folder",
            "createdTime": "2025-01-15T10:00:00Z",
            "modifiedTime": "2025-01-16T10:00:00Z",
            "owners": [{"emailAddress": "owner@example.com"}],
        }

        result = format_file(folder)

        assert result["id"] == "folder-123"
        assert result["is_folder"] is True


class TestAuthCommands:
    """Tests for auth CLI commands."""

    @patch("ruffly_utils.google_drive.drive_utils.list_accounts")
    def test_auth_status_no_accounts(self, mock_list_accounts, runner):
        """Test auth status when no accounts configured."""
        mock_list_accounts.return_value = []

        result = runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["logged_in"] is False
        assert "ruffly-google-auth add" in data["message"]

    @patch("ruffly_utils.google_drive.drive_utils.list_accounts")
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
        assert "user1@example.com" in data["accounts"]

    def test_auth_login_redirects(self, runner):
        """Test auth login redirects to ruffly-google-auth."""
        result = runner.invoke(cli, ["auth", "login"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ruffly-google-auth" in data["message"]
        assert data["command"] == "ruffly-google-auth add"

    def test_auth_logout_redirects(self, runner):
        """Test auth logout redirects to ruffly-google-auth."""
        result = runner.invoke(cli, ["auth", "logout"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ruffly-google-auth" in data["message"]


class TestFilesCommands:
    """Tests for files CLI commands."""

    def test_files_list(self, runner, mock_drive_service):
        """Test files list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "files": [
                {
                    "id": "file-123",
                    "name": "document.pdf",
                    "mimeType": "application/pdf",
                    "modifiedTime": "2025-01-15T10:00:00Z",
                }
            ]
        }
        mock_drive_service.files.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "list", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "files" in data
        assert data["count"] == 1

    def test_files_get(self, runner, mock_drive_service):
        """Test files get command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "file-123",
            "name": "document.pdf",
            "mimeType": "application/pdf",
        }
        mock_drive_service.files.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "get", "file-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "file-123"

    def test_files_copy(self, runner, mock_drive_service):
        """Test files copy command."""
        mock_copy = MagicMock()
        mock_copy.execute.return_value = {
            "id": "copy-123",
            "name": "document copy.pdf",
            "webViewLink": "https://drive.google.com/file/d/copy-123/view",
        }
        mock_drive_service.files.return_value.copy.return_value = mock_copy

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "copy", "file-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["copied"] is True
        assert data["file_id"] == "copy-123"

    def test_files_rename(self, runner, mock_drive_service):
        """Test files rename command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {
            "id": "file-123",
            "name": "new_name.pdf",
        }
        mock_drive_service.files.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "rename", "file-123", "new_name.pdf", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["renamed"] is True

    def test_files_trash(self, runner, mock_drive_service):
        """Test files trash command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {}
        mock_drive_service.files.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "trash", "file-123", "--confirm", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "trash"
        assert data["resource_type"] == "file"

    def test_files_star(self, runner, mock_drive_service):
        """Test files star command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {}
        mock_drive_service.files.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "star", "file-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["starred"] is True


class TestFoldersCommands:
    """Tests for folders CLI commands."""

    def test_folders_create(self, runner, mock_drive_service):
        """Test folders create command."""
        mock_create = MagicMock()
        mock_create.execute.return_value = {
            "id": "folder-new",
            "name": "New Folder",
            "webViewLink": "https://drive.google.com/drive/folders/folder-new",
        }
        mock_drive_service.files.return_value.create.return_value = mock_create

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["folders", "create", "New Folder", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["name"] == "New Folder"

    def test_folders_list(self, runner, mock_drive_service):
        """Test folders list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "files": [
                {
                    "id": "folder-123",
                    "name": "My Folder",
                    "mimeType": "application/vnd.google-apps.folder",
                }
            ]
        }
        mock_drive_service.files.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["folders", "list", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "folders" in data
        assert data["count"] == 1


class TestSharingCommands:
    """Tests for sharing CLI commands."""

    def test_sharing_list(self, runner, mock_drive_service):
        """Test sharing list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "permissions": [
                {
                    "id": "perm-123",
                    "type": "user",
                    "role": "writer",
                    "emailAddress": "user@example.com",
                }
            ]
        }
        mock_drive_service.permissions.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["sharing", "list", "file-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "permissions" in data
        assert data["count"] == 1

    def test_sharing_add(self, runner, mock_drive_service):
        """Test sharing add command."""
        mock_create = MagicMock()
        mock_create.execute.return_value = {
            "id": "perm-new",
            "type": "user",
            "role": "reader",
            "emailAddress": "user@example.com",
        }
        mock_drive_service.permissions.return_value.create.return_value = mock_create

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, [
                "sharing", "add", "file-123", "user@example.com", "-A", "test@example.com"
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["shared"] is True
        assert data["email"] == "user@example.com"


class TestSearchCommand:
    """Tests for search command."""

    def test_search(self, runner, mock_drive_service):
        """Test search command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "files": [
                {
                    "id": "file-123",
                    "name": "report.pdf",
                    "mimeType": "application/pdf",
                }
            ]
        }
        mock_drive_service.files.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["search", "report", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["query"] == "report"
        assert data["count"] == 1


class TestStorageCommand:
    """Tests for storage command."""

    def test_storage(self, runner, mock_drive_service):
        """Test storage command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "storageQuota": {
                "usage": "1073741824",
                "limit": "16106127360",
            },
            "user": {
                "emailAddress": "user@example.com",
            }
        }
        mock_drive_service.about.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["storage", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["user"] == "user@example.com"
        assert "usage" in data


class TestTestCommand:
    """Tests for test command."""

    def test_test_connection_success(self, runner, mock_drive_service):
        """Test successful connection test."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "user": {
                "emailAddress": "user@example.com",
                "displayName": "Test User",
            }
        }
        mock_drive_service.about.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["test", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["status"] == "connected"
        assert data["email"] == "user@example.com"


class TestFilesCommandsExtended:
    """Extended tests for files CLI commands."""

    def test_files_delete(self, runner, mock_drive_service):
        """Test files delete command."""
        mock_delete = MagicMock()
        mock_delete.execute.return_value = {}
        mock_drive_service.files.return_value.delete.return_value = mock_delete

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "delete", "file-123", "--confirm", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "file"

    def test_files_delete_dry_run(self, runner, mock_drive_service):
        """Test files delete with dry-run flag."""
        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "delete", "file-123", "--dry-run", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True

    def test_files_move(self, runner, mock_drive_service):
        """Test files move command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {"parents": ["old-folder"]}
        mock_drive_service.files.return_value.get.return_value = mock_get

        mock_update = MagicMock()
        mock_update.execute.return_value = {
            "id": "file-123",
            "name": "document.pdf",
            "parents": ["new-folder"],
        }
        mock_drive_service.files.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "move", "file-123", "new-folder", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["moved"] is True
        assert data["new_parent"] == "new-folder"

    def test_files_untrash(self, runner, mock_drive_service):
        """Test files untrash command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {}
        mock_drive_service.files.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "untrash", "file-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["untrashed"] is True
        assert data["file_id"] == "file-123"

    def test_files_unstar(self, runner, mock_drive_service):
        """Test files unstar command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {}
        mock_drive_service.files.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "unstar", "file-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["unstarred"] is True
        assert data["file_id"] == "file-123"


class TestCommentsCommands:
    """Tests for comments CLI commands."""

    def test_comments_list(self, runner, mock_drive_service):
        """Test comments list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "comments": [
                {
                    "id": "comment-123",
                    "content": "Great work!",
                    "author": {"displayName": "John Doe", "emailAddress": "john@example.com"},
                    "createdTime": "2025-01-15T10:00:00Z",
                    "resolved": False,
                    "replies": [],
                }
            ]
        }
        mock_drive_service.comments.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["comments", "list", "file-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "comments" in data
        assert data["count"] == 1
        assert data["comments"][0]["content"] == "Great work!"

    def test_comments_get(self, runner, mock_drive_service):
        """Test comments get command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "comment-123",
            "content": "Great work!",
            "author": {"displayName": "John Doe"},
            "createdTime": "2025-01-15T10:00:00Z",
            "replies": [],
        }
        mock_drive_service.comments.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["comments", "get", "file-123", "comment-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "comment-123"

    def test_comments_add(self, runner, mock_drive_service):
        """Test comments add command."""
        mock_create = MagicMock()
        mock_create.execute.return_value = {
            "id": "comment-new",
            "content": "New comment",
            "author": {"displayName": "Test User"},
            "createdTime": "2025-01-15T10:00:00Z",
        }
        mock_drive_service.comments.return_value.create.return_value = mock_create

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["comments", "add", "file-123", "New comment", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["added"] is True
        assert data["content"] == "New comment"

    def test_comments_update(self, runner, mock_drive_service):
        """Test comments update command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {
            "id": "comment-123",
            "content": "Updated comment",
            "modifiedTime": "2025-01-15T12:00:00Z",
        }
        mock_drive_service.comments.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["comments", "update", "file-123", "comment-123", "Updated comment", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["updated"] is True

    def test_comments_delete(self, runner, mock_drive_service):
        """Test comments delete command."""
        mock_delete = MagicMock()
        mock_delete.execute.return_value = {}
        mock_drive_service.comments.return_value.delete.return_value = mock_delete

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["comments", "delete", "file-123", "comment-123", "--confirm", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "comment"

    def test_comments_resolve(self, runner, mock_drive_service):
        """Test comments resolve command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {"content": "Some comment"}
        mock_drive_service.comments.return_value.get.return_value = mock_get

        mock_update = MagicMock()
        mock_update.execute.return_value = {"id": "comment-123", "resolved": True}
        mock_drive_service.comments.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["comments", "resolve", "file-123", "comment-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["resolved"] is True


class TestRepliesCommands:
    """Tests for replies CLI commands."""

    def test_replies_list(self, runner, mock_drive_service):
        """Test replies list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "replies": [
                {
                    "id": "reply-123",
                    "content": "Thanks!",
                    "author": {"displayName": "Jane Doe"},
                    "createdTime": "2025-01-15T11:00:00Z",
                }
            ]
        }
        mock_drive_service.replies.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["replies", "list", "file-123", "comment-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "replies" in data
        assert data["count"] == 1

    def test_replies_add(self, runner, mock_drive_service):
        """Test replies add command."""
        mock_create = MagicMock()
        mock_create.execute.return_value = {
            "id": "reply-new",
            "content": "New reply",
            "author": {"displayName": "Test User"},
            "createdTime": "2025-01-15T12:00:00Z",
        }
        mock_drive_service.replies.return_value.create.return_value = mock_create

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["replies", "add", "file-123", "comment-123", "New reply", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["added"] is True

    def test_replies_delete(self, runner, mock_drive_service):
        """Test replies delete command."""
        mock_delete = MagicMock()
        mock_delete.execute.return_value = {}
        mock_drive_service.replies.return_value.delete.return_value = mock_delete

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["replies", "delete", "file-123", "comment-123", "reply-123", "--confirm", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "reply"


class TestRevisionsCommands:
    """Tests for revisions CLI commands."""

    def test_revisions_list(self, runner, mock_drive_service):
        """Test revisions list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "revisions": [
                {
                    "id": "rev-123",
                    "mimeType": "application/pdf",
                    "modifiedTime": "2025-01-15T10:00:00Z",
                    "keepForever": False,
                    "lastModifyingUser": {"displayName": "John Doe"},
                }
            ]
        }
        mock_drive_service.revisions.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["revisions", "list", "file-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "revisions" in data
        assert data["count"] == 1

    def test_revisions_get(self, runner, mock_drive_service):
        """Test revisions get command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "rev-123",
            "mimeType": "application/pdf",
            "modifiedTime": "2025-01-15T10:00:00Z",
            "lastModifyingUser": {"displayName": "John Doe"},
        }
        mock_drive_service.revisions.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["revisions", "get", "file-123", "rev-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "rev-123"

    def test_revisions_keep(self, runner, mock_drive_service):
        """Test revisions keep command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {}
        mock_drive_service.revisions.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["revisions", "keep", "file-123", "rev-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["updated"] is True
        assert data["keep_forever"] is True

    def test_revisions_delete(self, runner, mock_drive_service):
        """Test revisions delete command."""
        mock_delete = MagicMock()
        mock_delete.execute.return_value = {}
        mock_drive_service.revisions.return_value.delete.return_value = mock_delete

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["revisions", "delete", "file-123", "rev-123", "--confirm", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "revision"


class TestDrivesCommands:
    """Tests for shared drives CLI commands."""

    def test_drives_list(self, runner, mock_drive_service):
        """Test drives list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "drives": [
                {
                    "id": "drive-123",
                    "name": "Team Drive",
                    "createdTime": "2025-01-01T00:00:00Z",
                }
            ]
        }
        mock_drive_service.drives.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["drives", "list", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "drives" in data
        assert data["count"] == 1

    def test_drives_get(self, runner, mock_drive_service):
        """Test drives get command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "drive-123",
            "name": "Team Drive",
            "createdTime": "2025-01-01T00:00:00Z",
        }
        mock_drive_service.drives.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["drives", "get", "drive-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "drive-123"

    def test_drives_create(self, runner, mock_drive_service):
        """Test drives create command."""
        mock_create = MagicMock()
        mock_create.execute.return_value = {
            "id": "drive-new",
            "name": "New Team Drive",
            "createdTime": "2025-01-15T00:00:00Z",
        }
        mock_drive_service.drives.return_value.create.return_value = mock_create

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["drives", "create", "New Team Drive", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True

    def test_drives_rename(self, runner, mock_drive_service):
        """Test drives rename command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {
            "id": "drive-123",
            "name": "Renamed Drive",
        }
        mock_drive_service.drives.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["drives", "rename", "drive-123", "Renamed Drive", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["renamed"] is True

    def test_drives_hide(self, runner, mock_drive_service):
        """Test drives hide command."""
        mock_hide = MagicMock()
        mock_hide.execute.return_value = {}
        mock_drive_service.drives.return_value.hide.return_value = mock_hide

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["drives", "hide", "drive-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["hidden"] is True

    def test_drives_unhide(self, runner, mock_drive_service):
        """Test drives unhide command."""
        mock_unhide = MagicMock()
        mock_unhide.execute.return_value = {}
        mock_drive_service.drives.return_value.unhide.return_value = mock_unhide

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["drives", "unhide", "drive-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["unhidden"] is True

    def test_drives_delete(self, runner, mock_drive_service):
        """Test drives delete command."""
        mock_delete = MagicMock()
        mock_delete.execute.return_value = {}
        mock_drive_service.drives.return_value.delete.return_value = mock_delete

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["drives", "delete", "drive-123", "--confirm", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "shared_drive"

    def test_drives_files(self, runner, mock_drive_service):
        """Test drives files command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "files": [
                {
                    "id": "file-123",
                    "name": "document.pdf",
                    "mimeType": "application/pdf",
                }
            ]
        }
        mock_drive_service.files.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["drives", "files", "drive-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "files" in data
        assert data["count"] == 1


class TestMembersCommands:
    """Tests for shared drive members CLI commands."""

    def test_members_list(self, runner, mock_drive_service):
        """Test members list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "permissions": [
                {
                    "id": "perm-123",
                    "type": "user",
                    "role": "writer",
                    "emailAddress": "user@example.com",
                    "displayName": "Test User",
                }
            ]
        }
        mock_drive_service.permissions.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["members", "list", "drive-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "members" in data
        assert data["count"] == 1

    def test_members_add(self, runner, mock_drive_service):
        """Test members add command."""
        mock_create = MagicMock()
        mock_create.execute.return_value = {
            "id": "perm-new",
            "type": "user",
            "role": "writer",
            "emailAddress": "new@example.com",
        }
        mock_drive_service.permissions.return_value.create.return_value = mock_create

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["members", "add", "drive-123", "new@example.com", "--role", "writer", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["added"] is True
        assert data["email"] == "new@example.com"

    def test_members_update(self, runner, mock_drive_service):
        """Test members update command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {
            "id": "perm-123",
            "type": "user",
            "role": "organizer",
            "emailAddress": "user@example.com",
        }
        mock_drive_service.permissions.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["members", "update", "drive-123", "perm-123", "--role", "organizer", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["updated"] is True

    def test_members_remove(self, runner, mock_drive_service):
        """Test members remove command."""
        mock_delete = MagicMock()
        mock_delete.execute.return_value = {}
        mock_drive_service.permissions.return_value.delete.return_value = mock_delete

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["members", "remove", "drive-123", "perm-123", "--confirm", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "remove"
        assert data["resource_type"] == "member"


class TestChangesCommands:
    """Tests for changes CLI commands."""

    def test_changes_start_token(self, runner, mock_drive_service):
        """Test changes start-token command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {"startPageToken": "token123"}
        mock_drive_service.changes.return_value.getStartPageToken.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["changes", "start-token", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["start_page_token"] == "token123"

    def test_changes_list(self, runner, mock_drive_service):
        """Test changes list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "changes": [
                {
                    "changeType": "file",
                    "time": "2025-01-15T10:00:00Z",
                    "fileId": "file-123",
                    "file": {
                        "id": "file-123",
                        "name": "document.pdf",
                        "mimeType": "application/pdf",
                    },
                }
            ],
            "newStartPageToken": "newtoken456",
        }
        mock_drive_service.changes.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["changes", "list", "token123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "changes" in data
        assert data["count"] == 1
        assert data["new_start_page_token"] == "newtoken456"

    def test_changes_stop(self, runner, mock_drive_service):
        """Test changes stop command."""
        mock_stop = MagicMock()
        mock_stop.execute.return_value = {}
        mock_drive_service.channels.return_value.stop.return_value = mock_stop

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["changes", "stop", "channel-123", "resource-456", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["stopped"] is True


class TestTrashCommands:
    """Tests for trash CLI commands."""

    def test_trash_list(self, runner, mock_drive_service):
        """Test trash list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "files": [
                {
                    "id": "file-123",
                    "name": "deleted.pdf",
                    "mimeType": "application/pdf",
                }
            ]
        }
        mock_drive_service.files.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["trash", "list", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "trashed_files" in data
        assert data["count"] == 1

    def test_trash_empty(self, runner, mock_drive_service):
        """Test trash empty command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "files": [
                {"id": "file-1", "name": "deleted1.pdf"},
                {"id": "file-2", "name": "deleted2.pdf"},
            ]
        }
        mock_drive_service.files.return_value.list.return_value = mock_list

        mock_empty = MagicMock()
        mock_empty.execute.return_value = {}
        mock_drive_service.files.return_value.emptyTrash.return_value = mock_empty

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["trash", "empty", "--confirm", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "empty_trash"

    def test_trash_empty_already_empty(self, runner, mock_drive_service):
        """Test trash empty when already empty."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {"files": []}
        mock_drive_service.files.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["trash", "empty", "--confirm", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["emptied"] is False


class TestPropertiesCommands:
    """Tests for properties CLI commands."""

    def test_properties_list(self, runner, mock_drive_service):
        """Test properties list command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "file-123",
            "name": "document.pdf",
            "properties": {"key1": "value1"},
            "appProperties": {"appKey": "appValue"},
        }
        mock_drive_service.files.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["properties", "list", "file-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["properties"] == {"key1": "value1"}
        assert data["app_properties"] == {"appKey": "appValue"}

    def test_properties_get(self, runner, mock_drive_service):
        """Test properties get command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "file-123",
            "properties": {"myKey": "myValue"},
        }
        mock_drive_service.files.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["properties", "get", "file-123", "myKey", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["key"] == "myKey"
        assert data["value"] == "myValue"
        assert data["exists"] is True

    def test_properties_set(self, runner, mock_drive_service):
        """Test properties set command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {"id": "file-123"}
        mock_drive_service.files.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["properties", "set", "file-123", "myKey", "myValue", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["set"] is True
        assert data["key"] == "myKey"
        assert data["value"] == "myValue"

    def test_properties_delete(self, runner, mock_drive_service):
        """Test properties delete command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {"id": "file-123"}
        mock_drive_service.files.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["properties", "delete", "file-123", "myKey", "--confirm", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "property"

    def test_properties_set_multiple(self, runner, mock_drive_service):
        """Test properties set-multiple command."""
        mock_update = MagicMock()
        mock_update.execute.return_value = {"id": "file-123"}
        mock_drive_service.files.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, [
                "properties", "set-multiple", "file-123",
                "-p", "key1=value1", "-p", "key2=value2", "-A", "test@example.com"
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["set"] is True
        assert data["properties"] == {"key1": "value1", "key2": "value2"}


class TestExportCommands:
    """Tests for export CLI commands."""

    def test_export_formats(self, runner, mock_drive_service):
        """Test export formats command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "doc-123",
            "name": "My Document",
            "mimeType": "application/vnd.google-apps.document",
        }
        mock_drive_service.files.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["export", "formats", "doc-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["is_google_file"] is True
        assert "pdf" in data["formats"]
        assert "docx" in data["formats"]

    def test_export_formats_non_google_file(self, runner, mock_drive_service):
        """Test export formats for non-Google file."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "file-123",
            "name": "document.pdf",
            "mimeType": "application/pdf",
        }
        mock_drive_service.files.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["export", "formats", "file-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["is_google_file"] is False


class TestRecentCommand:
    """Tests for recent command."""

    def test_recent(self, runner, mock_drive_service):
        """Test recent command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "files": [
                {
                    "id": "file-123",
                    "name": "recent.pdf",
                    "mimeType": "application/pdf",
                    "modifiedTime": "2025-01-15T10:00:00Z",
                }
            ]
        }
        mock_drive_service.files.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["recent", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "files" in data
        assert data["count"] == 1


class TestActivityCommand:
    """Tests for activity command."""

    def test_activity(self, runner, mock_drive_service):
        """Test activity command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "files": [
                {
                    "id": "file-123",
                    "name": "document.pdf",
                    "mimeType": "application/pdf",
                    "modifiedTime": "2025-01-15T10:00:00Z",
                    "lastModifyingUser": {
                        "displayName": "John Doe",
                        "emailAddress": "john@example.com",
                    },
                }
            ]
        }
        mock_drive_service.files.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["activity", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "activity" in data
        assert data["count"] == 1
        assert data["activity"][0]["modified_by"] == "John Doe"


class TestSharingExtended:
    """Extended tests for sharing commands."""

    def test_sharing_remove(self, runner, mock_drive_service):
        """Test sharing remove command."""
        mock_delete = MagicMock()
        mock_delete.execute.return_value = {}
        mock_drive_service.permissions.return_value.delete.return_value = mock_delete

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["sharing", "remove", "file-123", "perm-456", "--confirm", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "remove"
        assert data["resource_type"] == "permission"

    def test_sharing_link(self, runner, mock_drive_service):
        """Test sharing link command."""
        mock_create = MagicMock()
        mock_create.execute.return_value = {"id": "anyone-perm"}
        mock_drive_service.permissions.return_value.create.return_value = mock_create

        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "webViewLink": "https://drive.google.com/file/d/file-123/view"
        }
        mock_drive_service.files.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["sharing", "link", "file-123", "-A", "test@example.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["shared"] is True
        assert "url" in data


class TestErrorHandling:
    """Tests for error handling."""

    def test_api_error_not_found(self, runner, mock_drive_service):
        """Test 404 error handling."""
        mock_get = MagicMock()
        mock_get.execute.side_effect = Exception("File not found (404)")
        mock_drive_service.files.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "get", "nonexistent", "-A", "test@example.com"])

        assert result.exit_code == 1

    def test_api_error_permission_denied(self, runner, mock_drive_service):
        """Test 403 error handling."""
        mock_get = MagicMock()
        mock_get.execute.side_effect = Exception("PERMISSION_DENIED")
        mock_drive_service.files.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_drive.drive_utils.get_drive_service",
            return_value=mock_drive_service
        ):
            result = runner.invoke(cli, ["files", "get", "restricted", "-A", "test@example.com"])

        assert result.exit_code == 1
