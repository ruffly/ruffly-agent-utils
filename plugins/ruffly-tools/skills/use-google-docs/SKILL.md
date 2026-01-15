---
name: use-google-docs
description: Manages Google Docs documents including creation, sharing, comments, revisions, formatting, and markdown conversion. Use when user needs to create documents, share with links for Slack, manage comments and revisions, format text, or convert from markdown.
---

# Google Docs

Google Docs operations for creating and managing documents. Supports markdown conversion via [markgdoc](https://pypi.org/project/markgdoc/), template variables, and comprehensive document formatting.

## When to use this skill

Use this skill when:

- Creating new Google Docs documents
- Creating documents from markdown files (key use case!)
- Sharing documents with others (get link for Slack)
- Managing comments and replies
- Viewing and comparing revisions
- Formatting text (bold, italic, colors, styles)
- Finding and replacing text with template variables
- Inserting tables (including from CSV) and images
- Managing page setup, headers, footers, TOC
- Working with named ranges

## Quick Reference

| Operation | Command |
|-----------|---------|
| List documents | `ruffly-google-docs documents list -A user@example.com` |
| Create document | `ruffly-google-docs documents create "Title" -A user@example.com` |
| From markdown | `ruffly-google-docs documents create "Report" --from-markdown report.md -A user@example.com` |
| Replace content | `ruffly-google-docs content set <id> --from-markdown updated.md -A user@example.com` |
| Get shareable link | `ruffly-google-docs sharing link <id> --anyone-with-link -A user@example.com` |
| List comments | `ruffly-google-docs comments list <id> -A user@example.com` |
| Export as PDF | `ruffly-google-docs revisions export <id> <rev> --format pdf -A user@example.com` |

## Installation

```bash
# Install ruffly-google-docs with dependencies
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[google-docs]"

# Verify installation
ruffly-google-docs --help
```

## Authentication

Google Docs uses multi-account OAuth authentication. Accounts are managed via `ruffly-google-auth`:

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
# Check auth status
ruffly-google-docs auth status

# Example: List documents using a specific account
ruffly-google-docs documents list -A user@example.com
```

## Commands

All API commands require `--account/-A` to specify the Google account.

### Test Connection

```bash
# Test API connection
ruffly-google-docs test -A user@example.com
```

### Documents CRUD

```bash
# List recent documents
ruffly-google-docs documents list -A user@example.com
ruffly-google-docs documents list --limit 20 -A user@example.com

# Create a new document
ruffly-google-docs documents create "Project Notes" -A user@example.com

# Create from markdown (key use case!)
ruffly-google-docs documents create "Report" --from-markdown report.md -A user@example.com

# Create from template with variable substitution
ruffly-google-docs documents create "Contract" --from-template TMPL_ID --vars '{"name":"John"}' -A user@example.com
ruffly-google-docs documents create "Contract" --from-template TMPL_ID --vars '{"name":"John"}' --strict -A user@example.com

# Get document details
ruffly-google-docs documents get abc123xyz -A user@example.com
ruffly-google-docs documents get abc123xyz --content -A user@example.com

# Update document title
ruffly-google-docs documents update abc123xyz --title "New Title" -A user@example.com

# Copy a document
ruffly-google-docs documents copy abc123xyz -A user@example.com
ruffly-google-docs documents copy abc123xyz --title "Copy of Document" -A user@example.com

# Move to a folder
ruffly-google-docs documents move abc123xyz folder-id-456 -A user@example.com

# Delete a document (see Safety Rules below)
ruffly-google-docs documents delete abc123xyz --dry-run -A user@example.com
ruffly-google-docs documents delete abc123xyz --confirm -A user@example.com
```

### Sharing (for Slack!)

This is the key feature for sharing documents in Slack:

```bash
# List current permissions
ruffly-google-docs sharing list abc123xyz -A user@example.com

# Share with specific user
ruffly-google-docs sharing add abc123xyz user@example.com -A user@example.com
ruffly-google-docs sharing add abc123xyz user@example.com --role writer -A user@example.com
ruffly-google-docs sharing add abc123xyz user@example.com --role commenter -A user@example.com

# Create public link (anyone with link can view) - GREAT FOR SLACK!
ruffly-google-docs sharing add abc123xyz --anyone-with-link -A user@example.com
ruffly-google-docs sharing add abc123xyz --anyone-with-link --role commenter -A user@example.com

# Share with entire domain
ruffly-google-docs sharing add abc123xyz --domain example.com -A user@example.com

# Get shareable link (combines permission + URL)
ruffly-google-docs sharing link abc123xyz -A user@example.com
ruffly-google-docs sharing link abc123xyz --anyone-with-link -A user@example.com

# Remove permission (see Safety Rules below)
ruffly-google-docs sharing remove abc123xyz perm-id --confirm -A user@example.com
```

### Comments

Comments list includes full context (quoted text) and complete reply threads with author details.

```bash
# List comments with context and replies
ruffly-google-docs comments list abc123xyz -A user@example.com
ruffly-google-docs comments list abc123xyz --include-resolved -A user@example.com

# Add a comment
ruffly-google-docs comments add abc123xyz "Great work!" -A user@example.com

# Add comment anchored to specific text
ruffly-google-docs comments add abc123xyz "Fix this typo" --anchor "the text to anchor to" -A user@example.com

# Reply to a comment
ruffly-google-docs comments reply abc123xyz comment-id "Done!" -A user@example.com

# Resolve a comment
ruffly-google-docs comments resolve abc123xyz comment-id -A user@example.com
```

### Revisions

```bash
# List revisions
ruffly-google-docs revisions list abc123xyz -A user@example.com

# Get revision details
ruffly-google-docs revisions get abc123xyz rev-id -A user@example.com

# Export revision (pdf, docx, txt, html)
ruffly-google-docs revisions export abc123xyz rev-id --format pdf -A user@example.com
ruffly-google-docs revisions export abc123xyz rev-id --format docx -A user@example.com

# Diff two revisions
ruffly-google-docs revisions diff abc123xyz rev-1 rev-2 -A user@example.com
```

### Suggested Edits (read-only)

```bash
# List suggested edits
ruffly-google-docs suggested-edits list abc123xyz -A user@example.com
```

### Content Operations

```bash
# Get document content as text
ruffly-google-docs content get abc123xyz -A user@example.com

# Get as markdown
ruffly-google-docs content get abc123xyz --format markdown -A user@example.com

# Get as HTML
ruffly-google-docs content get abc123xyz --format html -A user@example.com

# Get raw JSON structure
ruffly-google-docs content get abc123xyz --format json -A user@example.com

# Replace ALL content from markdown (preserves doc ID, sharing, comments!)
ruffly-google-docs content set abc123xyz --from-markdown updated.md -A user@example.com

# Replace ALL content with plain text
ruffly-google-docs content set abc123xyz --from-text "New content here" -A user@example.com

# Append text to end
ruffly-google-docs content append abc123xyz "New paragraph" -A user@example.com

# Replace text throughout document
ruffly-google-docs content replace abc123xyz "old text" "new text" -A user@example.com
```

**Tip:** Use `content set --from-markdown` when iterating on shared documents. It replaces all content while preserving the document URL, sharing permissions, and comments.

### Formatting

```bash
# Format text by index range
ruffly-google-docs format text abc123xyz 10 50 --bold -A user@example.com
ruffly-google-docs format text abc123xyz 10 50 --italic --underline -A user@example.com
ruffly-google-docs format text abc123xyz 10 50 --color "#FF0000" -A user@example.com
ruffly-google-docs format text abc123xyz 10 50 --background-color "#FFFF00" -A user@example.com
ruffly-google-docs format text abc123xyz 10 50 --font "Arial" --size 14 -A user@example.com

# Find text and apply formatting
ruffly-google-docs format find abc123xyz "IMPORTANT" --bold --color "#FF0000" -A user@example.com
ruffly-google-docs format find abc123xyz "TODO" --background-color "#FFFF00" -A user@example.com

# Apply named paragraph style
ruffly-google-docs format style abc123xyz 1 50 --style HEADING_1 -A user@example.com
ruffly-google-docs format style abc123xyz 1 30 --style TITLE -A user@example.com
```

Available paragraph styles: NORMAL_TEXT, TITLE, SUBTITLE, HEADING_1, HEADING_2, HEADING_3, HEADING_4, HEADING_5, HEADING_6

### Tables

```bash
# List tables in document
ruffly-google-docs tables list abc123xyz -A user@example.com

# Insert a table
ruffly-google-docs tables insert abc123xyz --rows 3 --cols 4 -A user@example.com

# Insert table from CSV file
ruffly-google-docs tables insert abc123xyz --from-csv data.csv -A user@example.com

# Insert table from JSON data
ruffly-google-docs tables insert abc123xyz --from-json '[["Name","Score"],["Alice",95],["Bob",87]]' -A user@example.com

# Format table header row
ruffly-google-docs tables format abc123xyz 0 --header-row -A user@example.com

# Set table background color
ruffly-google-docs tables format abc123xyz 0 --background-color "#E8E8E8" -A user@example.com
```

### Images

```bash
# List images in document
ruffly-google-docs images list abc123xyz -A user@example.com

# Insert image from URL
ruffly-google-docs images insert abc123xyz "https://example.com/image.png" -A user@example.com

# Insert with size
ruffly-google-docs images insert abc123xyz "https://example.com/logo.png" --width 400 --height 200 -A user@example.com
```

### Find-Replace (with template support)

```bash
# Simple find and replace
ruffly-google-docs find-replace abc123xyz "old" "new" -A user@example.com
ruffly-google-docs find-replace abc123xyz "Company Name" "Acme Inc" --match-case -A user@example.com

# Template variable substitution (wraps in {{}})
ruffly-google-docs find-replace abc123xyz "NAME" "John Smith" --template -A user@example.com
ruffly-google-docs find-replace abc123xyz "DATE" "2025-01-15" --template -A user@example.com
```

### Page Setup

```bash
# Set orientation
ruffly-google-docs page setup abc123xyz --orientation landscape -A user@example.com
ruffly-google-docs page setup abc123xyz --orientation portrait -A user@example.com

# Set margins (in inches)
ruffly-google-docs page setup abc123xyz --margin-top 1 --margin-bottom 1 -A user@example.com
ruffly-google-docs page setup abc123xyz --margin-left 0.75 --margin-right 0.75 -A user@example.com

# Set page size
ruffly-google-docs page setup abc123xyz --page-size letter -A user@example.com
ruffly-google-docs page setup abc123xyz --page-size a4 -A user@example.com
ruffly-google-docs page setup abc123xyz --page-size legal -A user@example.com
```

### Table of Contents

```bash
# Add table of contents at beginning
ruffly-google-docs toc add abc123xyz -A user@example.com

# Add at specific index
ruffly-google-docs toc add abc123xyz --index 100 -A user@example.com
```

### Headers and Footers

```bash
# Set header
ruffly-google-docs headers-footers set-header abc123xyz "CONFIDENTIAL" -A user@example.com

# Set footer
ruffly-google-docs headers-footers set-footer abc123xyz "Page {{PAGE}}" -A user@example.com
```

### Named Ranges

```bash
# List named ranges
ruffly-google-docs named-ranges list abc123xyz -A user@example.com

# Create named range
ruffly-google-docs named-ranges create abc123xyz "intro" 1 100 -A user@example.com

# Delete named range (see Safety Rules below)
ruffly-google-docs named-ranges delete abc123xyz "intro" --confirm -A user@example.com
```

### Audit

```bash
# List recent operations
ruffly-google-docs audit list
ruffly-google-docs audit list --days 30

# View statistics
ruffly-google-docs audit stats

# Cleanup old logs
ruffly-google-docs audit cleanup --days 90 --confirm
```

## Output Format

All commands output JSON:

```json
// ruffly-google-docs documents list -A user@example.com
{
  "documents": [
    {
      "id": "abc123xyz",
      "title": "Project Notes",
      "url": "https://docs.google.com/document/d/abc123xyz/edit",
      "modified_time": "2025-01-15T10:30:00Z"
    }
  ],
  "count": 1
}

// ruffly-google-docs documents create "Report" --from-markdown report.md -A user@example.com
{
  "created": true,
  "id": "new-doc-123",
  "title": "Report",
  "url": "https://docs.google.com/document/d/new-doc-123/edit",
  "from_markdown": "report.md"
}

// ruffly-google-docs sharing link abc123xyz --anyone-with-link -A user@example.com
{
  "document_id": "abc123xyz",
  "url": "https://docs.google.com/document/d/abc123xyz/edit",
  "shared": true,
  "anyone_with_link": true,
  "role": "reader"
}

// ruffly-google-docs comments add abc123xyz "Review this" -A user@example.com
{
  "created": true,
  "document_id": "abc123xyz",
  "comment_id": "comment-xyz",
  "content": "Review this"
}
```

## Markdown to Document

Create documents from markdown files:

```markdown
# Document Title

This becomes the first heading.

## Section One

Content with **bold** and *italic* text.

- Bullet point 1
- Bullet point 2

## Section Two

More content here.

| Name | Score |
|------|-------|
| Alice | 95 |
| Bob | 87 |
```

The markdown is converted to Google Docs format using [markgdoc](https://pypi.org/project/markgdoc/).

## Template Variables

Use template documents with `{{variable}}` placeholders:

```bash
# Create template document with placeholders like:
# {{NAME}}, {{DATE}}, {{COMPANY}}

# Then create from template
ruffly-google-docs documents create "Contract for John" \
  --from-template TEMPLATE_ID \
  --vars '{"NAME":"John Smith","DATE":"2025-01-15","COMPANY":"Acme Inc"}' \
  -A user@example.com

# Or use a JSON file
ruffly-google-docs documents create "Contract" \
  --from-template TEMPLATE_ID \
  --vars-file variables.json \
  -A user@example.com

# Use --strict to fail if any {{variables}} remain unsubstituted
ruffly-google-docs documents create "Contract" \
  --from-template TEMPLATE_ID \
  --vars '{"NAME":"John"}' \
  --strict \
  -A user@example.com
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found: ruffly-google-docs" | Run `pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[google-docs]"` |
| "markgdoc not installed" | Run `pip install markgdoc` |
| "Account not found" | Run `ruffly-google-auth add` to add an account |
| "Missing --account flag" | All API commands require `-A user@example.com` |
| "Permission denied" | Check you have access to the document |
| "Document not found" | Verify the document ID is correct |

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

## Safety Rules

For destructive operations, see [Safety Rules](../_shared/safety-rules.md) for complete guidelines.

### Destructive Operations

The following commands support safety flags:

| Command | Operation | Safety Flags |
|---------|-----------|--------------|
| `documents delete` | Delete a document | `--dry-run`, `--confirm`, `--force` |
| `sharing remove` | Remove sharing permission | `--dry-run`, `--confirm`, `--force` |
| `named-ranges delete` | Delete a named range | `--dry-run`, `--confirm`, `--force` |

### Safety Flag Usage

```bash
# Preview what will happen
ruffly-google-docs documents delete abc123xyz --dry-run -A user@example.com

# Confirm the operation
ruffly-google-docs documents delete abc123xyz --confirm -A user@example.com

# Override protected resource checks (use with caution)
ruffly-google-docs documents delete abc123xyz --confirm --force -A user@example.com
```

## Tips

1. **Markdown first**: Create documents from markdown for consistent formatting
2. **Get shareable link**: Use `sharing link --anyone-with-link` to get links for Slack
3. **Template variables**: Use `{{VARIABLE}}` syntax in template docs
4. **Use --strict**: When using templates, use `--strict` to catch missing variables
5. **Export formats**: Use `revisions export` for PDF/DOCX/TXT/HTML
6. **Diff revisions**: Use `revisions diff` to compare document versions
7. **Find and format**: Use `format find` to highlight specific text throughout
8. **CSV tables**: Use `tables insert --from-csv` for data from spreadsheets
9. **Safety first**: Always use `--dry-run` before destructive operations
