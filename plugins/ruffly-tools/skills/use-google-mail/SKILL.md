---
name: use-google-mail
description: Manages Gmail operations including sending, reading, searching, and organizing emails. Use when user needs to send emails, check inbox, search messages, manage labels, or set up filters and vacation responses.
---

# Gmail

Gmail operations for sending, reading, searching, and managing emails.

## When to use this skill

- Sending, replying to, or forwarding emails
- Reading and searching messages
- Managing inbox (archive, trash, star, mark read/unread)
- Working with threads, labels, and drafts
- Batch operations on multiple messages
- Managing filters and settings

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[google-mail]"
ruffly-google-mail --help
```

## Authentication

Gmail uses multi-account OAuth authentication. Accounts are managed via `ruffly-google-auth`:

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
ruffly-google-mail auth status

# Example: List messages using a specific account
ruffly-google-mail messages list -A user@example.com
```

## Quick Reference

All API commands require `--account/-A` to specify the Google account.

### Messages

```bash
ruffly-google-mail messages list --unread --limit 20 -A user@example.com
ruffly-google-mail messages list --query "from:john@example.com" -A user@example.com
ruffly-google-mail messages get msg-id-123 -A user@example.com
ruffly-google-mail messages send "to@example.com" "Subject" "Body" -A user@example.com
ruffly-google-mail messages send "to@example.com" "Subject" "Body" --attach file.pdf -A user@example.com
ruffly-google-mail messages reply msg-id-123 "Reply body" -A user@example.com
ruffly-google-mail messages forward msg-id-123 "forward@example.com" -A user@example.com
ruffly-google-mail messages archive msg-id-123 -A user@example.com
ruffly-google-mail messages trash msg-id-123 -A user@example.com
ruffly-google-mail messages modify msg-id-123 --add-label Work -A user@example.com
```

### Batch Operations

```bash
ruffly-google-mail batch trash --query "from:newsletter older_than:30d" --dry-run -A user@example.com
ruffly-google-mail batch delete --query "in:trash older_than:30d" --confirm -A user@example.com
ruffly-google-mail batch modify --query "from:client" --add-label Work -A user@example.com
```

### Threads & Labels

```bash
ruffly-google-mail threads list --query "subject:meeting" -A user@example.com
ruffly-google-mail threads get thread-id-123 -A user@example.com
ruffly-google-mail labels list -A user@example.com
ruffly-google-mail labels create "New Label" -A user@example.com
```

### Drafts & Filters

```bash
ruffly-google-mail drafts create "to@example.com" "Subject" "Body" -A user@example.com
ruffly-google-mail drafts send draft-id-123 -A user@example.com
ruffly-google-mail filters create --from "sender@example.com" --add-label Work -A user@example.com
```

### Settings

```bash
ruffly-google-mail settings vacation --enable --subject "OOO" --body "Away..." -A user@example.com
ruffly-google-mail settings signature --signature "Best,<br>John" -A user@example.com
```

### Shortcuts

```bash
ruffly-google-mail inbox --limit 20 -A user@example.com
ruffly-google-mail unread -A user@example.com
ruffly-google-mail search "from:john is:unread has:attachment" -A user@example.com
```

For complete command reference, see [references/command-reference.md](references/command-reference.md).

## Output Format

All commands output JSON:

```json
// ruffly-google-mail messages list -A user@example.com
{
  "messages": [
    {
      "id": "msg-123",
      "from": "sender@example.com",
      "subject": "Meeting Tomorrow",
      "labels": ["INBOX", "UNREAD"]
    }
  ],
  "count": 1,
  "next_page_token": "TOKEN"
}

// ruffly-google-mail messages send -A user@example.com
{
  "sent": true,
  "message_id": "sent-msg-123",
  "to": "recipient@example.com"
}
```

## Search Syntax

| Operator | Example |
|----------|---------|
| `from:` | `from:john@example.com` |
| `subject:` | `subject:meeting` |
| `is:` | `is:unread`, `is:starred` |
| `has:` | `has:attachment` |
| `after:` | `after:2025/01/01` |
| `older_than:` | `older_than:30d` |
| `label:` | `label:work` |

## Safety for Destructive Operations

```bash
ruffly-google-mail batch trash --query "..." --dry-run -A user@example.com   # Preview
ruffly-google-mail batch delete --query "..." --confirm -A user@example.com  # Execute
```

See [Safety Rules](../_shared/safety-rules.md) for guidelines.

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found" | `pip install "git+...#egg=ruffly-utils[google-mail]"` |
| "Account not found" | Run `ruffly-google-auth add` to add an account |
| "Missing --account flag" | All API commands require `-A user@example.com` |
| "Permission denied" | Re-authenticate to grant required permissions |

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
