"""Tests for the Granola CLI wrapper."""

import json
from unittest.mock import MagicMock, patch, mock_open
from pathlib import Path

import pytest
from click.testing import CliRunner

from ruffly_utils.granola.granola_utils import (
    cli,
    output,
    GranolaClient,
    prosemirror_to_text,
    prosemirror_to_markdown,
    format_document_summary,
)


class TestHelpers:
    """Tests for helper functions."""

    def test_output_json(self, capsys):
        """Should output JSON to stdout."""
        output({"key": "value"})
        captured = capsys.readouterr()
        assert json.loads(captured.out) == {"key": "value"}

    def test_output_handles_datetime(self, capsys):
        """Should handle datetime objects in JSON output."""
        from datetime import datetime
        output({"time": datetime(2024, 1, 15, 12, 0, 0)})
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert "2024-01-15" in data["time"]

    def test_format_document_summary(self):
        """Should format document summary correctly."""
        doc = {
            "id": "doc-123",
            "title": "Weekly Standup",
            "created_at": "2024-01-15T10:00:00Z",
            "updated_at": "2024-01-15T11:00:00Z",
        }
        result = format_document_summary(doc)
        assert result["id"] == "doc-123"
        assert result["title"] == "Weekly Standup"
        assert result["created_at"] == "2024-01-15T10:00:00Z"

    def test_format_document_summary_untitled(self):
        """Should handle missing title."""
        doc = {"id": "doc-123"}
        result = format_document_summary(doc)
        assert result["title"] == "(Untitled)"


class TestProseMirrorConversion:
    """Tests for ProseMirror to text/markdown conversion."""

    def test_prosemirror_to_text_empty(self):
        """Should handle empty content."""
        assert prosemirror_to_text({}) == ""
        assert prosemirror_to_text(None) == ""

    def test_prosemirror_to_text_paragraph(self):
        """Should convert paragraph to text."""
        data = {
            "content": [
                {
                    "type": "paragraph",
                    "content": [{"type": "text", "text": "Hello world"}]
                }
            ]
        }
        result = prosemirror_to_text(data)
        assert "Hello world" in result

    def test_prosemirror_to_text_heading(self):
        """Should convert heading to text with markdown markers."""
        data = {
            "content": [
                {
                    "type": "heading",
                    "attrs": {"level": 2},
                    "content": [{"type": "text", "text": "Section Title"}]
                }
            ]
        }
        result = prosemirror_to_text(data)
        assert "## Section Title" in result

    def test_prosemirror_to_text_bullet_list(self):
        """Should convert bullet list to text."""
        data = {
            "content": [
                {
                    "type": "bulletList",
                    "content": [
                        {"type": "listItem", "content": [
                            {"type": "paragraph", "content": [
                                {"type": "text", "text": "Item 1"}
                            ]}
                        ]},
                        {"type": "listItem", "content": [
                            {"type": "paragraph", "content": [
                                {"type": "text", "text": "Item 2"}
                            ]}
                        ]},
                    ]
                }
            ]
        }
        result = prosemirror_to_text(data)
        assert "- Item 1" in result
        assert "- Item 2" in result

    def test_prosemirror_to_markdown_bold(self):
        """Should convert bold text to markdown."""
        data = {
            "content": [
                {
                    "type": "paragraph",
                    "content": [
                        {
                            "type": "text",
                            "text": "important",
                            "marks": [{"type": "bold"}]
                        }
                    ]
                }
            ]
        }
        result = prosemirror_to_markdown(data)
        assert "**important**" in result

    def test_prosemirror_to_markdown_italic(self):
        """Should convert italic text to markdown."""
        data = {
            "content": [
                {
                    "type": "paragraph",
                    "content": [
                        {
                            "type": "text",
                            "text": "emphasis",
                            "marks": [{"type": "italic"}]
                        }
                    ]
                }
            ]
        }
        result = prosemirror_to_markdown(data)
        assert "*emphasis*" in result

    def test_prosemirror_to_markdown_code(self):
        """Should convert inline code to markdown."""
        data = {
            "content": [
                {
                    "type": "paragraph",
                    "content": [
                        {
                            "type": "text",
                            "text": "variable",
                            "marks": [{"type": "code"}]
                        }
                    ]
                }
            ]
        }
        result = prosemirror_to_markdown(data)
        assert "`variable`" in result

    def test_prosemirror_to_markdown_link(self):
        """Should convert link to markdown."""
        data = {
            "content": [
                {
                    "type": "paragraph",
                    "content": [
                        {
                            "type": "text",
                            "text": "Click here",
                            "marks": [{"type": "link", "attrs": {"href": "https://example.com"}}]
                        }
                    ]
                }
            ]
        }
        result = prosemirror_to_markdown(data)
        assert "[Click here](https://example.com)" in result

    def test_prosemirror_to_markdown_code_block(self):
        """Should convert code block to markdown."""
        data = {
            "content": [
                {
                    "type": "codeBlock",
                    "attrs": {"language": "python"},
                    "content": [{"type": "text", "text": "print('hello')"}]
                }
            ]
        }
        result = prosemirror_to_markdown(data)
        assert "```python" in result
        assert "print('hello')" in result


