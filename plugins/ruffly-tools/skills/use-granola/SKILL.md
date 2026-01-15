---
name: use-granola
description: Manages Granola meeting transcripts and notes via the ruffly-granola CLI. Use when retrieving meeting notes, searching transcripts, or exporting meeting content to markdown.
---

# Granola Meeting Transcripts

Access your Granola meeting notes and transcripts via `ruffly-granola`.

## When to use this skill

Use this skill when:

- Listing or searching meeting notes
- Reading specific meeting notes or transcripts
- Exporting meeting notes to markdown
- Getting today's meetings
- Retrieving raw transcripts with speaker identification

## Prerequisites

This CLI requires the **Granola desktop app** to be installed and logged in. It reads credentials from the local app storage - there's no separate API key needed.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[granola]"
ruffly-granola --help
```

## Quick Reference

```bash
# Check if Granola credentials are available
ruffly-granola test

# List recent meeting notes
ruffly-granola notes list

# Get a specific note's content
ruffly-granola notes get <note-id> --format markdown

# Get raw transcript with speakers
ruffly-granola notes transcript <note-id>

# Search notes
ruffly-granola notes search "project planning"

# Today's meetings
ruffly-granola today

# Export to markdown file
ruffly-granola export markdown <note-id> meeting-notes.md
```

## Authentication

### How it works

`ruffly-granola` reads credentials from the Granola desktop app's local storage:
- **macOS**: `~/Library/Application Support/Granola/supabase.json`

No manual configuration needed - just install Granola and log in.

### Check status

```bash
ruffly-granola auth status
ruffly-granola test
```

### Troubleshooting auth

If authentication fails:
1. Open the Granola app
2. Log out and log back in
3. Try `ruffly-granola test` again

## Commands

### List notes

```bash
# List recent notes (default: 25)
ruffly-granola notes list

# List more notes
ruffly-granola notes list --limit 100

# Paginate through results
ruffly-granola notes list --limit 25 --offset 25

# Bypass cache for fresh data
ruffly-granola notes list --no-cache
```

### Get note details

```bash
# Get note as JSON (includes raw ProseMirror content)
ruffly-granola notes get <note-id>

# Get note as plain text
ruffly-granola notes get <note-id> --format text

# Get note as markdown
ruffly-granola notes get <note-id> --format markdown
```

### Search notes

**Note:** Search is performed client-side by fetching all notes (up to 500) and filtering locally. For large collections, this may be slow.

```bash
# Search by title or content
ruffly-granola notes search "quarterly review"

# Limit results
ruffly-granola notes search "standup" --limit 10
```

### Get raw transcript

Get the original meeting transcript with speaker identification and timestamps:

```bash
# Get transcript as JSON (with utterances, speakers, timestamps)
ruffly-granola notes transcript <note-id>

# Get formatted text output with speakers
ruffly-granola notes transcript <note-id> --format text
```

### Recent notes

```bash
# Notes from last 7 days (default)
ruffly-granola notes recent

# Notes from last 30 days
ruffly-granola notes recent --days 30
```

### Today's notes

```bash
# Get all notes from today
ruffly-granola today
```

### Export to files

```bash
# Export to markdown file
ruffly-granola export markdown <note-id> meeting-notes.md

# Include metadata as YAML frontmatter
ruffly-granola export markdown <note-id> notes.md --include-metadata

# Export to plain text
ruffly-granola export text <note-id> meeting.txt

# Get markdown without saving to file
ruffly-granola export markdown <note-id>
```

## Output Format

All commands output JSON:

```json
// ruffly-granola notes list
{
  "notes": [
    {
      "id": "abc123",
      "title": "Team Standup",
      "created_at": "2025-01-06T10:00:00Z",
      "updated_at": "2025-01-06T10:45:00Z"
    }
  ],
  "count": 1
}

// ruffly-granola notes get abc123 --format markdown
{
  "id": "abc123",
  "title": "Team Standup",
  "markdown": "# Team Standup\n\n## Discussion\n..."
}
```

### Working with jq

```bash
# Extract just the titles
ruffly-granola notes list | jq '.notes[].title'

# Get count of notes
ruffly-granola notes list | jq '.count'

# Get markdown content directly
ruffly-granola notes get <id> --format markdown | jq -r '.markdown'
```

## Common Workflows

### Find and export a meeting

```bash
# Search for the meeting
ruffly-granola notes search "product sync"

# Get the ID from results and export
ruffly-granola export markdown abc123 product-sync.md --include-metadata
```

### Get today's meeting summaries

```bash
# List today's meetings with titles
ruffly-granola today | jq -r '.notes[] | "\(.title) - \(.id)"'
```

### Batch export recent notes

```bash
# Export all notes from the last week to markdown files
for id in $(ruffly-granola notes recent --days 7 | jq -r '.notes[].id'); do
  title=$(ruffly-granola notes get "$id" | jq -r '.title' | tr ' ' '_')
  ruffly-granola export markdown "$id" "${title}.md"
done
```

## Cache Management

Results are cached locally for faster subsequent access:

```bash
# Check cache status
ruffly-granola cache status

# Clear cache
ruffly-granola cache clear

# Bypass cache for a single request
ruffly-granola notes list --no-cache
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "Granola credentials not found" | Install Granola from https://granola.ai and log in |
| "Authentication failed" / 401 | Open Granola app, log out and log back in |
| Slow searches | Use `--limit` to reduce scope; search filters locally |
| Rate limit (429) | Automatic retry with backoff; wait and retry |

## Important Notes

- **No official API**: This CLI uses the internal API that Granola's desktop app uses
- **Local credentials only**: Credentials are read from your local machine
- **Read-only**: This CLI only reads notes, it cannot create or modify them
- **macOS only**: Currently only supports macOS (where Granola stores credentials)
- **Automatic retries**: Rate limits (429) and server errors (5xx) are automatically retried with exponential backoff

## Tips

1. **Use `today` for quick access**: Get all notes from today with one command
2. **Export with metadata**: Use `--include-metadata` to get YAML frontmatter
3. **Transcript vs notes**: Use `notes transcript` for raw speaker-attributed text
4. **Format options**: Choose `json`, `text`, or `markdown` for different use cases
5. **Search limitations**: Search fetches up to 500 notes client-side - use specific terms
