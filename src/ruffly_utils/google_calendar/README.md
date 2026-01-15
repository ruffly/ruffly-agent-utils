# ruffly-google-calendar

Google Calendar CLI for events and scheduling with JSON output.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

Complete OAuth flow to authenticate:

```bash
ruffly-google-calendar auth login
```

This stores tokens in your keychain.

## Auth Type

This utility uses **user** auth type (personal Google account stored in keychain).

## Commands

### Authentication

```bash
# Login (OAuth flow)
ruffly-google-calendar auth login

# Check status
ruffly-google-calendar auth status
```

### Calendars

```bash
# List calendars
ruffly-google-calendar calendars list

# Get calendar details
ruffly-google-calendar calendars get primary
ruffly-google-calendar calendars get CALENDAR_ID
```

### Events

```bash
# List upcoming events
ruffly-google-calendar events list
ruffly-google-calendar events list --calendar work@group.calendar.google.com
ruffly-google-calendar events list --max 50

# Get event details
ruffly-google-calendar events get EVENT_ID

# Create event
ruffly-google-calendar events create "Meeting" -s "2025-01-15 14:00"
ruffly-google-calendar events create "Meeting" -s "2025-01-15 14:00" -e "2025-01-15 15:00"

# Create with Google Meet
ruffly-google-calendar events create "Video Call" -s "2025-01-15 14:00" --meet

# Create all-day event
ruffly-google-calendar events create "Holiday" -s "2025-01-15" --all-day

# Create with attendees
ruffly-google-calendar events create "Sync" -s "2025-01-15 14:00" \
    --attendees "john@example.com,jane@example.com"

# Create with reminder
ruffly-google-calendar events create "Deadline" -s "2025-01-15 14:00" --reminder 30

# Create recurring event
ruffly-google-calendar events create "Standup" -s "2025-01-15 09:00" -r weekly
ruffly-google-calendar events create "Standup" -s "2025-01-15 09:00" -r "weekly:MO,WE,FR"
ruffly-google-calendar events create "Monthly" -s "2025-01-15 10:00" -r monthly

# Quick add (natural language)
ruffly-google-calendar events quick-add "Meeting tomorrow at 3pm"
ruffly-google-calendar events quick-add "Lunch with John on Friday at noon"

# Update event
ruffly-google-calendar events update EVENT_ID --summary "New Title"
ruffly-google-calendar events update EVENT_ID --start "2025-01-16 14:00"
ruffly-google-calendar events update EVENT_ID --location "Conference Room A"

# Delete event
ruffly-google-calendar events delete EVENT_ID --confirm

# Move event to another calendar
ruffly-google-calendar events move EVENT_ID DEST_CALENDAR_ID
```

### Recurring Events

```bash
# List instances of recurring event
ruffly-google-calendar events instances EVENT_ID

# Update single instance
ruffly-google-calendar events update INSTANCE_ID --summary "Modified Meeting"

# Delete single instance
ruffly-google-calendar events delete INSTANCE_ID --confirm
```

### Quick Views

```bash
# Today's events
ruffly-google-calendar today

# This week's events
ruffly-google-calendar week

# Upcoming events (next 7 days)
ruffly-google-calendar upcoming
```

### Free/Busy

```bash
# Check availability
ruffly-google-calendar freebusy query 2025-01-15 2025-01-16

# Check multiple calendars
ruffly-google-calendar freebusy query 2025-01-15 2025-01-16 \
    --calendars "me@example.com,team@example.com"
```

### Access Control (ACL)

```bash
# List who has access
ruffly-google-calendar acl list primary
ruffly-google-calendar acl list CALENDAR_ID

# Share calendar
ruffly-google-calendar acl add primary user@example.com --role reader
ruffly-google-calendar acl add primary user@example.com --role writer

# Revoke access
ruffly-google-calendar acl delete primary "user:user@example.com" --confirm
```

### Audit

```bash
# View audit log
ruffly-google-calendar audit list --days 7
ruffly-google-calendar audit stats
```

## Output Format

All commands output JSON:

```json
{
  "id": "event123",
  "summary": "Team Meeting",
  "start": {
    "dateTime": "2025-01-15T14:00:00-05:00"
  },
  "end": {
    "dateTime": "2025-01-15T15:00:00-05:00"
  },
  "hangoutLink": "https://meet.google.com/xxx-xxx-xxx"
}
```
