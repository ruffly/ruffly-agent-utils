# ruffly-google-drive

Google Drive CLI for file and folder management with JSON output.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

Complete OAuth flow to authenticate:

```bash
ruffly-google-drive auth login
```

This stores tokens in your keychain.

## Auth Type

This utility uses **user** auth type (personal Google account stored in keychain).

## Commands

### Authentication

```bash
# Login (OAuth flow)
ruffly-google-drive auth login

# Check status
ruffly-google-drive auth status

# Test connection
ruffly-google-drive test
```

### Files

```bash
# List files
ruffly-google-drive files list
ruffly-google-drive files list --folder FOLDER_ID
ruffly-google-drive files list --query "name contains 'report'"

# Get file info
ruffly-google-drive files get FILE_ID

# Upload file
ruffly-google-drive files upload ./report.pdf
ruffly-google-drive files upload ./report.pdf --folder FOLDER_ID
ruffly-google-drive files upload ./data.csv --name "Q4 Data.csv"

# Download file
ruffly-google-drive files download FILE_ID ./local-file.pdf

# Copy file
ruffly-google-drive files copy FILE_ID
ruffly-google-drive files copy FILE_ID --name "Copy of File"
ruffly-google-drive files copy FILE_ID --folder DEST_FOLDER_ID

# Move file
ruffly-google-drive files move FILE_ID FOLDER_ID

# Rename file
ruffly-google-drive files rename FILE_ID "New Name.pdf"

# Trash file
ruffly-google-drive files trash FILE_ID --confirm

# Untrash file
ruffly-google-drive files untrash FILE_ID

# Delete permanently
ruffly-google-drive files delete FILE_ID --force --confirm

# Star/unstar
ruffly-google-drive files star FILE_ID
ruffly-google-drive files unstar FILE_ID
```

### Folders

```bash
# Create folder
ruffly-google-drive folders create "New Folder"
ruffly-google-drive folders create "Subfolder" --parent PARENT_ID

# List folder contents
ruffly-google-drive files list --folder FOLDER_ID
```

### Sharing

```bash
# List permissions
ruffly-google-drive sharing list FILE_ID

# Share with user
ruffly-google-drive sharing add FILE_ID user@example.com --role reader
ruffly-google-drive sharing add FILE_ID user@example.com --role writer
ruffly-google-drive sharing add FILE_ID user@example.com --role commenter

# Share with notification
ruffly-google-drive sharing add FILE_ID user@example.com --role reader \
    --notify --message "Please review this document"

# Remove access
ruffly-google-drive sharing remove FILE_ID PERMISSION_ID --confirm

# Create shareable link
ruffly-google-drive sharing link FILE_ID --role reader
```

### Comments

```bash
# List comments
ruffly-google-drive comments list FILE_ID

# Add comment
ruffly-google-drive comments add FILE_ID "Please review section 3"

# Reply to comment
ruffly-google-drive comments reply FILE_ID COMMENT_ID "Fixed, thanks!"

# Resolve comment
ruffly-google-drive comments resolve FILE_ID COMMENT_ID

# Delete comment
ruffly-google-drive comments delete FILE_ID COMMENT_ID --confirm
```

### Revisions

```bash
# List revisions
ruffly-google-drive revisions list FILE_ID

# Get revision
ruffly-google-drive revisions get FILE_ID REVISION_ID

# Download revision
ruffly-google-drive revisions download FILE_ID REVISION_ID ./old-version.pdf

# Delete revision
ruffly-google-drive revisions delete FILE_ID REVISION_ID --confirm
```

### Shared Drives

```bash
# List shared drives
ruffly-google-drive drives list

# Get shared drive
ruffly-google-drive drives get DRIVE_ID

# Create shared drive
ruffly-google-drive drives create "Team Drive"

# Delete shared drive
ruffly-google-drive drives delete DRIVE_ID --force --confirm

# List files in shared drive
ruffly-google-drive drives files DRIVE_ID

# Manage members
ruffly-google-drive drives members list DRIVE_ID
ruffly-google-drive drives members add DRIVE_ID user@example.com --role writer
ruffly-google-drive drives members remove DRIVE_ID MEMBER_ID --confirm
```

### File Properties

```bash
# List properties
ruffly-google-drive properties list FILE_ID

# Set property
ruffly-google-drive properties set FILE_ID "status" "approved"

# Delete property
ruffly-google-drive properties delete FILE_ID "status" --confirm
```

### Changes

```bash
# List recent changes
ruffly-google-drive changes list

# Watch for changes
ruffly-google-drive changes watch --webhook "https://example.com/webhook"
```

### Export

```bash
# Export Google Doc to PDF
ruffly-google-drive export FILE_ID output.pdf --format pdf

# Export Google Sheet to CSV
ruffly-google-drive export FILE_ID output.csv --format csv

# Export Google Slides to PDF
ruffly-google-drive export FILE_ID slides.pdf --format pdf
```

### Trash

```bash
# List trash
ruffly-google-drive trash list

# Empty trash
ruffly-google-drive trash empty --force --confirm
```

### Search

```bash
# Search files
ruffly-google-drive search "quarterly report"
ruffly-google-drive search "mimeType='application/pdf'"
ruffly-google-drive search "modifiedTime > '2024-01-01'"
```

### Audit

```bash
# View audit log
ruffly-google-drive audit list --days 7
ruffly-google-drive audit stats
```

## Output Format

All commands output JSON:

```json
{
  "id": "file123",
  "name": "Report.pdf",
  "mimeType": "application/pdf",
  "webViewLink": "https://drive.google.com/file/d/file123/view",
  "parents": ["folder456"]
}
```
