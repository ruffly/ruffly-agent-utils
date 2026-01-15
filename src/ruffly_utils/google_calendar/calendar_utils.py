#!/usr/bin/env python3
"""Google Calendar CLI for calendar and event management.

Provides commands to manage calendars, events, and scheduling.
"""

import json
import sys
from datetime import datetime, timedelta
from functools import wraps
from typing import Any, Optional

import click

from ruffly_utils.audit import log_operation, get_audit_log, clear_audit_log, get_audit_stats
from ruffly_utils.google_auth import get_credentials, list_accounts, has_account
from ruffly_utils.google_auth.scopes import get_service_scopes
from ruffly_utils.safety import (
    confirm_option,
    dry_run_option,
    force_option,
    format_destructive_result,
    run_safety_checks,
)
from ruffly_utils.update_check import add_update_check_to_cli

# Cache for calendar service per account
_calendar_services: dict[str, Any] = {}


def output(data: Any) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


def get_calendar_service(account_email: str):
    """Get or create Google Calendar API service for the specified account.

    Args:
        account_email: The Google account email address

    Returns:
        Google Calendar API service object
    """
    global _calendar_services

    if account_email not in _calendar_services:
        try:
            from googleapiclient.discovery import build
        except ImportError:
            error_exit(
                "google-api-python-client not installed. Install with:\n"
                "  pip install google-api-python-client"
            )

        try:
            creds = get_credentials(account_email, scopes=get_service_scopes("calendar"))
        except ValueError as e:
            error_exit(str(e))

        _calendar_services[account_email] = build("calendar", "v3", credentials=creds)

    return _calendar_services[account_email]


def account_option(f):
    """Decorator to add required --account option to commands."""
    @click.option(
        "--account", "-A", "account_email", required=True,
        help="Google account email (required). Run 'ruffly-google-auth list' to see available accounts."
    )
    @wraps(f)
    def wrapper(*args, **kwargs):
        return f(*args, **kwargs)
    return wrapper


def handle_api_error(error) -> None:
    """Handle Google API errors with user-friendly messages."""
    message = str(error)

    if "not found" in message.lower() or "404" in message:
        error_exit(f"Calendar or event not found: {message}")
    elif "PERMISSION_DENIED" in message or "403" in message:
        error_exit("Permission denied. Check your access to this calendar.")
    elif "UNAUTHENTICATED" in message or "401" in message:
        error_exit("Authentication failed. Run: ruffly-google-calendar auth login")
    else:
        error_exit(f"API error: {message}")


def parse_datetime(dt_str: str) -> str:
    """Parse datetime string and return ISO format."""
    # Try various formats
    formats = [
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%d",
    ]

    for fmt in formats:
        try:
            dt = datetime.strptime(dt_str, fmt)
            return dt.isoformat()
        except ValueError:
            continue

    # If nothing works, return as-is (let the API handle it)
    return dt_str


def parse_recurrence(recurrence_str: str) -> list[str]:
    """Parse recurrence pattern to RRULE format.

    Supports:
    - Simple patterns: daily, weekly, monthly, yearly
    - Weekly with days: weekly:MO,WE,FR
    - Count limit: daily:10 (repeat 10 times)
    - Until date: daily:until:2025-12-31
    - Full RRULE: RRULE:FREQ=WEEKLY;BYDAY=MO,WE,FR
    """
    recurrence_str = recurrence_str.strip()

    # If already an RRULE, return as-is
    if recurrence_str.upper().startswith("RRULE:"):
        return [recurrence_str]

    # Parse simple patterns
    parts = recurrence_str.lower().split(":")
    freq = parts[0]

    freq_map = {
        "daily": "DAILY",
        "weekly": "WEEKLY",
        "monthly": "MONTHLY",
        "yearly": "YEARLY",
    }

    if freq not in freq_map:
        # Maybe it's shorthand like "MO,WE,FR" for weekly
        if all(d in ["mo", "tu", "we", "th", "fr", "sa", "su"] for d in freq.split(",")):
            return [f"RRULE:FREQ=WEEKLY;BYDAY={freq.upper()}"]
        error_exit(f"Invalid recurrence pattern: {recurrence_str}. Use daily, weekly, monthly, yearly, or RRULE:...")

    rrule = f"RRULE:FREQ={freq_map[freq]}"

    # Handle additional parameters
    if len(parts) > 1:
        param = parts[1]
        if param.isdigit():
            # Count
            rrule += f";COUNT={param}"
        elif param == "until" and len(parts) > 2:
            # Until date
            until_date = parts[2].replace("-", "")
            rrule += f";UNTIL={until_date}T235959Z"
        elif freq == "weekly" and "," in param:
            # Days of week for weekly
            days = param.upper()
            rrule += f";BYDAY={days}"
        elif freq == "weekly":
            # Single day
            rrule += f";BYDAY={param.upper()}"

    return [rrule]


def parse_reminder(reminder_str: str) -> dict:
    """Parse reminder string to reminder dict.

    Supports:
    - Minutes: 10, 30, 60
    - With method: email:30, popup:10
    """
    parts = reminder_str.split(":")

    if len(parts) == 1:
        # Just minutes, default to popup
        return {"method": "popup", "minutes": int(parts[0])}
    else:
        method = parts[0].lower()
        if method not in ["email", "popup"]:
            error_exit(f"Invalid reminder method: {method}. Use 'email' or 'popup'")
        return {"method": method, "minutes": int(parts[1])}


# Color mapping: colorId (1-11) to color name
# Note: colorId is private to the calendar owner
COLOR_MAP = {
    "1": "lavender",
    "2": "sage",
    "3": "grape",
    "4": "flamingo",
    "5": "banana",
    "6": "tangerine",
    "7": "peacock",
    "8": "graphite",
    "9": "blueberry",
    "10": "basil",
    "11": "tomato",
}

# Reverse mapping: name to colorId
COLOR_NAME_TO_ID = {name: id for id, name in COLOR_MAP.items()}


