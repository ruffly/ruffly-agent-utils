---
name: use-amplitude
description: Manages Amplitude product analytics including events, charts, cohorts, user profiles, and taxonomy. Use when user needs to analyze product usage, query user behavior, or work with analytics data.
---

# Amplitude Product Analytics

Amplitude product analytics operations for charts, events, cohorts, users, funnels, retention, and taxonomy.

## When to use this skill

- Analyzing product usage and user behavior
- Querying event data and user journeys
- Managing cohorts and segments
- Working with funnels and retention analysis
- Exploring event and user property taxonomy
- Creating and viewing charts

## Org Knowledge

Check [references/org-knowledge.md](references/org-knowledge.md) for institutional knowledge about how we use Amplitude. This includes:

- Project/app configuration
- Key events and properties we track
- Cohort definitions
- Cross-references to other tools

Apply this knowledge when executing queries. If the knowledge seems stale or you notice patterns that should be documented, offer to update it.

## Quick Reference

| Operation | Command |
|-----------|---------|
| Test connection | `ruffly-amplitude test` |
| List projects | `ruffly-amplitude projects list` |
| Switch project | `ruffly-amplitude projects use backend` |
| List charts | `ruffly-amplitude charts query CHART_ID` |
| List cohorts | `ruffly-amplitude cohorts list` |
| List events | `ruffly-amplitude taxonomy events` |
| Search users | `ruffly-amplitude users get USER_ID` |
| Revenue LTV | `ruffly-amplitude revenue ltv` |
| User composition | `ruffly-amplitude composition query --property country` |
| Active users | `ruffly-amplitude active users` |
| Check auth | `ruffly-amplitude auth status` |

## Installation

```bash
# Install ruffly-amplitude
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[amplitude]"

# Verify installation
ruffly-amplitude --help
```

## Authentication

Store your Amplitude API credentials using ruffly-credentials:

```bash
# Set up API key (stored in keychain by default)
ruffly-credentials set AMPLITUDE_API_KEY "xxxxxxxxxx"

# Set up Secret key
ruffly-credentials set AMPLITUDE_SECRET_KEY "xxxxxxxxxx"

# Test connection
ruffly-amplitude test

# Check auth status
ruffly-amplitude auth status
```

### Getting Amplitude API Keys

your organization has **multiple Amplitude projects**. Before setting up credentials, determine which project you need:

