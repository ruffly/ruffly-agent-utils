# HubSpot Command Reference

Complete command reference for ruffly-hubspot. See [SKILL.md](../SKILL.md) for overview and common workflows.

## CRM Objects

### Contacts

```bash
# List and filter
ruffly-hubspot contacts list
ruffly-hubspot contacts list --limit 50
ruffly-hubspot contacts list --email "john@"
ruffly-hubspot contacts list --firstname "John" --lastname "Doe"

# Get with specific properties
ruffly-hubspot contacts get 12345
ruffly-hubspot contacts get 12345 --properties "email,phone,company"

# Search
ruffly-hubspot contacts search "john@example.com"

# Count
ruffly-hubspot contacts count
ruffly-hubspot contacts count --lifecycle "customer"

# Create
ruffly-hubspot contacts create --email "new@example.com" --firstname "New" --lastname "Contact"
ruffly-hubspot contacts create --email "new@example.com" --props "phone=555-1234,company=Acme"

# Update
ruffly-hubspot contacts update 12345 --props "firstname=Updated,phone=555-9999"

# Delete (requires --confirm)
ruffly-hubspot contacts delete 12345 --confirm
ruffly-hubspot contacts delete 12345 --dry-run  # Preview

# Engagement summary
ruffly-hubspot contacts engagements 12345
```

### Companies

```bash
ruffly-hubspot companies list
ruffly-hubspot companies list --name "Acme"
ruffly-hubspot companies list --domain "acme.com"
ruffly-hubspot companies get 67890
ruffly-hubspot companies get 67890 --properties "name,domain,industry,revenue"
ruffly-hubspot companies create --name "New Corp" --domain "newcorp.com"
ruffly-hubspot companies update 67890 --props "industry=Technology"
ruffly-hubspot companies delete 67890 --confirm
```

### Deals

```bash
ruffly-hubspot deals list
ruffly-hubspot deals list --stage "closedwon"
ruffly-hubspot deals list --pipeline "default"
ruffly-hubspot deals get 11111
ruffly-hubspot deals pipelines                    # List pipelines and stages
ruffly-hubspot deals summary                      # Summarize by stage
ruffly-hubspot deals summary --pipeline "sales"
ruffly-hubspot deals velocity                     # Win rate, conversion
ruffly-hubspot deals velocity --pipeline "sales"
ruffly-hubspot deals velocity --days 90
ruffly-hubspot deals create --dealname "Big Deal" --amount "50000" --stage "qualifiedtobuy"
ruffly-hubspot deals update 11111 --props "amount=75000,dealstage=closedwon"
ruffly-hubspot deals delete 11111 --confirm
```

### Tickets

```bash
ruffly-hubspot tickets list
ruffly-hubspot tickets list --status "open"
ruffly-hubspot tickets list --priority "HIGH"
ruffly-hubspot tickets get 22222
ruffly-hubspot tickets search "login issue"
ruffly-hubspot tickets pipelines
ruffly-hubspot tickets create --subject "New Issue" --content "Description here" --priority "HIGH"
ruffly-hubspot tickets update 22222 --props "hs_ticket_priority=LOW"
ruffly-hubspot tickets delete 22222 --confirm
```

## Activities

### Notes

```bash
ruffly-hubspot notes list
ruffly-hubspot notes get 33333
ruffly-hubspot notes search "meeting summary"
ruffly-hubspot notes create --body "Meeting notes here"
ruffly-hubspot notes update 33333 --props "hs_note_body=Updated notes"
ruffly-hubspot notes delete 33333 --confirm
```

### Tasks

```bash
ruffly-hubspot tasks list
ruffly-hubspot tasks list --status "NOT_STARTED"
ruffly-hubspot tasks get 44444
ruffly-hubspot tasks search "follow up"
ruffly-hubspot tasks create --subject "Follow up call" --status "NOT_STARTED" --priority "HIGH"
ruffly-hubspot tasks update 44444 --props "hs_task_status=COMPLETED"
ruffly-hubspot tasks delete 44444 --confirm
```

### Calls

```bash
ruffly-hubspot calls list
ruffly-hubspot calls get 55555
ruffly-hubspot calls create --title "Sales Call" --status "COMPLETED" --duration "1800000"
ruffly-hubspot calls update 55555 --props "hs_call_body=Updated notes"
ruffly-hubspot calls delete 55555 --confirm
```

