---
name: use-google-sheets
description: Manages Google Sheets operations including reading, writing, formatting, and data manipulation. Use when user needs to read or write spreadsheet data, import CSV files, format cells, sort data, or automate spreadsheet tasks.
---

# Google Sheets

Google Sheets operations for reading, writing, formatting, and managing spreadsheets.

## When to use this skill

Use this skill when:

- Reading or writing data to Google Sheets
- Importing CSV/TSV data into sheets
- Exporting sheet data to CSV files
- Sorting data by columns
- Finding and replacing text across sheets
- Creating new spreadsheets or sheets (tabs)
- Formatting cells (bold, colors, borders, number formats)
- Managing spreadsheet structure (add/rename/delete sheets)
- Protecting ranges from editing
- Automating spreadsheet workflows

## Installation

```bash
# Install ruffly-google-sheets with Google Sheets dependencies
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[google-sheets]"

# Verify installation
ruffly-google-sheets --help
```

## Authentication

Google Sheets uses multi-account OAuth authentication. Accounts are managed via `ruffly-google-auth`:

```bash
# Add a Google account (opens browser for OAuth)
ruffly-google-auth add

# List configured accounts
ruffly-google-auth list

# Check account status
ruffly-google-auth status user@example.com

# Remove an account
ruffly-google-auth remove user@example.com --confirm
```

**Important:** All API commands require the `--account` (or `-A`) flag to specify which account to use. There is no default account.

```bash
# Check auth status for an account
ruffly-google-sheets auth status

# Example: List spreadsheets using a specific account
ruffly-google-sheets spreadsheets list -A user@example.com
```

## Commands

All API commands require `--account/-A` to specify the Google account.

### Spreadsheets

```bash
# List your recent spreadsheets
ruffly-google-sheets spreadsheets list -A user@example.com
ruffly-google-sheets spreadsheets list --limit 20 -A user@example.com

# Get spreadsheet info (by ID, URL, or title)
ruffly-google-sheets spreadsheets get "My Budget" -A user@example.com
ruffly-google-sheets spreadsheets get abc123xyz -A user@example.com
ruffly-google-sheets spreadsheets get "https://docs.google.com/spreadsheets/d/abc123/edit" -A user@example.com

# Create a new spreadsheet
ruffly-google-sheets spreadsheets create "My New Spreadsheet" -A user@example.com
ruffly-google-sheets spreadsheets create "Report" --folder FOLDER_ID -A user@example.com
```

### Sheets (Tabs)

```bash
# List sheets in a spreadsheet
ruffly-google-sheets sheets list <spreadsheet-id> -A user@example.com

# Add a new sheet
ruffly-google-sheets sheets add <spreadsheet-id> "Summary" -A user@example.com
ruffly-google-sheets sheets add <spreadsheet-id> "Data" --rows 500 --cols 10 -A user@example.com

# Rename a sheet
ruffly-google-sheets sheets rename <spreadsheet-id> "Sheet1" "Overview" -A user@example.com

# Delete a sheet (destructive - see Safety Rules below)
ruffly-google-sheets sheets delete <spreadsheet-id> "Sheet2" --dry-run -A user@example.com
ruffly-google-sheets sheets delete <spreadsheet-id> "Sheet2" --confirm -A user@example.com
```

### Reading Data

```bash
# Read a range of cells
ruffly-google-sheets read <spreadsheet-id> "A1:C10" -A user@example.com
ruffly-google-sheets read <spreadsheet-id> "A1:Z100" --sheet "Data" -A user@example.com

# Read from specific sheet
ruffly-google-sheets read <spreadsheet-id> "B2:D5" -s "Summary" -A user@example.com
```

### Writing Data

