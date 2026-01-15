---
name: use-google-calendar
description: Use when creating, updating, or querying calendar events, checking availability with free/busy, setting up recurring events, adding Google Meet links, or managing calendar sharing and permissions.
---

# Google Calendar

Google Calendar operations for managing calendars, events, and scheduling.

## When to use this skill

Use this skill when:

- Listing calendars and checking availability
- Creating, updating, or deleting calendar events
- Creating recurring events (daily, weekly, monthly)
- Adding Google Meet video conferencing to events
- Setting custom reminders on events
- Viewing instances of recurring events
- Managing calendar sharing (ACL)
- Viewing today's or this week's schedule
- Using quick-add to create events with natural language
- Checking free/busy times
- Moving events between calendars

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[google-calendar]"
ruffly-google-calendar --help
```

## Authentication

Google Calendar uses multi-account OAuth authentication. Accounts are managed via `ruffly-google-auth`:

```bash
# Add a Google account (opens browser for OAuth)
ruffly-google-auth add

# List configured accounts
ruffly-google-auth list

# Check account status
ruffly-google-auth status user@example.com

# Remove an account
ruffly-google-auth remove user@example.com --confirm
```

**Important:** All API commands require the `--account` (or `-A`) flag to specify which account to use. There is no default account.

```bash
# Check auth status
ruffly-google-calendar auth status

# Example: List events using a specific account
ruffly-google-calendar events list -A user@example.com
```

## Quick Reference

All API commands require `--account/-A` to specify the Google account.

### Calendars & Events

```bash
ruffly-google-calendar calendars list -A user@example.com
ruffly-google-calendar events list -A user@example.com
ruffly-google-calendar events list --limit 20 --from 2025-01-15 --to 2025-01-31 -A user@example.com
ruffly-google-calendar events get event-id-123 -A user@example.com
```

### Create Events

```bash
ruffly-google-calendar events create "Meeting" -s "2025-01-15 14:00" -A user@example.com
ruffly-google-calendar events create "Meeting" -s "2025-01-15 14:00" -e "2025-01-15 15:30" -A user@example.com
ruffly-google-calendar events create "Meeting" -s "2025-01-15 14:00" --meet -A user@example.com
ruffly-google-calendar events create "Meeting" -s "2025-01-15 14:00" --attendee user@example.com -A user@example.com
ruffly-google-calendar events create "Holiday" -s "2025-01-20" --all-day -A user@example.com
```

### Recurring Events

```bash
ruffly-google-calendar events create "Standup" -s "2025-01-15 09:00" -r daily -A user@example.com
ruffly-google-calendar events create "Sync" -s "2025-01-15 10:00" -r weekly -A user@example.com
ruffly-google-calendar events create "Review" -s "2025-01-15 14:00" -r monthly -A user@example.com
ruffly-google-calendar events create "MWF" -s "2025-01-15 09:00" -r "weekly:MO,WE,FR" -A user@example.com
ruffly-google-calendar events instances RECURRING_ID --limit 10 -A user@example.com
```

### Quick-Add (Natural Language)

```bash
ruffly-google-calendar events quick-add "Meeting tomorrow at 3pm" -A user@example.com
ruffly-google-calendar events quick-add "Lunch with John on Friday at noon" -A user@example.com
```

### Update & Delete

```bash
ruffly-google-calendar events update event-id --summary "New Title" -A user@example.com
ruffly-google-calendar events update event-id --start "2025-01-15 15:00" -A user@example.com
ruffly-google-calendar events delete event-id -A user@example.com
ruffly-google-calendar events move event-id destination-calendar-id -A user@example.com
```

### Free/Busy & Shortcuts

```bash
ruffly-google-calendar freebusy query 2025-01-15T09:00 2025-01-15T17:00 -A user@example.com
ruffly-google-calendar today -A user@example.com
ruffly-google-calendar week -A user@example.com
```

### Find Mutual Availability

```bash
# Find 30-min slots with an attendee
ruffly-google-calendar find-time -a colleague@example.com \
  -r "2025-01-15 to 2025-01-20" -A user@example.com

# Find 1-hour slots with timezone display
ruffly-google-calendar find-time -a colleague@example.com \
  -d 60 -r "2025-01-15 to 2025-01-20" \
  --my-timezone America/Los_Angeles \
  --their-timezone America/Chicago -A user@example.com

# Include outside business hours
ruffly-google-calendar find-time -a colleague@example.com \
  -r "2025-01-15 to 2025-01-20" --all-hours -A user@example.com

# Custom working hours (8am-6pm)
ruffly-google-calendar find-time -a colleague@example.com \
  -r "2025-01-15 to 2025-01-20" --working-start 8 --working-end 18 -A user@example.com
