# Google Calendar Command Reference

Complete command reference for ruffly-google-calendar. See [SKILL.md](../SKILL.md) for overview.

## Calendars

```bash
ruffly-google-calendar calendars list
ruffly-google-calendar calendars get primary
ruffly-google-calendar calendars get calendar-id-123
```

## Events

```bash
# List
ruffly-google-calendar events list
ruffly-google-calendar events list --calendar primary
ruffly-google-calendar events list --limit 20 --time-min "2025-01-01" --time-max "2025-01-31"

# Get
ruffly-google-calendar events get event-id-123
ruffly-google-calendar events get event-id-123 --calendar secondary-calendar

# Create
ruffly-google-calendar events create "Meeting" -s "2025-01-20 14:00"
ruffly-google-calendar events create "Meeting" -s "2025-01-20 14:00" -e "2025-01-20 15:00"
ruffly-google-calendar events create "Meeting" -s "2025-01-20 14:00" --description "Details"
ruffly-google-calendar events create "Meeting" -s "2025-01-20 14:00" --location "Room 101"
ruffly-google-calendar events create "Meeting" -s "2025-01-20 14:00" --meet  # Google Meet
ruffly-google-calendar events create "Meeting" -s "2025-01-20 14:00" --attendee john@example.com
ruffly-google-calendar events create "Meeting" -s "2025-01-20 14:00" --reminder 30

# Recurring
ruffly-google-calendar events create "Daily Standup" -s "2025-01-20 09:00" -r daily
ruffly-google-calendar events create "Weekly Sync" -s "2025-01-20 10:00" -r weekly
ruffly-google-calendar events create "Monthly Review" -s "2025-01-20 14:00" -r monthly
ruffly-google-calendar events create "MWF Standup" -s "2025-01-20 09:00" -r "weekly:MO,WE,FR"

# Quick-add (natural language)
ruffly-google-calendar events quick-add "Meeting tomorrow at 3pm"
ruffly-google-calendar events quick-add "Lunch with John on Friday at noon"

# Update
ruffly-google-calendar events update event-id-123 --summary "New Title"
ruffly-google-calendar events update event-id-123 --start "2025-01-20 15:00"
ruffly-google-calendar events update event-id-123 --description "Updated details"
ruffly-google-calendar events update event-id-123 --location "New Room"

# Delete
ruffly-google-calendar events delete event-id-123
ruffly-google-calendar events delete event-id-123 --send-updates all
ruffly-google-calendar events delete event-id-123 --force

# Recurring instances
ruffly-google-calendar events instances event-id-123
ruffly-google-calendar events instances event-id-123 --time-min "2025-01-01" --time-max "2025-03-31"

# Move to another calendar
ruffly-google-calendar events move event-id-123 destination-calendar-id
```

## Free/Busy

```bash
ruffly-google-calendar freebusy query 2025-01-20 2025-01-21
ruffly-google-calendar freebusy query 2025-01-20 2025-01-21 --calendars "primary,other@example.com"
```

## Shortcuts

```bash
ruffly-google-calendar today
ruffly-google-calendar today --calendar work-calendar
ruffly-google-calendar week
ruffly-google-calendar week --calendar primary
```

## ACL (Sharing)

```bash
ruffly-google-calendar acl list primary
ruffly-google-calendar acl add primary user@example.com --role reader
ruffly-google-calendar acl add primary user@example.com --role writer
ruffly-google-calendar acl delete primary "user:user@example.com"
```

## Recurrence Patterns

| Pattern | Description |
|---------|-------------|
| `daily` | Every day |
| `weekly` | Every week on same day |
| `monthly` | Every month on same date |
| `weekly:MO,WE,FR` | Every Monday, Wednesday, Friday |
| `weekly:TU,TH` | Every Tuesday, Thursday |