```bash
# Write to a range (values as JSON array)
ruffly-google-sheets write <spreadsheet-id> "A1" -v '[["Name", "Value"], ["Total", 100]]' -A user@example.com

# Write formulas (parsed by default)
ruffly-google-sheets write <spreadsheet-id> "B2" -v '[["=SUM(A1:A10)"]]' -A user@example.com

# Write raw text (don't parse as formulas)
ruffly-google-sheets write <spreadsheet-id> "C1" -v '[["=NOT_A_FORMULA"]]' --raw -A user@example.com

# Write to specific sheet
ruffly-google-sheets write <spreadsheet-id> "A1" -v '[["data"]]' -s "Sheet2" -A user@example.com

# Append rows to end of sheet
ruffly-google-sheets append <spreadsheet-id> -v '[["Alice", 100], ["Bob", 200]]' -A user@example.com
ruffly-google-sheets append <spreadsheet-id> -v '[["New Row"]]' -s "Data" -A user@example.com

# Clear a range (destructive - see Safety Rules below)
ruffly-google-sheets clear <spreadsheet-id> "A1:C10" --dry-run -A user@example.com
ruffly-google-sheets clear <spreadsheet-id> "A1:C10" --confirm -A user@example.com
```

### Formatting

```bash
# Format cells (bold, italic, colors)
ruffly-google-sheets format cells <id> "A1:B5" --bold -A user@example.com
ruffly-google-sheets format cells <id> "A1:A10" --bold --bg-color yellow -A user@example.com
ruffly-google-sheets format cells <id> "B2:D5" --italic --text-color blue -A user@example.com
ruffly-google-sheets format cells <id> "C1:C100" --font-size 14 -A user@example.com

# Number formats
ruffly-google-sheets format cells <id> "D1:D10" --number-format currency -A user@example.com
ruffly-google-sheets format cells <id> "E1:E10" --number-format percent -A user@example.com
ruffly-google-sheets format cells <id> "F1:F10" --number-format date -A user@example.com

# Alignment
ruffly-google-sheets format cells <id> "A1:Z1" --align center -A user@example.com

# Freeze rows/columns
ruffly-google-sheets format freeze <id> --rows 1 -A user@example.com
ruffly-google-sheets format freeze <id> --rows 1 --cols 2 -A user@example.com

# Add borders
ruffly-google-sheets format border <id> "A1:D10" -A user@example.com
ruffly-google-sheets format border <id> "A1:D10" --style dashed --color gray -A user@example.com
```

### Colors

Available named colors: black, white, red, orange, yellow, green, blue, purple, pink, gray

Or use hex: `--bg-color "#FF5733"`

### Protection

```bash
# Protect a range from editing
ruffly-google-sheets protection add <id> "A1:C10" -A user@example.com
ruffly-google-sheets protection add <id> "A1:A100" -d "Formula column" -A user@example.com
ruffly-google-sheets protection add <id> "B2:D5" --warning -A user@example.com  # Show warning instead of blocking

# List protected ranges
ruffly-google-sheets protection list <id> -A user@example.com
```

### Import Data

```bash
# Import CSV file into a sheet
ruffly-google-sheets import csv <spreadsheet-id> data.csv -A user@example.com
ruffly-google-sheets import csv <spreadsheet-id> data.csv --sheet "Import" -A user@example.com
ruffly-google-sheets import csv <spreadsheet-id> data.csv --clear -A user@example.com  # Clear sheet first

# Import from stdin
cat data.csv | ruffly-google-sheets import csv <spreadsheet-id> - -A user@example.com

# Import TSV (tab-separated)
ruffly-google-sheets import csv <spreadsheet-id> data.tsv --delimiter $'\t' -A user@example.com

# Import starting at a specific cell
ruffly-google-sheets import csv <spreadsheet-id> data.csv --range "B5" -A user@example.com
```

### Export Data

```bash
# Export sheet to CSV file
ruffly-google-sheets export csv <spreadsheet-id> output.csv -A user@example.com
ruffly-google-sheets export csv <spreadsheet-id> output.csv --sheet "Data" -A user@example.com

# Export specific range
ruffly-google-sheets export csv <spreadsheet-id> output.csv --range "A1:D100" -A user@example.com

# Export to stdout (for piping)
ruffly-google-sheets export csv <spreadsheet-id> -A user@example.com > output.csv

# Export as TSV
ruffly-google-sheets export csv <spreadsheet-id> output.tsv --delimiter $'\t' -A user@example.com
```

