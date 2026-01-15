# Zendesk Command Reference

Complete command reference for ruffly-zendesk. See [SKILL.md](../SKILL.md) for overview.

## Articles

```bash
# List
ruffly-zendesk articles list
ruffly-zendesk articles list --section 12345 --page 1 --limit 30
ruffly-zendesk articles list --sort created_at --order desc

# Search
ruffly-zendesk articles search "how to"
ruffly-zendesk articles search "billing" --limit 20
ruffly-zendesk articles find-similar --title "Getting Started Guide"

# Get/Create/Update/Delete
ruffly-zendesk articles get 123456789
ruffly-zendesk articles create --title "How to Reset Password" --body-file article.md --section "FAQ"
ruffly-zendesk articles create --title "Draft" --body-file draft.md --section "FAQ" --draft
ruffly-zendesk articles update 123456789 --title "Updated Title"
ruffly-zendesk articles update 123456789 --body-file updated.md
ruffly-zendesk articles delete 123456789 --force

# Validate/Export/Publish
ruffly-zendesk articles validate --title "Article" --body-file content.md
ruffly-zendesk articles export 123456789 --output-file article.md
ruffly-zendesk articles publish 123456789
ruffly-zendesk articles unpublish 123456789
ruffly-zendesk articles move 123456789 98765
ruffly-zendesk articles labels 123456789 --set "faq,billing"
```

## Categories & Sections

```bash
# Categories
ruffly-zendesk categories list
ruffly-zendesk categories get 12345
ruffly-zendesk categories create "FAQ" --description "FAQs"
ruffly-zendesk categories update 12345 --name "New Name"
ruffly-zendesk categories delete 12345 --force

# Sections
ruffly-zendesk sections list
ruffly-zendesk sections list --category "Getting Started"
ruffly-zendesk sections create "Billing FAQ" --category "FAQ"
ruffly-zendesk sections update 12345 --name "New Name"
ruffly-zendesk sections delete 12345 --force

# Structure
ruffly-zendesk structure sync --output-file structure.json
```

## Tickets

```bash
# List/Get
ruffly-zendesk tickets list
ruffly-zendesk tickets list --status open --assignee 12345
ruffly-zendesk tickets get 12345

# Create
ruffly-zendesk tickets create --subject "Issue" --description "Details..."
ruffly-zendesk tickets create --subject "Bug" -d "Steps..." --requester-email john@example.com --priority high

# Update/Close
ruffly-zendesk tickets update 12345 --status pending
ruffly-zendesk tickets update 12345 --priority urgent --comment "Escalating"
ruffly-zendesk tickets update 12345 --tags "vip,escalated" --internal
ruffly-zendesk tickets close 12345 --comment "Resolved"

# Search
ruffly-zendesk tickets search "status:open priority:high"
ruffly-zendesk tickets search "requester:john@example.com"
ruffly-zendesk tickets search "created>2024-01-01 tags:urgent"

# Comments
ruffly-zendesk tickets comments 12345
ruffly-zendesk tickets add-comment 12345 "Thanks for your patience"
ruffly-zendesk tickets add-comment 12345 "Internal note" --internal

# Assign/Delete
ruffly-zendesk tickets assign 12345 --user 67890
ruffly-zendesk tickets delete 12345 --force
```

## Users

```bash
ruffly-zendesk users list
ruffly-zendesk users list --role agent
ruffly-zendesk users get 12345
ruffly-zendesk users search "john@example.com"
ruffly-zendesk users me
```

## Organizations

```bash
ruffly-zendesk orgs list
ruffly-zendesk orgs get 12345
ruffly-zendesk orgs search --name "Acme"
ruffly-zendesk orgs create "Acme Corp" --domains "acme.com"
ruffly-zendesk orgs update 12345 --name "New Name"
ruffly-zendesk orgs delete 12345 --force
ruffly-zendesk orgs users 12345
ruffly-zendesk orgs tickets 12345
```

## Analytics

