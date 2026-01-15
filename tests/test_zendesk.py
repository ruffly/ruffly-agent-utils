"""Tests for ruffly-zendesk CLI."""

import json
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.zendesk.zendesk_utils import (
    cli,
    error_exit,
    get_credentials,
    output,
    ZendeskClient,
    SupportClient,
)


@pytest.fixture
def runner():
    """Create a CLI test runner."""
    return CliRunner()


@pytest.fixture
def mock_credentials():
    """Mock credentials for testing."""
    return {
        "subdomain": "test-company",
        "oauth_token": "test-oauth-token",
    }


@pytest.fixture
def mock_session():
    """Create a mock requests session."""
    session = MagicMock()
    return session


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


class TestGetCredentials:
    """Tests for credential retrieval."""

    @patch("ruffly_utils.zendesk.zendesk_utils.subprocess.run")
    def test_get_credentials_from_ruffly_credentials(self, mock_run):
        """Test getting credentials from ruffly-credentials."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=json.dumps({"value": "test-subdomain"})
        )

        creds = get_credentials()
        assert mock_run.called
        # First call should be for ZENDESK_SUBDOMAIN
        first_call_args = mock_run.call_args_list[0][0][0]
        assert "ZENDESK_SUBDOMAIN" in first_call_args

    @patch("ruffly_utils.zendesk.zendesk_utils.subprocess.run")
    @patch.dict("os.environ", {"ZENDESK_SUBDOMAIN": "env-subdomain"})
    def test_get_credentials_fallback_to_env(self, mock_run):
        """Test fallback to environment variables."""
        mock_run.return_value = MagicMock(returncode=1, stdout="")

        creds = get_credentials()
        assert creds["subdomain"] == "env-subdomain"


class TestZendeskClient:
    """Tests for ZendeskClient class."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_client_initialization(self, mock_get_session, mock_credentials):
        """Test client initializes correctly."""
        mock_get_session.return_value = MagicMock()

        client = ZendeskClient(mock_credentials)
        assert client.subdomain == "test-company"
        assert client.locale == "en-us"
        assert "test-company.zendesk.com" in client.base_url

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_client_requires_subdomain(self, mock_get_session):
        """Test client requires subdomain."""
        mock_get_session.return_value = MagicMock()

        with pytest.raises(SystemExit):
            ZendeskClient({})

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_list_categories(self, mock_get_session, mock_credentials):
        """Test listing categories."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "categories": [
                {"id": 1, "name": "Getting Started"},
                {"id": 2, "name": "FAQ"},
            ]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = ZendeskClient(mock_credentials)
        categories = client.list_categories()

        assert len(categories) == 2
        assert categories[0]["name"] == "Getting Started"

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_search_articles(self, mock_get_session, mock_credentials):
        """Test searching articles."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "results": [
                {"id": 123, "title": "How to set up"},
                {"id": 456, "title": "Getting started guide"},
            ]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = ZendeskClient(mock_credentials)
        results = client.search_articles("setup")

        assert len(results) == 2
        # Verify params are passed correctly
        call_kwargs = mock_session.request.call_args[1]
        assert call_kwargs["params"]["query"] == "setup"


