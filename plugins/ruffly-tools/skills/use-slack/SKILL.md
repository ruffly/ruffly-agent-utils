---
name: use-slack
description: Manages Slack messaging and workspace operations as the current user. Use when user needs to send messages, read channels, manage reactions, upload files, set reminders, or update status across workspaces.
---

# Slack

Slack operations for messaging and workspace management as the current user (not a bot). Supports multiple workspaces with automatic switching.

## When to use this skill

Use this skill when:

- Sending messages or replies in channels
- Reading channel history or threads
- Searching messages or files
- Managing reactions (emoji responses)
- Sending direct messages
- Setting your status
- Managing reminders
- Looking up users
- Uploading, listing, or sharing files
- Creating, archiving, or managing channels
- Scheduling messages for later
- Sending rich messages with Block Kit
- Pinning or starring important items
- Working across multiple Slack workspaces

## Org Knowledge

Check [references/org-knowledge.md](references/org-knowledge.md) for institutional knowledge about how we use Slack. This includes:

- Channel naming conventions (z-*, proj_*, customer_*, etc.)
- Key channels by department
- Integration patterns (Linear, Chargebee, etc.)
- Cross-references to other tools

Apply this knowledge when working with channels. If the knowledge seems stale or you notice patterns that should be documented, offer to update it.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[slack]"
ruffly-slack --help
```

## Authentication

Slack uses user OAuth tokens (not bot tokens) to act as you. Supports multiple workspaces.

### Get a Token

1. Go to https://api.slack.com/apps
2. Create/use an app with **User Token Scopes** (NOT Bot Token Scopes)
3. Required scopes: `channels:read`, `channels:history`, `channels:write`, `chat:write`, `users:read`, `reactions:read/write`, `search:read`, `im:read/history/write`, `reminders:read/write`, `users.profile:write`, `files:read/write`, `pins:read/write`, `stars:read/write`
4. Install the app and copy the **User OAuth Token** (starts with `xoxp-`)

### Manage Workspaces

```bash
ruffly-slack auth add xoxp-your-token          # Add workspace (auto-detects name)
ruffly-slack auth list                          # List all workspaces
ruffly-slack auth use "your organization"                # Switch default workspace
ruffly-slack auth remove "OldWorkspace"         # Remove a workspace
ruffly-slack auth status                        # Check current workspace status
```

### Using Multiple Workspaces

```bash
ruffly-slack -w your organization channels list          # Target specific workspace
ruffly-slack -w T12345678 messages send ...     # Use team ID
ruffly-slack channels list                      # Uses default workspace
```

The first workspace added becomes the default. Use `-w/--workspace` to override.

## Quick Reference

### Channels

```bash
ruffly-slack channels list                          # List channels
ruffly-slack channels info general                  # Get channel info
ruffly-slack channels history C123456 --limit 50   # Get history
ruffly-slack channels unread                        # Channels with unreads
ruffly-slack channels unread --type all            # Include private channels
ruffly-slack channels create new-channel           # Create channel
ruffly-slack channels topic C123456 "Topic"        # Set topic
```

### Messages

Messages automatically convert Markdown to Slack mrkdwn format (**bold** → *bold*, [links](url) → <url|links>, etc.).

```bash
ruffly-slack messages send C123456 "Hello!"        # Send message
ruffly-slack messages send C123456 "**Bold** and [link](url)"  # Auto-converts markdown
ruffly-slack messages send C123456 "Reply" --thread 1234567890.123456
ruffly-slack messages update C123456 1234567890.123456 "Updated"
ruffly-slack messages delete C123456 1234567890.123456
```

### Reactions

```bash
ruffly-slack reactions add C123456 1234567890.123456 thumbsup
ruffly-slack reactions remove C123456 1234567890.123456 thumbsup
```

### Users & Status

```bash
ruffly-slack users list                             # List users
ruffly-slack users info U123456                    # User details
ruffly-slack users lookup john@example.com         # Find by email
ruffly-slack status set "Working from home" --emoji :house:
ruffly-slack status clear
```

### Search & DMs

```bash
ruffly-slack search "project update"               # Search messages
ruffly-slack dm send U123456 "Hey!"               # Send DM
ruffly-slack dm history U123456                    # DM history
ruffly-slack dm recent --since "2 hours ago"      # All DMs since time
ruffly-slack dm recent --since "2025-01-14 09:00" # Since specific datetime
```

### Files

```bash
ruffly-slack files upload report.pdf -c general    # Upload file
ruffly-slack files list --channel C123456         # List files
ruffly-slack files delete F123456                  # Delete file
```

### Reminders & Scheduled

```bash
ruffly-slack reminders add "Review PR" "in 2 hours"
ruffly-slack scheduled send C123456 "Good morning!" 1705395600
```

### Pins & Stars

```bash
ruffly-slack pins add C123456 1234567890.123456
ruffly-slack stars add -c C123456 -t 1234567890.123456
```

For complete command reference, see [Command Reference](references/command-reference.md).

## Output Format

All commands output JSON:

```json
// ruffly-slack messages send C123456 "Hello!"
{
  "sent": true,
  "channel": "C123456",
  "ts": "1705312800.000000",
  "text": "Hello!"
}

