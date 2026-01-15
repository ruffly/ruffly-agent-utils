"""Tests for ruffly-google-calendar CLI."""

import json
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.google_calendar.calendar_utils import (
    cli,
    error_exit,
    format_acl_rule,
    format_calendar,
    format_event,
    output,
    parse_datetime,
    parse_recurrence,
    parse_reminder,
    parse_color,
    COLOR_MAP,
    COLOR_NAME_TO_ID,
    _parse_date_range,
    _find_available_slots,
    _slots_in_range,
)


# Test account email used in all tests
TEST_ACCOUNT = "test@example.com"


@pytest.fixture
def runner():
    """Create a CLI test runner."""
    return CliRunner()


@pytest.fixture
def mock_calendar_service():
    """Create a mock Google Calendar service."""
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

    def test_parse_datetime_iso_format(self):
        """Test parsing ISO datetime format."""
        result = parse_datetime("2025-01-15T10:30:00")
        assert result == "2025-01-15T10:30:00"

    def test_parse_datetime_date_only(self):
        """Test parsing date-only format."""
        result = parse_datetime("2025-01-15")
        assert "2025-01-15" in result

    def test_parse_datetime_space_separated(self):
        """Test parsing space-separated datetime."""
        result = parse_datetime("2025-01-15 10:30")
        assert "2025-01-15" in result
        assert "10:30" in result

    def test_format_event(self):
        """Test event formatting."""
        event = {
            "id": "event-123",
            "summary": "Test Meeting",
            "description": "A test meeting",
            "location": "Room 101",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "status": "confirmed",
            "htmlLink": "https://calendar.google.com/event/123",
            "attendees": [
                {"email": "user@example.com", "responseStatus": "accepted"}
            ],
            "created": "2025-01-10T00:00:00Z",
            "updated": "2025-01-12T00:00:00Z",
        }

        result = format_event(event)

        assert result["id"] == "event-123"
        assert result["summary"] == "Test Meeting"
        assert result["start"] == "2025-01-15T10:00:00"
        assert result["attendees"][0]["email"] == "user@example.com"
        assert result["recurring"] is False

    def test_format_event_all_day(self):
        """Test formatting all-day event."""
        event = {
            "id": "event-456",
            "summary": "Holiday",
            "start": {"date": "2025-01-15"},
            "end": {"date": "2025-01-16"},
        }

        result = format_event(event)

        assert result["start"] == "2025-01-15"
        assert result["end"] == "2025-01-16"

    def test_format_calendar(self):
        """Test calendar formatting."""
        calendar = {
            "id": "primary",
            "summary": "My Calendar",
            "description": "Personal calendar",
            "primary": True,
            "accessRole": "owner",
            "backgroundColor": "#4285f4",
            "timeZone": "America/New_York",
        }

        result = format_calendar(calendar)

        assert result["id"] == "primary"
        assert result["summary"] == "My Calendar"
        assert result["primary"] is True
        assert result["time_zone"] == "America/New_York"


class TestRecurrenceAndReminderParsing:
    """Tests for recurrence and reminder parsing."""

    def test_parse_recurrence_daily(self):
        """Test parsing simple daily recurrence."""
        result = parse_recurrence("daily")
        assert result == ["RRULE:FREQ=DAILY"]

    def test_parse_recurrence_weekly(self):
        """Test parsing simple weekly recurrence."""
        result = parse_recurrence("weekly")
        assert result == ["RRULE:FREQ=WEEKLY"]

    def test_parse_recurrence_monthly(self):
        """Test parsing simple monthly recurrence."""
        result = parse_recurrence("monthly")
        assert result == ["RRULE:FREQ=MONTHLY"]

    def test_parse_recurrence_yearly(self):
        """Test parsing simple yearly recurrence."""
        result = parse_recurrence("yearly")
        assert result == ["RRULE:FREQ=YEARLY"]

    def test_parse_recurrence_daily_with_count(self):
        """Test parsing daily recurrence with count."""
        result = parse_recurrence("daily:10")
        assert result == ["RRULE:FREQ=DAILY;COUNT=10"]

    def test_parse_recurrence_weekly_with_days(self):
        """Test parsing weekly recurrence with specific days."""
        result = parse_recurrence("weekly:MO,WE,FR")
        assert result == ["RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR"]

    def test_parse_recurrence_weekly_single_day(self):
        """Test parsing weekly recurrence with single day."""
        result = parse_recurrence("weekly:TU")
        assert result == ["RRULE:FREQ=WEEKLY;BYDAY=TU"]

    def test_parse_recurrence_with_until(self):
        """Test parsing recurrence with until date."""
        result = parse_recurrence("daily:until:2025-12-31")
        assert result == ["RRULE:FREQ=DAILY;UNTIL=20251231T235959Z"]

    def test_parse_recurrence_full_rrule(self):
        """Test passing full RRULE through."""
        rrule = "RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR;COUNT=12"
        result = parse_recurrence(rrule)
        assert result == [rrule]

    def test_parse_recurrence_shorthand_days(self):
        """Test parsing shorthand day list."""
        result = parse_recurrence("mo,we,fr")
        assert result == ["RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR"]

    def test_parse_recurrence_invalid(self):
        """Test parsing invalid recurrence pattern."""
        with pytest.raises(SystemExit):
            parse_recurrence("invalid")

    def test_parse_reminder_minutes_only(self):
        """Test parsing reminder with just minutes."""
        result = parse_reminder("30")
        assert result == {"method": "popup", "minutes": 30}

    def test_parse_reminder_popup_with_method(self):
        """Test parsing reminder with popup method."""
        result = parse_reminder("popup:15")
        assert result == {"method": "popup", "minutes": 15}

    def test_parse_reminder_email_with_method(self):
        """Test parsing reminder with email method."""
        result = parse_reminder("email:60")
        assert result == {"method": "email", "minutes": 60}

    def test_parse_reminder_invalid_method(self):
        """Test parsing reminder with invalid method."""
        with pytest.raises(SystemExit):
            parse_reminder("sms:30")


