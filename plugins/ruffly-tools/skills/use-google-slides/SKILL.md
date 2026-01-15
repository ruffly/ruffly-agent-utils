---
name: use-google-slides
description: Manages Google Slides presentations including slide creation, content population, templates, markdown generation, and sharing. Use when user needs to create presentations, add slides, populate templates, export to PDF, or generate decks from markdown.
---

# Google Slides

Google Slides operations for creating and managing presentations. Uses [gslides-api](https://pypi.org/project/gslides-api/) for type-safe operations with Pydantic models.

## When to use this skill

Use this skill when:

- Creating new Google Slides presentations
- Managing slides within presentations (add, delete, duplicate, reorder, move)
- Adding content to slides (text, images, shapes, tables, charts)
- Managing speaker notes
- Exporting presentations to PDF
- Creating presentations from templates with variable substitution
- Sharing presentations with others
- Generating presentations from markdown
- Find-and-replace text across presentations
- Extracting text from presentations
- Managing comments on presentations
- Batch operations for efficient multi-step updates
- Copying presentations

## Quick Reference

| Operation | Command |
|-----------|---------|
| List presentations | `ruffly-google-slides presentations list -A user@example.com` |
| Create presentation | `ruffly-google-slides presentations create "Title" -A user@example.com` |
| Add slide | `ruffly-google-slides slides add <id> -A user@example.com` |
| Populate slide | `ruffly-google-slides slides populate <id> 0 --title "Title" -A user@example.com` |
| Export PDF | `ruffly-google-slides export pdf <id> output.pdf -A user@example.com` |
| From markdown | `ruffly-google-slides generate from-markdown file.md -A user@example.com` |
| Share | `ruffly-google-slides presentations share <id> user@example.com -A user@example.com` |

## Installation

```bash
# Install ruffly-google-slides with gslides-api dependencies
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[google-slides]"

# Verify installation
ruffly-google-slides --help
```

## Authentication

Google Slides uses multi-account OAuth authentication. Accounts are managed via `ruffly-google-auth`:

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
ruffly-google-slides auth status

# Example: List presentations using a specific account
ruffly-google-slides presentations list -A user@example.com
```

## Commands

All API commands require `--account/-A` to specify the Google account.

### Test Connection

```bash
# Test API connection
ruffly-google-slides test
```

### Presentations

```bash
# List recent presentations
ruffly-google-slides presentations list -A user@example.com
ruffly-google-slides presentations list --limit 20 -A user@example.com

# Create a new presentation
ruffly-google-slides presentations create "Q4 Report" -A user@example.com

# Get presentation details
ruffly-google-slides presentations get abc123xyz -A user@example.com

# Share a presentation
ruffly-google-slides presentations share abc123xyz user@example.com -A user@example.com
ruffly-google-slides presentations share abc123xyz user@example.com --role reader -A user@example.com
ruffly-google-slides presentations share abc123xyz user@example.com --role commenter -A user@example.com

# Copy a presentation
ruffly-google-slides presentations copy abc123xyz -A user@example.com
ruffly-google-slides presentations copy abc123xyz --title "New Copy" -A user@example.com
ruffly-google-slides presentations copy abc123xyz --folder folder-id-456 -A user@example.com
```

### Slides

```bash
# List all slides in a presentation
ruffly-google-slides slides list abc123xyz -A user@example.com

# Add a new slide
ruffly-google-slides slides add abc123xyz -A user@example.com
ruffly-google-slides slides add abc123xyz --layout TITLE_AND_BODY -A user@example.com
ruffly-google-slides slides add abc123xyz --layout BLANK --index 0 -A user@example.com

# Populate template placeholders
ruffly-google-slides slides populate abc123xyz 0 --title "Welcome" -A user@example.com
ruffly-google-slides slides populate abc123xyz 1 --title "Agenda" --body "Item 1\nItem 2\nItem 3" -A user@example.com
ruffly-google-slides slides populate abc123xyz 2 --subtitle "Q4 2025" -A user@example.com

# Add a text box (custom positioning)
ruffly-google-slides slides add-text abc123xyz 0 "Hello World" -A user@example.com
ruffly-google-slides slides add-text abc123xyz 0 "Custom Text" --x 50 --y 200 --width 300 --height 50 -A user@example.com

# Add an image from URL
ruffly-google-slides slides add-image abc123xyz 0 "https://example.com/image.png" -A user@example.com
ruffly-google-slides slides add-image abc123xyz 0 "https://example.com/logo.png" --x 50 --y 50 --width 200 --height 100 -A user@example.com

# Duplicate a slide
ruffly-google-slides slides duplicate abc123xyz 0 -A user@example.com

# Delete a slide (see Safety Rules below)
ruffly-google-slides slides delete abc123xyz 2 --dry-run -A user@example.com
ruffly-google-slides slides delete abc123xyz 2 --confirm -A user@example.com
ruffly-google-slides slides delete abc123xyz 2 --force -A user@example.com
```

### Text Operations

```bash
# Find and replace text throughout presentation
ruffly-google-slides text replace-all abc123xyz "{{name}}" "John Doe" -A user@example.com
ruffly-google-slides text replace-all abc123xyz "old text" "new text" --match-case -A user@example.com
```

### Generate Presentations

```bash
# Generate from markdown file
ruffly-google-slides generate from-markdown presentation.md -A user@example.com
ruffly-google-slides generate from-markdown presentation.md --title "Custom Title" -A user@example.com
```

### Tables

```bash
# Add a table to a slide
ruffly-google-slides tables add abc123 0 --rows 3 --cols 4 -A user@example.com
ruffly-google-slides tables add abc123 0 --data '[["Name","Q1","Q2"],["Alice",100,120]]' -A user@example.com
ruffly-google-slides tables add abc123 0 --rows 2 --cols 3 --x 50 --y 200 -A user@example.com

# Populate an existing table
ruffly-google-slides tables populate abc123 table_id '[["A","B"],["C","D"]]' -A user@example.com
ruffly-google-slides tables populate abc123 table_id '[["Updated"]]' --start-row 1 -A user@example.com
```

### Speaker Notes

```bash
# Get speaker notes for a slide
ruffly-google-slides notes get abc123 0 -A user@example.com

# Set speaker notes
ruffly-google-slides notes set abc123 0 "Remember to mention X and Y" -A user@example.com

# Get all speaker notes from presentation
ruffly-google-slides notes get-all abc123 -A user@example.com

# Clear speaker notes (see Safety Rules below)
ruffly-google-slides notes clear abc123 0 --dry-run -A user@example.com
ruffly-google-slides notes clear abc123 0 --confirm -A user@example.com
```

### Export

```bash
# Export presentation to PDF
ruffly-google-slides export pdf abc123 presentation.pdf -A user@example.com
ruffly-google-slides export pdf abc123 -A user@example.com > presentation.pdf  # to stdout
```

### Slide Movement

```bash
# Move a slide to a new position
ruffly-google-slides slides move abc123 3 --to 0 -A user@example.com
ruffly-google-slides slides move abc123 0 --to 5 -A user@example.com

# Reorder slides to specific arrangement
ruffly-google-slides slides reorder abc123 "2,0,1,3" -A user@example.com
ruffly-google-slides slides reorder abc123 "3,2,1,0" -A user@example.com
```

### Shapes

```bash
# Add shapes to slides
ruffly-google-slides shapes add abc123 0 --type RECTANGLE -A user@example.com
ruffly-google-slides shapes add abc123 0 --type ELLIPSE --fill-color "#FF0000" -A user@example.com
ruffly-google-slides shapes add abc123 0 --type STAR --x 200 --y 150 --width 100 --height 100 -A user@example.com

# Add lines
ruffly-google-slides shapes add-line abc123 0 --start-x 50 --start-y 100 --end-x 400 --end-y 100 -A user@example.com
ruffly-google-slides shapes add-line abc123 0 --color "#0000FF" --weight 2 -A user@example.com
```

Available shape types: RECTANGLE, ROUND_RECTANGLE, ELLIPSE, TRIANGLE, RIGHT_TRIANGLE, PARALLELOGRAM, TRAPEZOID, PENTAGON, HEXAGON, STAR, ARROW_EAST, ARROW_NORTH, CLOUD

### Charts

```bash
# Add a chart from Google Sheets
ruffly-google-slides charts add abc123 0 --spreadsheet-id xyz789 -A user@example.com
ruffly-google-slides charts add abc123 0 --spreadsheet-id xyz789 --sheet-id 12345 -A user@example.com
ruffly-google-slides charts add abc123 0 --spreadsheet-id xyz789 --linking-mode NOT_LINKED_IMAGE -A user@example.com
```

### Comments

```bash
# List comments on a presentation
ruffly-google-slides comments list abc123 -A user@example.com

# Add a comment
ruffly-google-slides comments add abc123 "Please review slide 3" -A user@example.com

# Resolve a comment
ruffly-google-slides comments resolve abc123 comment-xyz -A user@example.com

# Delete a comment (see Safety Rules below)
ruffly-google-slides comments delete abc123 comment-xyz --dry-run -A user@example.com
ruffly-google-slides comments delete abc123 comment-xyz --confirm -A user@example.com
```

### Template Variables

```bash
# Create presentation from template with variable substitution
ruffly-google-slides template create abc123 --vars '{"name":"John","date":"2025-01-15"}' -A user@example.com
ruffly-google-slides template create abc123 --vars-file vars.json -A user@example.com
ruffly-google-slides template create abc123 --vars '{"company":"Acme"}' --title "Acme Report" -A user@example.com
```

Variables in templates should be formatted as `{{variable_name}}`.

### Text Extraction

```bash
# Extract all text from presentation
ruffly-google-slides text extract abc123 -A user@example.com
ruffly-google-slides text extract abc123 --format plain -A user@example.com
ruffly-google-slides text extract abc123 --with-notes -A user@example.com  # include speaker notes
```

### Batch Operations

```bash
# Execute batch requests from JSON file
ruffly-google-slides batch execute abc123xyz requests.json -A user@example.com
```

## Slide Layouts

Available predefined layouts for `--layout`:

| Layout | Description |
|--------|-------------|
| `BLANK` | Empty slide (default) |
| `TITLE` | Title slide |
| `TITLE_AND_BODY` | Title with body text |
| `TITLE_AND_TWO_COLUMNS` | Title with two columns |
| `TITLE_ONLY` | Only title placeholder |
| `SECTION_HEADER` | Section header |
| `ONE_COLUMN_TEXT` | Single column text |
| `MAIN_POINT` | Main point layout |
| `BIG_NUMBER` | Big number layout |

## Output Format

All commands output JSON:

```json
// ruffly-google-slides presentations list -A user@example.com
{
  "presentations": [
    {
      "id": "abc123xyz",
      "title": "Q4 Report",
      "url": "https://docs.google.com/presentation/d/abc123xyz/edit",
      "modified_time": "2025-01-15T10:30:00Z"
    }
  ],
  "count": 1
}

// ruffly-google-slides presentations create "New Deck" -A user@example.com
{
  "id": "new-pres-123",
  "title": "New Deck",
  "url": "https://docs.google.com/presentation/d/new-pres-123/edit"
}

// ruffly-google-slides slides list abc123xyz -A user@example.com
{
  "presentation_id": "abc123xyz",
  "slides": [
    {
      "index": 0,
      "id": "slide-abc",
      "placeholders": [
        {"type": "TITLE", "id": "title-element"},
        {"type": "BODY", "id": "body-element"}
      ]
    }
  ],
  "count": 1
}

// ruffly-google-slides slides populate abc123xyz 0 --title "Hello" -A user@example.com
{
  "populated": true,
  "slide_index": 0,
  "placeholders_filled": ["TITLE"]
}

// ruffly-google-slides text replace-all abc123xyz "old" "new" -A user@example.com
{
  "replaced": true,
  "find_text": "old",
  "replace_text": "new",
  "occurrences_changed": 5
}

// ruffly-google-slides presentations copy abc123xyz --title "My Copy" -A user@example.com
{
  "id": "copy-456",
  "title": "My Copy",
  "url": "https://docs.google.com/presentation/d/copy-456/edit",
  "source_id": "abc123xyz"
}
```

## Markdown to Slides

Generate presentations from markdown files:

```markdown
# Presentation Title

This becomes the title slide.

## Agenda

- Item 1
- Item 2
- Item 3

## Main Content

Details about the main topic.

## Conclusion

Summary and next steps.
```

Each `#` or `##` heading creates a new slide.

## Batch Request File Format

For `batch execute`, create a JSON file with request objects:

```json
[
  {
    "createSlide": {
      "slideLayoutReference": {"predefinedLayout": "TITLE_AND_BODY"}
    }
  },
  {
    "insertText": {
      "objectId": "slide-title-id",
      "text": "New Title",
      "insertionIndex": 0
    }
  }
]
```

See [Google Slides API docs](https://developers.google.com/slides/api/reference/rest/v1/presentations/batchUpdate) for request formats.

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found: ruffly-google-slides" | Run `pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[google-slides]"` |
| "gslides-api not installed" | Run `pip install gslides-api` |
| "Account not found" | Run `ruffly-google-auth add` to add an account |
| "Missing --account flag" | All API commands require `-A user@example.com` |
| "Permission denied" | Check you have access to the presentation |
| "Presentation not found" | Verify the presentation ID is correct |
| "No placeholders found" | The slide may not use a template layout |
| "Slide index out of range" | Check slide count with `slides list` command |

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
| `slides delete` | Delete a slide | `--dry-run`, `--confirm`, `--force` |
| `notes clear` | Clear speaker notes | `--dry-run`, `--confirm`, `--force` |
| `comments delete` | Delete a comment | `--dry-run`, `--confirm`, `--force` |

### Safety Flag Usage

```bash
# Preview what will happen
ruffly-google-slides slides delete abc123 0 --dry-run -A user@example.com

# Confirm the operation
ruffly-google-slides slides delete abc123 0 --confirm -A user@example.com

# Override protected resource checks (use with caution)
ruffly-google-slides slides delete abc123 0 --confirm --force -A user@example.com
```

## Tips

1. **Check placeholders first**: Use `slides list` to see available placeholders before populating
2. **Use appropriate layouts**: Choose layouts with placeholders for `populate`, use `BLANK` for custom positioning
3. **Share permissions**: Use `--role reader` for view-only, `--role writer` for edit access
4. **Slide indexing**: Slide indices start at 0 (first slide is index 0)
5. **Text replacement**: Use `text replace-all` for template-style replacements (e.g., `{{placeholder}}`)
6. **Batch operations**: For complex multi-step updates, prepare requests in JSON and use `batch execute`
7. **Copy presentations**: Use `presentations copy` to duplicate existing presentations as templates
8. **Safety first**: Always use `--dry-run` before destructive operations to preview what will change
