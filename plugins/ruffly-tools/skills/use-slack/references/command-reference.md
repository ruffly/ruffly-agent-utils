# Slack Command Reference

Complete command reference for ruffly-slack. See [SKILL.md](../SKILL.md) for overview.

## Global Options

```bash
ruffly-slack --workspace "your organization" channels list    # Target specific workspace
ruffly-slack -w T12345678 messages send ...          # Use team ID
```

## Authentication

```bash
# Add workspace (auto-detects name from token)
ruffly-slack auth add xoxp-your-token-here

# List all configured workspaces
ruffly-slack auth list

# Switch default workspace
ruffly-slack auth use "your organization"
ruffly-slack auth use T12345678

# Check status
ruffly-slack auth status
ruffly-slack -w "your organization" auth status

# Remove workspace
ruffly-slack auth remove "your organization"
ruffly-slack auth remove T12345678 --confirm
```

## Channels

```bash
# List
ruffly-slack channels list
ruffly-slack channels list --type private
ruffly-slack channels list --exclude-archived

# Info/History
ruffly-slack channels info C123456
ruffly-slack channels info general
ruffly-slack channels history C123456 --limit 50

# Create/Manage
ruffly-slack channels create new-channel
ruffly-slack channels create private-channel --private
ruffly-slack channels rename C123456 new-name
ruffly-slack channels archive C123456
ruffly-slack channels unarchive C123456

# Join/Leave
ruffly-slack channels join C123456
ruffly-slack channels leave C123456
ruffly-slack channels invite C123456 U123456
ruffly-slack channels kick C123456 U123456

# Topic/Purpose
ruffly-slack channels topic C123456 "New topic"
ruffly-slack channels purpose C123456 "Channel purpose"
```

## Messages

```bash
# Send
ruffly-slack messages send C123456 "Hello world"
ruffly-slack messages send general "Hello"
ruffly-slack messages send U123456 "DM message"

# Reply
ruffly-slack messages reply C123456 1234567890.123456 "Reply text"
ruffly-slack messages reply C123456 1234567890.123456 "Reply" --broadcast

# Update/Delete
ruffly-slack messages update C123456 1234567890.123456 "Updated text"
ruffly-slack messages delete C123456 1234567890.123456

# Schedule
ruffly-slack messages schedule C123456 "Hello" --at "2025-01-20 09:00"
ruffly-slack messages schedule C123456 "Reminder" --in 3600

# Block Kit
ruffly-slack messages blocks C123456 blocks.json
ruffly-slack messages blocks C123456 '[{"type":"section","text":{"type":"mrkdwn","text":"*Bold*"}}]'
```

## Reactions

```bash
ruffly-slack reactions add C123456 1234567890.123456 thumbsup
ruffly-slack reactions remove C123456 1234567890.123456 thumbsup
ruffly-slack reactions get C123456 1234567890.123456
ruffly-slack reactions list --user U123456
```

## Users

```bash
ruffly-slack users list
ruffly-slack users list --limit 100
ruffly-slack users info U123456
ruffly-slack users info @username
ruffly-slack users me
ruffly-slack users presence U123456
```

## Status

```bash
ruffly-slack status
ruffly-slack status set "In a meeting" :calendar:
ruffly-slack status set "Away" :palm_tree: --expires "2025-01-20"
ruffly-slack status clear
```

## Reminders

```bash
ruffly-slack reminders list
ruffly-slack reminders add "Call John" --at "2025-01-20 15:00"
ruffly-slack reminders add "Review PR" --in 3600
ruffly-slack reminders add "Standup" --channel C123456 --in 300
ruffly-slack reminders complete reminder-id
ruffly-slack reminders delete reminder-id
```

## Files

```bash
ruffly-slack files list
ruffly-slack files list --channel C123456
ruffly-slack files list --user U123456 --types images
ruffly-slack files info F123456
ruffly-slack files upload /path/to/file.pdf --channel C123456
ruffly-slack files upload file.png --channel C123456 --title "Screenshot"
ruffly-slack files share F123456 --channel C123456
ruffly-slack files download F123456 --output local-file.pdf
ruffly-slack files delete F123456
```

## Pins & Stars

```bash
# Pins
ruffly-slack pins list C123456
ruffly-slack pins add C123456 1234567890.123456
ruffly-slack pins remove C123456 1234567890.123456

# Stars
ruffly-slack stars list
ruffly-slack stars add --channel C123456 --timestamp 1234567890.123456
ruffly-slack stars remove --channel C123456 --timestamp 1234567890.123456
```

## Search

```bash
ruffly-slack search messages "search query"
ruffly-slack search messages "from:@john in:#general"
ruffly-slack search files "filename"
```

## DMs

```bash
ruffly-slack dm open U123456
ruffly-slack dm list
ruffly-slack dm history D123456 --limit 50
```

## Pagination

```bash
ruffly-slack page channels --limit 100
ruffly-slack page channels --cursor "cursor_from_previous"
ruffly-slack page users --limit 200
ruffly-slack page messages C123456 --limit 100
```

## Admin

```bash
ruffly-slack admin info
```
