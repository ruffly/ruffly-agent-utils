# ruffly-linear

Linear project management CLI with JSON output.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

Store your Linear API key:

```bash
ruffly-credentials set "LINEAR_API_KEY" "lin_api_xxxxx" --store 1password
```

Get an API key from: https://linear.app/settings/api

## Auth Type

This utility uses **team** auth type (shared credentials via 1Password).

## Commands

### Authentication

```bash
# Check auth status
ruffly-linear whoami
```

### Issues

```bash
# List issues
ruffly-linear issues list --team TEAM
ruffly-linear issues list --state "In Progress"
ruffly-linear issues list --assignee "@me"

# Get issue details
ruffly-linear issues get TEAM-123

# Create issue
ruffly-linear issues create --title "Bug fix" --team TEAM
ruffly-linear issues create --title "Feature" --team TEAM --description "Details..."

# Update issue
ruffly-linear issues update TEAM-123 --state STATE_ID
ruffly-linear issues update TEAM-123 --assignee USER_ID

# Delete/archive issue
ruffly-linear issues delete TEAM-123 --archive
```

### Projects

```bash
# List projects
ruffly-linear projects list
ruffly-linear projects list --team TEAM

# Get project details
ruffly-linear projects get PROJECT_ID

# Get project statistics
ruffly-linear projects stats PROJECT_ID

# Create project
ruffly-linear projects create "Project Name" --team TEAM

# Delete project
ruffly-linear projects delete PROJECT_ID --confirm
```

### Teams

```bash
# List teams
ruffly-linear teams list

# Get team details
ruffly-linear teams get TEAM_ID
```

### Initiatives

```bash
# List initiatives
ruffly-linear initiatives list

# Get initiative details
ruffly-linear initiatives get INITIATIVE_ID

# Create initiative
ruffly-linear initiatives create "Q1 Goals"

# Add project to initiative
ruffly-linear initiatives add-project INITIATIVE_ID PROJECT_ID

# Remove project from initiative
ruffly-linear initiatives remove-project INITIATIVE_ID PROJECT_ID

# Delete initiative
ruffly-linear initiatives delete INITIATIVE_ID --confirm
```

### Documents

```bash
# List documents
ruffly-linear documents list

# Get document
ruffly-linear documents get DOC_ID

# Create document
ruffly-linear documents create "Title" --content "# Markdown content"

# Delete document
ruffly-linear documents delete DOC_ID --confirm
```

### Milestones

```bash
# List milestones
ruffly-linear milestones list

# Create milestone
ruffly-linear milestones create "v1.0 Release" --project PROJECT_ID

# Add issue to milestone
ruffly-linear milestones add-issue MILESTONE_ID ISSUE_ID

# Delete milestone
ruffly-linear milestones delete MILESTONE_ID --confirm
```

### Roadmaps

```bash
# List roadmaps
ruffly-linear roadmaps list

# Get roadmap
ruffly-linear roadmaps get ROADMAP_ID

# Delete roadmap
ruffly-linear roadmaps delete ROADMAP_ID --confirm
```

### Webhooks

```bash
# List webhooks
ruffly-linear webhooks list

# Create webhook
ruffly-linear webhooks create "https://example.com/webhook" --label "My Hook"

# Delete webhook
ruffly-linear webhooks delete WEBHOOK_ID --confirm
```

### Audit

```bash
# View audit log
ruffly-linear audit list --days 7
ruffly-linear audit stats
```

## Output Format

All commands output JSON:

```json
{
  "id": "abc123",
  "identifier": "TEAM-123",
  "title": "Issue title",
  "state": {
    "name": "In Progress"
  }
}
```