def parse_color(color_str: str) -> str:
    """Parse color input and return colorId.

    Accepts:
    - Numeric ID: 1-11
    - Color name: lavender, sage, grape, flamingo, banana,
                  tangerine, peacock, graphite, blueberry, basil, tomato

    Returns colorId as string (what the API expects).
    """
    color_str = color_str.strip().lower()

    # Check if numeric
    if color_str.isdigit():
        if color_str in COLOR_MAP:
            return color_str
        else:
            error_exit(f"Invalid color ID: {color_str}. Must be 1-11.")

    # Check if name
    if color_str in COLOR_NAME_TO_ID:
        return COLOR_NAME_TO_ID[color_str]

    valid_names = ", ".join(sorted(COLOR_NAME_TO_ID.keys()))
    error_exit(f"Invalid color: {color_str}. Use 1-11 or: {valid_names}")


def format_event(event: dict) -> dict:
    """Format an event for output."""
    start = event.get("start", {})
    end = event.get("end", {})

    # Extract conference/meet info
    conference_data = event.get("conferenceData", {})
    meet_link = None
    if conference_data:
        entry_points = conference_data.get("entryPoints", [])
        for ep in entry_points:
            if ep.get("entryPointType") == "video":
                meet_link = ep.get("uri")
                break

    # Extract reminders
    reminders_data = event.get("reminders", {})
    reminders = None
    if not reminders_data.get("useDefault", True):
        reminders = reminders_data.get("overrides", [])

    # Get colorId and resolve to name
    color_id = event.get("colorId")
    color_name = COLOR_MAP.get(color_id) if color_id else None

    result = {
        "id": event.get("id"),
        "summary": event.get("summary", "(No title)"),
        "description": event.get("description"),
        "location": event.get("location"),
        "start": start.get("dateTime") or start.get("date"),
        "end": end.get("dateTime") or end.get("date"),
        "status": event.get("status"),
        "html_link": event.get("htmlLink"),
        "attendees": [
            {
                "email": a.get("email"),
                "response": a.get("responseStatus"),
                "organizer": a.get("organizer", False),
            }
            for a in event.get("attendees", [])
        ],
        "recurring": event.get("recurringEventId") is not None,
        "recurring_event_id": event.get("recurringEventId"),
        "recurrence": event.get("recurrence"),
        "color_id": color_id,
        "color_name": color_name,
        "meet_link": meet_link,
        "reminders": reminders,
        "created": event.get("created"),
        "updated": event.get("updated"),
    }

    return result


def format_calendar(calendar: dict) -> dict:
    """Format a calendar for output."""
    return {
        "id": calendar.get("id"),
        "summary": calendar.get("summary"),
        "description": calendar.get("description"),
        "primary": calendar.get("primary", False),
        "access_role": calendar.get("accessRole"),
        "background_color": calendar.get("backgroundColor"),
        "time_zone": calendar.get("timeZone"),
    }


# ============================================================================
# CLI Commands
# ============================================================================

@click.group()
@click.version_option()
def cli():
    """Google Calendar CLI for calendar and event management.

    Manage calendars, create events, and handle scheduling.
    """
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


# ----------------------------------------------------------------------------
# Auth commands (redirects to ruffly-google-auth)
# ----------------------------------------------------------------------------

@cli.group()
def auth():
    """Authentication commands.

    Account management is handled by ruffly-google-auth.
    Run 'ruffly-google-auth add' to add a Google account.
    """
    pass


@auth.command("login")
def auth_login():
    """Add a Google account (redirects to ruffly-google-auth).

    Use ruffly-google-auth to manage Google accounts:
      ruffly-google-auth add      # Add a new account
      ruffly-google-auth list     # List accounts
      ruffly-google-auth remove   # Remove an account
    """
    output({
        "message": "Use ruffly-google-auth to manage accounts",
        "commands": {
            "add": "ruffly-google-auth add",
            "list": "ruffly-google-auth list",
            "remove": "ruffly-google-auth remove EMAIL --confirm",
            "status": "ruffly-google-auth status EMAIL",
        },
    })


@auth.command("logout")
def auth_logout():
    """Remove a Google account (redirects to ruffly-google-auth).

    Use ruffly-google-auth to manage accounts:
      ruffly-google-auth remove EMAIL --confirm
    """
    output({
        "message": "Use ruffly-google-auth to manage accounts",
        "command": "ruffly-google-auth remove EMAIL --confirm",
    })


@auth.command("status")
@click.option("--account", "-A", "account_email", help="Google account email to check")
def auth_status(account_email: Optional[str]):
    """Check authentication status.

    Without --account: Lists all available accounts.
    With --account: Checks if the specific account can access Calendar.
    """
    accounts = list_accounts()

    if not accounts:
        output({
            "logged_in": False,
            "message": "No Google accounts configured. Run: ruffly-google-auth add",
        })
        return

    if not account_email:
        # List all accounts
        output({
            "accounts": [a["email"] for a in accounts],
            "count": len(accounts),
            "message": "Use --account EMAIL to check specific account status",
        })
        return

    # Check specific account
    if not has_account(account_email):
        output({
            "account": account_email,
            "logged_in": False,
            "message": f"Account not found. Run: ruffly-google-auth add",
        })
        return

    try:
        service = get_calendar_service(account_email)
        calendar = service.calendarList().get(calendarId="primary").execute()
        output({
            "account": account_email,
            "logged_in": True,
            "ready": True,
            "primary_calendar": calendar.get("summary"),
            "timezone": calendar.get("timeZone"),
        })
    except Exception as e:
        output({
            "account": account_email,
            "logged_in": True,
            "ready": False,
            "error": str(e),
        })


# ----------------------------------------------------------------------------
# Calendars commands
# ----------------------------------------------------------------------------

@cli.group()
def calendars():
    """Manage calendars."""
    pass


@calendars.command("list")
@account_option
@click.option("--show-hidden", is_flag=True, help="Show hidden calendars")
def calendars_list(account_email: str, show_hidden: bool):
    """List all calendars."""
    try:
        service = get_calendar_service(account_email)
        results = service.calendarList().list(
            showHidden=show_hidden
        ).execute()

        calendars_data = [
            format_calendar(cal)
            for cal in results.get("items", [])
        ]

        output({
            "account": account_email,
            "calendars": calendars_data,
            "count": len(calendars_data),
        })
    except Exception as e:
        handle_api_error(e)