### Sorting

```bash
# Sort a range by column
ruffly-google-sheets sort <spreadsheet-id> "A1:D100" --by A -A user@example.com
ruffly-google-sheets sort <spreadsheet-id> "A1:D100" --by B --order desc -A user@example.com

# Sort with header row (excludes first row from sort)
ruffly-google-sheets sort <spreadsheet-id> "A1:D100" --by C --header -A user@example.com

# Sort specific sheet
ruffly-google-sheets sort <spreadsheet-id> "A1:D100" --by A --sheet "Data" -A user@example.com
```

### Find & Replace

```bash
# Find cells containing text
ruffly-google-sheets find <spreadsheet-id> "search term" -A user@example.com
ruffly-google-sheets find <spreadsheet-id> "error" --sheet "Logs" -A user@example.com

# Case-sensitive search
ruffly-google-sheets find <spreadsheet-id> "ERROR" --match-case -A user@example.com

# Match entire cell contents only
ruffly-google-sheets find <spreadsheet-id> "Total" --match-entire -A user@example.com

# Replace text (destructive - see Safety Rules below)
ruffly-google-sheets replace <spreadsheet-id> "old" "new" --dry-run -A user@example.com
ruffly-google-sheets replace <spreadsheet-id> "old" "new" --confirm -A user@example.com
ruffly-google-sheets replace <spreadsheet-id> "Draft" "Final" --sheet "Report" --confirm -A user@example.com

# Case-sensitive replace
ruffly-google-sheets replace <spreadsheet-id> "error" "fixed" --match-case --confirm -A user@example.com

# Replace entire cell contents only
ruffly-google-sheets replace <spreadsheet-id> "N/A" "0" --match-entire --confirm -A user@example.com
```

### Connection Test

```bash
# Test API connection
ruffly-google-sheets test
```

## Output Format

All commands output JSON:

```json
// ruffly-google-sheets spreadsheets get "Budget" -A user@example.com
{
  "title": "Budget 2025",
  "id": "abc123xyz",
  "url": "https://docs.google.com/spreadsheets/d/abc123xyz/edit",
  "sheets": [
    {"title": "Overview", "id": 0},
    {"title": "Data", "id": 123456}
  ]
}

// ruffly-google-sheets read abc123 "A1:B3" -A user@example.com
{
  "range": "A1:B3",
  "sheet": "Sheet1",
  "values": [
    ["Name", "Amount"],
    ["Alice", "100"],
    ["Bob", "200"]
  ]
}
```

## Safety Rules

Destructive operations (delete sheets, clear ranges, replace text) support safety flags:

| Flag | Purpose |
|------|---------|
| `--dry-run` | Show what would happen without making changes |
| `--confirm` | Confirm bulk operations (required when affecting 5+ items) |
| `--force` | Override protected resource checks |
| `--max-batch N` | Override batch limit for large operations (default: 20) |

**Best practice**: Always use `--dry-run` first to preview changes, then run with `--confirm`.

See [Safety Rules](../_shared/safety-rules.md) for complete guidelines on destructive operations.

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found: ruffly-google-sheets" | Run `pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[google-sheets]"` |
| "gspread not installed" | Run `pip install gspread gspread-formatting` |
| "Account not found" | Run `ruffly-google-auth add` to add an account |
| "Missing --account flag" | All API commands require `-A user@example.com` |
| "Permission denied" | Check you have access to the spreadsheet |
| "Spreadsheet not found" | Verify the ID/URL/title is correct |

## Multi-Account Authentication

Authentication is managed centrally via `ruffly-google-auth`:

```bash
# Add a new account
ruffly-google-auth add

# List all accounts
ruffly-google-auth list

# Check account status
ruffly-google-auth status user@example.com

# Remove an account
ruffly-google-auth remove user@example.com --confirm

# Migration from legacy single-account setup
ruffly-google-auth migrate check   # See what legacy tokens exist
ruffly-google-auth migrate run     # Convert to multi-account format
```

See [Handling Tool Authentication](../use-tool-auth/SKILL.md) for complete credential management details.
