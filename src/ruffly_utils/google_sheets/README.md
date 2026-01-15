# ruffly-google-sheets

Google Sheets CLI for spreadsheet operations with JSON output.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

Complete OAuth flow to authenticate:

```bash
ruffly-google-sheets auth login
```

This stores tokens in your keychain.

## Auth Type

This utility uses **user** auth type (personal Google account stored in keychain).

## Commands

### Authentication

```bash
# Login (OAuth flow)
ruffly-google-sheets auth login

# Check status
ruffly-google-sheets auth status
```

### Spreadsheets

```bash
# List spreadsheets
ruffly-google-sheets spreadsheets list
ruffly-google-sheets spreadsheets list --limit 50

# Get spreadsheet info
ruffly-google-sheets spreadsheets get SPREADSHEET_ID

# Create spreadsheet
ruffly-google-sheets spreadsheets create "New Spreadsheet"
ruffly-google-sheets spreadsheets create "Budget" --sheets "Q1,Q2,Q3,Q4"
```

### Sheets (Tabs)

```bash
# List sheets in spreadsheet
ruffly-google-sheets sheets list SPREADSHEET_ID

# Add sheet
ruffly-google-sheets sheets add SPREADSHEET_ID "New Tab"

# Delete sheet
ruffly-google-sheets sheets delete SPREADSHEET_ID "Sheet1" --confirm

# Rename sheet
ruffly-google-sheets sheets rename SPREADSHEET_ID "Old Name" "New Name"

# Copy sheet to another spreadsheet
ruffly-google-sheets sheets copy SPREADSHEET_ID "Sheet1" --to DEST_SPREADSHEET_ID
```

### Reading Data

```bash
# Read cell range
ruffly-google-sheets read SPREADSHEET_ID "A1:C10"
ruffly-google-sheets read SPREADSHEET_ID "Sheet1!A1:C10"

# Read entire sheet
ruffly-google-sheets read SPREADSHEET_ID "Sheet1"

# Read with options
ruffly-google-sheets read SPREADSHEET_ID "A:A" --major-dimension COLUMNS
```

### Writing Data

```bash
# Write to cells
ruffly-google-sheets write SPREADSHEET_ID "A1" -v '[["Name", "Age"], ["John", 30]]'

# Write from JSON file
ruffly-google-sheets write SPREADSHEET_ID "A1" --data-file data.json

# Append rows
ruffly-google-sheets append SPREADSHEET_ID -v '[["New", "Row"]]'
ruffly-google-sheets append SPREADSHEET_ID --sheet "Sheet2" -v '[["Data"]]'
```

### Clearing Data

```bash
# Clear range
ruffly-google-sheets clear SPREADSHEET_ID "A1:C10" --confirm

# Clear entire sheet
ruffly-google-sheets clear SPREADSHEET_ID "Sheet1" --confirm
```

### Formatting

```bash
# Format cells
ruffly-google-sheets format cells SPREADSHEET_ID "A1:B5" --bold
ruffly-google-sheets format cells SPREADSHEET_ID "A1:B5" --bg-color yellow
ruffly-google-sheets format cells SPREADSHEET_ID "A1" --font-size 14 --align center

# Multiple formats
ruffly-google-sheets format cells SPREADSHEET_ID "A1:A10" \
    --bold --italic --text-color blue
```

### Find and Replace

```bash
# Find text
ruffly-google-sheets find SPREADSHEET_ID "search term"
ruffly-google-sheets find SPREADSHEET_ID "error" --sheet "Logs"

# Replace text
ruffly-google-sheets replace SPREADSHEET_ID "old" "new" --confirm
ruffly-google-sheets replace SPREADSHEET_ID "2023" "2024" --sheet "Data" --confirm
```

### Sorting

```bash
# Sort range by column
ruffly-google-sheets sort SPREADSHEET_ID "A1:D100" --by A
ruffly-google-sheets sort SPREADSHEET_ID "A1:D100" --by B --descending
```

### Import/Export

```bash
# Import CSV file
ruffly-google-sheets import csv SPREADSHEET_ID data.csv
ruffly-google-sheets import csv SPREADSHEET_ID data.csv --sheet "Import"

# Export to CSV
ruffly-google-sheets export csv SPREADSHEET_ID output.csv
ruffly-google-sheets export csv SPREADSHEET_ID output.csv --sheet "Sheet1"
```

### Named Ranges

```bash
# List named ranges
ruffly-google-sheets named-ranges list SPREADSHEET_ID

# Create named range
ruffly-google-sheets named-ranges create SPREADSHEET_ID "TotalSales" "B10"

# Delete named range
ruffly-google-sheets named-ranges delete SPREADSHEET_ID "OldRange" --confirm
```

### Audit

```bash
# View audit log
ruffly-google-sheets audit list --days 7
ruffly-google-sheets audit stats
```

## Output Format

All commands output JSON:

```json
{
  "spreadsheetId": "abc123",
  "range": "Sheet1!A1:C10",
  "values": [
    ["Name", "Age", "City"],
    ["John", 30, "NYC"]
  ]
}
```
