"""Tests for ruffly-google-slides CLI."""

import json
import sys
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.google_slides.slides_utils import (
    cli,
    error_exit,
    get_presentation_url,
    output,
)

# Test account for mocked API calls
TEST_ACCOUNT = "test@example.com"


@pytest.fixture
def runner():
    """Create a CLI test runner."""
    return CliRunner()


@pytest.fixture
def mock_api_client():
    """Create a mock gslides-api client."""
    client = MagicMock()
    # Setup drive service mock
    drive = MagicMock()
    client._drive_service = drive
    # Setup slides service mock
    slides = MagicMock()
    client._slides_service = slides
    return client


@pytest.fixture
def mock_gslides_api():
    """Create mock gslides_api module."""
    mock_module = MagicMock()
    mock_module.Presentation = MagicMock()
    mock_module.GoogleAPIClient = MagicMock()
    return mock_module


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

    def test_get_presentation_url(self):
        """Test URL generation."""
        url = get_presentation_url("abc123xyz")
        assert url == "https://docs.google.com/presentation/d/abc123xyz/edit"


class TestAuthCommands:
    """Tests for auth CLI commands."""

    @patch("ruffly_utils.google_slides.slides_utils.list_accounts")
    def test_auth_status_no_accounts(self, mock_list_accounts, runner):
        """Test auth status when no accounts configured."""
        mock_list_accounts.return_value = []

        result = runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["logged_in"] is False

    @patch("ruffly_utils.google_slides.slides_utils.list_accounts")
    def test_auth_status_with_accounts(self, mock_list_accounts, runner):
        """Test auth status when accounts are configured."""
        mock_list_accounts.return_value = [{"email": "test@example.com"}]

        result = runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["logged_in"] is True
        assert data["count"] == 1

    def test_auth_login_redirects(self, runner):
        """Test login redirects to ruffly-google-auth."""
        result = runner.invoke(cli, ["auth", "login"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ruffly-google-auth" in data["message"]

    def test_auth_logout_redirects(self, runner):
        """Test logout redirects to ruffly-google-auth."""
        result = runner.invoke(cli, ["auth", "logout"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ruffly-google-auth" in data["message"]


class TestPresentationsCommands:
    """Tests for presentations CLI commands."""

    def test_presentations_list(self, runner, mock_api_client, mock_gslides_api):
        """Test presentations list command."""
        mock_files = MagicMock()
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "files": [
                {
                    "id": "pres-123",
                    "name": "Test Presentation",
                    "modifiedTime": "2025-01-01T00:00:00Z",
                }
            ]
        }
        mock_files.list.return_value = mock_list
        mock_api_client._drive_service.files.return_value = mock_files

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["presentations", "list", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "presentations" in data
        assert data["count"] == 1

    def test_presentations_create(self, runner, mock_api_client, mock_gslides_api):
        """Test presentations create command."""
        mock_presentation = MagicMock()
        mock_presentation.presentationId = "new-pres-123"
        mock_presentation.title = "My New Presentation"
        mock_gslides_api.Presentation.create_blank.return_value = mock_presentation

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["presentations", "create", "My New Presentation", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "new-pres-123"
        assert data["title"] == "My New Presentation"

    def test_presentations_get(self, runner, mock_api_client, mock_gslides_api):
        """Test presentations get command."""
        mock_presentation = MagicMock()
        mock_presentation.presentationId = "pres-123"
        mock_presentation.title = "Test Presentation"
        mock_slide1 = MagicMock()
        mock_slide1.objectId = "slide-1"
        mock_slide2 = MagicMock()
        mock_slide2.objectId = "slide-2"
        mock_presentation.slides = [mock_slide1, mock_slide2]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["presentations", "get", "pres-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "pres-123"
        assert data["slide_count"] == 2

    def test_presentations_share(self, runner, mock_api_client):
        """Test presentations share command."""
        mock_permissions = MagicMock()
        mock_create = MagicMock()
        mock_create.execute.return_value = {"id": "permission-123"}
        mock_permissions.create.return_value = mock_create
        mock_api_client._drive_service.permissions.return_value = mock_permissions

        with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
            result = runner.invoke(cli, [
                "presentations", "share", "pres-123", "user@example.com", "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["shared"] is True
        assert data["email"] == "user@example.com"


class TestSlidesCommands:
    """Tests for slides CLI commands."""

    def test_slides_add(self, runner, mock_api_client, mock_gslides_api):
        """Test slides add command."""
        mock_api_client.batch_update.return_value = {
            "replies": [{"createSlide": {"objectId": "new-slide-123"}}]
        }

        # Mock the request module
        mock_request = MagicMock()
        mock_gslides_api.request = mock_request

        with patch.dict(sys.modules, {
            "gslides_api": mock_gslides_api,
            "gslides_api.request": mock_request
        }):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["slides", "add", "pres-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["added"] is True
        assert data["slide_id"] == "new-slide-123"

    def test_slides_list(self, runner, mock_api_client, mock_gslides_api):
        """Test slides list command."""
        # Create mock slide with placeholder
        mock_element = MagicMock()
        mock_element.objectId = "elem-1"
        mock_element.shape = MagicMock()
        mock_element.shape.placeholder = MagicMock()
        mock_element.shape.placeholder.type = "TITLE"

        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_slide.pageElements = [mock_element]

        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["slides", "list", "pres-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 1
        assert len(data["slides"]) == 1
        assert data["slides"][0]["placeholders"][0]["type"] == "TITLE"


class TestTextCommands:
    """Tests for text CLI commands."""

    def test_text_replace_all(self, runner, mock_api_client, mock_gslides_api):
        """Test text replace-all command."""
        mock_api_client.batch_update.return_value = {
            "replies": [{"replaceAllText": {"occurrencesChanged": 5}}]
        }

        mock_request = MagicMock()
        mock_gslides_api.request = mock_request

        with patch.dict(sys.modules, {
            "gslides_api": mock_gslides_api,
            "gslides_api.request": mock_request
        }):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, [
                    "text", "replace-all", "pres-123", "old text", "new text", "-A", TEST_ACCOUNT
                ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["replaced"] is True
        assert data["occurrences_changed"] == 5


class TestTestCommand:
    """Tests for test CLI command."""

    def test_test_connection_success(self, runner, mock_api_client):
        """Test successful connection test."""
        mock_files = MagicMock()
        mock_list = MagicMock()
        mock_list.execute.return_value = {"files": [{"id": "pres-1"}]}
        mock_files.list.return_value = mock_list
        mock_api_client._drive_service.files.return_value = mock_files

        with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
            result = runner.invoke(cli, ["test", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["status"] == "connected"
        assert data["presentations_accessible"] is True


class TestSlidesDeleteCommand:
    """Tests for slides delete command with safety checks."""

    def test_slides_delete_dry_run(self, runner, mock_api_client, mock_gslides_api):
        """Test slides delete with --dry-run shows preview."""
        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide, MagicMock(objectId="slide-2")]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        mock_request = MagicMock()
        mock_gslides_api.request = mock_request

        with patch.dict(sys.modules, {
            "gslides_api": mock_gslides_api,
            "gslides_api.request": mock_request
        }):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["slides", "delete", "pres-123", "0", "--dry-run", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data.get("dry_run") is True

    def test_slides_delete_with_confirm(self, runner, mock_api_client, mock_gslides_api):
        """Test slides delete with --confirm flag."""
        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide, MagicMock(objectId="slide-2")]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        mock_request = MagicMock()
        mock_gslides_api.request = mock_request

        mock_batch_update = MagicMock()
        mock_batch_update.execute.return_value = {"replies": []}
        mock_api_client._slides_service.presentations.return_value.batchUpdate.return_value = mock_batch_update
        mock_api_client.batch_update.return_value = {"replies": []}

        with patch.dict(sys.modules, {
            "gslides_api": mock_gslides_api,
            "gslides_api.request": mock_request
        }):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["slides", "delete", "pres-123", "0", "--confirm", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data.get("operation") == "delete"


class TestSlidesDuplicateCommand:
    """Tests for slides duplicate command."""

    def test_slides_duplicate(self, runner, mock_api_client, mock_gslides_api):
        """Test slides duplicate command."""
        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        mock_request = MagicMock()
        mock_gslides_api.request = mock_request

        mock_api_client.batch_update.return_value = {
            "replies": [{"duplicateObject": {"objectId": "slide-1-copy"}}]
        }

        with patch.dict(sys.modules, {
            "gslides_api": mock_gslides_api,
            "gslides_api.request": mock_request
        }):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["slides", "duplicate", "pres-123", "0", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["duplicated"] is True
        assert data["new_slide_id"] == "slide-1-copy"


class TestSlidesMoveCommand:
    """Tests for slides move command."""

    def test_slides_move(self, runner, mock_api_client, mock_gslides_api):
        """Test slides move command."""
        mock_slides = [MagicMock(objectId=f"slide-{i}") for i in range(4)]
        mock_presentation = MagicMock()
        mock_presentation.slides = mock_slides
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        mock_batch_update = MagicMock()
        mock_batch_update.execute.return_value = {"replies": []}
        mock_api_client._slides_service.presentations.return_value.batchUpdate.return_value = mock_batch_update

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["slides", "move", "pres-123", "3", "--to", "0", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["moved"] is True
        assert data["from_index"] == 3
        assert data["to_index"] == 0


class TestNotesCommands:
    """Tests for speaker notes commands."""

    def test_notes_get(self, runner, mock_api_client, mock_gslides_api):
        """Test notes get command."""
        # Create mock notes page structure
        mock_text_run = MagicMock()
        mock_text_run.content = "Speaker notes content"
        mock_text_element = MagicMock()
        mock_text_element.textRun = mock_text_run

        mock_text = MagicMock()
        mock_text.textElements = [mock_text_element]

        mock_shape = MagicMock()
        mock_shape.placeholder = MagicMock(type="BODY")
        mock_shape.text = mock_text

        mock_element = MagicMock()
        mock_element.objectId = "notes-shape"
        mock_element.shape = mock_shape

        mock_notes_page = MagicMock()
        mock_notes_page.pageElements = [mock_element]

        mock_slide_props = MagicMock()
        mock_slide_props.notesPage = mock_notes_page

        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_slide.slideProperties = mock_slide_props

        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["notes", "get", "pres-123", "0", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "notes" in data
        assert data["slide_index"] == 0

    def test_notes_set(self, runner, mock_api_client, mock_gslides_api):
        """Test notes set command."""
        # Create mock structure
        mock_shape = MagicMock()
        mock_shape.placeholder = MagicMock(type="BODY")

        mock_element = MagicMock()
        mock_element.objectId = "notes-shape"
        mock_element.shape = mock_shape

        mock_notes_page = MagicMock()
        mock_notes_page.pageElements = [mock_element]

        mock_slide_props = MagicMock()
        mock_slide_props.notesPage = mock_notes_page

        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_slide.slideProperties = mock_slide_props

        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        mock_batch_update = MagicMock()
        mock_batch_update.execute.return_value = {"replies": []}
        mock_api_client._slides_service.presentations.return_value.batchUpdate.return_value = mock_batch_update

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["notes", "set", "pres-123", "0", "Test notes", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["notes_set"] is True

    def test_notes_clear_dry_run(self, runner, mock_api_client, mock_gslides_api):
        """Test notes clear with --dry-run."""
        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["notes", "clear", "pres-123", "0", "--dry-run", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data.get("dry_run") is True


class TestTablesCommands:
    """Tests for tables commands."""

    def test_tables_add(self, runner, mock_api_client, mock_gslides_api):
        """Test tables add command."""
        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        mock_batch_update = MagicMock()
        mock_batch_update.execute.return_value = {"replies": []}
        mock_api_client._slides_service.presentations.return_value.batchUpdate.return_value = mock_batch_update

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["tables", "add", "pres-123", "0", "--rows", "3", "--cols", "4", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["added"] is True
        assert data["rows"] == 3
        assert data["cols"] == 4

    def test_tables_add_with_data(self, runner, mock_api_client, mock_gslides_api):
        """Test tables add with data."""
        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        mock_batch_update = MagicMock()
        mock_batch_update.execute.return_value = {"replies": []}
        mock_api_client._slides_service.presentations.return_value.batchUpdate.return_value = mock_batch_update

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, [
                    "tables", "add", "pres-123", "0",
                    "--data", '[["A","B"],["C","D"]]', "-A", TEST_ACCOUNT
                ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["added"] is True

    def test_tables_populate(self, runner, mock_api_client):
        """Test tables populate command."""
        mock_batch_update = MagicMock()
        mock_batch_update.execute.return_value = {"replies": []}
        mock_api_client._slides_service.presentations.return_value.batchUpdate.return_value = mock_batch_update

        with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
            result = runner.invoke(cli, [
                "tables", "populate", "pres-123", "table-id",
                '[["X","Y"],["Z","W"]]', "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["populated"] is True
        assert data["cells_updated"] == 4


class TestShapesCommands:
    """Tests for shapes commands."""

    def test_shapes_add(self, runner, mock_api_client, mock_gslides_api):
        """Test shapes add command."""
        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        mock_batch_update = MagicMock()
        mock_batch_update.execute.return_value = {"replies": []}
        mock_api_client._slides_service.presentations.return_value.batchUpdate.return_value = mock_batch_update

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["shapes", "add", "pres-123", "0", "--type", "ELLIPSE", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["added"] is True
        assert data["shape_type"] == "ELLIPSE"

    def test_shapes_add_with_fill_color(self, runner, mock_api_client, mock_gslides_api):
        """Test shapes add with fill color."""
        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        mock_batch_update = MagicMock()
        mock_batch_update.execute.return_value = {"replies": []}
        mock_api_client._slides_service.presentations.return_value.batchUpdate.return_value = mock_batch_update

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, [
                    "shapes", "add", "pres-123", "0",
                    "--type", "RECTANGLE", "--fill-color", "#FF0000", "-A", TEST_ACCOUNT
                ])

        assert result.exit_code == 0

    def test_shapes_add_line(self, runner, mock_api_client, mock_gslides_api):
        """Test shapes add-line command."""
        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        mock_batch_update = MagicMock()
        mock_batch_update.execute.return_value = {"replies": []}
        mock_api_client._slides_service.presentations.return_value.batchUpdate.return_value = mock_batch_update

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, [
                    "shapes", "add-line", "pres-123", "0",
                    "--start-x", "50", "--end-x", "400", "-A", TEST_ACCOUNT
                ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["added"] is True


class TestCommentsCommands:
    """Tests for comments commands."""

    def test_comments_list(self, runner, mock_api_client):
        """Test comments list command."""
        mock_comments = MagicMock()
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "comments": [
                {
                    "id": "comment-1",
                    "content": "Test comment",
                    "author": {"displayName": "Test User"},
                    "createdTime": "2025-01-01T00:00:00Z",
                    "resolved": False,
                    "replies": []
                }
            ]
        }
        mock_comments.list.return_value = mock_list
        mock_api_client._drive_service.comments.return_value = mock_comments

        with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
            result = runner.invoke(cli, ["comments", "list", "pres-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 1
        assert data["comments"][0]["content"] == "Test comment"

    def test_comments_add(self, runner, mock_api_client):
        """Test comments add command."""
        mock_comments = MagicMock()
        mock_create = MagicMock()
        mock_create.execute.return_value = {
            "id": "new-comment-123",
            "content": "New comment"
        }
        mock_comments.create.return_value = mock_create
        mock_api_client._drive_service.comments.return_value = mock_comments

        with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
            result = runner.invoke(cli, ["comments", "add", "pres-123", "New comment", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["added"] is True
        assert data["id"] == "new-comment-123"

    def test_comments_resolve(self, runner, mock_api_client):
        """Test comments resolve command."""
        mock_comments = MagicMock()
        mock_update = MagicMock()
        mock_update.execute.return_value = {}
        mock_comments.update.return_value = mock_update
        mock_api_client._drive_service.comments.return_value = mock_comments

        with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
            result = runner.invoke(cli, ["comments", "resolve", "pres-123", "comment-1", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["resolved"] is True

    def test_comments_delete_dry_run(self, runner, mock_api_client):
        """Test comments delete with --dry-run."""
        with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
            result = runner.invoke(cli, ["comments", "delete", "pres-123", "comment-1", "--dry-run", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data.get("dry_run") is True


class TestTemplateCommands:
    """Tests for template commands."""

    def test_template_create(self, runner, mock_api_client, mock_gslides_api):
        """Test template create command."""
        mock_source = MagicMock()
        mock_source.title = "Template"

        mock_new_pres = MagicMock()
        mock_new_pres.presentationId = "new-pres-123"

        mock_source.copy_via_drive.return_value = mock_new_pres
        mock_gslides_api.Presentation.from_id.return_value = mock_source

        mock_batch_update = MagicMock()
        mock_batch_update.execute.return_value = {"replies": []}
        mock_api_client._slides_service.presentations.return_value.batchUpdate.return_value = mock_batch_update

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, [
                    "template", "create", "template-123",
                    "--vars", '{"name":"John"}', "-A", TEST_ACCOUNT
                ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "new-pres-123"
        assert "name" in data["variables_replaced"]


class TestTextExtractCommand:
    """Tests for text extract command."""

    def test_text_extract(self, runner, mock_api_client, mock_gslides_api):
        """Test text extract command."""
        # Create mock text content
        mock_text_run = MagicMock()
        mock_text_run.content = "Slide text"
        mock_text_element = MagicMock()
        mock_text_element.textRun = mock_text_run

        mock_text = MagicMock()
        mock_text.textElements = [mock_text_element]

        mock_shape = MagicMock()
        mock_shape.text = mock_text

        mock_element = MagicMock()
        mock_element.objectId = "elem-1"
        mock_element.shape = mock_shape
        mock_element.table = None

        mock_slide = MagicMock()
        mock_slide.objectId = "slide-1"
        mock_slide.pageElements = [mock_element]
        mock_slide.slideProperties = None

        mock_presentation = MagicMock()
        mock_presentation.slides = [mock_slide]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["text", "extract", "pres-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["slide_count"] == 1


class TestPresentationsCopyCommand:
    """Tests for presentations copy command."""

    def test_presentations_copy(self, runner, mock_api_client, mock_gslides_api):
        """Test presentations copy command."""
        mock_source = MagicMock()
        mock_source.title = "Original"

        mock_new_pres = MagicMock()
        mock_new_pres.presentationId = "copy-123"
        mock_new_pres.title = "Copy of Original"

        mock_source.copy_via_drive.return_value = mock_new_pres
        mock_gslides_api.Presentation.from_id.return_value = mock_source

        with patch.dict(sys.modules, {"gslides_api": mock_gslides_api}):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["presentations", "copy", "source-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "copy-123"
        assert data["source_id"] == "source-123"


class TestErrorHandling:
    """Tests for error handling."""

    def test_slide_index_out_of_range(self, runner, mock_api_client, mock_gslides_api):
        """Test error when slide index is out of range."""
        mock_presentation = MagicMock()
        mock_presentation.slides = [MagicMock(objectId="slide-1")]
        mock_gslides_api.Presentation.from_id.return_value = mock_presentation

        mock_request = MagicMock()
        mock_gslides_api.request = mock_request

        with patch.dict(sys.modules, {
            "gslides_api": mock_gslides_api,
            "gslides_api.request": mock_request
        }):
            with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
                result = runner.invoke(cli, ["slides", "delete", "pres-123", "5", "--confirm", "-A", TEST_ACCOUNT])

        assert result.exit_code == 1
        # Error should be in stderr

    def test_invalid_json_data(self, runner, mock_api_client):
        """Test error when JSON data is invalid."""
        with patch("ruffly_utils.google_slides.slides_utils.get_api_client", return_value=mock_api_client):
            result = runner.invoke(cli, [
                "tables", "populate", "pres-123", "table-id", "not-valid-json", "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 1


class TestHexToRgb:
    """Tests for hex color conversion."""

    def test_hex_to_rgb_conversion(self):
        """Test hex to RGB conversion helper."""
        from ruffly_utils.google_slides.slides_utils import _hex_to_rgb

        # Test red
        r, g, b = _hex_to_rgb("#FF0000")
        assert abs(r - 1.0) < 0.01
        assert abs(g - 0.0) < 0.01
        assert abs(b - 0.0) < 0.01

        # Test green
        r, g, b = _hex_to_rgb("#00FF00")
        assert abs(r - 0.0) < 0.01
        assert abs(g - 1.0) < 0.01
        assert abs(b - 0.0) < 0.01

        # Test with no hash
        r, g, b = _hex_to_rgb("0000FF")
        assert abs(r - 0.0) < 0.01
        assert abs(g - 0.0) < 0.01
        assert abs(b - 1.0) < 0.01

    def test_hex_to_rgb_invalid(self):
        """Test hex to RGB with invalid input."""
        from ruffly_utils.google_slides.slides_utils import _hex_to_rgb

        r, g, b = _hex_to_rgb("invalid")
        assert r == 0 and g == 0 and b == 0