@calendars.command("get")
@account_option
@click.argument("calendar_id")
def calendars_get(account_email: str, calendar_id: str):
    """Get calendar details."""
    try:
        service = get_calendar_service(account_email)
        calendar = service.calendarList().get(calendarId=calendar_id).execute()
        output(format_calendar(calendar))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Events commands
# ----------------------------------------------------------------------------

@cli.group()
def events():
    """Manage calendar events."""
    pass


@events.command("list")
@account_option
@click.option("--calendar", "-c", "calendar_id", default="primary", help="Calendar ID")
@click.option("--from", "-f", "time_min", help="Start time (ISO format or YYYY-MM-DD)")
@click.option("--to", "-t", "time_max", help="End time (ISO format or YYYY-MM-DD)")
@click.option("--limit", "-n", default=10, help="Maximum number of events")
@click.option("--query", "-q", help="Search query")
@click.option("--upcoming", is_flag=True, help="Show only upcoming events")
def events_list(
    account_email: str,
    calendar_id: str,
    time_min: Optional[str],
    time_max: Optional[str],
    limit: int,
    query: Optional[str],
    upcoming: bool,
):
    """List calendar events."""
    try:
        service = get_calendar_service(account_email)

        params: dict[str, Any] = {
            "calendarId": calendar_id,
            "maxResults": limit,
            "singleEvents": True,
            "orderBy": "startTime",
        }

        if upcoming or not time_min:
            params["timeMin"] = datetime.utcnow().isoformat() + "Z"

        if time_min and not upcoming:
            params["timeMin"] = parse_datetime(time_min) + "Z"

        if time_max:
            params["timeMax"] = parse_datetime(time_max) + "Z"

        if query:
            params["q"] = query

        results = service.events().list(**params).execute()

        events_data = [
            format_event(event)
            for event in results.get("items", [])
        ]

        output({
            "account": account_email,
            "calendar_id": calendar_id,
            "events": events_data,
            "count": len(events_data),
        })
    except Exception as e:
        handle_api_error(e)


@events.command("get")
@account_option
@click.argument("event_id")
@click.option("--calendar", "-c", "calendar_id", default="primary", help="Calendar ID")
def events_get(account_email: str, event_id: str, calendar_id: str):
    """Get event details."""
    try:
        service = get_calendar_service(account_email)
        event = service.events().get(
            calendarId=calendar_id,
            eventId=event_id
        ).execute()
        output(format_event(event))
    except Exception as e:
        handle_api_error(e)


@events.command("create")
@account_option
@click.argument("summary")
@click.option("--calendar", "-c", "calendar_id", default="primary", help="Calendar ID")
@click.option("--start", "-s", required=True, help="Start time (YYYY-MM-DD HH:MM or ISO)")
@click.option("--end", "-e", help="End time (defaults to 1 hour after start)")
@click.option("--description", "-d", help="Event description")
@click.option("--location", "-l", help="Event location")
@click.option("--attendee", "-a", "attendees", multiple=True, help="Attendee email(s)")
@click.option("--all-day", is_flag=True, help="Create all-day event")
@click.option("--timezone", "-z", help="Timezone (e.g., America/New_York)")
@click.option("--recurrence", "-r", help="Recurrence pattern: daily, weekly, monthly, yearly, weekly:MO,WE,FR, daily:10, or RRULE:...")
@click.option("--meet", is_flag=True, help="Add Google Meet video conferencing")
@click.option("--reminder", "reminders", multiple=True, help="Reminder in minutes (e.g., 10, 30) or method:minutes (e.g., email:60)")
@click.option("--color", help="Event color: 1-11 or name (lavender, sage, grape, flamingo, banana, tangerine, peacock, graphite, blueberry, basil, tomato)")
def events_create(
    account_email: str,
    summary: str,
    calendar_id: str,
    start: str,
    end: Optional[str],
    description: Optional[str],
    location: Optional[str],
    attendees: tuple,
    all_day: bool,
    timezone: Optional[str],
    recurrence: Optional[str],
    meet: bool,
    reminders: tuple,
    color: Optional[str],
):
    """Create a new event.

    Examples:
      # Simple event
      ruffly-google-calendar events create "Team Meeting" -s "2025-01-15 10:00" -A user@example.com

      # With Google Meet
      ruffly-google-calendar events create "Standup" -s "2025-01-15 09:00" --meet -A user@example.com

      # Recurring event (daily for 10 days)
      ruffly-google-calendar events create "Daily Check-in" -s "2025-01-15 09:00" -r "daily:10" -A user@example.com

      # Weekly on specific days
      ruffly-google-calendar events create "Team Sync" -s "2025-01-15 10:00" -r "weekly:MO,WE,FR" -A user@example.com

      # With reminders
      ruffly-google-calendar events create "Important Meeting" -s "2025-01-15 14:00" --reminder 30 --reminder email:60 -A user@example.com

      # With color (deep work)
      ruffly-google-calendar events create "Focus time" -s "2025-01-15 10:00" --color peacock -A user@example.com
    """
    import uuid

    try:
        service = get_calendar_service(account_email)

        event_body: dict[str, Any] = {
            "summary": summary,
        }

        if description:
            event_body["description"] = description

        if location:
            event_body["location"] = location

        if attendees:
            event_body["attendees"] = [{"email": email} for email in attendees]

        # Handle recurrence
        if recurrence:
            event_body["recurrence"] = parse_recurrence(recurrence)

        # Handle Google Meet
        if meet:
            event_body["conferenceData"] = {
                "createRequest": {
                    "requestId": str(uuid.uuid4()),
                    "conferenceSolutionKey": {"type": "hangoutsMeet"},
                }
            }

        # Handle reminders
        if reminders:
            event_body["reminders"] = {
                "useDefault": False,
                "overrides": [parse_reminder(r) for r in reminders],
            }

        # Handle color
        if color:
            event_body["colorId"] = parse_color(color)

        # Handle start/end times
        if all_day:
            # All-day events use date format
            start_date = start.split("T")[0] if "T" in start else start.split(" ")[0]
            event_body["start"] = {"date": start_date}

            if end:
                end_date = end.split("T")[0] if "T" in end else end.split(" ")[0]
            else:
                # Default to same day
                end_date = start_date
            event_body["end"] = {"date": end_date}
        else:
            # Timed events
            start_dt = parse_datetime(start)
            event_body["start"] = {"dateTime": start_dt}
            if timezone:
                event_body["start"]["timeZone"] = timezone

            if end:
                end_dt = parse_datetime(end)
            else:
                # Default to 1 hour after start
                start_obj = datetime.fromisoformat(start_dt)
                end_obj = start_obj + timedelta(hours=1)
                end_dt = end_obj.isoformat()

            event_body["end"] = {"dateTime": end_dt}
            if timezone:
                event_body["end"]["timeZone"] = timezone

        # Use conferenceDataVersion=1 if adding Meet
        conference_version = 1 if meet else 0

        event = service.events().insert(
            calendarId=calendar_id,
            body=event_body,
            sendUpdates="all" if attendees else "none",
            conferenceDataVersion=conference_version
        ).execute()

        log_operation(
            service="google-calendar",
            operation="create",
            resource_type="event",
            resource_id=event.get("id"),
            details={"summary": summary, "calendar_id": calendar_id},
        )

        output({
            "created": True,
            "event": format_event(event),
        })
    except Exception as e:
        handle_api_error(e)