### Emails

```bash
ruffly-hubspot emails list
ruffly-hubspot emails get 66666
ruffly-hubspot emails create --subject "Follow up" --text "Email body" --direction "EMAIL"
ruffly-hubspot emails update 66666 --props "hs_email_text=Updated body"
ruffly-hubspot emails delete 66666 --confirm
```

### Meetings

```bash
ruffly-hubspot meetings list
ruffly-hubspot meetings get 77777
ruffly-hubspot meetings create --title "Team Sync" --body "Weekly meeting"
ruffly-hubspot meetings update 77777 --props "hs_meeting_body=Updated agenda"
ruffly-hubspot meetings delete 77777 --confirm
```

## Associations

```bash
# List associations
ruffly-hubspot associations list contacts 12345 companies

# Create association
ruffly-hubspot associations create contacts 12345 companies 67890
ruffly-hubspot associations create contacts 12345 companies 67890 --type-id 1

# Delete association
ruffly-hubspot associations delete contacts 12345 companies 67890

# List association types
ruffly-hubspot associations types contacts companies
```

## Properties (Schema)

```bash
ruffly-hubspot properties list contacts
ruffly-hubspot properties get contacts email
ruffly-hubspot properties groups contacts
```

## Batch Operations

```bash
# Read multiple objects
ruffly-hubspot batch read contacts 123,456,789
ruffly-hubspot batch read contacts 123,456,789 --properties "email,firstname"

# Create from JSON file
ruffly-hubspot batch create contacts data.json

# Archive multiple (requires --confirm for >5 items)
ruffly-hubspot batch archive contacts 123,456,789 --confirm
```

## Products & Line Items

```bash
# Products
ruffly-hubspot products list
ruffly-hubspot products get 88888
ruffly-hubspot products create --name "Enterprise Plan" --price "999.00"
ruffly-hubspot products create --name "Pro Plan" --price "499.00" --props "description=Full features"
ruffly-hubspot products update 88888 --props "price=1099.00"
ruffly-hubspot products delete 88888 --confirm

# Line items
ruffly-hubspot lineitems list
ruffly-hubspot lineitems get 99999
ruffly-hubspot lineitems create --name "Enterprise License" --quantity 10 --price "999.00"
ruffly-hubspot lineitems update 99999 --props "quantity=15,price=899.00"
ruffly-hubspot lineitems delete 99999 --confirm
```

## Owners & Lists

```bash
# Owners
ruffly-hubspot owners list
ruffly-hubspot owners list --email "user@company.com"
ruffly-hubspot owners get 11111

# Lists
ruffly-hubspot lists list
ruffly-hubspot lists get 12345
ruffly-hubspot lists members 12345 --limit 50
```

## Timeline & Lookups

```bash
# Activity timeline for any object
ruffly-hubspot timeline get contacts 12345
ruffly-hubspot timeline get companies 67890
ruffly-hubspot timeline get deals 11111 --limit 100

# Lookup by identifier
ruffly-hubspot lookup email "john@example.com"
ruffly-hubspot lookup domain "acme.com"
```

## Export & Import CSV

```bash
# Export
ruffly-hubspot export csv contacts contacts.csv
ruffly-hubspot export csv companies companies.csv --limit 500
ruffly-hubspot export csv deals deals.csv --properties "dealname,amount,dealstage"
ruffly-hubspot export csv contacts filtered.csv --filter-property lifecyclestage --filter-value customer

# Import
ruffly-hubspot import csv contacts contacts.csv
ruffly-hubspot import csv contacts contacts.csv --dry-run  # Preview
ruffly-hubspot import csv contacts contacts.csv --update-existing
```

## Merge & Recent

```bash
# Merge duplicates
ruffly-hubspot merge contacts 12345 67890  # primary secondary
ruffly-hubspot merge companies 11111 22222

# Recent changes
ruffly-hubspot recent contacts
ruffly-hubspot recent companies --days 7
ruffly-hubspot recent deals --days 30 --limit 50
```

## Pagination

```bash
ruffly-hubspot page contacts --limit 100
ruffly-hubspot page contacts --after "cursor_from_previous"
ruffly-hubspot page deals --after "abc123" --limit 50
```

## Connection Test

```bash
ruffly-hubspot test
ruffly-hubspot whoami
```