class TestAuth:
    """Tests for authentication."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.granola.granola_utils.GranolaClient")
    @patch("ruffly_utils.granola.granola_utils.get_granola_credentials")
    def test_auth_status_success(self, mock_creds, mock_client_class):
        """Should show auth status when authenticated."""
        mock_creds.return_value = {"access_token": "test-token"}
        mock_client = MagicMock()
        mock_client.get_documents.return_value = [{"id": "doc-1"}]
        mock_client_class.return_value = mock_client

        result = self.runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["authenticated"] is True

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_test_connection_success(self, mock_get_client):
        """Should report successful connection."""
        mock_client = MagicMock()
        mock_client.get_documents.return_value = [{"id": "doc-1"}]
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["test"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["connected"] is True


class TestNotesCommands:
    """Tests for notes subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_notes_list(self, mock_get_client):
        """Should list notes."""
        mock_client = MagicMock()
        mock_client.get_documents.return_value = [
            {
                "id": "doc-123",
                "title": "Weekly Standup",
                "created_at": "2024-01-15T10:00:00Z",
                "updated_at": "2024-01-15T11:00:00Z",
            },
            {
                "id": "doc-456",
                "title": "Product Review",
                "created_at": "2024-01-14T10:00:00Z",
                "updated_at": "2024-01-14T11:00:00Z",
            },
        ]
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["notes", "list", "--no-cache"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 2
        assert data["notes"][0]["title"] == "Weekly Standup"

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_notes_list_with_limit(self, mock_get_client):
        """Should respect limit parameter."""
        mock_client = MagicMock()
        mock_client.get_documents.return_value = []
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["notes", "list", "--limit", "10", "--no-cache"])

        assert result.exit_code == 0
        mock_client.get_documents.assert_called_once_with(limit=10, offset=0)

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_notes_get_json(self, mock_get_client):
        """Should get note as JSON."""
        mock_client = MagicMock()
        mock_client.get_document.return_value = {
            "id": "doc-123",
            "title": "Meeting Notes",
            "created_at": "2024-01-15T10:00:00Z",
            "updated_at": "2024-01-15T11:00:00Z",
            "last_viewed_panel": {"content": []},
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["notes", "get", "doc-123", "--no-cache"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "doc-123"
        assert data["title"] == "Meeting Notes"

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_notes_get_text_format(self, mock_get_client):
        """Should get note as text."""
        mock_client = MagicMock()
        mock_client.get_document.return_value = {
            "id": "doc-123",
            "title": "Meeting Notes",
            "created_at": "2024-01-15T10:00:00Z",
            "updated_at": "2024-01-15T11:00:00Z",
            "last_viewed_panel": {
                "content": [
                    {"type": "paragraph", "content": [{"type": "text", "text": "Discussion items"}]}
                ]
            },
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["notes", "get", "doc-123", "--format", "text", "--no-cache"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "content" in data
        assert "Discussion items" in data["content"]

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_notes_get_markdown_format(self, mock_get_client):
        """Should get note as markdown."""
        mock_client = MagicMock()
        mock_client.get_document.return_value = {
            "id": "doc-123",
            "title": "Meeting Notes",
            "created_at": "2024-01-15T10:00:00Z",
            "updated_at": "2024-01-15T11:00:00Z",
            "last_viewed_panel": {
                "content": [
                    {"type": "heading", "attrs": {"level": 2}, "content": [{"type": "text", "text": "Agenda"}]}
                ]
            },
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["notes", "get", "doc-123", "--format", "markdown", "--no-cache"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "markdown" in data
        assert "## Agenda" in data["markdown"]

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_notes_search(self, mock_get_client):
        """Should search notes."""
        mock_client = MagicMock()
        mock_client.search_documents.return_value = [
            {
                "id": "doc-123",
                "title": "Product Planning",
                "created_at": "2024-01-15T10:00:00Z",
                "updated_at": "2024-01-15T11:00:00Z",
            }
        ]
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["notes", "search", "product"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["query"] == "product"
        assert data["count"] == 1
        assert data["results"][0]["title"] == "Product Planning"

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_notes_recent(self, mock_get_client):
        """Should get recent notes."""
        mock_client = MagicMock()
        # Return a note from today
        from datetime import datetime
        mock_client.get_documents.return_value = [
            {
                "id": "doc-123",
                "title": "Today's Meeting",
                "created_at": datetime.utcnow().isoformat() + "Z",
                "updated_at": datetime.utcnow().isoformat() + "Z",
            }
        ]
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["notes", "recent", "--days", "7"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["days"] == 7


class TestTodayCommand:
    """Tests for today convenience command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_today(self, mock_get_client):
        """Should get today's notes."""
        from datetime import datetime
        mock_client = MagicMock()
        mock_client.get_documents.return_value = [
            {
                "id": "doc-123",
                "title": "Morning Standup",
                "created_at": datetime.utcnow().isoformat() + "Z",
                "updated_at": datetime.utcnow().isoformat() + "Z",
            }
        ]
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["today"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "date" in data
        assert "notes" in data


class TestExportCommands:
    """Tests for export subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_export_markdown_stdout(self, mock_get_client):
        """Should export to markdown without file."""
        mock_client = MagicMock()
        mock_client.get_document.return_value = {
            "id": "doc-123",
            "title": "Meeting Notes",
            "created_at": "2024-01-15T10:00:00Z",
            "updated_at": "2024-01-15T11:00:00Z",
            "last_viewed_panel": {
                "content": [
                    {"type": "paragraph", "content": [{"type": "text", "text": "Notes here"}]}
                ]
            },
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["export", "markdown", "doc-123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "markdown" in data
        assert "# Meeting Notes" in data["markdown"]

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_export_markdown_with_metadata(self, mock_get_client):
        """Should include YAML frontmatter when requested."""
        mock_client = MagicMock()
        mock_client.get_document.return_value = {
            "id": "doc-123",
            "title": "Meeting Notes",
            "created_at": "2024-01-15T10:00:00Z",
            "updated_at": "2024-01-15T11:00:00Z",
            "last_viewed_panel": {"content": []},
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["export", "markdown", "doc-123", "--include-metadata"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "---" in data["markdown"]
        assert "source: granola" in data["markdown"]

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_export_text_stdout(self, mock_get_client):
        """Should export to text without file."""
        mock_client = MagicMock()
        mock_client.get_document.return_value = {
            "id": "doc-123",
            "title": "Meeting Notes",
            "created_at": "2024-01-15T10:00:00Z",
            "updated_at": "2024-01-15T11:00:00Z",
            "last_viewed_panel": {
                "content": [
                    {"type": "paragraph", "content": [{"type": "text", "text": "Notes here"}]}
                ]
            },
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["export", "text", "doc-123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "text" in data
        assert "Meeting Notes" in data["text"]


class TestCacheCommands:
    """Tests for cache commands."""

    def setup_method(self):
        self.runner = CliRunner()

    def test_cache_status(self):
        """Should show cache statistics."""
        result = self.runner.invoke(cli, ["cache", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert isinstance(data, dict)

    def test_cache_clear(self):
        """Should clear cache."""
        result = self.runner.invoke(cli, ["cache", "clear"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["cleared"] is True


class TestGranolaCredentials:
    """Tests for credential loading."""

    @patch("builtins.open", mock_open(read_data='{"workos_tokens": "{\\"accessToken\\": \\"test-token\\"}"}'))
    @patch("pathlib.Path.exists")
    def test_get_credentials_success(self, mock_exists):
        """Should load credentials from file."""
        mock_exists.return_value = True

        from ruffly_utils.granola.granola_utils import get_granola_credentials
        creds = get_granola_credentials()

        assert creds["access_token"] == "test-token"

    @patch("pathlib.Path.exists")
    def test_get_credentials_missing_file(self, mock_exists):
        """Should error when credentials file is missing."""
        mock_exists.return_value = False

        from ruffly_utils.granola.granola_utils import get_granola_credentials

        with pytest.raises(SystemExit):
            get_granola_credentials()


class TestGranolaClient:
    """Tests for GranolaClient class."""

    def setup_method(self):
        self.creds = {"access_token": "test-token"}

    @patch("ruffly_utils.granola.granola_utils.get_session")
    def test_client_initialization(self, mock_get_session):
        """Should initialize client with correct settings."""
        mock_get_session.return_value = MagicMock()
        client = GranolaClient(self.creds)

        assert client.BASE_URL == "https://api.granola.ai"

    @patch("ruffly_utils.granola.granola_utils.get_session")
    def test_get_documents(self, mock_get_session):
        """Should call API to get documents."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"docs": [{"id": "doc-1"}]}
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = GranolaClient(self.creds)
        docs = client.get_documents(limit=10, offset=0)

        assert len(docs) == 1
        assert docs[0]["id"] == "doc-1"
        mock_session.request.assert_called_once()

    @patch("ruffly_utils.granola.granola_utils.get_session")
    def test_get_transcript(self, mock_get_session):
        """Should call transcript API endpoint."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.content = b'{"utterances": []}'
        mock_response.json.return_value = {
            "utterances": [
                {"speaker": "Alice", "text": "Hello", "start_time": "00:00:01"}
            ]
        }
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = GranolaClient(self.creds)
        transcript = client.get_transcript("doc-123")

        assert "utterances" in transcript
        assert transcript["utterances"][0]["speaker"] == "Alice"


class TestTranscriptCommand:
    """Tests for transcript command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_transcript_json(self, mock_get_client):
        """Should get transcript as JSON."""
        mock_client = MagicMock()
        mock_client.get_transcript.return_value = {
            "utterances": [
                {"speaker": "Alice", "text": "Hello everyone", "start_time": "00:00:01"},
                {"speaker": "Bob", "text": "Hi Alice", "start_time": "00:00:05"},
            ]
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["notes", "transcript", "doc-123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["note_id"] == "doc-123"
        assert "transcript" in data
        assert len(data["transcript"]["utterances"]) == 2

    @patch("ruffly_utils.granola.granola_utils.get_client")
    def test_transcript_text_format(self, mock_get_client):
        """Should format transcript as text with speakers."""
        mock_client = MagicMock()
        mock_client.get_transcript.return_value = {
            "utterances": [
                {"speaker": "Alice", "text": "Hello everyone", "start_time": "00:00:01"},
                {"speaker": "Bob", "text": "Hi Alice", "start_time": "00:00:05"},
            ]
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["notes", "transcript", "doc-123", "--format", "text"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "Alice:" in data["transcript"]
        assert "Bob:" in data["transcript"]
        assert data["utterance_count"] == 2


class TestErrorHandling:
    """Tests for HTTP error handling."""

    def setup_method(self):
        self.creds = {"access_token": "test-token"}

    @patch("ruffly_utils.granola.granola_utils.get_session")
    def test_401_authentication_error(self, mock_get_session):
        """Should handle 401 auth errors."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = GranolaClient(self.creds)

        with pytest.raises(SystemExit):
            client.get_documents()

    @patch("ruffly_utils.granola.granola_utils.get_session")
    def test_403_permission_error(self, mock_get_session):
        """Should handle 403 permission errors."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 403
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = GranolaClient(self.creds)

        with pytest.raises(SystemExit):
            client.get_documents()

    @patch("ruffly_utils.granola.granola_utils.get_session")
    def test_404_not_found_error(self, mock_get_session):
        """Should handle 404 not found errors."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = GranolaClient(self.creds)

        with pytest.raises(SystemExit):
            client.get_documents()

    @patch("ruffly_utils.granola.granola_utils.time.sleep")
    @patch("ruffly_utils.granola.granola_utils.get_session")
    def test_429_rate_limit_with_retry(self, mock_get_session, mock_sleep):
        """Should retry on 429 with exponential backoff."""
        mock_session = MagicMock()

        # First two calls return 429, third succeeds
        mock_429 = MagicMock()
        mock_429.status_code = 429
        mock_429.headers = {}

        mock_success = MagicMock()
        mock_success.status_code = 200
        mock_success.content = b'{"docs": []}'
        mock_success.json.return_value = {"docs": []}

        mock_session.request.side_effect = [mock_429, mock_429, mock_success]
        mock_get_session.return_value = mock_session

        client = GranolaClient(self.creds)
        docs = client.get_documents()

        assert docs == []
        assert mock_session.request.call_count == 3
        assert mock_sleep.call_count == 2  # Slept twice before success

    @patch("ruffly_utils.granola.granola_utils.time.sleep")
    @patch("ruffly_utils.granola.granola_utils.get_session")
    def test_429_rate_limit_exhausted(self, mock_get_session, mock_sleep):
        """Should error after max retries on 429."""
        mock_session = MagicMock()

        mock_429 = MagicMock()
        mock_429.status_code = 429
        mock_429.headers = {}

        # Always return 429
        mock_session.request.return_value = mock_429
        mock_get_session.return_value = mock_session

        client = GranolaClient(self.creds)

        with pytest.raises(SystemExit):
            client.get_documents()

    @patch("ruffly_utils.granola.granola_utils.time.sleep")
    @patch("ruffly_utils.granola.granola_utils.get_session")
    def test_5xx_server_error_with_retry(self, mock_get_session, mock_sleep):
        """Should retry on 5xx server errors."""
        mock_session = MagicMock()

        mock_500 = MagicMock()
        mock_500.status_code = 500

        mock_success = MagicMock()
        mock_success.status_code = 200
        mock_success.content = b'{"docs": []}'
        mock_success.json.return_value = {"docs": []}

        mock_session.request.side_effect = [mock_500, mock_success]
        mock_get_session.return_value = mock_session

        client = GranolaClient(self.creds)
        docs = client.get_documents()

        assert docs == []
        assert mock_session.request.call_count == 2