```bash
ruffly-zendesk analytics stats
ruffly-zendesk analytics agents --agent-id 12345 --days 30
ruffly-zendesk analytics recent --days 7 --limit 100
```

## Satisfaction Ratings (CSAT)

```bash
ruffly-zendesk satisfaction list
ruffly-zendesk satisfaction list --score good
ruffly-zendesk satisfaction get 12345
ruffly-zendesk satisfaction ticket 12345
ruffly-zendesk satisfaction reasons
```

## Tags

```bash
ruffly-zendesk tags list
ruffly-zendesk tags ticket 12345
ruffly-zendesk tags set 12345 "billing,urgent"
ruffly-zendesk tags add 12345 "escalated"
ruffly-zendesk tags remove 12345 "resolved"
ruffly-zendesk tags autocomplete "bill"
```

## Ticket Fields & Forms

```bash
# Fields
ruffly-zendesk fields list
ruffly-zendesk fields get 12345
ruffly-zendesk fields create --title "Category" --type tagger --options "bug,feature"
ruffly-zendesk fields update 12345 --title "New Title"
ruffly-zendesk fields delete 12345 --force
ruffly-zendesk fields options 12345

# Forms
ruffly-zendesk forms list
ruffly-zendesk forms get 12345
ruffly-zendesk forms create --name "Bug Report" --fields "111,222,333"
ruffly-zendesk forms update 12345 --name "New Name"
ruffly-zendesk forms delete 12345 --force
```

## Ticket Metrics

```bash
ruffly-zendesk metrics get 12345
ruffly-zendesk metrics list
ruffly-zendesk metrics by-id 67890
```

## Attachments

```bash
ruffly-zendesk attachments upload report.pdf
ruffly-zendesk attachments get 12345
ruffly-zendesk attachments download 12345 ./file.pdf
ruffly-zendesk attachments delete 12345 --force
ruffly-zendesk attachments add-to-ticket 12345 screenshot.png --comment "Attached"
```

## Bulk Operations

```bash
ruffly-zendesk bulk update "123,456,789" --status pending
ruffly-zendesk bulk update "123,456,789" --add-tags "escalated"
ruffly-zendesk bulk delete "123,456,789" --force
ruffly-zendesk bulk job-status "abc123-job-id"
```

## Admin

```bash
# Groups
ruffly-zendesk admin groups list
ruffly-zendesk admin groups get 12345
ruffly-zendesk admin groups create "Support Team"
ruffly-zendesk admin groups delete 12345 --force
ruffly-zendesk admin groups members 12345

# Views
ruffly-zendesk admin views list
ruffly-zendesk admin views get 12345
ruffly-zendesk admin views tickets 12345
ruffly-zendesk admin views count 12345

# Macros
ruffly-zendesk admin macros list
ruffly-zendesk admin macros get 12345
ruffly-zendesk admin macros apply 11111 12345

# Triggers
ruffly-zendesk admin triggers list
ruffly-zendesk admin triggers get 12345
ruffly-zendesk admin triggers enable 12345
ruffly-zendesk admin triggers disable 12345

# Automations
ruffly-zendesk admin automations list
ruffly-zendesk admin automations get 12345

# SLA
ruffly-zendesk admin sla list
ruffly-zendesk admin sla get 12345
ruffly-zendesk admin sla delete 12345 --force
ruffly-zendesk admin sla reorder "1,2,3,4"
```

## Search Syntax

| Modifier | Example | Description |
|----------|---------|-------------|
| `status:` | `status:open` | Filter by status |
| `priority:` | `priority:high` | Filter by priority |
| `type:` | `type:problem` | Filter by type |
| `requester:` | `requester:email@...` | Filter by requester |
| `assignee:` | `assignee:john` | Filter by assignee |
| `group:` | `group:Support` | Filter by group |
| `tags:` | `tags:urgent` | Filter by tag |
| `created>` | `created>2024-01-01` | Created after date |
| `updated<` | `updated<2024-12-01` | Updated before date |