@events.command("update")
@account_option
@click.argument("event_id")
@click.option("--calendar", "-c", "calendar_id", default="primary", help="Calendar ID")
@click.option("--summary", "-t", help="New title/summary")
@click.option("--start", "-s", help="New start time")
@click.option("--end", "-e", help="New end time")
@click.option("--description", "-d", help="New description")
@click.option("--location", "-l", help="New location")
@click.option("--color", help="Event color: 1-11 or name (lavender, sage, grape, flamingo, banana, tangerine, peacock, graphite, blueberry, basil, tomato)")
def events_update(
    account_email: str,
    event_id: str,
    calendar_id: str,
    summary: Optional[str],
    start: Optional[str],
    end: Optional[str],
    description: Optional[str],
    location: Optional[str],
    color: Optional[str],
):
    """Update an existing event."""
    try:
        service = get_calendar_service(account_email)

        # Get existing event
        event = service.events().get(
            calendarId=calendar_id,
            eventId=event_id
        ).execute()

        # Update fields
        if summary:
            event["summary"] = summary

        if description is not None:
            event["description"] = description

        if location is not None:
            event["location"] = location

        if color is not None:
            event["colorId"] = parse_color(color)

        if start:
            start_dt = parse_datetime(start)
            if "date" in event.get("start", {}):
                event["start"] = {"date": start_dt.split("T")[0]}
            else:
                event["start"] = {"dateTime": start_dt}

        if end:
            end_dt = parse_datetime(end)
            if "date" in event.get("end", {}):
                event["end"] = {"date": end_dt.split("T")[0]}
            else:
                event["end"] = {"dateTime": end_dt}

        updated_event = service.events().update(
            calendarId=calendar_id,
            eventId=event_id,
            body=event
        ).execute()

        log_operation(
            service="google-calendar",
            operation="update",
            resource_type="event",
            resource_id=event_id,
            details={"calendar_id": calendar_id},
        )

        output({
            "updated": True,
            "event": format_event(updated_event),
        })
    except Exception as e:
        handle_api_error(e)


