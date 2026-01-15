---
name: use-google-drive
description: Use when uploading, downloading, or sharing files in Google Drive. Handles file permissions, comments, revisions, shared drives, exports to different formats, and bulk file operations.
---

# Google Drive

Google Drive operations for file management, collaboration, version history, and team drives.

## When to use this skill

Use this skill when:

- Listing, searching, or browsing files and folders
- Uploading or downloading files
- Creating, moving, copying, or renaming files/folders
- Sharing files with others
- Managing file permissions
- Working with comments and replies on files
- Viewing or restoring file revisions (version history)
- Managing shared drives (team drives) and members
- Tracking file changes and activity
- Setting custom file properties/metadata
- Exporting Google Docs/Sheets/Slides to various formats
- Bulk operations (empty trash, batch exports)

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[google-drive]"
ruffly-google-drive --help
```

## Authentication

Google Drive uses multi-account OAuth authentication. Accounts are managed via `ruffly-google-auth`:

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
ruffly-google-drive auth status

# Example: List files using a specific account
ruffly-google-drive files list -A user@example.com
```

## Quick Reference

All API commands require `--account/-A` to specify the Google account.

### Files

```bash
ruffly-google-drive files list -A user@example.com
ruffly-google-drive files list --folder folder-id --type document -A user@example.com
ruffly-google-drive files get file-id-123 -A user@example.com
ruffly-google-drive files upload /path/file.pdf --folder folder-id -A user@example.com
ruffly-google-drive files download file-id --output local.pdf -A user@example.com
ruffly-google-drive files copy file-id --name "Copy" -A user@example.com
ruffly-google-drive files move file-id folder-id -A user@example.com
ruffly-google-drive files rename file-id "new_name.pdf" -A user@example.com
ruffly-google-drive files trash file-id -A user@example.com
ruffly-google-drive files delete file-id --force -A user@example.com
```

### Folders

```bash
ruffly-google-drive folders list --parent folder-id -A user@example.com
ruffly-google-drive folders create "New Folder" --parent parent-id -A user@example.com
```

### Sharing

```bash
ruffly-google-drive sharing list file-id -A user@example.com
ruffly-google-drive sharing add file-id user@example.com --role writer -A user@example.com
ruffly-google-drive sharing link file-id --role reader -A user@example.com
ruffly-google-drive sharing remove file-id permission-id -A user@example.com
```

### Comments & Replies

```bash
ruffly-google-drive comments list file-id -A user@example.com
ruffly-google-drive comments add file-id "Great work!" -A user@example.com
ruffly-google-drive comments resolve file-id comment-id -A user@example.com
ruffly-google-drive replies add file-id comment-id "Thanks!" -A user@example.com
```

### Revisions

```bash
ruffly-google-drive revisions list file-id -A user@example.com
ruffly-google-drive revisions download file-id revision-id --output old.pdf -A user@example.com
ruffly-google-drive revisions keep file-id revision-id -A user@example.com
```

### Shared Drives

```bash
ruffly-google-drive drives list -A user@example.com
ruffly-google-drive drives create "Team Drive" -A user@example.com
ruffly-google-drive drives files drive-id -A user@example.com
ruffly-google-drive members list drive-id -A user@example.com
ruffly-google-drive members add drive-id user@example.com --role writer -A user@example.com
```

### Changes & Activity

```bash
ruffly-google-drive changes start-token -A user@example.com
ruffly-google-drive changes list PAGE_TOKEN --include-removed -A user@example.com
ruffly-google-drive activity --limit 50 -A user@example.com
```

### Properties, Search, Export

```bash
ruffly-google-drive properties set file-id key "value" -A user@example.com
ruffly-google-drive search "quarterly report" -A user@example.com
ruffly-google-drive export file doc-id pdf --output doc.pdf -A user@example.com
ruffly-google-drive export batch folder-id pdf --output-dir ./exports/ -A user@example.com
```

For complete command reference, see [Command Reference](references/command-reference.md).

## Output Format

All commands output JSON:

```json
// ruffly-google-drive files list -A user@example.com
{
  "files": [
    {
      "id": "file-123",
      "name": "document.pdf",
      "mime_type": "application/pdf",
      "size": "1024",
      "modified_time": "2025-01-16T10:00:00Z",
      "web_view_link": "https://drive.google.com/file/d/file-123/view",
      "shared": true
    }
  ],
  "count": 1
}

// ruffly-google-drive revisions list file-123 -A user@example.com
{
  "file_id": "file-123",
  "revisions": [
    {
      "id": "revision-789",
      "modified_time": "2025-01-16T10:00:00Z",
      "modified_by": "Jane Doe",
      "keep_forever": false
    }
  ],
  "count": 1
}
```

## Reference Tables

### File Types

| Type | Description |
|------|-------------|
| `folder` | Folders |
| `document` / `doc` | Google Docs |
| `spreadsheet` / `sheet` | Google Sheets |
| `presentation` / `slides` | Google Slides |

### Sharing Roles

| Role | Description |
|------|-------------|
| `reader` | View only (default) |
| `commenter` | View and comment |
| `writer` | View, comment, and edit |
| `fileOrganizer` | Manage files in shared drives |
| `organizer` | Full access (for shared drives) |

### Export Formats

| Google Docs | Google Sheets | Google Slides |
|-------------|---------------|---------------|
| pdf, docx, odt, rtf, txt, html, epub | xlsx, ods, pdf, csv, tsv, html | pptx, odp, pdf, txt |

## Safety for Destructive Operations

Destructive commands support safety flags. See [Safety Rules](../_shared/safety-rules.md).

```bash
ruffly-google-drive files delete file-id --dry-run -A user@example.com
ruffly-google-drive files delete file-id --confirm -A user@example.com
ruffly-google-drive trash empty --force --confirm -A user@example.com
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found" | `pip install "git+...#egg=ruffly-utils[google-drive]"` |
| "Account not found" | Run `ruffly-google-auth add` to add an account |
| "Missing --account flag" | All API commands require `-A user@example.com` |
| "Permission denied" | Check your access to the file/folder |
| "Quota exceeded" | Check storage with `storage` command |
| "Cannot delete head revision" | The most recent revision cannot be deleted |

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

See [Handling Tool Authentication](../use-tool-auth/SKILL.md) for details.

## Tips

1. **Use file IDs**: Most commands use file/folder IDs (found in URLs or list output)
2. **Root folder**: Omit `--folder` to list files in root/My Drive
3. **Search syntax**: Search uses Google Drive's full-text search
4. **Starred files**: Use star to bookmark important files for quick access
5. **Google Docs export**: Use `export file` for fine-grained export control
6. **Batch operations**: Use `export batch` to export multiple files at once
7. **Track changes**: Use `changes start-token` once, then `changes list` periodically
8. **Version history**: Use revisions to view or restore previous versions
9. **File properties**: Store custom metadata without modifying file contents