// ruffly-slack users info U123456
{
  "id": "U123456",
  "name": "johndoe",
  "real_name": "John Doe",
  "email": "john@example.com",
  "status_text": "Working",
  "status_emoji": ":computer:"
}
```

## Reference Tables

### Channel Types

| Type | Description |
|------|-------------|
| `public` | Public channels (default) |
| `private` | Private channels |
| `im` | Direct messages |
| `mpim` | Multi-person DMs |

### Search Modifiers

| Modifier | Example | Description |
|----------|---------|-------------|
| `from:` | `from:@john` | Messages from user |
| `in:` | `in:#general` | Messages in channel |
| `has:` | `has:link` | Has links/reactions/etc |
| `before:` | `before:2025-01-01` | Before date |
| `after:` | `after:2025-01-01` | After date |

## Safety for Destructive Operations

Destructive commands support safety flags. See [Safety Rules](../_shared/safety-rules.md).

| Command | Safety Flags |
|---------|--------------|
| `messages delete` | --dry-run, --confirm, --force |
| `files delete` | --dry-run, --confirm, --force |
| `channels archive` | --dry-run, --confirm, --force |

```bash
ruffly-slack messages delete C123456 1705312800.000000 --dry-run
ruffly-slack messages delete C123456 1705312800.000000 --confirm
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found" | `pip install "git+...#egg=ruffly-utils[slack]"` |
| "Invalid token format" | Use User OAuth Token (xoxp-), not Bot Token (xoxb-) |
| "missing_scope" | Add required scope in Slack app settings |
| "not_in_channel" | Join the channel first |

## Integration with ruffly-credentials

Credentials are stored per-workspace:

```bash
ruffly-credentials which SLACK_TOKEN_T12345678        # Token for workspace
ruffly-credentials which SLACK_WORKSPACE_T12345678   # Workspace info
ruffly-credentials which SLACK_DEFAULT_WORKSPACE     # Default workspace ID
ruffly-credentials which SLACK_WORKSPACE_REGISTRY    # List of workspace IDs
```

See [Handling Tool Authentication](../handling-tool-auth/SKILL.md) for details.

## Caching

Reference data (channels, users) is cached locally for faster lookups.

```bash
# Check cache status
ruffly-slack cache status

# Clear cache if data seems stale
ruffly-slack cache clear

# Force fresh data on any list command
ruffly-slack channels list --no-cache
```

## Tips

1. **Multi-workspace**: Add multiple workspaces with `auth add`, switch with `-w` flag
2. **Auto-detection**: Token validation auto-detects workspace name on `auth add`
3. **Default workspace**: First workspace added becomes default; change with `auth use`
4. **Channel references**: Use channel IDs (C...) or names (#general or general)
5. **Message timestamps**: Message `ts` values uniquely identify messages
6. **Thread replies**: Use `--thread` with the parent message's `ts`
7. **User lookup**: Use `users lookup` to find user IDs from emails
8. **Search scope**: Add `in:#channel` to limit search to specific channels
9. **Rate limits**: Slack has rate limits; space out bulk operations
10. **Block Kit**: Use `send-blocks` for rich formatting
