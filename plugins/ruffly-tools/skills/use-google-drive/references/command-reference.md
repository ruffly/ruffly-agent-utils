# Google Drive Command Reference

Complete command reference for ruffly-google-drive. See [SKILL.md](../SKILL.md) for overview.

## Files

```bash
# List
ruffly-google-drive files list
ruffly-google-drive files list --folder folder-id
ruffly-google-drive files list --query "report" --type document
ruffly-google-drive files list --starred --shared --trashed

# Get/Upload/Download
ruffly-google-drive files get file-id-123
ruffly-google-drive files upload /path/to/file.pdf --folder folder-id
ruffly-google-drive files download file-id-123 --output local.pdf
ruffly-google-drive files download doc-id --format pdf

# Copy/Move/Rename
ruffly-google-drive files copy file-id-123 --name "Copy"
ruffly-google-drive files move file-id-123 folder-id-456
ruffly-google-drive files rename file-id-123 "new_name.pdf"

# Trash/Delete
ruffly-google-drive files trash file-id-123
ruffly-google-drive files untrash file-id-123
ruffly-google-drive files delete file-id-123 --force

# Star
ruffly-google-drive files star file-id-123
ruffly-google-drive files unstar file-id-123
```

## Folders

```bash
ruffly-google-drive folders list --parent folder-id
ruffly-google-drive folders create "New Folder" --parent parent-id
```

## Sharing

```bash
ruffly-google-drive sharing list file-id-123
ruffly-google-drive sharing add file-id-123 user@example.com --role writer
ruffly-google-drive sharing link file-id-123 --role reader
ruffly-google-drive sharing remove file-id-123 permission-id
```

## Comments & Replies

```bash
ruffly-google-drive comments list file-id-123
ruffly-google-drive comments add file-id-123 "Great work!"
ruffly-google-drive comments resolve file-id-123 comment-id
ruffly-google-drive replies add file-id-123 comment-id "Thanks!"
```

## Revisions

```bash
ruffly-google-drive revisions list file-id-123
ruffly-google-drive revisions get file-id-123 revision-id
ruffly-google-drive revisions download file-id-123 revision-id --output old.pdf
ruffly-google-drive revisions keep file-id-123 revision-id
```

## Shared Drives

```bash
ruffly-google-drive drives list
ruffly-google-drive drives get drive-id
ruffly-google-drive drives create "Team Drive"
ruffly-google-drive drives files drive-id
ruffly-google-drive members list drive-id
ruffly-google-drive members add drive-id user@example.com --role writer
```

## Changes

```bash
ruffly-google-drive changes start-token
ruffly-google-drive changes list PAGE_TOKEN --include-removed
ruffly-google-drive activity --limit 50
```

## Properties

```bash
ruffly-google-drive properties list file-id
ruffly-google-drive properties set file-id key "value"
ruffly-google-drive properties delete file-id key
```

## Export

```bash
ruffly-google-drive export formats file-id
ruffly-google-drive export file file-id pdf --output doc.pdf
ruffly-google-drive export batch folder-id pdf --output-dir ./exports/
```

## Other

```bash
ruffly-google-drive search "quarterly report"
ruffly-google-drive storage
ruffly-google-drive recent --limit 20
ruffly-google-drive trash list
ruffly-google-drive trash empty --force
```