class TestArticlesCommands:
    """Tests for articles CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_articles_search(self, mock_get_session, mock_get_creds, runner):
        """Test articles search command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.json.return_value = {"results": []}
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["articles", "search", "test query"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "results" in data
        assert "count" in data

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_articles_get(self, mock_get_session, mock_get_creds, runner):
        """Test articles get command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "article": {"id": 123, "title": "Test Article"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["articles", "get", "123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == 123


class TestCategoriesCommands:
    """Tests for categories CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_categories_list(self, mock_get_session, mock_get_creds, runner):
        """Test categories list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "categories": [{"id": 1, "name": "FAQ"}]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["categories", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "categories" in data
        assert data["count"] == 1


class TestSectionsCommands:
    """Tests for sections CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_sections_list(self, mock_get_session, mock_get_creds, runner):
        """Test sections list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.json.return_value = {
            "sections": [{"id": 1, "name": "Basics"}]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["sections", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "sections" in data


class TestContentValidation:
    """Tests for content validation."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_validate_content_detects_todo(self, mock_get_session, mock_credentials):
        """Test that validation detects TODO markers."""
        mock_get_session.return_value = MagicMock()
        client = ZendeskClient(mock_credentials)

        result = client.validate_content(
            "Test Title",
            "This is content with TODO markers that should fail"
        )

        assert result["has_errors"] is True
        assert any("TODO" in e for e in result["errors"])

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_validate_content_short_title(self, mock_get_session, mock_credentials):
        """Test that validation detects short titles."""
        mock_get_session.return_value = MagicMock()
        client = ZendeskClient(mock_credentials)

        result = client.validate_content("Hi", "This is sufficient content " * 10)

        assert result["has_errors"] is True
        assert any("short" in e.lower() for e in result["errors"])

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_validate_content_passes_good_content(self, mock_get_session, mock_credentials):
        """Test that validation passes good content."""
        mock_get_session.return_value = MagicMock()
        client = ZendeskClient(mock_credentials)

        result = client.validate_content(
            "How to configure your account settings",
            "This is a comprehensive guide to configuring your account. " * 10
        )

        assert result["has_errors"] is False


class TestErrorHandling:
    """Tests for HTTP error handling in _request methods."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_rate_limit_429_error(self, mock_get_session, mock_credentials):
        """Test that 429 rate limit errors are handled with retry info."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.headers = {"Retry-After": "120"}
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = ZendeskClient(mock_credentials)

        with pytest.raises(SystemExit) as exc_info:
            client._request("GET", "articles.json")

        assert exc_info.value.code == 1

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_auth_401_error(self, mock_get_session, mock_credentials):
        """Test that 401 authentication errors show helpful message."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = ZendeskClient(mock_credentials)

        with pytest.raises(SystemExit) as exc_info:
            client._request("GET", "articles.json")

        assert exc_info.value.code == 1

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_permission_403_error(self, mock_get_session, mock_credentials):
        """Test that 403 permission errors are handled."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 403
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = ZendeskClient(mock_credentials)

        with pytest.raises(SystemExit) as exc_info:
            client._request("GET", "articles.json")

        assert exc_info.value.code == 1

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_not_found_404_error(self, mock_get_session, mock_credentials):
        """Test that 404 not found errors are handled."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = ZendeskClient(mock_credentials)

        with pytest.raises(SystemExit) as exc_info:
            client._request("GET", "articles/99999.json")

        assert exc_info.value.code == 1

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_support_client_rate_limit_429(self, mock_get_session, mock_credentials):
        """Test SupportClient handles 429 rate limits."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.headers = {"Retry-After": "60"}
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = SupportClient(mock_credentials)

        with pytest.raises(SystemExit) as exc_info:
            client._request("GET", "tickets.json")

        assert exc_info.value.code == 1

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_support_client_auth_401(self, mock_get_session, mock_credentials):
        """Test SupportClient handles 401 auth errors."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = SupportClient(mock_credentials)

        with pytest.raises(SystemExit) as exc_info:
            client._request("GET", "tickets.json")

        assert exc_info.value.code == 1


class TestBulkOperationsSafety:
    """Tests for bulk operations with safety module."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_bulk_update_dry_run(self, mock_get_session, mock_get_creds, runner):
        """Test bulk update with --dry-run shows preview."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }

        result = runner.invoke(
            cli, ["bulk", "update", "1,2,3", "--status", "pending", "--dry-run"]
        )

        # Should exit with code 0 for dry-run preview
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data.get("dry_run") is True
        assert data.get("operation") == "update"
        assert len(data.get("summaries", [])) == 3

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_bulk_update_requires_confirm_for_many(
        self, mock_get_session, mock_get_creds, runner
    ):
        """Test bulk update requires --confirm for >10 tickets."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }

        # Create 15 ticket IDs
        ticket_ids = ",".join(str(i) for i in range(1, 16))

        result = runner.invoke(
            cli, ["bulk", "update", ticket_ids, "--status", "pending"]
        )

        # Should be blocked without --confirm
        assert result.exit_code == 2
        data = json.loads(result.output)
        assert "blocked" in data.get("status", "").lower() or "confirm" in str(data).lower()

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_bulk_delete_dry_run(self, mock_get_session, mock_get_creds, runner):
        """Test bulk delete with --dry-run shows preview."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }

        result = runner.invoke(cli, ["bulk", "delete", "1,2,3", "--dry-run"])

        # Should exit with code 0 for dry-run preview
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data.get("dry_run") is True
        assert data.get("operation") == "delete"
        assert len(data.get("summaries", [])) == 3

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_bulk_delete_requires_confirm_for_many(
        self, mock_get_session, mock_get_creds, runner
    ):
        """Test bulk delete requires --confirm for many tickets."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }

        # Create 10 ticket IDs (threshold for delete is lower)
        ticket_ids = ",".join(str(i) for i in range(1, 11))

        result = runner.invoke(cli, ["bulk", "delete", ticket_ids])

        # Should be blocked without --confirm
        assert result.exit_code == 2
        data = json.loads(result.output)
        assert "blocked" in data.get("status", "").lower() or "confirm" in str(data).lower()

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_bulk_update_proceeds_with_confirm(
        self, mock_get_session, mock_get_creds, runner
    ):
        """Test bulk update proceeds with --confirm flag."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "job_status": {"id": "job123", "status": "queued"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        # Create 15 ticket IDs
        ticket_ids = ",".join(str(i) for i in range(1, 16))

        result = runner.invoke(
            cli, ["bulk", "update", ticket_ids, "--status", "pending", "--confirm"]
        )

        # Should proceed with --confirm
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "job_status" in str(data) or data.get("operation") == "update"


class TestTicketsCommands:
    """Tests for tickets CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_tickets_list(self, mock_get_session, mock_get_creds, runner):
        """Test tickets list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "tickets": [{"id": 1, "subject": "Test ticket"}],
            "count": 1,
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["tickets", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "tickets" in data

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_tickets_get(self, mock_get_session, mock_get_creds, runner):
        """Test tickets get command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "ticket": {"id": 123, "subject": "Test ticket"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["tickets", "get", "123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == 123

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_tickets_create(self, mock_get_session, mock_get_creds, runner):
        """Test tickets create command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "ticket": {"id": 456, "subject": "New ticket"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(
            cli,
            ["tickets", "create", "--subject", "Test Issue", "-d", "Description here"],
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == 456

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_tickets_search(self, mock_get_session, mock_get_creds, runner):
        """Test tickets search command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "results": [{"id": 1, "subject": "Test"}],
            "count": 1,
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["tickets", "search", "status:open"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "results" in data
        assert data["count"] == 1


class TestUsersCommands:
    """Tests for users CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_users_list(self, mock_get_session, mock_get_creds, runner):
        """Test users list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "users": [{"id": 1, "name": "John Doe", "email": "john@test.com"}],
            "count": 1,
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["users", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "users" in data

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_users_get(self, mock_get_session, mock_get_creds, runner):
        """Test users get command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "user": {"id": 123, "name": "John Doe"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["users", "get", "123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == 123

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_users_me(self, mock_get_session, mock_get_creds, runner):
        """Test users me command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "user": {"id": 999, "name": "Current User", "email": "me@test.com"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["users", "me"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["email"] == "me@test.com"


class TestOrganizationsCommands:
    """Tests for organizations CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_orgs_list(self, mock_get_session, mock_get_creds, runner):
        """Test orgs list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "organizations": [{"id": 1, "name": "Acme Corp"}],
            "count": 1,
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["orgs", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "organizations" in data

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_orgs_get(self, mock_get_session, mock_get_creds, runner):
        """Test orgs get command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "organization": {"id": 123, "name": "Test Org"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["orgs", "get", "123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == 123

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_orgs_create(self, mock_get_session, mock_get_creds, runner):
        """Test orgs create command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "organization": {"id": 456, "name": "New Org"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["orgs", "create", "New Org", "--domains", "neworg.com"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == 456


class TestTagsCommands:
    """Tests for tags CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_tags_list(self, mock_get_session, mock_get_creds, runner):
        """Test tags list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "tags": [{"name": "urgent", "count": 50}, {"name": "billing", "count": 30}]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["tags", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "tags" in data
        assert data["count"] == 2

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_tags_ticket(self, mock_get_session, mock_get_creds, runner):
        """Test tags ticket command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "ticket": {"id": 123, "tags": ["urgent", "billing"]}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["tags", "ticket", "123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["ticket_id"] == 123
        assert "urgent" in data["tags"]


class TestAnalyticsCommands:
    """Tests for analytics CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_analytics_stats(self, mock_get_session, mock_get_creds, runner):
        """Test analytics stats command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"count": 10}
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["analytics", "stats"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "by_status" in data
        assert "by_priority" in data


class TestAdminGroupsCommands:
    """Tests for admin groups CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_admin_groups_list(self, mock_get_session, mock_get_creds, runner):
        """Test admin groups list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "groups": [{"id": 1, "name": "Support Team"}]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["admin", "groups", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "groups" in data
        assert data["count"] == 1


class TestAdminViewsCommands:
    """Tests for admin views CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_admin_views_list(self, mock_get_session, mock_get_creds, runner):
        """Test admin views list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "views": [{"id": 1, "title": "Open Tickets"}]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["admin", "views", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "views" in data


class TestAdminMacrosCommands:
    """Tests for admin macros CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_admin_macros_list(self, mock_get_session, mock_get_creds, runner):
        """Test admin macros list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "macros": [{"id": 1, "title": "Close and Resolve"}]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["admin", "macros", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "macros" in data


class TestSatisfactionCommands:
    """Tests for satisfaction CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_satisfaction_list(self, mock_get_session, mock_get_creds, runner):
        """Test satisfaction list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "satisfaction_ratings": [{"id": 1, "score": "good"}],
            "count": 1,
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["satisfaction", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "satisfaction_ratings" in data


class TestFieldsCommands:
    """Tests for fields CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_fields_list(self, mock_get_session, mock_get_creds, runner):
        """Test fields list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "ticket_fields": [{"id": 1, "title": "Subject", "type": "text"}]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["fields", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ticket_fields" in data


class TestFormsCommands:
    """Tests for forms CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_forms_list(self, mock_get_session, mock_get_creds, runner):
        """Test forms list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "ticket_forms": [{"id": 1, "name": "Default Form"}]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["forms", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ticket_forms" in data


class TestMetricsCommands:
    """Tests for metrics CLI commands."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_metrics_get(self, mock_get_session, mock_get_creds, runner):
        """Test metrics get command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "ticket_metric": {
                "id": 1,
                "ticket_id": 123,
                "reply_time_in_minutes": {"business": 30},
            }
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["metrics", "get", "123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "reply_time_in_minutes" in data

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_metrics_list(self, mock_get_session, mock_get_creds, runner):
        """Test metrics list command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "ticket_metrics": [{"id": 1, "ticket_id": 123}],
            "count": 1,
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["metrics", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ticket_metrics" in data


class TestTestCommand:
    """Tests for test command."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_credentials")
    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_test_command(self, mock_get_session, mock_get_creds, runner):
        """Test the test connection command."""
        mock_get_creds.return_value = {
            "subdomain": "test",
            "oauth_token": "token",
        }
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"categories": [], "user": {"name": "Test User"}}
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_session.get.return_value = mock_response
        mock_get_session.return_value = mock_session

        result = runner.invoke(cli, ["test"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["status"] == "connected"


class TestSupportClientMethods:
    """Tests for SupportClient methods."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_support_client_initialization(self, mock_get_session, mock_credentials):
        """Test SupportClient initializes correctly."""
        mock_get_session.return_value = MagicMock()

        client = SupportClient(mock_credentials)
        assert client.subdomain == "test-company"
        assert "test-company.zendesk.com" in client.base_url

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_support_client_requires_subdomain(self, mock_get_session):
        """Test SupportClient requires subdomain."""
        mock_get_session.return_value = MagicMock()

        with pytest.raises(SystemExit):
            SupportClient({})

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_list_tickets(self, mock_get_session, mock_credentials):
        """Test listing tickets."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "tickets": [
                {"id": 1, "subject": "Test ticket", "status": "open"},
            ],
            "count": 1,
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = SupportClient(mock_credentials)
        result = client.list_tickets()

        assert len(result["tickets"]) == 1
        assert result["tickets"][0]["subject"] == "Test ticket"

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_create_ticket(self, mock_get_session, mock_credentials):
        """Test creating a ticket."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "ticket": {"id": 999, "subject": "New ticket"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = SupportClient(mock_credentials)
        result = client.create_ticket(
            subject="New ticket",
            description="Test description",
            priority="high",
        )

        assert result["id"] == 999
        # Verify the request was made with correct data
        call_kwargs = mock_session.request.call_args[1]
        assert call_kwargs["json"]["ticket"]["subject"] == "New ticket"
        assert call_kwargs["json"]["ticket"]["priority"] == "high"

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_search_tickets(self, mock_get_session, mock_credentials):
        """Test searching tickets."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "results": [{"id": 1, "subject": "Found ticket"}],
            "count": 1,
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = SupportClient(mock_credentials)
        result = client.search_tickets("status:open")

        assert len(result["results"]) == 1
        # Verify search query includes type:ticket prefix
        call_kwargs = mock_session.request.call_args[1]
        assert "type:ticket" in call_kwargs["params"]["query"]

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_list_organizations(self, mock_get_session, mock_credentials):
        """Test listing organizations."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "organizations": [{"id": 1, "name": "Acme Corp"}],
            "count": 1,
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = SupportClient(mock_credentials)
        result = client.list_organizations()

        assert len(result["organizations"]) == 1
        assert result["organizations"][0]["name"] == "Acme Corp"

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_create_organization(self, mock_get_session, mock_credentials):
        """Test creating an organization."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "organization": {"id": 456, "name": "New Org"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = SupportClient(mock_credentials)
        result = client.create_organization(
            name="New Org",
            domain_names=["neworg.com"],
            tags=["vip"],
        )

        assert result["id"] == 456
        call_kwargs = mock_session.request.call_args[1]
        assert call_kwargs["json"]["organization"]["name"] == "New Org"
        assert "neworg.com" in call_kwargs["json"]["organization"]["domain_names"]

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_list_groups(self, mock_get_session, mock_credentials):
        """Test listing groups."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "groups": [{"id": 1, "name": "Support"}]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = SupportClient(mock_credentials)
        result = client.list_groups()

        assert len(result) == 1
        assert result[0]["name"] == "Support"

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_list_tags(self, mock_get_session, mock_credentials):
        """Test listing tags."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "tags": [{"name": "urgent", "count": 50}]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = SupportClient(mock_credentials)
        result = client.list_tags()

        assert len(result) == 1
        assert result[0]["name"] == "urgent"

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_bulk_update_tickets(self, mock_get_session, mock_credentials):
        """Test bulk updating tickets."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "job_status": {"id": "job123", "status": "queued"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = SupportClient(mock_credentials)
        result = client.bulk_update_tickets(
            ticket_ids=[1, 2, 3],
            status="pending",
        )

        assert result["job_status"]["status"] == "queued"
        assert result["ticket_count"] == 3


class TestHTMLToMarkdown:
    """Tests for HTML to Markdown conversion."""

    def test_html_to_markdown_headings(self):
        """Test heading conversion."""
        from ruffly_utils.zendesk.zendesk_utils import html_to_markdown

        html = "<h1>Main Title</h1><h2>Subtitle</h2>"
        result = html_to_markdown(html)

        assert "# Main Title" in result
        assert "## Subtitle" in result

    def test_html_to_markdown_bold_italic(self):
        """Test bold and italic conversion."""
        from ruffly_utils.zendesk.zendesk_utils import html_to_markdown

        html = "<strong>Bold</strong> and <em>italic</em>"
        result = html_to_markdown(html)

        assert "**Bold**" in result
        assert "*italic*" in result

    def test_html_to_markdown_lists(self):
        """Test list conversion."""
        from ruffly_utils.zendesk.zendesk_utils import html_to_markdown

        html = "<ul><li>Item 1</li><li>Item 2</li></ul>"
        result = html_to_markdown(html)

        assert "- Item 1" in result
        assert "- Item 2" in result

    def test_html_to_markdown_links(self):
        """Test link conversion."""
        from ruffly_utils.zendesk.zendesk_utils import html_to_markdown

        html = '<a href="https://example.com">Example</a>'
        result = html_to_markdown(html)

        assert "[Example](https://example.com)" in result

    def test_html_to_markdown_code(self):
        """Test code conversion."""
        from ruffly_utils.zendesk.zendesk_utils import html_to_markdown

        html = "<code>inline code</code>"
        result = html_to_markdown(html)

        assert "`inline code`" in result


class TestZendeskClientMethods:
    """Additional tests for ZendeskClient methods."""

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_list_articles(self, mock_get_session, mock_credentials):
        """Test listing articles."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "articles": [{"id": 1, "title": "Test Article"}],
            "page": 1,
            "page_count": 1,
            "count": 1,
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = ZendeskClient(mock_credentials)
        result = client.list_articles()

        assert len(result["articles"]) == 1
        assert result["count"] == 1

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_get_article(self, mock_get_session, mock_credentials):
        """Test getting an article."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "article": {"id": 123, "title": "Test", "body": "<p>Content</p>"}
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = ZendeskClient(mock_credentials)
        result = client.get_article(123)

        assert result["id"] == 123
        assert result["title"] == "Test"

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_list_sections(self, mock_get_session, mock_credentials):
        """Test listing sections."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "sections": [{"id": 1, "name": "Getting Started"}]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = ZendeskClient(mock_credentials)
        result = client.list_sections()

        assert len(result) == 1
        assert result[0]["name"] == "Getting Started"

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_validate_content_lorem_ipsum(self, mock_get_session, mock_credentials):
        """Test validation detects lorem ipsum."""
        mock_get_session.return_value = MagicMock()
        client = ZendeskClient(mock_credentials)

        result = client.validate_content(
            "Test Title",
            "Lorem ipsum dolor sit amet consectetur adipiscing elit."
        )

        assert result["has_errors"] is True
        assert any("lorem ipsum" in e.lower() for e in result["errors"])

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_validate_content_placeholder(self, mock_get_session, mock_credentials):
        """Test validation detects [insert...] placeholders."""
        mock_get_session.return_value = MagicMock()
        client = ZendeskClient(mock_credentials)

        result = client.validate_content(
            "Test Title",
            "Please [insert your name here] to continue. " * 10
        )

        assert result["has_errors"] is True
        assert any("insert" in e.lower() for e in result["errors"])

    @patch("ruffly_utils.zendesk.zendesk_utils.get_session")
    def test_find_similar_articles(self, mock_get_session, mock_credentials):
        """Test finding similar articles."""
        mock_session = MagicMock()
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "results": [
                {"id": 1, "title": "Password Reset Guide"},
                {"id": 2, "title": "How to Reset Account"},
            ]
        }
        mock_response.raise_for_status = MagicMock()
        mock_session.request.return_value = mock_response
        mock_get_session.return_value = mock_session

        client = ZendeskClient(mock_credentials)
        result = client.find_similar_articles("Reset Password")

        assert "matches" in result
        assert "has_duplicates" in result
        assert "total_found" in result
