---
name: use-zendesk
description: Manages Zendesk support operations including tickets, Help Center articles, users, organizations, and analytics. Use when user needs to manage tickets, update Help Center content, view CSAT scores, or work with support data.
---

# Zendesk

Comprehensive Zendesk CLI for Help Center content, support tickets, users, organizations, analytics, and administration.

## When to use this skill

- Managing Help Center articles, categories, and sections
- Working with support tickets (create, update, search, close, assign)
- Managing organizations and users
- Viewing analytics and CSAT scores
- Bulk ticket operations
- Administering groups, views, macros, triggers, automations, SLA

## Org Knowledge

Check [references/org-knowledge.md](references/org-knowledge.md) for institutional knowledge about how we use Zendesk. This includes:

- Organization structure and statuses (dealerships/rooftops)
- Ticket categories and custom statuses
- Common tags and their meanings
- Cross-references to Linear and Ruffly systems

Apply this knowledge when executing queries. If the knowledge seems stale or you notice patterns that should be documented, offer to update it.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[zendesk]"
ruffly-zendesk --help
```

## Authentication

### Option 1: OAuth Login (Recommended for Teams)

Each user logs in with their own Zendesk account. Requires one-time admin setup.

**User login:**

```bash
ruffly-zendesk auth login    # Opens browser for Zendesk sign-in
ruffly-zendesk auth status   # Check who you're logged in as
ruffly-zendesk auth logout   # Log out
```

**Admin setup (one-time):**

1. Go to **Zendesk Admin Center** → **Apps and integrations** → **APIs** → **Zendesk API** → **OAuth Clients**
2. Click **Add OAuth client**
3. Set:
   - **Client name**: `ruffly-cli`
   - **Redirect URL**: `http://localhost:8080/callback`
4. Copy the **Client ID** and **Secret**
5. Store in 1Password for team access:

```bash
ruffly-op create "ZENDESK_OAUTH_CLIENT_ID" -f password=<client_id>
ruffly-op create "ZENDESK_OAUTH_CLIENT_SECRET" -f password=<secret>
```

### Option 2: API Token (Admin/Service Account)

For automated scripts or when OAuth isn't available.

```bash
# Admin creates token in Zendesk Admin > APIs > Zendesk API > Add API token
ruffly-zendesk auth setup <api-token>
```

**Note:** API tokens inherit the creator's permissions. For limited access, create a service account user with agent-level permissions and generate the token from that account.

### Config File

Defaults are stored in `src/ruffly_utils/zendesk/config.yml`:

```yaml
subdomain: yourcompany
locale: en-us
```

Override subdomain if needed: `ruffly-credentials set ZENDESK_SUBDOMAIN other-subdomain`

## Quick Reference

### Articles

```bash
ruffly-zendesk articles list --section 12345
ruffly-zendesk articles search "how to"
ruffly-zendesk articles get 123456789
ruffly-zendesk articles create --title "Title" --body-file article.md --section "FAQ"
ruffly-zendesk articles update 123456789 --body-file updated.md
ruffly-zendesk articles publish 123456789
ruffly-zendesk articles export 123456789 --output-file article.md
```

### Tickets

```bash
ruffly-zendesk tickets list --status open
ruffly-zendesk tickets search "status:open priority:high"
ruffly-zendesk tickets get 12345
ruffly-zendesk tickets create --subject "Issue" --description "Details..."
ruffly-zendesk tickets update 12345 --status pending --comment "Note"
ruffly-zendesk tickets close 12345 --comment "Resolved"
ruffly-zendesk tickets assign 12345 --user 67890
```

### Users & Organizations

```bash
ruffly-zendesk users list --role agent
ruffly-zendesk users search "john@example.com"
ruffly-zendesk orgs list
ruffly-zendesk orgs search --name "Acme"
ruffly-zendesk orgs create "Acme Corp" --domains "acme.com"
```

### Analytics & CSAT

```bash
ruffly-zendesk analytics stats
ruffly-zendesk analytics agents --days 30
ruffly-zendesk satisfaction list --score good
ruffly-zendesk satisfaction ticket 12345
```

### Tags & Bulk Operations

```bash
ruffly-zendesk tags set 12345 "billing,urgent"
ruffly-zendesk bulk update "123,456,789" --status pending --add-tags "escalated"
ruffly-zendesk bulk delete "123,456,789" --force
```

### Admin

```bash
ruffly-zendesk admin groups list
ruffly-zendesk admin views tickets 12345
ruffly-zendesk admin macros apply 11111 12345
ruffly-zendesk admin triggers enable 12345
ruffly-zendesk admin sla list
```

For complete command reference, see [references/command-reference.md](references/command-reference.md).

## Output Format

All commands output JSON:

```json
// ruffly-zendesk tickets list --status open
{
  "tickets": [
    {
      "id": 12345,
      "subject": "Issue with billing",
      "status": "open",
      "priority": "high"
    }
  ],
  "count": 1
}

// ruffly-zendesk analytics stats
{
  "by_status": {"new": 5, "open": 12, "pending": 8},
  "by_priority": {"low": 3, "normal": 15, "high": 7},
  "total": 27
}
```

## Ticket Statuses & Priorities

| Status | Description |
|--------|-------------|
| `new` | Newly created |
| `open` | Being worked on |
| `pending` | Awaiting response |
| `hold` | On hold |
| `solved` | Resolved |
| `closed` | Closed |

| Priority | Description |
|----------|-------------|
| `low` | Non-urgent |
| `normal` | Standard |
| `high` | Important |
| `urgent` | Critical |

## Safety for Destructive Operations

```bash
ruffly-zendesk tickets delete 12345 --dry-run    # Preview
ruffly-zendesk tickets delete 12345 --force      # Execute
ruffly-zendesk bulk delete "1,2,3" --confirm     # Bulk requires confirm
```

See [Safety Rules](../_shared/safety-rules.md) for guidelines.

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found" | `pip install "git+...#egg=ruffly-utils[zendesk]"` |
| "credentials not found" | `ruffly-credentials set ZENDESK_SUBDOMAIN ...` |
| "Permission denied" | Check API token permissions |

## Integration with ruffly-credentials

```bash
ruffly-credentials which ZENDESK_SUBDOMAIN
ruffly-credentials which ZENDESK_OAUTH_TOKEN
```

See [Handling Tool Authentication](../handling-tool-auth/SKILL.md) for details.

## Caching

Reference data (categories, sections, groups) is cached locally for faster lookups.

```bash
# Check cache status
ruffly-zendesk cache status

# Clear cache if data seems stale
ruffly-zendesk cache clear

# Force fresh data on specific commands
ruffly-zendesk categories list --no-cache
ruffly-zendesk sections list --no-cache
```
