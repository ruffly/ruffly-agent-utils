# ruffly-zendesk

Zendesk CLI for tickets, Help Center, users, organizations, and analytics.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

Store your Zendesk credentials:

```bash
ruffly-credentials set "ZENDESK_SUBDOMAIN" "yourcompany" --store 1password
ruffly-credentials set "ZENDESK_EMAIL" "user@example.com" --store 1password
ruffly-credentials set "ZENDESK_API_TOKEN" "xxxxx" --store 1password
```

Get an API token from: Zendesk Admin > Apps and integrations > APIs > Zendesk API

## Auth Type

This utility uses **team** auth type (shared support platform credentials via 1Password).

## Commands

### Connection Test

```bash
ruffly-zendesk test
```

### Tickets

```bash
# List tickets
ruffly-zendesk tickets list
ruffly-zendesk tickets list --status open
ruffly-zendesk tickets list --assignee 12345

# Get ticket
ruffly-zendesk tickets get 12345

# Search tickets
ruffly-zendesk tickets search "status:open priority:high"

# Create ticket
ruffly-zendesk tickets create --subject "Issue" -d "Description..."
ruffly-zendesk tickets create --subject "Bug" -d "Details" --priority high

# Update ticket
ruffly-zendesk tickets update 12345 --status pending --comment "Working on it"

# Get comments
ruffly-zendesk tickets comments 12345

# Add comment
ruffly-zendesk tickets add-comment 12345 "Reply message"
ruffly-zendesk tickets add-comment 12345 "Internal note" --internal

# Close ticket
ruffly-zendesk tickets close 12345

# Assign ticket
ruffly-zendesk tickets assign 12345 --user 67890
```

### Help Center Articles

```bash
# List articles
ruffly-zendesk articles list
ruffly-zendesk articles list --section "FAQ"

# Search articles
ruffly-zendesk articles search "how to"

# Get article
ruffly-zendesk articles get 123456789

# Create article
ruffly-zendesk articles create --title "Title" --body-file article.md --section "FAQ"

# Update article
ruffly-zendesk articles update 123456789 --title "New Title"
ruffly-zendesk articles update 123456789 --body-file updated.md

# Export to markdown
ruffly-zendesk articles export 123456789

# Publish/unpublish
ruffly-zendesk articles publish 123456789
ruffly-zendesk articles unpublish 123456789

# Move to section
ruffly-zendesk articles move 123456789 98765

# Delete article
ruffly-zendesk articles delete 123456789 --confirm
```

### Categories & Sections

```bash
# Categories
ruffly-zendesk categories list
ruffly-zendesk categories create "FAQ"
ruffly-zendesk categories update 12345 --name "New Name"

# Sections
ruffly-zendesk sections list
ruffly-zendesk sections create "Billing" --category "FAQ"

# Sync structure to file
ruffly-zendesk structure sync
```

### Users

```bash
# List users
ruffly-zendesk users list
ruffly-zendesk users list --role agent

# Get user
ruffly-zendesk users get 12345

# Search users
ruffly-zendesk users search "john@example.com"

# Current user
ruffly-zendesk users me
```

### Organizations

```bash
# List organizations
ruffly-zendesk orgs list

# Get organization
ruffly-zendesk orgs get 12345

# Search organizations
ruffly-zendesk orgs search --name "Acme"

# Create organization
ruffly-zendesk orgs create "Acme Corp" --domains "acme.com"

# Update organization
ruffly-zendesk orgs update 12345 --name "New Name"

# Delete organization
ruffly-zendesk orgs delete 12345 --force --confirm

# List org users/tickets
ruffly-zendesk orgs users 12345
ruffly-zendesk orgs tickets 12345
```

### Analytics

```bash
# Ticket statistics
ruffly-zendesk analytics stats

# Agent performance
ruffly-zendesk analytics agents --days 30

# Recent activity
ruffly-zendesk analytics recent --days 7
```

### Satisfaction (CSAT)

```bash
# List ratings
ruffly-zendesk satisfaction list
ruffly-zendesk satisfaction list --score good

# Get rating
ruffly-zendesk satisfaction get 12345

# Get ticket's rating
ruffly-zendesk satisfaction ticket 12345

# List rating reasons
ruffly-zendesk satisfaction reasons
```

### Tags

```bash
# List all tags
ruffly-zendesk tags list

# Get ticket tags
ruffly-zendesk tags ticket 12345

# Set tags (replace all)
ruffly-zendesk tags set 12345 "bug,urgent"

# Add tags
ruffly-zendesk tags add 12345 "escalated"

# Remove tags
ruffly-zendesk tags remove 12345 "resolved"

# Autocomplete
ruffly-zendesk tags autocomplete "bill"
```

### Ticket Fields & Forms

```bash
# Fields
ruffly-zendesk fields list
ruffly-zendesk fields get 12345
ruffly-zendesk fields create --title "Type" --type tagger --options "bug,feature"
ruffly-zendesk fields delete 12345 --force --confirm

# Forms
ruffly-zendesk forms list
ruffly-zendesk forms get 12345
ruffly-zendesk forms create --name "Bug Report" --fields "111,222"
ruffly-zendesk forms delete 12345 --force --confirm
```

### Bulk Operations

```bash
# Bulk update
ruffly-zendesk bulk update "1,2,3" --status pending
ruffly-zendesk bulk update "1,2,3" --add-tags "urgent"

# Bulk delete
ruffly-zendesk bulk delete "1,2,3" --force --confirm

# Check job status
ruffly-zendesk bulk job-status "job-id"
```

### Admin

```bash
# Groups
ruffly-zendesk admin groups list
ruffly-zendesk admin groups create "Support Team"

# Views
ruffly-zendesk admin views list
ruffly-zendesk admin views tickets 12345

# Macros
ruffly-zendesk admin macros list
ruffly-zendesk admin macros apply 11111 22222  # Apply macro to ticket

# Triggers
ruffly-zendesk admin triggers list
ruffly-zendesk admin triggers enable 12345

# Automations
ruffly-zendesk admin automations list

# SLA Policies
ruffly-zendesk admin sla list
ruffly-zendesk admin sla get 12345
ruffly-zendesk admin sla delete 12345 --force --confirm
ruffly-zendesk admin sla reorder "1,2,3"
```

### Audit

```bash
# View audit log
ruffly-zendesk audit list --days 7
ruffly-zendesk audit stats
```

## Output Format

All commands output JSON:

```json
{
  "id": 12345,
  "subject": "Ticket subject",
  "status": "open",
  "priority": "high",
  "requester_id": 67890
}
```
