# ruffly-google-mail

Gmail CLI for email operations with JSON output.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

Complete OAuth flow to authenticate:

```bash
ruffly-google-mail auth login
```

This stores tokens in your keychain.

## Auth Type

This utility uses **user** auth type (personal Google account stored in keychain).

## Commands

### Authentication

```bash
# Login (OAuth flow)
ruffly-google-mail auth login

# Check status
ruffly-google-mail auth status
```

### Messages

```bash
# List messages
ruffly-google-mail messages list
ruffly-google-mail messages list --max 50
ruffly-google-mail messages list --query "from:john@example.com"
ruffly-google-mail messages list --query "is:unread"
ruffly-google-mail messages list --label INBOX

# Get message
ruffly-google-mail messages get MESSAGE_ID
ruffly-google-mail messages get MESSAGE_ID --format full

# Send message
ruffly-google-mail messages send --to "user@example.com" --subject "Hello" --body "Message"
ruffly-google-mail messages send --to "user@example.com" --subject "Report" --body-file email.txt

# Send with attachments
ruffly-google-mail messages send --to "user@example.com" --subject "Files" \
    --body "See attached" --attach report.pdf --attach data.csv

# Send HTML email
ruffly-google-mail messages send --to "user@example.com" --subject "Newsletter" \
    --html-file newsletter.html

# Reply to message
ruffly-google-mail messages reply MESSAGE_ID --body "Thanks!"

# Forward message
ruffly-google-mail messages forward MESSAGE_ID --to "other@example.com"

# Trash message
ruffly-google-mail messages trash MESSAGE_ID --confirm

# Delete permanently
ruffly-google-mail messages delete MESSAGE_ID --force --confirm

# Archive message
ruffly-google-mail messages archive MESSAGE_ID
```

### Threads

```bash
# List threads
ruffly-google-mail threads list
ruffly-google-mail threads list --query "subject:project"

# Get thread (all messages)
ruffly-google-mail threads get THREAD_ID

# Trash thread
ruffly-google-mail threads trash THREAD_ID --confirm

# Delete thread permanently
ruffly-google-mail threads delete THREAD_ID --force --confirm
```

### Labels

```bash
# List labels
ruffly-google-mail labels list

# Get label
ruffly-google-mail labels get LABEL_ID

# Create label
ruffly-google-mail labels create "Work/Projects"

# Update label
ruffly-google-mail labels update LABEL_ID --name "New Name"

# Delete label
ruffly-google-mail labels delete LABEL_ID --force --confirm

# Add label to message
ruffly-google-mail messages modify MESSAGE_ID --add-labels "Projects"

# Remove label from message
ruffly-google-mail messages modify MESSAGE_ID --remove-labels "INBOX"
```

### Drafts

```bash
# List drafts
ruffly-google-mail drafts list

# Get draft
ruffly-google-mail drafts get DRAFT_ID

# Create draft
ruffly-google-mail drafts create --to "user@example.com" --subject "Draft" --body "..."

# Update draft
ruffly-google-mail drafts update DRAFT_ID --body "Updated content"

# Send draft
ruffly-google-mail drafts send DRAFT_ID

# Delete draft
ruffly-google-mail drafts delete DRAFT_ID --confirm
```

### Search

```bash
# Search messages
ruffly-google-mail search "quarterly report"
ruffly-google-mail search "from:boss@example.com is:unread"
ruffly-google-mail search "has:attachment filename:pdf"
ruffly-google-mail search "after:2024/01/01 before:2024/02/01"
```

### Batch Operations

```bash
# Batch trash
ruffly-google-mail batch trash "msg1,msg2,msg3" --force --confirm

# Batch delete
ruffly-google-mail batch delete "msg1,msg2,msg3" --force --confirm

# Batch modify labels
ruffly-google-mail batch modify "msg1,msg2" --add-labels "Archive"
```

### Filters

```bash
# List filters
ruffly-google-mail filters list

# Get filter
ruffly-google-mail filters get FILTER_ID

# Create filter
ruffly-google-mail filters create --from "newsletter@example.com" --add-label "Newsletters"
ruffly-google-mail filters create --subject "Invoice" --add-label "Finance" --archive

# Delete filter
ruffly-google-mail filters delete FILTER_ID --force --confirm
```

### Settings

```bash
# Get vacation responder
ruffly-google-mail settings vacation get

# Set vacation responder
ruffly-google-mail settings vacation set --subject "Out of Office" \
    --body "I'm away until Jan 20"

# Turn off vacation responder
ruffly-google-mail settings vacation off

# Get signature
ruffly-google-mail settings signature get

# Set signature
ruffly-google-mail settings signature set --text "Best regards,\nJohn"
```

### Audit

```bash
# View audit log
ruffly-google-mail audit list --days 7
ruffly-google-mail audit stats
```

## Output Format

All commands output JSON:

```json
{
  "id": "msg123",
  "threadId": "thread456",
  "snippet": "Hello, I wanted to follow up...",
  "payload": {
    "headers": [
      {"name": "From", "value": "john@example.com"},
      {"name": "Subject", "value": "Follow up"}
    ]
  }
}
```
