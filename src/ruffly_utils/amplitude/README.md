# ruffly-amplitude

Amplitude CLI for product analytics with JSON output.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

Set up credentials:

```bash
ruffly-amplitude auth setup --api-key API_KEY --secret-key SECRET_KEY
```

Or store manually:

```bash
ruffly-credentials set "AMPLITUDE_API_KEY" "xxxxx" --store 1password
ruffly-credentials set "AMPLITUDE_SECRET_KEY" "xxxxx" --store 1password
```

Get your keys from: Amplitude > Settings > Projects > [Your Project] > General

## Auth Type

This utility uses **team** auth type (shared Amplitude credentials via 1Password).

## Commands

### Authentication

```bash
# Test connection
ruffly-amplitude test

# Set up credentials
ruffly-amplitude auth setup --api-key KEY --secret-key SECRET

# Check status
ruffly-amplitude auth status
```

### Charts (Dashboard REST API)

```bash
# Query saved chart
ruffly-amplitude charts query CHART_ID

# With date range
ruffly-amplitude charts query CHART_ID --start 20250101 --end 20250115

# Export format
ruffly-amplitude charts query CHART_ID --format csv
```

### Event Segmentation

```bash
# Query event data
ruffly-amplitude segment query --event "signup" --days 7

# Group by property
ruffly-amplitude segment query --event "purchase" --group-by "platform"
```

### Funnels

```bash
# Query saved funnel
ruffly-amplitude funnels query CHART_ID

# Create funnel query
ruffly-amplitude funnels query --events "signup,purchase" --days 30
```

### Retention

```bash
# Query saved retention
ruffly-amplitude retention query CHART_ID

# Create retention query
ruffly-amplitude retention query --start-event signup --return-event login
```

### User Lookup

```bash
# Get user properties
ruffly-amplitude users get USER_ID

# Get user's events
ruffly-amplitude users events USER_ID
```

### Events Export

```bash
# Export events for date range
ruffly-amplitude events export --start 20250101 --end 20250115
```

### Cohorts

```bash
# List cohorts
ruffly-amplitude cohorts list

# Get cohort details
ruffly-amplitude cohorts get COHORT_ID

# Export cohort users
ruffly-amplitude cohorts users COHORT_ID
```

### Taxonomy

```bash
# List event types
ruffly-amplitude taxonomy events

# Get properties for event
ruffly-amplitude taxonomy properties EVENT_NAME

# List user properties
ruffly-amplitude taxonomy user-properties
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

### Cache

```bash
# Show cache stats
ruffly-amplitude cache status

# Clear cache
ruffly-amplitude cache clear
```

## Output Format

All commands output JSON:

```json
{
  "data": {
    "series": [...],
    "xValues": ["2025-01-01", "2025-01-02", ...],
    "labels": ["Signups"]
  }
}
```
