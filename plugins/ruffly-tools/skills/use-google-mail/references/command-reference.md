# Gmail Command Reference

Complete command reference for ruffly-google-mail. See [SKILL.md](../SKILL.md) for overview.

## Messages

```bash
# List
ruffly-google-mail messages list
ruffly-google-mail messages list --limit 20 --unread
ruffly-google-mail messages list --starred --label INBOX
ruffly-google-mail messages list --query "from:john@example.com"
ruffly-google-mail messages list --limit 10 --page-token "TOKEN"

# Get
ruffly-google-mail messages get msg-id-123
ruffly-google-mail messages get msg-id-123 --format metadata

# Send
ruffly-google-mail messages send "to@example.com" "Subject" "Body"
ruffly-google-mail messages send "to@example.com" "Subject" "Body" --cc "cc@example.com"
ruffly-google-mail messages send "to@example.com" "Subject" "<h1>HTML</h1>" --html
ruffly-google-mail messages send "to@example.com" "Subject" "Body" --attach file.pdf

# Reply/Forward
ruffly-google-mail messages reply msg-id-123 "Reply body"
ruffly-google-mail messages forward msg-id-123 "forward@example.com" --comment "FYI"

# Manage
ruffly-google-mail messages mark-read msg-id-123
ruffly-google-mail messages mark-unread msg-id-123
ruffly-google-mail messages star msg-id-123
ruffly-google-mail messages unstar msg-id-123
ruffly-google-mail messages archive msg-id-123
ruffly-google-mail messages trash msg-id-123
ruffly-google-mail messages untrash msg-id-123
ruffly-google-mail messages spam msg-id-123
ruffly-google-mail messages not-spam msg-id-123
ruffly-google-mail messages delete msg-id-123 --force

# Modify labels
ruffly-google-mail messages modify msg-id-123 --add-label Work
ruffly-google-mail messages modify msg-id-123 --remove-label INBOX
```

## Attachments

```bash
ruffly-google-mail attachments list msg-id-123
ruffly-google-mail attachments download msg-id-123 att-id-456 --output file.pdf
ruffly-google-mail attachments download-all msg-id-123 --output-dir ./downloads/
```

## Batch Operations

```bash
ruffly-google-mail batch trash --query "from:newsletter@example.com older_than:30d"
ruffly-google-mail batch trash --query "label:promotions" --dry-run
ruffly-google-mail batch delete --query "in:trash older_than:30d" --confirm
ruffly-google-mail batch modify --query "from:client@example.com" --add-label Work
ruffly-google-mail batch mark-read --query "from:notifications@github.com"
```

## Threads

```bash
ruffly-google-mail threads list
ruffly-google-mail threads list --query "subject:meeting" --label INBOX
ruffly-google-mail threads get thread-id-123
ruffly-google-mail threads trash thread-id-123
ruffly-google-mail threads untrash thread-id-123
ruffly-google-mail threads delete thread-id-123 --force
ruffly-google-mail threads modify thread-id-123 --add-label Work
```

## Labels

```bash
ruffly-google-mail labels list
ruffly-google-mail labels get Label_123
ruffly-google-mail labels create "New Label"
ruffly-google-mail labels create "Hidden" --list-visibility labelHide
ruffly-google-mail labels update Label_123 --name "Renamed"
ruffly-google-mail labels update Label_123 --bg-color "#4285f4" --text-color "#ffffff"
ruffly-google-mail labels delete Label_123 --force
```

## Drafts

```bash
ruffly-google-mail drafts list
ruffly-google-mail drafts get draft-id-123
ruffly-google-mail drafts create "to@example.com" "Subject" "Body"
ruffly-google-mail drafts update draft-id-123 --subject "Updated Subject"
ruffly-google-mail drafts send draft-id-123
ruffly-google-mail drafts delete draft-id-123
```

## Filters

```bash
ruffly-google-mail filters list
ruffly-google-mail filters get filter-id-123
ruffly-google-mail filters create --from "sender@example.com" --add-label Work
ruffly-google-mail filters create --to "team@example.com" --add-label Team --archive
ruffly-google-mail filters create --subject "Newsletter" --archive --add-label Newsletters
ruffly-google-mail filters create --has-attachment --add-label Attachments
ruffly-google-mail filters delete filter-id-123 --force
```

## Settings

```bash
# Vacation
ruffly-google-mail settings vacation
ruffly-google-mail settings vacation --enable --subject "OOO" --body "I'm away..."
ruffly-google-mail settings vacation --enable --subject "OOO" --body "<p>Away</p>" --html
ruffly-google-mail settings vacation --disable

# Signature
ruffly-google-mail settings signature
ruffly-google-mail settings signature --signature "Best,<br>John Doe"
ruffly-google-mail settings signature --signature ""

# Forwarding
ruffly-google-mail settings forwarding
ruffly-google-mail settings forwarding --list
ruffly-google-mail settings forwarding --add "forward-to@example.com"
```

## History

```bash
ruffly-google-mail history start-id
ruffly-google-mail history list 12345 --limit 100
ruffly-google-mail history list 12345 --types messageAdded,labelAdded
ruffly-google-mail history list 12345 --label INBOX
```

## Search & Shortcuts

```bash
ruffly-google-mail search "from:john@example.com"
ruffly-google-mail search "subject:meeting is:unread" --limit 20
ruffly-google-mail search "label:work" --type threads
ruffly-google-mail inbox --limit 20
ruffly-google-mail unread --limit 20
```

## Search Syntax

| Operator | Example |
|----------|---------|
| `from:` | `from:john@example.com` |
| `to:` | `to:me` |
| `subject:` | `subject:meeting` |
| `label:` | `label:work` |
| `is:` | `is:unread`, `is:starred` |
| `has:` | `has:attachment` |
| `after:` | `after:2025/01/01` |
| `before:` | `before:2025/01/31` |
| `newer_than:` | `newer_than:7d` |
| `older_than:` | `older_than:1m` |
| `in:` | `in:inbox`, `in:trash` |
| `filename:` | `filename:report.pdf` |

## System Labels

| Label ID | Description |
|----------|-------------|
| `INBOX` | Inbox |
| `SENT` | Sent |
| `DRAFT` | Drafts |
| `TRASH` | Trash |
| `SPAM` | Spam |
| `STARRED` | Starred |
| `UNREAD` | Unread |
| `IMPORTANT` | Important |
