# ruffly-hubspot

HubSpot CRM CLI with JSON output.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

Store your HubSpot API key:

```bash
ruffly-credentials set "HUBSPOT_API_KEY" "pat-na1-xxxxx" --store 1password
```

Get a private app token from: https://app.hubspot.com/private-apps/

## Auth Type

This utility uses **team** auth type (shared CRM credentials via 1Password).

## Commands

### Authentication

```bash
# Test connection
ruffly-hubspot test

# Check auth
ruffly-hubspot whoami
```

### Contacts

```bash
# List contacts
ruffly-hubspot contacts list
ruffly-hubspot contacts list --limit 50

# Get contact
ruffly-hubspot contacts get 12345

# Search contacts
ruffly-hubspot contacts search "john@example.com"

# Create contact
ruffly-hubspot contacts create --email "user@example.com" --firstname "John" --lastname "Doe"

# Update contact
ruffly-hubspot contacts update 12345 --props "phone=555-1234,company=Acme"

# Delete contact
ruffly-hubspot contacts delete 12345 --confirm

# Get engagement summary
ruffly-hubspot contacts engagements 12345
```

### Companies

```bash
# List companies
ruffly-hubspot companies list

# Get company
ruffly-hubspot companies get 12345

# Search by domain
ruffly-hubspot lookup domain "acme.com"

# Create company
ruffly-hubspot companies create --name "Acme Corp" --domain "acme.com"

# Update company
ruffly-hubspot companies update 12345 --props "industry=Technology"

# Delete company
ruffly-hubspot companies delete 12345 --confirm
```

### Deals

```bash
# List deals
ruffly-hubspot deals list

# Get deal
ruffly-hubspot deals get 12345

# List pipelines
ruffly-hubspot deals pipelines

# Summary by stage
ruffly-hubspot deals summary

# Deal velocity analytics
ruffly-hubspot deals velocity --days 90

# Create deal
ruffly-hubspot deals create --name "New Deal" --pipeline "default" --stage "appointmentscheduled"

# Update deal
ruffly-hubspot deals update 12345 --props "amount=50000"

# Delete deal
ruffly-hubspot deals delete 12345 --confirm
```

### Tickets

```bash
# List tickets
ruffly-hubspot tickets list

# Get ticket
ruffly-hubspot tickets get 12345

# Create ticket
ruffly-hubspot tickets create --subject "Support request" --content "Details..."

# Update ticket
ruffly-hubspot tickets update 12345 --props "hs_pipeline_stage=2"

# Delete ticket
ruffly-hubspot tickets delete 12345 --confirm
```

### Activities (Notes, Tasks, Calls, Emails, Meetings)

```bash
# Notes
ruffly-hubspot notes list
ruffly-hubspot notes create --body "Meeting notes here"
ruffly-hubspot notes delete 12345 --confirm

# Tasks
ruffly-hubspot tasks list
ruffly-hubspot tasks create --subject "Follow up with client"
ruffly-hubspot tasks delete 12345 --confirm

# Calls
ruffly-hubspot calls list
ruffly-hubspot calls create --title "Sales Call" --duration 1800
ruffly-hubspot calls delete 12345 --confirm

# Emails
ruffly-hubspot emails list
ruffly-hubspot emails delete 12345 --confirm

# Meetings
ruffly-hubspot meetings list
ruffly-hubspot meetings create --title "Demo" --start "2024-01-15T14:00:00Z"
ruffly-hubspot meetings delete 12345 --confirm
```

### Timeline

```bash
# Get all activities for an object
ruffly-hubspot timeline get contacts 12345
ruffly-hubspot timeline get deals 67890 --limit 100
```

### Associations

```bash
# List associations
ruffly-hubspot associations list contacts 12345 companies

# Create association
ruffly-hubspot associations create contacts 12345 companies 67890

# Delete association
ruffly-hubspot associations delete contacts 12345 companies 67890 --confirm
```

### Products & Line Items

```bash
# Products
ruffly-hubspot products list
ruffly-hubspot products create --name "Enterprise Plan" --price "999"
ruffly-hubspot products delete 12345 --confirm

# Line items
ruffly-hubspot lineitems list
ruffly-hubspot lineitems create --name "License" --quantity 10 --price "99"
ruffly-hubspot lineitems delete 12345 --confirm
```

### Batch Operations

```bash
# Read multiple records
ruffly-hubspot batch read contacts 123,456,789

# Create from JSON file
ruffly-hubspot batch create contacts data.json

# Archive multiple records
ruffly-hubspot batch archive contacts 123,456,789 --confirm
```

### Export/Import

```bash
# Export to CSV
ruffly-hubspot export csv contacts contacts.csv
ruffly-hubspot export csv deals deals.csv --properties "dealname,amount,closedate"

# Import from CSV
ruffly-hubspot import csv contacts contacts.csv --dry-run
ruffly-hubspot import csv contacts contacts.csv
ruffly-hubspot import csv contacts data.csv --update-existing
```

### Merge Duplicates

```bash
# Merge contacts (keeps first, merges second into it)
ruffly-hubspot merge contacts 12345 67890 --confirm

# Merge companies
ruffly-hubspot merge companies 11111 22222 --confirm
```

### Recent Changes

```bash
# Recently modified records
ruffly-hubspot recent contacts --days 7
ruffly-hubspot recent deals --days 30
```

### Audit

```bash
# View audit log
ruffly-hubspot audit list --days 7
ruffly-hubspot audit stats
```

## Output Format

All commands output JSON:

```json
{
  "id": "12345",
  "properties": {
    "firstname": "John",
    "lastname": "Doe",
    "email": "john@example.com"
  },
  "createdAt": "2024-01-15T10:30:00Z"
}
```