@events.command("delete")
@account_option
@click.argument("event_id")
@click.option("--calendar", "-c", "calendar_id", default="primary", help="Calendar ID")
@dry_run_option
@confirm_option
@force_option
def events_delete(account_email: str, event_id: str, calendar_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete an event."""
    try:
        items = [{"id": event_id, "type": "event"}]
        blocked = run_safety_checks(
            operation="delete",
            resource_type="event",
            tool="ruffly-google-calendar",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_calendar_service(account_email)
        service.events().delete(
            calendarId=calendar_id,
            eventId=event_id
        ).execute()

        log_operation(
            service="google-calendar",
            operation="delete",
            resource_type="event",
            resource_id=event_id,
            details={"calendar_id": calendar_id},
        )

        output(format_destructive_result("delete", "event", items))
    except Exception as e:
        handle_api_error(e)


@events.command("quick-add")
@account_option
@click.argument("text")
@click.option("--calendar", "-c", "calendar_id", default="primary", help="Calendar ID")
def events_quick_add(account_email: str, text: str, calendar_id: str):
    """Create event using natural language.

    Examples:
      "Meeting with John tomorrow at 3pm"
      "Lunch at noon on Friday"
      "Doctor appointment on Jan 15 at 2:30pm"
    """
    try:
        service = get_calendar_service(account_email)

        event = service.events().quickAdd(
            calendarId=calendar_id,
            text=text
        ).execute()

        log_operation(
            service="google-calendar",
            operation="create",
            resource_type="event",
            resource_id=event.get("id"),
            details={"quick_add": text, "calendar_id": calendar_id},
        )

        output({
            "created": True,
            "event": format_event(event),
        })
    except Exception as e:
        handle_api_error(e)


@events.command("move")
@account_option
@click.argument("event_id")
@click.argument("destination_calendar")
@click.option("--calendar", "-c", "source_calendar", default="primary", help="Source calendar ID")
def events_move(account_email: str, event_id: str, destination_calendar: str, source_calendar: str):
    """Move event to another calendar."""
    try:
        service = get_calendar_service(account_email)

        event = service.events().move(
            calendarId=source_calendar,
            eventId=event_id,
            destination=destination_calendar
        ).execute()

        log_operation(
            service="google-calendar",
            operation="update",
            resource_type="event",
            resource_id=event_id,
            details={"from_calendar": source_calendar, "to_calendar": destination_calendar},
        )

        output({
            "moved": True,
            "event": format_event(event),
            "from_calendar": source_calendar,
            "to_calendar": destination_calendar,
        })
    except Exception as e:
        handle_api_error(e)


@events.command("instances")
@account_option
@click.argument("event_id")
@click.option("--calendar", "-c", "calendar_id", default="primary", help="Calendar ID")
@click.option("--from", "-f", "time_min", help="Start time filter (ISO format or YYYY-MM-DD)")
@click.option("--to", "-t", "time_max", help="End time filter (ISO format or YYYY-MM-DD)")
@click.option("--limit", "-n", default=25, help="Maximum number of instances to return")
def events_instances(
    account_email: str,
    event_id: str,
    calendar_id: str,
    time_min: Optional[str],
    time_max: Optional[str],
    limit: int,
):
    """List instances of a recurring event.

    Gets individual occurrences of a recurring event. Use this to see when
    a recurring event occurs, modify individual instances, or delete specific
    occurrences.

    Examples:
      # List next 10 instances
      ruffly-google-calendar events instances EVENT_ID -n 10 -A user@example.com

      # Instances in a date range
      ruffly-google-calendar events instances EVENT_ID -f 2025-01-01 -t 2025-03-31 -A user@example.com
    """
    try:
        service = get_calendar_service(account_email)

        params: dict[str, Any] = {
            "calendarId": calendar_id,
            "eventId": event_id,
            "maxResults": limit,
        }

        if time_min:
            params["timeMin"] = parse_datetime(time_min) + "Z"
        else:
            # Default to now
            params["timeMin"] = datetime.utcnow().isoformat() + "Z"

        if time_max:
            params["timeMax"] = parse_datetime(time_max) + "Z"

        results = service.events().instances(**params).execute()

        instances_data = [
            format_event(event)
            for event in results.get("items", [])
        ]

        output({
            "recurring_event_id": event_id,
            "calendar_id": calendar_id,
            "instances": instances_data,
            "count": len(instances_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Freebusy commands
# ----------------------------------------------------------------------------

@cli.group()
def freebusy():
    """Check availability."""
    pass


@freebusy.command("query")
@account_option
@click.argument("start")
@click.argument("end")
@click.option("--calendar", "-c", "calendars", multiple=True, default=["primary"], help="Calendar ID(s)")
def freebusy_query(account_email: str, start: str, end: str, calendars: tuple):
    """Check free/busy times for calendars.

    START and END should be in ISO format (YYYY-MM-DDTHH:MM:SS) or YYYY-MM-DD.
    """
    try:
        service = get_calendar_service(account_email)

        body = {
            "timeMin": parse_datetime(start) + "Z",
            "timeMax": parse_datetime(end) + "Z",
            "items": [{"id": cal_id} for cal_id in calendars],
        }

        result = service.freebusy().query(body=body).execute()

        calendars_busy = {}
        for cal_id, cal_data in result.get("calendars", {}).items():
            busy_times = cal_data.get("busy", [])
            calendars_busy[cal_id] = [
                {"start": b["start"], "end": b["end"]}
                for b in busy_times
            ]

        output({
            "account": account_email,
            "time_min": body["timeMin"],
            "time_max": body["timeMax"],
            "calendars": calendars_busy,
        })
    except Exception as e:
        handle_api_error(e)


def _get_timezone_info(account_email: str):
    """Get the primary calendar's timezone."""
    try:
        service = get_calendar_service(account_email)
        calendar = service.calendarList().get(calendarId="primary").execute()
        return calendar.get("timeZone", "UTC")
    except Exception:
        return "UTC"


def _parse_date_range(range_str: str) -> tuple[str, str]:
    """Parse a date range string like '2026-01-06 to 2026-01-10'.

    Raises ValueError if dates are invalid.
    """
    # Handle "YYYY-MM-DD to YYYY-MM-DD" format
    if " to " in range_str:
        parts = range_str.split(" to ")
        start, end = parts[0].strip(), parts[1].strip()
    # Handle comma-separated
    elif "," in range_str:
        parts = range_str.split(",")
        start, end = parts[0].strip(), parts[1].strip()
    else:
        # Single date - use as both start and end
        start = end = range_str.strip()

    # Validate date format
    try:
        datetime.strptime(start, "%Y-%m-%d")
        datetime.strptime(end, "%Y-%m-%d")
    except ValueError as e:
        raise ValueError(f"Invalid date format. Use YYYY-MM-DD. Error: {e}")

    return start, end


def _find_available_slots(
    busy_periods: list[dict],
    start_dt: datetime,
    end_dt: datetime,
    duration_minutes: int,
    working_hours: bool,
    working_start: int,
    working_end: int,
    my_tz,
    their_tz,
) -> list[dict]:
    """Find available time slots given busy periods.

    Args:
        busy_periods: List of {"start": datetime, "end": datetime} dicts (UTC)
        start_dt: Range start (UTC)
        end_dt: Range end (UTC)
        duration_minutes: Required slot duration
        working_hours: Only return slots within working hours
        working_start: Working day start hour (0-23)
        working_end: Working day end hour (0-23)
        my_tz: My timezone object
        their_tz: Their timezone object (or None)

    Returns:
        List of available slots
    """
    try:
        from zoneinfo import ZoneInfo
    except ImportError:
        from backports.zoneinfo import ZoneInfo

    utc = ZoneInfo("UTC")
    duration = timedelta(minutes=duration_minutes)
    slots = []

    # Sort busy periods by start time
    sorted_busy = sorted(busy_periods, key=lambda x: x["start"])

    # Merge overlapping busy periods
    merged_busy = []
    for period in sorted_busy:
        if merged_busy and period["start"] <= merged_busy[-1]["end"]:
            merged_busy[-1]["end"] = max(merged_busy[-1]["end"], period["end"])
        else:
            merged_busy.append({"start": period["start"], "end": period["end"]})

    # Find gaps between busy periods
    current = start_dt
    for busy in merged_busy:
        if current < busy["start"]:
            # There's a gap - check if it's big enough
            gap_end = busy["start"]
            # Find slots within this gap
            slots.extend(_slots_in_range(
                current, gap_end, duration,
                working_hours, working_start, working_end,
                my_tz, their_tz, utc
            ))
        current = max(current, busy["end"])

    # Check remaining time after last busy period
    if current < end_dt:
        slots.extend(_slots_in_range(
            current, end_dt, duration,
            working_hours, working_start, working_end,
            my_tz, their_tz, utc
        ))

    return slots


def _slots_in_range(
    start: datetime,
    end: datetime,
    duration: timedelta,
    working_hours: bool,
    working_start: int,
    working_end: int,
    my_tz,
    their_tz,
    utc,
) -> list[dict]:
    """Find slots within a free range, respecting working hours."""
    slots = []
    slot_start = start

    while slot_start + duration <= end:
        # Convert to local times
        my_local = slot_start.astimezone(my_tz)
        their_local = slot_start.astimezone(their_tz) if their_tz else None

        # Check working hours in both timezones
        if working_hours:
            my_hour = my_local.hour
            my_weekday = my_local.weekday()

            # Skip weekends
            if my_weekday >= 5:  # Saturday=5, Sunday=6
                # Jump to next Monday
                days_to_monday = 7 - my_weekday
                slot_start = slot_start + timedelta(days=days_to_monday)
                slot_start = slot_start.replace(hour=0, minute=0, second=0, microsecond=0)
                continue

            # Check my working hours
            if my_hour < working_start:
                # Jump to start of working hours
                slot_start = my_local.replace(hour=working_start, minute=0, second=0, microsecond=0)
                slot_start = slot_start.astimezone(utc)
                continue
            if my_hour >= working_end:
                # Jump to next day
                next_day = my_local + timedelta(days=1)
                slot_start = next_day.replace(hour=working_start, minute=0, second=0, microsecond=0)
                slot_start = slot_start.astimezone(utc)
                continue

            # Check their working hours (if timezone provided)
            if their_local:
                their_hour = their_local.hour
                their_weekday = their_local.weekday()

                if their_weekday >= 5:
                    slot_start = slot_start + timedelta(minutes=30)
                    continue
                if their_hour < working_start or their_hour >= working_end:
                    slot_start = slot_start + timedelta(minutes=30)
                    continue

            # Also check end of slot is within working hours
            slot_end_local = (slot_start + duration).astimezone(my_tz)
            if slot_end_local.hour > working_end or (slot_end_local.hour == working_end and slot_end_local.minute > 0):
                # Jump to next day
                next_day = my_local + timedelta(days=1)
                slot_start = next_day.replace(hour=working_start, minute=0, second=0, microsecond=0)
                slot_start = slot_start.astimezone(utc)
                continue

        # Valid slot found
        slot_end = slot_start + duration
        slot_info = {
            "start": my_local.isoformat(),
            "end": (slot_start + duration).astimezone(my_tz).isoformat(),
            "start_utc": slot_start.isoformat().replace("+00:00", "Z"),
            "end_utc": slot_end.isoformat().replace("+00:00", "Z"),
        }

        if their_tz:
            slot_info["attendee_start"] = their_local.isoformat()
            slot_info["attendee_end"] = slot_end.astimezone(their_tz).isoformat()

        slots.append(slot_info)

        # Move to next potential slot (30 min increments)
        slot_start = slot_start + timedelta(minutes=30)

    return slots


@cli.command("find-time")
@account_option
@click.option("--attendee", "-a", "attendees", multiple=True, required=True,
              help="Attendee email address(es)")
@click.option("--duration", "-d", default=30, type=int,
              help="Meeting duration in minutes (default: 30)")
@click.option("--range", "-r", "date_range", required=True,
              help="Date range: 'YYYY-MM-DD to YYYY-MM-DD' or 'YYYY-MM-DD,YYYY-MM-DD'")
@click.option("--my-timezone", "my_tz_str", help="Your timezone (default: calendar timezone)")
@click.option("--their-timezone", "their_tz_str", help="Attendee timezone for display")
@click.option("--working-hours/--all-hours", default=True,
              help="Only suggest times during business hours (default: on)")
@click.option("--working-start", default=9, type=click.IntRange(0, 23),
              help="Working day start hour, 0-23 (default: 9)")
@click.option("--working-end", default=17, type=click.IntRange(0, 23),
              help="Working day end hour, 0-23 (default: 17)")
@click.option("--limit", "-n", default=10, type=int,
              help="Maximum number of slots to return (default: 10)")
@click.option("--calendar", "-c", "calendar_id", default="primary",
              help="Your calendar ID (default: primary)")
def find_time(
    account_email: str,
    attendees: tuple,
    duration: int,
    date_range: str,
    my_tz_str: Optional[str],
    their_tz_str: Optional[str],
    working_hours: bool,
    working_start: int,
    working_end: int,
    limit: int,
    calendar_id: str,
):
    """Find mutual availability with attendees.

    Checks your calendar and attendees' calendars to find time slots
    that work for everyone, with proper timezone handling.

    Examples:
      # Find 30-min slots this week
      ruffly-google-calendar find-time -a craig@example.com \\
        -r "2026-01-06 to 2026-01-10" -A user@example.com

      # Find 1-hour slots with timezone conversion
      ruffly-google-calendar find-time -a craig@example.com \\
        -d 60 -r "2026-01-06 to 2026-01-10" \\
        --my-timezone America/Los_Angeles \\
        --their-timezone America/Chicago -A user@example.com

      # Find slots including outside business hours
      ruffly-google-calendar find-time -a craig@example.com \\
        -r "2026-01-06 to 2026-01-10" --all-hours -A user@example.com

      # Custom working hours (8am-6pm)
      ruffly-google-calendar find-time -a craig@example.com \\
        -r "2026-01-06 to 2026-01-10" --working-start 8 --working-end 18 -A user@example.com
    """
    try:
        from zoneinfo import ZoneInfo
    except ImportError:
        try:
            from backports.zoneinfo import ZoneInfo
        except ImportError:
            error_exit(
                "zoneinfo not available. Install with:\n"
                "  pip install backports.zoneinfo"
            )

    try:
        service = get_calendar_service(account_email)

        # Parse date range
        try:
            start_date, end_date = _parse_date_range(date_range)
        except ValueError as e:
            error_exit(str(e))

        # Get timezone info
        if not my_tz_str:
            my_tz_str = _get_timezone_info(account_email)

        try:
            my_tz = ZoneInfo(my_tz_str)
        except Exception:
            error_exit(f"Invalid timezone: {my_tz_str}")

        their_tz = None
        if their_tz_str:
            try:
                their_tz = ZoneInfo(their_tz_str)
            except Exception:
                error_exit(f"Invalid timezone: {their_tz_str}")

        utc = ZoneInfo("UTC")

        # Parse dates and convert to UTC for API
        # Start at beginning of start_date in my timezone
        start_local = datetime.strptime(start_date, "%Y-%m-%d").replace(
            hour=0, minute=0, second=0, tzinfo=my_tz
        )
        # End at end of end_date in my timezone
        end_local = datetime.strptime(end_date, "%Y-%m-%d").replace(
            hour=23, minute=59, second=59, tzinfo=my_tz
        )

        start_utc = start_local.astimezone(utc)
        end_utc = end_local.astimezone(utc)

        # Build calendar list: mine + all attendees
        calendar_items = [{"id": calendar_id}]
        for attendee in attendees:
            calendar_items.append({"id": attendee})

        # Query freebusy for all calendars
        body = {
            "timeMin": start_utc.isoformat(),
            "timeMax": end_utc.isoformat(),
            "items": calendar_items,
        }

        result = service.freebusy().query(body=body).execute()

        # Collect all busy periods across all calendars
        all_busy = []
        calendar_errors = []

        for cal_id, cal_data in result.get("calendars", {}).items():
            errors = cal_data.get("errors", [])
            if errors:
                calendar_errors.append({
                    "calendar": cal_id,
                    "errors": errors,
                })
                continue

            for busy in cal_data.get("busy", []):
                # Parse ISO datetime strings to datetime objects
                busy_start = datetime.fromisoformat(busy["start"].replace("Z", "+00:00"))
                busy_end = datetime.fromisoformat(busy["end"].replace("Z", "+00:00"))
                all_busy.append({"start": busy_start, "end": busy_end})

        # Find available slots
        slots = _find_available_slots(
            busy_periods=all_busy,
            start_dt=start_utc,
            end_dt=end_utc,
            duration_minutes=duration,
            working_hours=working_hours,
            working_start=working_start,
            working_end=working_end,
            my_tz=my_tz,
            their_tz=their_tz,
        )

        # Limit results
        slots = slots[:limit]

        result_data = {
            "slots": slots,
            "count": len(slots),
            "query": {
                "attendees": list(attendees),
                "duration_minutes": duration,
                "range": {"start": start_date, "end": end_date},
                "my_timezone": my_tz_str,
                "their_timezone": their_tz_str,
                "working_hours": working_hours,
            },
        }

        if calendar_errors:
            result_data["warnings"] = calendar_errors

        output(result_data)

    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Today/Week commands (shortcuts)
# ----------------------------------------------------------------------------

@cli.command("today")
@account_option
@click.option("--calendar", "-c", "calendar_id", default="primary", help="Calendar ID")
def today(account_email: str, calendar_id: str):
    """Show today's events."""
    try:
        service = get_calendar_service(account_email)

        now = datetime.utcnow()
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_day = start_of_day + timedelta(days=1)

        results = service.events().list(
            calendarId=calendar_id,
            timeMin=start_of_day.isoformat() + "Z",
            timeMax=end_of_day.isoformat() + "Z",
            singleEvents=True,
            orderBy="startTime"
        ).execute()

        events_data = [
            format_event(event)
            for event in results.get("items", [])
        ]

        output({
            "account": account_email,
            "date": start_of_day.strftime("%Y-%m-%d"),
            "calendar_id": calendar_id,
            "events": events_data,
            "count": len(events_data),
        })
    except Exception as e:
        handle_api_error(e)


@cli.command("week")
@account_option
@click.option("--calendar", "-c", "calendar_id", default="primary", help="Calendar ID")
def week(account_email: str, calendar_id: str):
    """Show this week's events."""
    try:
        service = get_calendar_service(account_email)

        now = datetime.utcnow()
        # Start from beginning of today
        start_of_day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end_of_week = start_of_day + timedelta(days=7)

        results = service.events().list(
            calendarId=calendar_id,
            timeMin=start_of_day.isoformat() + "Z",
            timeMax=end_of_week.isoformat() + "Z",
            singleEvents=True,
            orderBy="startTime"
        ).execute()

        events_data = [
            format_event(event)
            for event in results.get("items", [])
        ]

        output({
            "account": account_email,
            "start_date": start_of_day.strftime("%Y-%m-%d"),
            "end_date": end_of_week.strftime("%Y-%m-%d"),
            "calendar_id": calendar_id,
            "events": events_data,
            "count": len(events_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Test command
# ----------------------------------------------------------------------------

@cli.command("test")
@account_option
def test(account_email: str):
    """Test API connection."""
    try:
        service = get_calendar_service(account_email)

        # Get primary calendar
        calendar = service.calendarList().get(calendarId="primary").execute()

        output({
            "status": "connected",
            "account": account_email,
            "primary_calendar": calendar.get("summary"),
            "timezone": calendar.get("timeZone"),
        })
    except Exception as e:
        error_exit(f"Connection test failed: {e}")


# ----------------------------------------------------------------------------
# ACL (Access Control List) commands
# ----------------------------------------------------------------------------

def format_acl_rule(rule: dict) -> dict:
    """Format an ACL rule for output."""
    scope = rule.get("scope", {})
    return {
        "id": rule.get("id"),
        "role": rule.get("role"),
        "scope_type": scope.get("type"),
        "scope_value": scope.get("value"),
        "etag": rule.get("etag"),
    }


@cli.group()
def acl():
    """Manage calendar access control (sharing).

    Control who can view, edit, or manage calendars.
    Roles: none, freeBusyReader, reader, writer, owner
    """
    pass


@acl.command("list")
@account_option
@click.argument("calendar_id")
@click.option("--show-deleted", is_flag=True, help="Show deleted ACL entries")
def acl_list(account_email: str, calendar_id: str, show_deleted: bool):
    """List access control rules for a calendar.

    Examples:
      ruffly-google-calendar acl list primary -A user@example.com
      ruffly-google-calendar acl list user@example.com -A user@example.com
    """
    try:
        service = get_calendar_service(account_email)

        results = service.acl().list(
            calendarId=calendar_id,
            showDeleted=show_deleted
        ).execute()

        rules = [
            format_acl_rule(rule)
            for rule in results.get("items", [])
        ]

        output({
            "account": account_email,
            "calendar_id": calendar_id,
            "rules": rules,
            "count": len(rules),
        })
    except Exception as e:
        handle_api_error(e)


@acl.command("get")
@account_option
@click.argument("calendar_id")
@click.argument("rule_id")
def acl_get(account_email: str, calendar_id: str, rule_id: str):
    """Get a specific access control rule.

    RULE_ID is typically in the format: user:email@example.com
    """
    try:
        service = get_calendar_service(account_email)

        rule = service.acl().get(
            calendarId=calendar_id,
            ruleId=rule_id
        ).execute()

        output(format_acl_rule(rule))
    except Exception as e:
        handle_api_error(e)


@acl.command("add")
@account_option
@click.argument("calendar_id")
@click.argument("email")
@click.option("--role", "-r", default="reader",
              type=click.Choice(["none", "freeBusyReader", "reader", "writer", "owner"]),
              help="Access role to grant")
@click.option("--domain", is_flag=True, help="Share with entire domain instead of user")
@click.option("--group", is_flag=True, help="Share with a group instead of user")
@click.option("--send-notification/--no-notification", default=True,
              help="Send notification email")
def acl_add(
    account_email: str,
    calendar_id: str,
    email: str,
    role: str,
    domain: bool,
    group: bool,
    send_notification: bool,
):
    """Add access control rule (share calendar).

    Examples:
      # Share with a user as reader
      ruffly-google-calendar acl add primary user@example.com -A myaccount@example.com

      # Share with editor access
      ruffly-google-calendar acl add primary user@example.com -r writer -A myaccount@example.com

      # Share with entire domain
      ruffly-google-calendar acl add primary example.com --domain -r reader -A myaccount@example.com

      # Share with a group
      ruffly-google-calendar acl add primary team@example.com --group -r writer -A myaccount@example.com
    """
    try:
        service = get_calendar_service(account_email)

        # Determine scope type
        if domain:
            scope_type = "domain"
        elif group:
            scope_type = "group"
        else:
            scope_type = "user"

        rule_body = {
            "role": role,
            "scope": {
                "type": scope_type,
                "value": email,
            },
        }

        rule = service.acl().insert(
            calendarId=calendar_id,
            body=rule_body,
            sendNotifications=send_notification
        ).execute()

        log_operation(
            service="google-calendar",
            operation="create",
            resource_type="acl_rule",
            resource_id=rule.get("id"),
            details={"calendar_id": calendar_id, "email": email, "role": role},
        )

        output({
            "added": True,
            "rule": format_acl_rule(rule),
        })
    except Exception as e:
        handle_api_error(e)


@acl.command("update")
@account_option
@click.argument("calendar_id")
@click.argument("rule_id")
@click.option("--role", "-r", required=True,
              type=click.Choice(["none", "freeBusyReader", "reader", "writer", "owner"]),
              help="New access role")
@click.option("--send-notification/--no-notification", default=True,
              help="Send notification email")
def acl_update(
    account_email: str,
    calendar_id: str,
    rule_id: str,
    role: str,
    send_notification: bool,
):
    """Update an access control rule.

    RULE_ID is typically in the format: user:email@example.com

    Examples:
      # Change user to writer
      ruffly-google-calendar acl update primary user:user@example.com -r writer -A myaccount@example.com
    """
    try:
        service = get_calendar_service(account_email)

        # Get existing rule first
        existing = service.acl().get(
            calendarId=calendar_id,
            ruleId=rule_id
        ).execute()

        # Update role
        existing["role"] = role

        rule = service.acl().update(
            calendarId=calendar_id,
            ruleId=rule_id,
            body=existing,
            sendNotifications=send_notification
        ).execute()

        log_operation(
            service="google-calendar",
            operation="update",
            resource_type="acl_rule",
            resource_id=rule_id,
            details={"calendar_id": calendar_id, "role": role},
        )

        output({
            "updated": True,
            "rule": format_acl_rule(rule),
        })
    except Exception as e:
        handle_api_error(e)


@acl.command("delete")
@account_option
@click.argument("calendar_id")
@click.argument("rule_id")
@dry_run_option
@confirm_option
@force_option
def acl_delete(account_email: str, calendar_id: str, rule_id: str, dry_run: bool, confirm: bool, force: bool):
    """Remove an access control rule (revoke access).

    RULE_ID is typically in the format: user:email@example.com

    Examples:
      ruffly-google-calendar acl delete primary user:user@example.com --confirm -A myaccount@example.com
    """
    try:
        items = [{"id": rule_id, "type": "acl_rule"}]
        blocked = run_safety_checks(
            operation="delete",
            resource_type="acl_rule",
            tool="ruffly-google-calendar",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_calendar_service(account_email)
        service.acl().delete(
            calendarId=calendar_id,
            ruleId=rule_id
        ).execute()

        log_operation(
            service="google-calendar",
            operation="delete",
            resource_type="acl_rule",
            resource_id=rule_id,
            details={"calendar_id": calendar_id},
        )

        output(format_destructive_result("delete", "acl_rule", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Audit commands
# ----------------------------------------------------------------------------

@cli.group()
def audit():
    """View audit log of mutations."""
    pass


@audit.command("list")
@click.option("--days", "-d", default=7, help="Days to look back")
@click.option("--operation", "-o", type=click.Choice(["create", "update", "delete"]), help="Filter by operation")
@click.option("--type", "-t", "resource_type", help="Filter by resource type")
@click.option("--limit", "-n", default=50, help="Maximum entries")
def audit_list(days: int, operation: Optional[str], resource_type: Optional[str], limit: int):
    """List recent audit log entries."""
    entries = get_audit_log(
        service="google-calendar",
        days=days,
        operation=operation,
        resource_type=resource_type,
        limit=limit,
    )
    output({"entries": entries, "count": len(entries)})


@audit.command("stats")
def audit_stats():
    """Show audit log statistics."""
    stats = get_audit_stats()
    service_stats = stats.get("services", {}).get("google-calendar", {})
    output({
        "service": "google-calendar",
        "entries": service_stats.get("entries", 0),
        "size_bytes": service_stats.get("size_bytes", 0),
        "oldest": service_stats.get("oldest"),
        "newest": service_stats.get("newest"),
    })


@audit.command("cleanup")
@click.option("--days", "-d", default=30, help="Keep logs newer than this many days")
def audit_cleanup(days: int):
    """Remove old audit log files."""
    removed = clear_audit_log(service="google-calendar", days_to_keep=days)
    output({"removed_files": removed, "kept_days": days})


if __name__ == "__main__":
    cli()
