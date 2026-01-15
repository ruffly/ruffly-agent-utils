---
name: use-hubspot
description: Manages HubSpot CRM records including contacts, companies, deals, tickets, and activities. Use when user needs to look up contacts, manage deals, analyze pipelines, search CRM data, or work with customer activities.
---

# HubSpot CRM

HubSpot CRM operations for contacts, companies, deals, tickets, and activities.

## When to use this skill

- Looking up or searching contacts, companies, deals, tickets
- Creating, updating, or deleting CRM records
- Managing associations between objects
- Analyzing deal pipelines, stages, and velocity
- Working with activities (notes, tasks, calls, emails, meetings)
- Batch operations on multiple records
- Exporting/importing CRM data to/from CSV
- Merging duplicate records

## Org Knowledge

Check [references/org-knowledge.md](references/org-knowledge.md) for institutional knowledge about how we use HubSpot. This includes:

- Pipeline structure and deal stages
- Deal naming conventions (Dealership - Department)
- Team organization and key users
- Cross-references to Chargebee, Notion, Looker

Apply this knowledge when working with CRM data. If the knowledge seems stale or you notice patterns that should be documented, offer to update it.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[hubspot]"
ruffly-hubspot --help
```

## Authentication

### Option 1: OAuth Login (Recommended)

```bash
# Login via browser (opens HubSpot for authorization)
ruffly-hubspot auth login

# Check auth status
ruffly-hubspot auth status

# Test connection
ruffly-hubspot test

# Logout when done
ruffly-hubspot auth logout
```

OAuth tokens refresh automatically. This is the easiest way to authenticate.

### Option 2: Private App Token

```bash
# Store token manually
ruffly-credentials set HUBSPOT_API_KEY "pat-na1-xxxxxxxx"

# Test connection
ruffly-hubspot test
ruffly-hubspot whoami
```

Get a token from HubSpot: **Settings > Integrations > Private Apps**.

Required scopes: `crm.objects.contacts.read`, `crm.objects.companies.read`, `crm.objects.deals.read`, `crm.objects.tickets.read` (add `.write` versions for mutations).

## Quick Reference

### CRM Objects (Contacts, Companies, Deals, Tickets)

All CRM objects support: `list`, `get`, `search`, `create`, `update`, `delete`.

```bash
# Contacts
ruffly-hubspot contacts list --email "john@" --limit 50
ruffly-hubspot contacts get 12345 --properties "email,phone,company"
ruffly-hubspot contacts search "john@example.com"
ruffly-hubspot contacts create --email "a@b.com" --firstname "John"
ruffly-hubspot contacts update 12345 --props "phone=555-9999"
ruffly-hubspot contacts delete 12345 --confirm
ruffly-hubspot contacts engagements 12345

# Companies
ruffly-hubspot companies list --domain "acme.com"
ruffly-hubspot companies create --name "Acme" --domain "acme.com"

# Deals
ruffly-hubspot deals list --stage "closedwon"
ruffly-hubspot deals pipelines
ruffly-hubspot deals summary --pipeline "sales"
ruffly-hubspot deals velocity --days 90

# Tickets
ruffly-hubspot tickets list --status "open" --priority "HIGH"
ruffly-hubspot tickets create --subject "Issue" --priority "HIGH"
```

### Activities

Notes, tasks, calls, emails, meetings all support: `list`, `get`, `search`, `create`, `update`, `delete`.

```bash
ruffly-hubspot notes create --body "Meeting notes"
ruffly-hubspot tasks create --subject "Follow up" --priority "HIGH"
ruffly-hubspot calls create --title "Sales Call" --duration "1800000"
ruffly-hubspot timeline get contacts 12345  # All activities for object
```

### Associations

```bash
ruffly-hubspot associations list contacts 12345 companies
ruffly-hubspot associations create contacts 12345 companies 67890
ruffly-hubspot associations types contacts companies
```

### Lookups

```bash
ruffly-hubspot lookup email "john@example.com"
ruffly-hubspot lookup domain "acme.com"
```

### Import/Export

```bash
ruffly-hubspot export csv contacts contacts.csv --properties "email,phone"
ruffly-hubspot import csv contacts contacts.csv --dry-run
ruffly-hubspot import csv contacts contacts.csv --update-existing
```

### Batch & Merge

```bash
ruffly-hubspot batch read contacts 123,456,789
ruffly-hubspot batch archive contacts 123,456 --confirm
ruffly-hubspot merge contacts 12345 67890  # primary, secondary
ruffly-hubspot recent contacts --days 7
```

For complete command reference, see [references/command-reference.md](references/command-reference.md).

## Output Format

All commands output JSON:

```json
// ruffly-hubspot contacts get 12345
{
  "id": "12345",
  "properties": {
    "firstname": "John",
    "email": "john@example.com",
    "lifecyclestage": "customer"
  }
}

// ruffly-hubspot deals summary
{
  "total_deals": 47,
  "total_amount": 1250000,
  "by_stage": [
    {"stage": "closedwon", "count": 15, "total_amount": 450000}
  ]
}

// ruffly-hubspot deals velocity
{
  "period_days": 90,
  "win_rate": 70.6,
  "avg_deal_size": 45000,
  "by_stage": [{"stage": "closedwon", "count": 12, "avg_days": 28.5}]
}

// ruffly-hubspot timeline get contacts 12345
{
  "object_type": "contacts",
  "object_id": "12345",
  "activities": [
    {"type": "note", "timestamp": "2024-06-20T10:30:00Z"},
    {"type": "call", "timestamp": "2024-06-19T14:00:00Z"}
  ]
}
```

## Safety for Destructive Operations

```bash
ruffly-hubspot contacts delete 12345 --dry-run   # Preview
ruffly-hubspot contacts delete 12345 --confirm   # Execute
ruffly-hubspot batch archive contacts 1,2,3,4,5,6 --confirm  # >5 items
```

| Flag | Purpose |
|------|---------|
| `--dry-run` | Preview without making changes |
| `--confirm` | Required for bulk (>5 deletes) |
| `--force` | Override protected resource checks |

See [Safety Rules](../_shared/safety-rules.md) for guidelines.

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found" | `pip install "git+...#egg=ruffly-utils[hubspot]"` |
| "No HubSpot API token" | `ruffly-hubspot auth login` (OAuth) or `ruffly-credentials set HUBSPOT_API_KEY <token>` |
| "OAuth client credentials not configured" | Admin must store HUBSPOT_OAUTH_CLIENT_ID and HUBSPOT_OAUTH_CLIENT_SECRET in 1Password |
| "Permission denied" | Check OAuth scopes or private app configuration |
| "Rate limit exceeded" | Wait and retry |

## Integration with ruffly-credentials

OAuth tokens are stored automatically in keychain after `ruffly-hubspot auth login`.

For Private App tokens:

```bash
ruffly-credentials set HUBSPOT_API_KEY "pat-na1-xxxxx"
ruffly-credentials which HUBSPOT_API_KEY
```

See [Handling Tool Authentication](../handling-tool-auth/SKILL.md) for details.

## Caching

Reference data (pipelines, owners) is cached locally for faster lookups.

```bash
# Check cache status
ruffly-hubspot cache status

# Clear cache if data seems stale
ruffly-hubspot cache clear

# Force fresh data on specific commands
ruffly-hubspot deals pipelines --no-cache
ruffly-hubspot owners list --no-cache
```