```

### Access Control (ACL)

```bash
ruffly-google-calendar acl list primary -A user@example.com
ruffly-google-calendar acl add primary user@example.com --role writer -A user@example.com
ruffly-google-calendar acl delete primary "user:user@example.com" -A user@example.com
```

For complete command reference, see [Command Reference](references/command-reference.md).

## Output Format

All commands output JSON:

```json
// ruffly-google-calendar events create "Meeting" -s "2025-01-15 14:00" --meet -A user@example.com
{
  "created": true,
  "event": {
    "id": "new-event-123",
    "summary": "Meeting",
    "start": "2025-01-15T14:00:00",
    "end": "2025-01-15T15:00:00",
    "meet_link": "https://meet.google.com/abc-defg-hij",
    "html_link": "https://calendar.google.com/event/..."
  }
}

// ruffly-google-calendar freebusy query 2025-01-15T09:00 2025-01-15T17:00 -A user@example.com
{
  "time_min": "2025-01-15T09:00:00Z",
  "time_max": "2025-01-15T17:00:00Z",
  "calendars": {
    "primary": [
      {"start": "2025-01-15T10:00:00Z", "end": "2025-01-15T11:00:00Z"}
    ]
  }
}
```

## Reference Tables

### ACL Roles

| Role | Description |
|------|-------------|
| `freeBusyReader` | See free/busy only |
| `reader` | View events |
| `writer` | Edit events |
| `owner` | Full control |

### Recurrence Patterns

| Pattern | Description |
|---------|-------------|
| `daily` | Every day |
| `weekly` | Every week on same day |
| `monthly` | Every month on same date |
| `weekly:MO,WE,FR` | Specific days |
| `RRULE:FREQ=WEEKLY;...` | Full RRULE syntax |

### Date/Time Formats

| Format | Example |
|--------|---------|
| ISO datetime | `2025-01-15T14:00:00` |
| Date + time | `2025-01-15 14:00` |
| Date only | `2025-01-15` |

## Common Patterns

### Schedule Video Call with Attendees

```bash
ruffly-google-calendar events create "Demo Call" \
  -s "2025-01-16 14:00" --meet \
  --attendee prospect@example.com \
  --reminder 30 -d "Agenda: Product overview" -A user@example.com
```

### Set Up Recurring Team Meeting

```bash
ruffly-google-calendar events create "Daily Standup" \
  -s "2025-01-15 09:30" -r "weekly:MO,TU,WE,TH,FR" \
  --meet --reminder 5 --attendee team@company.com -A user@example.com
```

### Check Availability Before Scheduling

```bash
ruffly-google-calendar freebusy query 2025-01-20T09:00 2025-01-20T18:00 \
  -c primary -c colleague@company.com -A user@example.com
```

### Find Time That Works for Everyone

```bash
# Find available slots across multiple calendars
ruffly-google-calendar find-time -a team-lead@company.com \
  -a designer@company.com -d 60 -r "2025-01-20 to 2025-01-24" -A user@example.com
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found" | `pip install "git+...#egg=ruffly-utils[google-calendar]"` |
| "Account not found" | Run `ruffly-google-auth add` to add an account |
| "Missing --account flag" | All API commands require `-A user@example.com` |
| "Token expired" | Run `ruffly-google-auth add` to re-authenticate |
| "Permission denied" | Verify access to the calendar ID |

## Multi-Account Authentication

Authentication is managed centrally via `ruffly-google-auth`:

```bash
# Add a new account
ruffly-google-auth add

# List all accounts
ruffly-google-auth list

# Check account status
ruffly-google-auth status user@example.com

# Remove an account
ruffly-google-auth remove user@example.com --confirm

# Migration from legacy single-account setup
ruffly-google-auth migrate check   # See what legacy tokens exist
ruffly-google-auth migrate run     # Convert to multi-account format
```

See [Handling Tool Authentication](../use-tool-auth/SKILL.md) for details.

## Tips

1. **Use "primary"**: The `primary` calendar ID always refers to your main calendar
2. **Quick-add for speed**: Use `events quick-add` with natural language
3. **Check availability first**: Use `freebusy query` before scheduling
4. **Find mutual times**: Use `find-time` to find slots that work for everyone
5. **Today/week shortcuts**: Use `today` and `week` for quick overview
6. **Instant video calls**: Use `--meet` flag to add Google Meet
7. **Simple recurrence**: Use shortcuts like `daily`, `weekly` instead of RRULE
8. **Multiple reminders**: Add multiple `--reminder` flags
9. **Share calendars**: Use `acl add` to share with users, groups, or domains
10. **Cross-timezone scheduling**: Use `--their-timezone` with `find-time` to show attendee's local times
