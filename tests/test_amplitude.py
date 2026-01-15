"""Tests for the Amplitude CLI wrapper."""

import json
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.amplitude.amplitude_utils import (
    cli,
    output,
    AmplitudeAPIError,
    AmplitudeClient,
)


class TestHelpers:
    """Tests for helper functions."""

    def test_output_json(self, capsys):
        """Should output data as JSON."""
        output({"key": "value"})
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert data["key"] == "value"

    def test_output_handles_datetime(self, capsys):
        """Should handle datetime serialization."""
        from datetime import datetime

        output({"date": datetime(2024, 1, 15, 10, 30)})
        captured = capsys.readouterr()
        data = json.loads(captured.out)
        assert "2024-01-15" in data["date"]


class TestAuth:
    """Tests for authentication."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_auth_status_success(self, mock_get_client):
        """Should report authenticated status."""
        mock_client = MagicMock()
        mock_client.api_key = "test-api-key-12345"
        mock_client.list_event_types.return_value = []
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["authenticated"] is True
        assert "test-api" in data["api_key"]

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_test_connection_success(self, mock_get_client):
        """Should report successful connection."""
        mock_client = MagicMock()
        mock_client.list_event_types.return_value = [{"event_type": "signup"}]
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["test"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["connected"] is True
        assert data["event_types_count"] == 1


class TestChartsCommands:
    """Tests for charts subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_charts_query(self, mock_get_client):
        """Should query a chart."""
        mock_client = MagicMock()
        mock_client.query_chart.return_value = {
            "data": [{"date": "2024-01-15", "value": 100}]
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["charts", "query", "chart-123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data["data"]) == 1
        assert data["data"][0]["value"] == 100

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_charts_query_with_dates(self, mock_get_client):
        """Should query a chart with date range."""
        mock_client = MagicMock()
        mock_client.query_chart.return_value = {"data": []}
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(
            cli, ["charts", "query", "chart-123", "--start", "20240101", "--end", "20240115"]
        )

        assert result.exit_code == 0
        mock_client.query_chart.assert_called_once_with("chart-123", "20240101", "20240115")


class TestSegmentCommands:
    """Tests for segment subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_segment_query(self, mock_get_client):
        """Should run segmentation query."""
        mock_client = MagicMock()
        mock_client.segment_events.return_value = {
            "data": {"series": [[100, 150, 200]]},
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(
            cli, ["segment", "query", "--event", "signup", "--days", "7"]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "data" in data

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_segment_query_with_group_by(self, mock_get_client):
        """Should run segmentation with grouping."""
        mock_client = MagicMock()
        mock_client.segment_events.return_value = {"data": {}}
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(
            cli,
            ["segment", "query", "--event", "signup", "--group-by", "platform"],
        )

        assert result.exit_code == 0
        call_args = mock_client.segment_events.call_args
        assert call_args[1]["group_by"] == ["platform"]


class TestFunnelsCommands:
    """Tests for funnels subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_funnels_query_with_chart_id(self, mock_get_client):
        """Should query a funnel chart."""
        mock_client = MagicMock()
        mock_client.query_chart.return_value = {
            "data": {"steps": [{"event": "signup", "count": 1000}]}
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["funnels", "query", "funnel-123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "data" in data

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_funnels_query_with_events(self, mock_get_client):
        """Should query funnel with event list."""
        mock_client = MagicMock()
        mock_client.query_funnel.return_value = {"data": {}}
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(
            cli, ["funnels", "query", "--events", "signup,purchase"]
        )

        assert result.exit_code == 0
        mock_client.query_funnel.assert_called_once()
        call_args = mock_client.query_funnel.call_args[0]
        assert call_args[0] == ["signup", "purchase"]


class TestRetentionCommands:
    """Tests for retention subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_retention_query_with_chart_id(self, mock_get_client):
        """Should query a retention chart."""
        mock_client = MagicMock()
        mock_client.query_chart.return_value = {
            "data": {"retention_rates": [1.0, 0.5, 0.3]}
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["retention", "query", "retention-123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "data" in data

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_retention_query_with_events(self, mock_get_client):
        """Should query retention with start/return events."""
        mock_client = MagicMock()
        mock_client.query_retention.return_value = {"data": {}}
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(
            cli,
            ["retention", "query", "--start-event", "signup", "--return-event", "login"],
        )

        assert result.exit_code == 0
        mock_client.query_retention.assert_called_once()


class TestUsersCommands:
    """Tests for users subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_users_get(self, mock_get_client):
        """Should get user properties."""
        mock_client = MagicMock()
        mock_client.get_user.return_value = {
            "user_id": "user-123",
            "properties": {"plan": "pro"},
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["users", "get", "user-123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["user_id"] == "user-123"

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_users_events(self, mock_get_client):
        """Should get user events."""
        mock_client = MagicMock()
        mock_client.get_user_events.return_value = {
            "events": [{"event_type": "signup", "event_time": "2024-01-15"}]
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["users", "events", "user-123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data["events"]) == 1


class TestEventsCommands:
    """Tests for events subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_events_export(self, mock_get_client):
        """Should export events."""
        mock_client = MagicMock()
        mock_client.export_events.return_value = {
            "events": [{"event_type": "signup"}]
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(
            cli, ["events", "export", "--start", "20240101", "--end", "20240115"]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "events" in data


class TestCohortsCommands:
    """Tests for cohorts subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_cohorts_list(self, mock_get_client):
        """Should list cohorts."""
        mock_client = MagicMock()
        mock_client.list_cohorts.return_value = [
            {"id": "cohort-1", "name": "Power Users"},
            {"id": "cohort-2", "name": "New Users"},
        ]
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["cohorts", "list", "--no-cache"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2
        assert data[0]["name"] == "Power Users"

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_cohorts_get(self, mock_get_client):
        """Should get cohort details."""
        mock_client = MagicMock()
        mock_client.get_cohort.return_value = {
            "id": "cohort-1",
            "name": "Power Users",
            "size": 1000,
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["cohorts", "get", "cohort-1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "cohort-1"
        assert data["size"] == 1000

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_cohorts_users(self, mock_get_client):
        """Should export cohort users."""
        mock_client = MagicMock()
        mock_client.export_cohort.return_value = {
            "users": ["user-1", "user-2", "user-3"]
        }
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["cohorts", "users", "cohort-1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data["users"]) == 3


class TestTaxonomyCommands:
    """Tests for taxonomy subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_taxonomy_events(self, mock_get_client):
        """Should list event types."""
        mock_client = MagicMock()
        mock_client.list_event_types.return_value = [
            {"event_type": "signup", "category": "core"},
            {"event_type": "purchase", "category": "revenue"},
        ]
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["taxonomy", "events", "--no-cache"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2
        assert data[0]["event_type"] == "signup"

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_taxonomy_properties(self, mock_get_client):
        """Should list event properties."""
        mock_client = MagicMock()
        mock_client.get_event_properties.return_value = [
            {"name": "plan", "type": "string"},
            {"name": "amount", "type": "number"},
        ]
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["taxonomy", "properties", "purchase"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_taxonomy_user_properties(self, mock_get_client):
        """Should list user properties."""
        mock_client = MagicMock()
        mock_client.list_user_properties.return_value = [
            {"name": "email", "type": "string"},
            {"name": "plan", "type": "string"},
        ]
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["taxonomy", "user-properties", "--no-cache"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2


class TestCacheCommands:
    """Tests for cache subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    def test_cache_status(self):
        """Should show cache status."""
        result = self.runner.invoke(cli, ["cache", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "entries" in data
        assert "total_size_bytes" in data

    def test_cache_clear(self):
        """Should clear cache."""
        result = self.runner.invoke(cli, ["cache", "clear"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["cleared"] is True


class TestErrorHandling:
    """Tests for error handling."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_api_error_handling(self, mock_get_client):
        """Should handle API errors."""
        mock_client = MagicMock()
        mock_client.list_event_types.side_effect = AmplitudeAPIError(
            "Rate limit exceeded", status_code=429
        )
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["test"])

        assert result.exit_code == 1
        assert "Rate limit" in result.output

    @patch("ruffly_utils.amplitude.amplitude_utils.get_client")
    def test_auth_error_handling(self, mock_get_client):
        """Should handle auth errors."""
        mock_client = MagicMock()
        mock_client.list_event_types.side_effect = AmplitudeAPIError(
            "Authentication failed", status_code=401
        )
        mock_get_client.return_value = mock_client

        result = self.runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["authenticated"] is False


class TestAmplitudeClient:
    """Tests for AmplitudeClient class."""

    def setup_method(self):
        self.creds = {
            "api_key": "test-api-key",
            "secret_key": "test-secret-key",
        }

    @patch("ruffly_utils.amplitude.amplitude_utils.requests.Session")
    def test_client_initialization(self, mock_session):
        """Should initialize client with credentials."""
        mock_session.return_value = MagicMock()
        client = AmplitudeClient(self.creds)

        assert client.api_key == "test-api-key"
        assert client.secret_key == "test-secret-key"

    @patch("ruffly_utils.amplitude.amplitude_utils.requests.Session")
    def test_request_success(self, mock_session):
        """Should make successful API requests."""
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"data": "test"}
        mock_resp.text = '{"data": "test"}'
        mock_session_instance = MagicMock()
        mock_session_instance.request.return_value = mock_resp
        mock_session.return_value = mock_session_instance

        client = AmplitudeClient(self.creds)
        result = client._request("GET", "https://api.amplitude.com/test")

        assert result == {"data": "test"}

    @patch("ruffly_utils.amplitude.amplitude_utils.requests.Session")
    def test_request_auth_error(self, mock_session):
        """Should raise error on 401."""
        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_session_instance = MagicMock()
        mock_session_instance.request.return_value = mock_resp
        mock_session.return_value = mock_session_instance

        client = AmplitudeClient(self.creds)

        with pytest.raises(AmplitudeAPIError) as exc:
            client._request("GET", "https://api.amplitude.com/test")

        assert exc.value.status_code == 401
        assert "Authentication failed" in str(exc.value)

    @patch("ruffly_utils.amplitude.amplitude_utils.requests.Session")
    def test_request_rate_limit(self, mock_session):
        """Should raise error on 429."""
        mock_resp = MagicMock()
        mock_resp.status_code = 429
        mock_session_instance = MagicMock()
        mock_session_instance.request.return_value = mock_resp
        mock_session.return_value = mock_session_instance

        client = AmplitudeClient(self.creds)

        with pytest.raises(AmplitudeAPIError) as exc:
            client._request("GET", "https://api.amplitude.com/test")

        assert exc.value.status_code == 429
        assert "Rate limit" in str(exc.value)