1. Go to [Amplitude](https://analytics.amplitude.com)
2. Select your organization from the org switcher (top-left)
3. Navigate to **Settings > Projects**
4. Select the appropriate project
5. Copy the **API Key** and **Secret Key**

**Important:** Each project has its own API Key and Secret Key. Make sure you're using credentials for the correct project.

## Commands

### Projects (Switching Between Backend/Frontend)

your organization has two main Amplitude projects stored in 1Password:

- **numbox-clients (frontend)** - Client/mobile/web analytics (default, most common)
- **numbox (backend)** - Server-side events

```bash
# List available projects
ruffly-amplitude projects list

# Switch to a project (partial matching works)
ruffly-amplitude projects use frontend    # or "client"
ruffly-amplitude projects use backend

# Check current connection
ruffly-amplitude auth status
```

**Project Selection Guidelines for Agents:**

- Use **frontend/client** for: user behavior, sessions, page views, button clicks, UI events
- Use **backend** for: server events, API calls, bot completions, background jobs

### Charts

```bash
# List charts
ruffly-amplitude charts list
ruffly-amplitude charts list --limit 50

# Get chart details
ruffly-amplitude charts get CHART_ID

# Get chart data/results
ruffly-amplitude charts data CHART_ID
ruffly-amplitude charts data CHART_ID --start 2024-01-01 --end 2024-01-31
```

### Segments

```bash
# List segments
ruffly-amplitude segments list
ruffly-amplitude segments list --limit 50

# Get segment details
ruffly-amplitude segments get SEGMENT_ID
```

### Funnels

```bash
# Get funnel data
ruffly-amplitude funnels get FUNNEL_ID
ruffly-amplitude funnels get FUNNEL_ID --start 2024-01-01 --end 2024-01-31

# List funnels (via charts)
ruffly-amplitude charts list --type funnel
```

### Retention

```bash
# Get retention data
ruffly-amplitude retention get RETENTION_ID
ruffly-amplitude retention get RETENTION_ID --start 2024-01-01 --end 2024-01-31
```

### Users

```bash
# Search for a user
ruffly-amplitude users search USER_ID

# Get user activity
ruffly-amplitude users activity USER_ID
ruffly-amplitude users activity USER_ID --limit 100

# Get user properties
ruffly-amplitude users properties USER_ID
```

### Events

```bash
# Query events
ruffly-amplitude events query --event "button_clicked"
ruffly-amplitude events query --event "purchase" --start 2024-01-01 --end 2024-01-31
ruffly-amplitude events query --event "signup" --group-by country

# Get event segmentation
ruffly-amplitude events segmentation --event "page_view" --segment "platform"
```

### Cohorts

```bash
# List cohorts
ruffly-amplitude cohorts list
ruffly-amplitude cohorts list --limit 50

# Get cohort details
ruffly-amplitude cohorts get COHORT_ID

# Get cohort members
ruffly-amplitude cohorts members COHORT_ID
ruffly-amplitude cohorts members COHORT_ID --limit 100

# Download cohort
ruffly-amplitude cohorts download COHORT_ID --output cohort.csv
```

### Taxonomy (Event/User Properties)

```bash
# List event types
ruffly-amplitude taxonomy events
ruffly-amplitude taxonomy events --limit 100

# List event properties
ruffly-amplitude taxonomy event-properties
ruffly-amplitude taxonomy event-properties --event "purchase"

# List user properties
ruffly-amplitude taxonomy user-properties
ruffly-amplitude taxonomy user-properties --limit 100
```

### Revenue LTV

```bash
# Query revenue LTV for new users
ruffly-amplitude revenue ltv --days 30

# With weekly aggregation
ruffly-amplitude revenue ltv --days 90 --interval 7
```

### User Composition

```bash
# Analyze users by property
ruffly-amplitude composition query --property country
ruffly-amplitude composition query --property platform --days 30

# With custom property
ruffly-amplitude composition query --property "gp:plan_type"
```

### Active Users

```bash
# Query active and new user counts
ruffly-amplitude active users --days 30

# With daily aggregation
ruffly-amplitude active users --days 7 --interval 1
```

### Sessions

```bash
# Query session length distribution
ruffly-amplitude sessions length --days 30
```

### Connection Test

```bash
# Test API connection
ruffly-amplitude test

# Check auth status
ruffly-amplitude auth status
```

## Output Format

All commands output JSON:

```json
// ruffly-amplitude users search USER_ID
{
  "user_id": "user-123",
  "properties": {
    "email": "user@example.com",
    "plan": "pro",
    "signup_date": "2024-01-15"
  },
  "last_seen": "2024-01-20T14:30:00Z",
  "first_seen": "2024-01-15T10:00:00Z",
  "device_ids": ["device-abc", "device-xyz"]
}

// ruffly-amplitude cohorts get COHORT_ID
{
  "id": "cohort-123",
  "name": "Power Users",
  "description": "Users with 10+ sessions",
  "size": 1500,
  "created_at": "2024-01-10T09:00:00Z",
  "last_computed": "2024-01-20T00:00:00Z"
}
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found: ruffly-amplitude" | Run `pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[amplitude]"` |
| "No Amplitude API key found" | Run `ruffly-credentials set AMPLITUDE_API_KEY <your-key>` |
| "No Amplitude secret key found" | Run `ruffly-credentials set AMPLITUDE_SECRET_KEY <your-key>` |
| "Authentication failed" | Check both API and Secret keys are valid |
| "Rate limit exceeded" | Wait a moment and retry |

## Integration with ruffly-credentials

The Amplitude utility uses ruffly-credentials for authentication. See [Handling Tool Authentication](../use-tool-auth/SKILL.md) for complete credential management details.

```bash
# Store keys in keychain (default)
ruffly-credentials set AMPLITUDE_API_KEY "xxxxx"
ruffly-credentials set AMPLITUDE_SECRET_KEY "xxxxx"

# Or store in 1Password for team sharing
ruffly-credentials set AMPLITUDE_API_KEY "xxxxx" --store 1password
ruffly-credentials set AMPLITUDE_SECRET_KEY "xxxxx" --store 1password

# Check where keys are stored
ruffly-credentials which AMPLITUDE_API_KEY
```

## Caching

Reference data (cohorts, taxonomy) is cached locally for faster lookups.

```bash
# Check cache status
ruffly-amplitude cache status

# Clear cache if data seems stale
ruffly-amplitude cache clear
```