class TestFormatAclRule:
    """Tests for ACL rule formatting."""

    def test_format_acl_rule(self):
        """Test ACL rule formatting."""
        rule = {
            "id": "user:test@example.com",
            "role": "writer",
            "scope": {
                "type": "user",
                "value": "test@example.com",
            },
            "etag": "abc123",
        }

        result = format_acl_rule(rule)

        assert result["id"] == "user:test@example.com"
        assert result["role"] == "writer"
        assert result["scope_type"] == "user"
        assert result["scope_value"] == "test@example.com"

    def test_format_acl_rule_domain(self):
        """Test ACL rule formatting for domain scope."""
        rule = {
            "id": "domain:example.com",
            "role": "reader",
            "scope": {
                "type": "domain",
                "value": "example.com",
            },
        }

        result = format_acl_rule(rule)

        assert result["scope_type"] == "domain"
        assert result["scope_value"] == "example.com"


class TestAuthCommands:
    """Tests for auth CLI commands - now redirects to ruffly-google-auth."""

    @patch("ruffly_utils.google_calendar.calendar_utils.list_accounts")
    def test_auth_status_no_accounts(self, mock_list_accounts, runner):
        """Test auth status when no accounts configured."""
        mock_list_accounts.return_value = []

        result = runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["logged_in"] is False
        assert "ruffly-google-auth add" in data["message"]

    @patch("ruffly_utils.google_calendar.calendar_utils.list_accounts")
    def test_auth_status_lists_accounts(self, mock_list_accounts, runner):
        """Test auth status lists available accounts."""
        mock_list_accounts.return_value = [
            {"email": "user1@example.com"},
            {"email": "user2@example.com"},
        ]

        result = runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] == 2
        assert "user1@example.com" in data["accounts"]

    def test_auth_login_redirects(self, runner):
        """Test auth login redirects to ruffly-google-auth."""
        result = runner.invoke(cli, ["auth", "login"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ruffly-google-auth" in data["message"]
        assert "add" in data["commands"]

    def test_auth_logout_redirects(self, runner):
        """Test auth logout redirects to ruffly-google-auth."""
        result = runner.invoke(cli, ["auth", "logout"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ruffly-google-auth" in data["message"]


class TestCalendarsCommands:
    """Tests for calendars CLI commands."""

    def test_calendars_list(self, runner, mock_calendar_service):
        """Test calendars list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "items": [
                {
                    "id": "primary",
                    "summary": "My Calendar",
                    "primary": True,
                    "accessRole": "owner",
                    "timeZone": "America/New_York",
                }
            ]
        }
        mock_calendar_service.calendarList.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, ["calendars", "list", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "calendars" in data
        assert data["count"] == 1
        assert data["calendars"][0]["id"] == "primary"

    def test_calendars_get(self, runner, mock_calendar_service):
        """Test calendars get command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "primary",
            "summary": "My Calendar",
            "primary": True,
            "accessRole": "owner",
            "timeZone": "America/New_York",
        }
        mock_calendar_service.calendarList.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, ["calendars", "get", "primary", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "primary"
        assert data["summary"] == "My Calendar"

    def test_calendars_list_requires_account(self, runner):
        """Test that calendars list requires --account flag."""
        result = runner.invoke(cli, ["calendars", "list"])
        assert result.exit_code != 0
        assert "Missing option" in result.output or "required" in result.output.lower()


class TestEventsCommands:
    """Tests for events CLI commands."""

    def test_events_list(self, runner, mock_calendar_service):
        """Test events list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "items": [
                {
                    "id": "event-123",
                    "summary": "Test Meeting",
                    "start": {"dateTime": "2025-01-15T10:00:00"},
                    "end": {"dateTime": "2025-01-15T11:00:00"},
                    "status": "confirmed",
                }
            ]
        }
        mock_calendar_service.events.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, ["events", "list", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "events" in data
        assert data["count"] == 1
        assert data["events"][0]["summary"] == "Test Meeting"

    def test_events_get(self, runner, mock_calendar_service):
        """Test events get command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "event-123",
            "summary": "Test Meeting",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, ["events", "get", "event-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["id"] == "event-123"
        assert data["summary"] == "Test Meeting"

    def test_events_create(self, runner, mock_calendar_service):
        """Test events create command."""
        mock_insert = MagicMock()
        mock_insert.execute.return_value = {
            "id": "new-event-123",
            "summary": "New Meeting",
            "start": {"dateTime": "2025-01-15T14:00:00"},
            "end": {"dateTime": "2025-01-15T15:00:00"},
            "status": "confirmed",
            "htmlLink": "https://calendar.google.com/event/new-event-123",
        }
        mock_calendar_service.events.return_value.insert.return_value = mock_insert

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "create", "New Meeting",
                "--start", "2025-01-15 14:00",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["event"]["summary"] == "New Meeting"

    def test_events_update(self, runner, mock_calendar_service):
        """Test events update command."""
        # First get the existing event
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "event-123",
            "summary": "Old Title",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
        }
        mock_calendar_service.events.return_value.get.return_value = mock_get

        # Then update it
        mock_update = MagicMock()
        mock_update.execute.return_value = {
            "id": "event-123",
            "summary": "New Title",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "update", "event-123",
                "--summary", "New Title",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["updated"] is True
        assert data["event"]["summary"] == "New Title"

    def test_events_delete_with_confirm(self, runner, mock_calendar_service):
        """Test events delete command with confirm flag."""
        mock_delete = MagicMock()
        mock_delete.execute.return_value = None
        mock_calendar_service.events.return_value.delete.return_value = mock_delete

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "delete", "event-123", "--confirm", "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "event"

    def test_events_quick_add(self, runner, mock_calendar_service):
        """Test events quick-add command."""
        mock_quick_add = MagicMock()
        mock_quick_add.execute.return_value = {
            "id": "quick-event-123",
            "summary": "Meeting tomorrow at 3pm",
            "start": {"dateTime": "2025-01-16T15:00:00"},
            "end": {"dateTime": "2025-01-16T16:00:00"},
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.quickAdd.return_value = mock_quick_add

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "quick-add", "Meeting tomorrow at 3pm", "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert "Meeting tomorrow at 3pm" in data["event"]["summary"]

    def test_events_move(self, runner, mock_calendar_service):
        """Test events move command."""
        mock_move = MagicMock()
        mock_move.execute.return_value = {
            "id": "event-123",
            "summary": "Test Meeting",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.move.return_value = mock_move

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "move", "event-123", "work-calendar", "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["moved"] is True
        assert data["to_calendar"] == "work-calendar"


class TestFreebusyCommands:
    """Tests for freebusy CLI commands."""

    def test_freebusy_query(self, runner, mock_calendar_service):
        """Test freebusy query command."""
        mock_query = MagicMock()
        mock_query.execute.return_value = {
            "calendars": {
                "primary": {
                    "busy": [
                        {
                            "start": "2025-01-15T10:00:00Z",
                            "end": "2025-01-15T11:00:00Z"
                        }
                    ]
                }
            }
        }
        mock_calendar_service.freebusy.return_value.query.return_value = mock_query

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "freebusy", "query",
                "2025-01-15T09:00:00", "2025-01-15T17:00:00",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "calendars" in data
        assert "primary" in data["calendars"]
        assert len(data["calendars"]["primary"]) == 1


class TestShortcutCommands:
    """Tests for shortcut CLI commands."""

    def test_today_command(self, runner, mock_calendar_service):
        """Test today command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "items": [
                {
                    "id": "event-today",
                    "summary": "Today's Meeting",
                    "start": {"dateTime": "2025-01-15T10:00:00"},
                    "end": {"dateTime": "2025-01-15T11:00:00"},
                    "status": "confirmed",
                }
            ]
        }
        mock_calendar_service.events.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, ["today", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "events" in data
        assert "date" in data

    def test_week_command(self, runner, mock_calendar_service):
        """Test week command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "items": [
                {
                    "id": "event-week",
                    "summary": "This Week's Meeting",
                    "start": {"dateTime": "2025-01-16T14:00:00"},
                    "end": {"dateTime": "2025-01-16T15:00:00"},
                    "status": "confirmed",
                }
            ]
        }
        mock_calendar_service.events.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, ["week", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "events" in data
        assert "start_date" in data
        assert "end_date" in data


class TestTestCommand:
    """Tests for test CLI command."""

    def test_test_connection_success(self, runner, mock_calendar_service):
        """Test successful connection test."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "primary",
            "summary": "My Calendar",
            "timeZone": "America/New_York",
        }
        mock_calendar_service.calendarList.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, ["test", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["status"] == "connected"
        assert data["primary_calendar"] == "My Calendar"


class TestEventsInstances:
    """Tests for events instances command."""

    def test_events_instances(self, runner, mock_calendar_service):
        """Test events instances command."""
        mock_instances = MagicMock()
        mock_instances.execute.return_value = {
            "items": [
                {
                    "id": "event-123_20250115T100000Z",
                    "summary": "Weekly Meeting",
                    "start": {"dateTime": "2025-01-15T10:00:00"},
                    "end": {"dateTime": "2025-01-15T11:00:00"},
                    "recurringEventId": "event-123",
                    "status": "confirmed",
                },
                {
                    "id": "event-123_20250122T100000Z",
                    "summary": "Weekly Meeting",
                    "start": {"dateTime": "2025-01-22T10:00:00"},
                    "end": {"dateTime": "2025-01-22T11:00:00"},
                    "recurringEventId": "event-123",
                    "status": "confirmed",
                },
            ]
        }
        mock_calendar_service.events.return_value.instances.return_value = mock_instances

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, ["events", "instances", "event-123", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "instances" in data
        assert data["count"] == 2
        assert data["recurring_event_id"] == "event-123"
        assert data["instances"][0]["recurring"] is True


class TestEventsCreateOptions:
    """Tests for events create with various options."""

    def test_events_create_with_meet(self, runner, mock_calendar_service):
        """Test events create with Google Meet."""
        mock_insert = MagicMock()
        mock_insert.execute.return_value = {
            "id": "new-event-meet",
            "summary": "Video Call",
            "start": {"dateTime": "2025-01-15T14:00:00"},
            "end": {"dateTime": "2025-01-15T15:00:00"},
            "conferenceData": {
                "entryPoints": [
                    {
                        "entryPointType": "video",
                        "uri": "https://meet.google.com/abc-defg-hij"
                    }
                ]
            },
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.insert.return_value = mock_insert

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "create", "Video Call",
                "--start", "2025-01-15 14:00",
                "--meet",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["event"]["meet_link"] == "https://meet.google.com/abc-defg-hij"

    def test_events_create_with_recurrence(self, runner, mock_calendar_service):
        """Test events create with recurrence."""
        mock_insert = MagicMock()
        mock_insert.execute.return_value = {
            "id": "new-recurring-event",
            "summary": "Daily Standup",
            "start": {"dateTime": "2025-01-15T09:00:00"},
            "end": {"dateTime": "2025-01-15T09:30:00"},
            "recurrence": ["RRULE:FREQ=DAILY;COUNT=10"],
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.insert.return_value = mock_insert

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "create", "Daily Standup",
                "--start", "2025-01-15 09:00",
                "--recurrence", "daily:10",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["event"]["recurrence"] == ["RRULE:FREQ=DAILY;COUNT=10"]

    def test_events_create_all_day(self, runner, mock_calendar_service):
        """Test events create all-day event."""
        mock_insert = MagicMock()
        mock_insert.execute.return_value = {
            "id": "new-all-day-event",
            "summary": "Company Holiday",
            "start": {"date": "2025-01-20"},
            "end": {"date": "2025-01-20"},
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.insert.return_value = mock_insert

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "create", "Company Holiday",
                "--start", "2025-01-20",
                "--all-day",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["event"]["start"] == "2025-01-20"

    def test_events_create_with_attendees(self, runner, mock_calendar_service):
        """Test events create with attendees."""
        mock_insert = MagicMock()
        mock_insert.execute.return_value = {
            "id": "new-meeting-event",
            "summary": "Team Meeting",
            "start": {"dateTime": "2025-01-15T14:00:00"},
            "end": {"dateTime": "2025-01-15T15:00:00"},
            "attendees": [
                {"email": "user1@example.com", "responseStatus": "needsAction"},
                {"email": "user2@example.com", "responseStatus": "needsAction"},
            ],
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.insert.return_value = mock_insert

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "create", "Team Meeting",
                "--start", "2025-01-15 14:00",
                "--attendee", "user1@example.com",
                "--attendee", "user2@example.com",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert len(data["event"]["attendees"]) == 2

    def test_events_create_with_reminders(self, runner, mock_calendar_service):
        """Test events create with reminders."""
        mock_insert = MagicMock()
        mock_insert.execute.return_value = {
            "id": "new-reminder-event",
            "summary": "Important Meeting",
            "start": {"dateTime": "2025-01-15T14:00:00"},
            "end": {"dateTime": "2025-01-15T15:00:00"},
            "reminders": {
                "useDefault": False,
                "overrides": [
                    {"method": "popup", "minutes": 30},
                    {"method": "email", "minutes": 60},
                ]
            },
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.insert.return_value = mock_insert

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "create", "Important Meeting",
                "--start", "2025-01-15 14:00",
                "--reminder", "30",
                "--reminder", "email:60",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["event"]["reminders"] is not None


class TestEventsDeleteDryRun:
    """Tests for events delete dry-run functionality."""

    def test_events_delete_dry_run(self, runner, mock_calendar_service):
        """Test events delete with dry-run flag."""
        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "delete", "event-123", "--dry-run",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True
        assert data["operation"] == "delete"
        assert data["would_affect_count"] == 1


class TestAclCommands:
    """Tests for ACL CLI commands."""

    def test_acl_list(self, runner, mock_calendar_service):
        """Test ACL list command."""
        mock_list = MagicMock()
        mock_list.execute.return_value = {
            "items": [
                {
                    "id": "user:owner@example.com",
                    "role": "owner",
                    "scope": {"type": "user", "value": "owner@example.com"},
                },
                {
                    "id": "user:reader@example.com",
                    "role": "reader",
                    "scope": {"type": "user", "value": "reader@example.com"},
                },
            ]
        }
        mock_calendar_service.acl.return_value.list.return_value = mock_list

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, ["acl", "list", "primary", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "rules" in data
        assert data["count"] == 2
        assert data["rules"][0]["role"] == "owner"

    def test_acl_get(self, runner, mock_calendar_service):
        """Test ACL get command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "user:test@example.com",
            "role": "writer",
            "scope": {"type": "user", "value": "test@example.com"},
        }
        mock_calendar_service.acl.return_value.get.return_value = mock_get

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, ["acl", "get", "primary", "user:test@example.com", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["role"] == "writer"
        assert data["scope_value"] == "test@example.com"

    def test_acl_add(self, runner, mock_calendar_service):
        """Test ACL add command."""
        mock_insert = MagicMock()
        mock_insert.execute.return_value = {
            "id": "user:new@example.com",
            "role": "reader",
            "scope": {"type": "user", "value": "new@example.com"},
        }
        mock_calendar_service.acl.return_value.insert.return_value = mock_insert

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "acl", "add", "primary", "new@example.com",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["added"] is True
        assert data["rule"]["role"] == "reader"

    def test_acl_add_with_role(self, runner, mock_calendar_service):
        """Test ACL add command with specific role."""
        mock_insert = MagicMock()
        mock_insert.execute.return_value = {
            "id": "user:editor@example.com",
            "role": "writer",
            "scope": {"type": "user", "value": "editor@example.com"},
        }
        mock_calendar_service.acl.return_value.insert.return_value = mock_insert

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "acl", "add", "primary", "editor@example.com", "--role", "writer",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["rule"]["role"] == "writer"

    def test_acl_add_domain(self, runner, mock_calendar_service):
        """Test ACL add command for domain."""
        mock_insert = MagicMock()
        mock_insert.execute.return_value = {
            "id": "domain:example.com",
            "role": "reader",
            "scope": {"type": "domain", "value": "example.com"},
        }
        mock_calendar_service.acl.return_value.insert.return_value = mock_insert

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "acl", "add", "primary", "example.com", "--domain",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["rule"]["scope_type"] == "domain"

    def test_acl_update(self, runner, mock_calendar_service):
        """Test ACL update command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "user:test@example.com",
            "role": "reader",
            "scope": {"type": "user", "value": "test@example.com"},
        }
        mock_calendar_service.acl.return_value.get.return_value = mock_get

        mock_update = MagicMock()
        mock_update.execute.return_value = {
            "id": "user:test@example.com",
            "role": "writer",
            "scope": {"type": "user", "value": "test@example.com"},
        }
        mock_calendar_service.acl.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "acl", "update", "primary", "user:test@example.com", "--role", "writer",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["updated"] is True
        assert data["rule"]["role"] == "writer"

    def test_acl_delete_with_confirm(self, runner, mock_calendar_service):
        """Test ACL delete command with confirm flag."""
        mock_delete = MagicMock()
        mock_delete.execute.return_value = None
        mock_calendar_service.acl.return_value.delete.return_value = mock_delete

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "acl", "delete", "primary", "user:test@example.com", "--confirm",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"
        assert data["resource_type"] == "acl_rule"

    def test_acl_delete_dry_run(self, runner, mock_calendar_service):
        """Test ACL delete with dry-run flag."""
        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "acl", "delete", "primary", "user:test@example.com", "--dry-run",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True
        assert data["operation"] == "delete"


class TestFormatEventWithMeet:
    """Tests for format_event with Meet link extraction."""

    def test_format_event_with_meet_link(self):
        """Test event formatting with Google Meet link."""
        event = {
            "id": "meet-event-123",
            "summary": "Video Call",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "conferenceData": {
                "entryPoints": [
                    {
                        "entryPointType": "video",
                        "uri": "https://meet.google.com/abc-defg-hij"
                    },
                    {
                        "entryPointType": "phone",
                        "uri": "tel:+1-555-123-4567"
                    }
                ]
            }
        }

        result = format_event(event)

        assert result["meet_link"] == "https://meet.google.com/abc-defg-hij"

    def test_format_event_with_custom_reminders(self):
        """Test event formatting with custom reminders."""
        event = {
            "id": "reminder-event-123",
            "summary": "Important Meeting",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "reminders": {
                "useDefault": False,
                "overrides": [
                    {"method": "popup", "minutes": 30},
                    {"method": "email", "minutes": 60},
                ]
            }
        }

        result = format_event(event)

        assert result["reminders"] is not None
        assert len(result["reminders"]) == 2

    def test_format_event_with_recurring_id(self):
        """Test event formatting for recurring event instance."""
        event = {
            "id": "instance-123",
            "summary": "Recurring Meeting",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "recurringEventId": "base-event-456",
        }

        result = format_event(event)

        assert result["recurring"] is True
        assert result["recurring_event_id"] == "base-event-456"


class TestParseDateRange:
    """Tests for date range parsing helper."""

    def test_parse_date_range_with_to(self):
        """Test parsing date range with 'to' separator."""
        start, end = _parse_date_range("2026-01-06 to 2026-01-10")
        assert start == "2026-01-06"
        assert end == "2026-01-10"

    def test_parse_date_range_with_comma(self):
        """Test parsing date range with comma separator."""
        start, end = _parse_date_range("2026-01-06,2026-01-10")
        assert start == "2026-01-06"
        assert end == "2026-01-10"

    def test_parse_date_range_single_date(self):
        """Test parsing single date (same start and end)."""
        start, end = _parse_date_range("2026-01-06")
        assert start == "2026-01-06"
        assert end == "2026-01-06"

    def test_parse_date_range_with_whitespace(self):
        """Test parsing date range with extra whitespace."""
        start, end = _parse_date_range("  2026-01-06  to  2026-01-10  ")
        assert start == "2026-01-06"
        assert end == "2026-01-10"

    def test_parse_date_range_invalid_format(self):
        """Test parsing date range with invalid date format."""
        with pytest.raises(ValueError) as exc_info:
            _parse_date_range("01-06-2026 to 01-10-2026")
        assert "Invalid date format" in str(exc_info.value)

    def test_parse_date_range_invalid_date(self):
        """Test parsing date range with invalid date value."""
        with pytest.raises(ValueError) as exc_info:
            _parse_date_range("2026-13-01 to 2026-01-10")  # Invalid month
        assert "Invalid date format" in str(exc_info.value)


class TestFindAvailableSlots:
    """Tests for the find available slots helper functions."""

    def test_find_slots_empty_calendar(self):
        """Test finding slots when calendars are completely free."""
        try:
            from zoneinfo import ZoneInfo
        except ImportError:
            from backports.zoneinfo import ZoneInfo

        utc = ZoneInfo("UTC")
        my_tz = ZoneInfo("America/Los_Angeles")

        # Monday 2026-01-05 (weekday) from 9am to 5pm PT
        # 9am PT = 5pm UTC, 5pm PT = 1am next day UTC
        start = datetime(2026, 1, 5, 17, 0, 0, tzinfo=utc)  # 9am PT
        end = datetime(2026, 1, 6, 1, 0, 0, tzinfo=utc)  # 5pm PT

        slots = _find_available_slots(
            busy_periods=[],
            start_dt=start,
            end_dt=end,
            duration_minutes=30,
            working_hours=True,
            working_start=9,
            working_end=17,
            my_tz=my_tz,
            their_tz=None,
        )

        # Should have slots from 9am to 4:30pm (16 30-min slots)
        assert len(slots) > 0
        # Check first slot is at 9am PT
        assert "09:00:00" in slots[0]["start"]

    def test_find_slots_with_busy_period(self):
        """Test finding slots with a busy period in the middle."""
        try:
            from zoneinfo import ZoneInfo
        except ImportError:
            from backports.zoneinfo import ZoneInfo

        utc = ZoneInfo("UTC")
        my_tz = ZoneInfo("America/Los_Angeles")

        # Monday 2026-01-05 (weekday)
        start = datetime(2026, 1, 5, 17, 0, 0, tzinfo=utc)  # 9am PT
        end = datetime(2026, 1, 6, 1, 0, 0, tzinfo=utc)  # 5pm PT

        # Busy from 10am-11am PT (6pm-7pm UTC)
        busy_periods = [
            {
                "start": datetime(2026, 1, 5, 18, 0, 0, tzinfo=utc),
                "end": datetime(2026, 1, 5, 19, 0, 0, tzinfo=utc),
            }
        ]

        slots = _find_available_slots(
            busy_periods=busy_periods,
            start_dt=start,
            end_dt=end,
            duration_minutes=30,
            working_hours=True,
            working_start=9,
            working_end=17,
            my_tz=my_tz,
            their_tz=None,
        )

        # Should not have any slots between 10am and 11am
        slot_starts = [s["start"] for s in slots]
        assert not any("10:00" in s for s in slot_starts)
        assert not any("10:30" in s for s in slot_starts)

    def test_find_slots_with_timezone_conversion(self):
        """Test finding slots with attendee timezone conversion."""
        try:
            from zoneinfo import ZoneInfo
        except ImportError:
            from backports.zoneinfo import ZoneInfo

        utc = ZoneInfo("UTC")
        my_tz = ZoneInfo("America/Los_Angeles")  # PT
        their_tz = ZoneInfo("America/Chicago")  # CT (2 hours ahead)

        # Monday 2026-01-05
        start = datetime(2026, 1, 5, 17, 0, 0, tzinfo=utc)  # 9am PT
        end = datetime(2026, 1, 6, 1, 0, 0, tzinfo=utc)  # 5pm PT

        slots = _find_available_slots(
            busy_periods=[],
            start_dt=start,
            end_dt=end,
            duration_minutes=30,
            working_hours=True,
            working_start=9,
            working_end=17,
            my_tz=my_tz,
            their_tz=their_tz,
        )

        assert len(slots) > 0
        # Should have attendee_start and attendee_end fields
        assert "attendee_start" in slots[0]
        assert "attendee_end" in slots[0]


class TestFindTimeCommand:
    """Tests for the find-time CLI command."""

    def test_find_time_basic(self, runner, mock_calendar_service):
        """Test basic find-time command."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "primary",
            "summary": "My Calendar",
            "timeZone": "America/Los_Angeles",
        }
        mock_calendar_service.calendarList.return_value.get.return_value = mock_get

        mock_query = MagicMock()
        mock_query.execute.return_value = {
            "calendars": {
                "primary": {"busy": []},
                "attendee@example.com": {"busy": []},
            }
        }
        mock_calendar_service.freebusy.return_value.query.return_value = mock_query

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "find-time",
                "-a", "attendee@example.com",
                "-r", "2026-01-05 to 2026-01-09",  # Mon-Fri
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "slots" in data
        assert "count" in data
        assert "query" in data
        assert data["query"]["attendees"] == ["attendee@example.com"]

    def test_find_time_with_duration(self, runner, mock_calendar_service):
        """Test find-time command with custom duration."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "primary",
            "summary": "My Calendar",
            "timeZone": "America/Los_Angeles",
        }
        mock_calendar_service.calendarList.return_value.get.return_value = mock_get

        mock_query = MagicMock()
        mock_query.execute.return_value = {
            "calendars": {
                "primary": {"busy": []},
                "attendee@example.com": {"busy": []},
            }
        }
        mock_calendar_service.freebusy.return_value.query.return_value = mock_query

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "find-time",
                "-a", "attendee@example.com",
                "-r", "2026-01-05 to 2026-01-09",
                "-d", "60",  # 1 hour
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["query"]["duration_minutes"] == 60

    def test_find_time_with_timezones(self, runner, mock_calendar_service):
        """Test find-time command with timezone options."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "primary",
            "summary": "My Calendar",
            "timeZone": "America/Los_Angeles",
        }
        mock_calendar_service.calendarList.return_value.get.return_value = mock_get

        mock_query = MagicMock()
        mock_query.execute.return_value = {
            "calendars": {
                "primary": {"busy": []},
                "attendee@example.com": {"busy": []},
            }
        }
        mock_calendar_service.freebusy.return_value.query.return_value = mock_query

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "find-time",
                "-a", "attendee@example.com",
                "-r", "2026-01-05 to 2026-01-09",
                "--my-timezone", "America/Los_Angeles",
                "--their-timezone", "America/Chicago",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["query"]["my_timezone"] == "America/Los_Angeles"
        assert data["query"]["their_timezone"] == "America/Chicago"
        # Slots should have attendee time info
        if data["count"] > 0:
            assert "attendee_start" in data["slots"][0]

    def test_find_time_all_hours(self, runner, mock_calendar_service):
        """Test find-time command with all-hours option."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "primary",
            "summary": "My Calendar",
            "timeZone": "America/Los_Angeles",
        }
        mock_calendar_service.calendarList.return_value.get.return_value = mock_get

        mock_query = MagicMock()
        mock_query.execute.return_value = {
            "calendars": {
                "primary": {"busy": []},
                "attendee@example.com": {"busy": []},
            }
        }
        mock_calendar_service.freebusy.return_value.query.return_value = mock_query

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "find-time",
                "-a", "attendee@example.com",
                "-r", "2026-01-05 to 2026-01-05",
                "--all-hours",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["query"]["working_hours"] is False

    def test_find_time_with_busy_calendars(self, runner, mock_calendar_service):
        """Test find-time when calendars have busy periods."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "primary",
            "summary": "My Calendar",
            "timeZone": "America/Los_Angeles",
        }
        mock_calendar_service.calendarList.return_value.get.return_value = mock_get

        mock_query = MagicMock()
        mock_query.execute.return_value = {
            "calendars": {
                "primary": {
                    "busy": [
                        # 10am-12pm PT on Jan 5
                        {"start": "2026-01-05T18:00:00Z", "end": "2026-01-05T20:00:00Z"}
                    ]
                },
                "attendee@example.com": {
                    "busy": [
                        # 2pm-3pm PT on Jan 5
                        {"start": "2026-01-05T22:00:00Z", "end": "2026-01-05T23:00:00Z"}
                    ]
                },
            }
        }
        mock_calendar_service.freebusy.return_value.query.return_value = mock_query

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "find-time",
                "-a", "attendee@example.com",
                "-r", "2026-01-05 to 2026-01-05",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        # Should have slots, but not during 10am-12pm or 2pm-3pm
        slot_starts = [s["start"] for s in data["slots"]]
        assert not any("10:00" in s for s in slot_starts)
        assert not any("10:30" in s for s in slot_starts)
        assert not any("11:00" in s for s in slot_starts)
        assert not any("11:30" in s for s in slot_starts)
        assert not any("14:00" in s for s in slot_starts)
        assert not any("14:30" in s for s in slot_starts)

    def test_find_time_with_limit(self, runner, mock_calendar_service):
        """Test find-time command respects limit option."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "primary",
            "summary": "My Calendar",
            "timeZone": "America/Los_Angeles",
        }
        mock_calendar_service.calendarList.return_value.get.return_value = mock_get

        mock_query = MagicMock()
        mock_query.execute.return_value = {
            "calendars": {
                "primary": {"busy": []},
                "attendee@example.com": {"busy": []},
            }
        }
        mock_calendar_service.freebusy.return_value.query.return_value = mock_query

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "find-time",
                "-a", "attendee@example.com",
                "-r", "2026-01-05 to 2026-01-09",
                "-n", "5",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["count"] <= 5

    def test_find_time_multiple_attendees(self, runner, mock_calendar_service):
        """Test find-time with multiple attendees."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "primary",
            "summary": "My Calendar",
            "timeZone": "America/Los_Angeles",
        }
        mock_calendar_service.calendarList.return_value.get.return_value = mock_get

        mock_query = MagicMock()
        mock_query.execute.return_value = {
            "calendars": {
                "primary": {"busy": []},
                "attendee1@example.com": {"busy": []},
                "attendee2@example.com": {"busy": []},
            }
        }
        mock_calendar_service.freebusy.return_value.query.return_value = mock_query

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "find-time",
                "-a", "attendee1@example.com",
                "-a", "attendee2@example.com",
                "-r", "2026-01-05 to 2026-01-09",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data["query"]["attendees"]) == 2

    def test_find_time_calendar_errors(self, runner, mock_calendar_service):
        """Test find-time handles calendar access errors."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "primary",
            "summary": "My Calendar",
            "timeZone": "America/Los_Angeles",
        }
        mock_calendar_service.calendarList.return_value.get.return_value = mock_get

        mock_query = MagicMock()
        mock_query.execute.return_value = {
            "calendars": {
                "primary": {"busy": []},
                "attendee@example.com": {
                    "errors": [{"domain": "calendar", "reason": "notFound"}]
                },
            }
        }
        mock_calendar_service.freebusy.return_value.query.return_value = mock_query

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "find-time",
                "-a", "attendee@example.com",
                "-r", "2026-01-05 to 2026-01-05",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "warnings" in data
        assert data["warnings"][0]["calendar"] == "attendee@example.com"

    def test_find_time_custom_working_hours(self, runner, mock_calendar_service):
        """Test find-time with custom working hours."""
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "primary",
            "summary": "My Calendar",
            "timeZone": "America/Los_Angeles",
        }
        mock_calendar_service.calendarList.return_value.get.return_value = mock_get

        mock_query = MagicMock()
        mock_query.execute.return_value = {
            "calendars": {
                "primary": {"busy": []},
                "attendee@example.com": {"busy": []},
            }
        }
        mock_calendar_service.freebusy.return_value.query.return_value = mock_query

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "find-time",
                "-a", "attendee@example.com",
                "-r", "2026-01-05 to 2026-01-05",
                "--working-start", "8",
                "--working-end", "18",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        # Should have slots starting from 8am
        if data["count"] > 0:
            assert "08:00" in data["slots"][0]["start"]


class TestColorParsing:
    """Tests for color parsing functionality."""

    def test_color_map_has_all_colors(self):
        """Test that COLOR_MAP has all 11 colors."""
        assert len(COLOR_MAP) == 11
        for i in range(1, 12):
            assert str(i) in COLOR_MAP

    def test_color_name_to_id_reverse_mapping(self):
        """Test that COLOR_NAME_TO_ID is correctly reversed."""
        assert len(COLOR_NAME_TO_ID) == 11
        for color_id, name in COLOR_MAP.items():
            assert COLOR_NAME_TO_ID[name] == color_id

    def test_parse_color_numeric_valid(self):
        """Test parsing valid numeric color IDs."""
        assert parse_color("1") == "1"
        assert parse_color("7") == "7"
        assert parse_color("11") == "11"

    def test_parse_color_name_valid(self):
        """Test parsing valid color names."""
        assert parse_color("peacock") == "7"
        assert parse_color("sage") == "2"
        assert parse_color("tomato") == "11"
        assert parse_color("lavender") == "1"

    def test_parse_color_case_insensitive(self):
        """Test that color names are case insensitive."""
        assert parse_color("PEACOCK") == "7"
        assert parse_color("Peacock") == "7"
        assert parse_color("pEaCoCk") == "7"

    def test_parse_color_with_whitespace(self):
        """Test parsing colors with surrounding whitespace."""
        assert parse_color("  peacock  ") == "7"
        assert parse_color("  7  ") == "7"

    def test_parse_color_invalid_number(self):
        """Test parsing invalid numeric color ID."""
        with pytest.raises(SystemExit):
            parse_color("0")
        with pytest.raises(SystemExit):
            parse_color("12")
        with pytest.raises(SystemExit):
            parse_color("99")

    def test_parse_color_invalid_name(self):
        """Test parsing invalid color name."""
        with pytest.raises(SystemExit):
            parse_color("purple")
        with pytest.raises(SystemExit):
            parse_color("invalid")


class TestFormatEventWithColor:
    """Tests for format_event with color fields."""

    def test_format_event_with_color(self):
        """Test event formatting includes color_id and color_name."""
        event = {
            "id": "color-event-123",
            "summary": "Colored Event",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "colorId": "7",
            "status": "confirmed",
        }

        result = format_event(event)

        assert result["color_id"] == "7"
        assert result["color_name"] == "peacock"

    def test_format_event_without_color(self):
        """Test event formatting when no color is set."""
        event = {
            "id": "no-color-event-123",
            "summary": "No Color Event",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "status": "confirmed",
        }

        result = format_event(event)

        assert result["color_id"] is None
        assert result["color_name"] is None

    def test_format_event_with_all_colors(self):
        """Test format_event correctly resolves all color IDs."""
        for color_id, expected_name in COLOR_MAP.items():
            event = {
                "id": f"event-{color_id}",
                "summary": f"Event with {expected_name}",
                "start": {"dateTime": "2025-01-15T10:00:00"},
                "end": {"dateTime": "2025-01-15T11:00:00"},
                "colorId": color_id,
            }

            result = format_event(event)

            assert result["color_id"] == color_id
            assert result["color_name"] == expected_name


class TestEventsWithColor:
    """Tests for events create and update with color option."""

    def test_events_create_with_color_name(self, runner, mock_calendar_service):
        """Test events create with color name."""
        mock_insert = MagicMock()
        mock_insert.execute.return_value = {
            "id": "new-event-color",
            "summary": "Focus Time",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "colorId": "7",
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.insert.return_value = mock_insert

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "create", "Focus Time",
                "--start", "2025-01-15 10:00",
                "--color", "peacock",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["event"]["color_id"] == "7"
        assert data["event"]["color_name"] == "peacock"

        # Verify the colorId was passed to the API
        call_kwargs = mock_calendar_service.events.return_value.insert.call_args[1]
        assert call_kwargs["body"]["colorId"] == "7"

    def test_events_create_with_color_id(self, runner, mock_calendar_service):
        """Test events create with numeric color ID."""
        mock_insert = MagicMock()
        mock_insert.execute.return_value = {
            "id": "new-event-color-id",
            "summary": "Leadership Meeting",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "colorId": "10",
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.insert.return_value = mock_insert

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "create", "Leadership Meeting",
                "--start", "2025-01-15 10:00",
                "--color", "10",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["event"]["color_id"] == "10"
        assert data["event"]["color_name"] == "basil"

    def test_events_update_with_color(self, runner, mock_calendar_service):
        """Test events update with color option."""
        # First get the existing event
        mock_get = MagicMock()
        mock_get.execute.return_value = {
            "id": "event-123",
            "summary": "Existing Event",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
        }
        mock_calendar_service.events.return_value.get.return_value = mock_get

        # Then update it
        mock_update = MagicMock()
        mock_update.execute.return_value = {
            "id": "event-123",
            "summary": "Existing Event",
            "start": {"dateTime": "2025-01-15T10:00:00"},
            "end": {"dateTime": "2025-01-15T11:00:00"},
            "colorId": "4",
            "status": "confirmed",
        }
        mock_calendar_service.events.return_value.update.return_value = mock_update

        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "update", "event-123",
                "--color", "flamingo",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["updated"] is True
        assert data["event"]["color_id"] == "4"
        assert data["event"]["color_name"] == "flamingo"

        # Verify the colorId was passed to the API
        call_kwargs = mock_calendar_service.events.return_value.update.call_args[1]
        assert call_kwargs["body"]["colorId"] == "4"

    def test_events_create_invalid_color(self, runner, mock_calendar_service):
        """Test events create with invalid color."""
        with patch(
            "ruffly_utils.google_calendar.calendar_utils.get_calendar_service",
            return_value=mock_calendar_service
        ):
            result = runner.invoke(cli, [
                "events", "create", "Test Event",
                "--start", "2025-01-15 10:00",
                "--color", "invalid",
                "-A", TEST_ACCOUNT
            ])

        assert result.exit_code != 0
