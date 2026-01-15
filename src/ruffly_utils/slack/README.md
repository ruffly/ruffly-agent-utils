# ruffly-slack

Slack CLI for messaging and workspace management as the current user.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

Complete OAuth flow to authenticate:

```bash
ruffly-slack auth login
```

This stores tokens in your keychain. Supports multiple workspaces.

## Auth Type

This utility uses **user** auth type (personal Slack identity stored in keychain).

## Commands

### Authentication

```bash
# Login (OAuth flow)
ruffly-slack auth login

# Check status
ruffly-slack auth status

# Switch workspace
ruffly-slack auth switch WORKSPACE_ID

# List workspaces
ruffly-slack auth workspaces
```

### Messages

```bash
# Send message
ruffly-slack messages send "#channel" "Hello world"
ruffly-slack messages send "@username" "Direct message"

# Send with formatting
ruffly-slack messages send "#channel" "Check out this *bold* text"

# Reply to thread
ruffly-slack messages send "#channel" "Thread reply" --thread-ts "1234567890.123456"

# Get message
ruffly-slack messages get CHANNEL_ID MESSAGE_TS

# Delete message
ruffly-slack messages delete CHANNEL_ID MESSAGE_TS --confirm
```

### Channels

```bash
# List channels
ruffly-slack channels list
ruffly-slack channels list --type public
ruffly-slack channels list --type private

# Get channel info
ruffly-slack channels get CHANNEL_ID

# Get channel history
ruffly-slack channels history CHANNEL_ID
ruffly-slack channels history CHANNEL_ID --limit 100

# Create channel
ruffly-slack channels create "new-channel"
ruffly-slack channels create "private-channel" --private

# Archive channel
ruffly-slack channels archive CHANNEL_ID --confirm

# Join/leave channel
ruffly-slack channels join CHANNEL_ID
ruffly-slack channels leave CHANNEL_ID
```

### Users

```bash
# List users
ruffly-slack users list

# Get user info
ruffly-slack users get USER_ID

# Get current user
ruffly-slack users me

# Search users
ruffly-slack users search "john"

# Get user presence
ruffly-slack users presence USER_ID
```

### Status

```bash
# Get current status
ruffly-slack status get

# Set status
ruffly-slack status set "Working from home" ":house:"
ruffly-slack status set "In a meeting" ":calendar:" --expiration "1h"

# Clear status
ruffly-slack status clear
```

### Reactions

```bash
# Add reaction
ruffly-slack reactions add CHANNEL_ID MESSAGE_TS "thumbsup"

# Remove reaction
ruffly-slack reactions remove CHANNEL_ID MESSAGE_TS "thumbsup"

# List reactions on message
ruffly-slack reactions list CHANNEL_ID MESSAGE_TS
```

### Files

```bash
# List files
ruffly-slack files list
ruffly-slack files list --channel CHANNEL_ID

# Upload file
ruffly-slack files upload "./report.pdf" --channel "#general"
ruffly-slack files upload "./image.png" --channel "#general" --title "Screenshot"

# Get file info
ruffly-slack files get FILE_ID

# Delete file
ruffly-slack files delete FILE_ID --confirm
```

### Reminders

```bash
# List reminders
ruffly-slack reminders list

# Create reminder
ruffly-slack reminders create "Call client" --time "tomorrow 2pm"
ruffly-slack reminders create "Review PR" --time "in 30 minutes"

# Delete reminder
ruffly-slack reminders delete REMINDER_ID --confirm
```

### Scheduled Messages

```bash
# List scheduled messages
ruffly-slack scheduled list

# Schedule message
ruffly-slack scheduled create "#channel" "Reminder!" --post-at "2024-01-15 09:00"

# Delete scheduled message
ruffly-slack scheduled delete MESSAGE_ID --confirm
```

### Pins

```bash
# List pins
ruffly-slack pins list CHANNEL_ID

# Add pin
ruffly-slack pins add CHANNEL_ID MESSAGE_TS

# Remove pin
ruffly-slack pins remove CHANNEL_ID MESSAGE_TS --confirm
```

### Stars

```bash
# List stars
ruffly-slack stars list

# Add star
ruffly-slack stars add CHANNEL_ID MESSAGE_TS

# Remove star
ruffly-slack stars remove CHANNEL_ID MESSAGE_TS --confirm
```

### Search

```bash
# Search messages
ruffly-slack search "quarterly report"
ruffly-slack search "from:@john budget"
ruffly-slack search "in:#finance Q4" --sort timestamp
```

### Audit

```bash
# View audit log
ruffly-slack audit list --days 7
ruffly-slack audit stats
```

## Output Format

All commands output JSON:

```json
{
  "ok": true,
  "channel": "C123456",
  "ts": "1234567890.123456",
  "message": {
    "text": "Hello world",
    "user": "U123456"
  }
}
```
