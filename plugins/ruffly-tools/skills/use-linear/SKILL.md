---
name: use-linear
description: Manages Linear project management operations including issues, projects, teams, initiatives, documents, and roadmaps. Use when user needs to create or update issues, track projects, manage cycles, or work with Linear data.
---

# Linear Project Management

Linear project management operations for issues, projects, teams, initiatives, and more.

## When to use this skill

- Managing issues (create, update, search, list, delete)
- Working with projects and project milestones
- Managing team workflows and cycles
- Creating and organizing initiatives and roadmaps
- Working with documents and attachments
- Managing webhooks for integrations
- Looking up users, labels, and workflow states

## Org Knowledge

Check [references/org-knowledge.md](references/org-knowledge.md) for institutional knowledge about how we use Linear. This includes:

- Special teams to exclude from general queries
- Cross-references to other tools
- Naming conventions and their meanings

Apply this knowledge when executing queries. If the knowledge seems stale or you notice patterns that should be documented, offer to update it.

## Quick Reference

| Operation | Command |
|-----------|---------|
| List issues | `ruffly-linear issues list --team TEAM` |
| Get issue | `ruffly-linear issues get TEAM-123` |
| Create issue | `ruffly-linear issues create --title "Bug" --team TEAM` |
| Update issue | `ruffly-linear issues update TEAM-123 --state STATE_ID` |
| List projects | `ruffly-linear projects list` |
| List teams | `ruffly-linear teams list` |
| Check auth | `ruffly-linear whoami` |

## Installation

```bash
# Install ruffly-linear with GraphQL client
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[linear]"

# Verify installation
ruffly-linear --help
```

## Authentication

Store your Linear API token using ruffly-credentials:

```bash
# Set up token (stored in keychain by default)
ruffly-credentials set LINEAR_API_KEY "lin_api_xxxxxxxxxx"

# Test connection
ruffly-linear test

# Check current user
ruffly-linear whoami
```

### Getting a Linear API token

1. Go to Linear: **Settings > API > Personal API keys**
2. Click **Create key**
3. Give it a name and copy the token

## Commands

### Issues

```bash
# List issues
ruffly-linear issues list
ruffly-linear issues list --team TEAM
ruffly-linear issues list --assignee USER_ID
ruffly-linear issues list --project PROJECT_ID
ruffly-linear issues list --state STATE_ID
ruffly-linear issues list --priority 1  # 0=none, 1=urgent, 2=high, 3=normal, 4=low

# Get a specific issue
ruffly-linear issues get TEAM-123
ruffly-linear issues get <issue-uuid>

# Create an issue
ruffly-linear issues create --title "Bug fix" --team TEAM
ruffly-linear issues create --title "Feature" --team TEAM --description "Details here" --priority 2
ruffly-linear issues create --title "Task" --team TEAM --assignee USER_ID --project PROJECT_ID

# Update an issue
ruffly-linear issues update TEAM-123 --title "Updated title"
ruffly-linear issues update TEAM-123 --state STATE_ID --priority 1
ruffly-linear issues update TEAM-123 --assignee USER_ID --due-date 2024-03-01

# Search issues
ruffly-linear issues search "authentication bug"
ruffly-linear issues search "feature request" --limit 50

# Delete an issue
ruffly-linear issues delete TEAM-123
ruffly-linear issues delete TEAM-123 --archive  # Archive instead of trash
```

### Projects

```bash
# List projects
ruffly-linear projects list
ruffly-linear projects list --team TEAM
ruffly-linear projects list --state started  # planned, started, paused, completed, canceled

# Get a specific project
ruffly-linear projects get <project-id>

# Create a project
ruffly-linear projects create --name "Q1 Release" --team TEAM
ruffly-linear projects create --name "Feature" --team TEAM --description "Project details" --state planned
ruffly-linear projects create --name "Sprint" --team TEAM --start-date 2024-01-01 --target-date 2024-03-01

# Update a project
ruffly-linear projects update <project-id> --name "Updated Name"
ruffly-linear projects update <project-id> --state completed
ruffly-linear projects update <project-id> --lead USER_ID --target-date 2024-06-01

# Get project statistics
ruffly-linear projects stats <project-id>

# Delete a project
ruffly-linear projects delete <project-id>
```

### Teams

```bash
# List teams
ruffly-linear teams list

# Get team details
ruffly-linear teams get TEAM
ruffly-linear teams get <team-uuid>
```

### Users

```bash
# List users
ruffly-linear users list
ruffly-linear users list --limit 100

# Get user details
ruffly-linear users get <user-id>
```

### Cycles (Sprints)

```bash
# List cycles
ruffly-linear cycles list
ruffly-linear cycles list --team TEAM

# Get current active cycle
ruffly-linear cycles current --team TEAM
```

### Labels

```bash
# List labels
ruffly-linear labels list
ruffly-linear labels list --team TEAM
```

### Workflow States

```bash
# List workflow states
ruffly-linear states list
ruffly-linear states list --team TEAM
```

### Comments

```bash
# List comments on an issue
ruffly-linear comments list TEAM-123

# Add a comment
ruffly-linear comments create TEAM-123 --body "This is my comment"
```

### Initiatives

```bash
# List initiatives
ruffly-linear initiatives list

# Get an initiative
ruffly-linear initiatives get <initiative-id>

# Create an initiative
ruffly-linear initiatives create --name "2024 Strategy"
ruffly-linear initiatives create --name "Q1 Goals" --description "Quarterly objectives" --target-date 2024-03-31

# Update an initiative
ruffly-linear initiatives update <initiative-id> --name "Updated Name"

# Delete an initiative
ruffly-linear initiatives delete <initiative-id>

# Add/remove projects
ruffly-linear initiatives add-project <initiative-id> <project-id>
ruffly-linear initiatives remove-project <relation-id>
```

### Roadmaps

```bash
# List roadmaps
ruffly-linear roadmaps list

# Get a roadmap
ruffly-linear roadmaps get <roadmap-id>

# Create a roadmap
ruffly-linear roadmaps create --name "Product Roadmap"
ruffly-linear roadmaps create --name "Engineering" --description "Technical roadmap" --owner USER_ID

# Update a roadmap
ruffly-linear roadmaps update <roadmap-id> --name "Updated Name"

# Delete (archive) a roadmap
ruffly-linear roadmaps delete <roadmap-id>
```

### Documents

```bash
# List documents
ruffly-linear documents list
ruffly-linear documents list --project PROJECT_ID

# Get a document
ruffly-linear documents get <document-id>

# Create a document
ruffly-linear documents create --title "Design Doc"
ruffly-linear documents create --title "Spec" --content "# Overview\n\nDetails..." --project PROJECT_ID

# Update a document
ruffly-linear documents update <document-id> --title "Updated Title"
ruffly-linear documents update <document-id> --content "New content"

# Search documents
ruffly-linear documents search "architecture"

# Delete a document
ruffly-linear documents delete <document-id>
```

### Attachments

```bash
# List attachments
ruffly-linear attachments list
ruffly-linear attachments list --issue TEAM-123

# Get an attachment
ruffly-linear attachments get <attachment-id>

# Create an attachment (URL)
ruffly-linear attachments create --issue TEAM-123 --title "Design" --url "https://figma.com/..."

# Delete an attachment
ruffly-linear attachments delete <attachment-id>
```

### Milestones

```bash
# List milestones
ruffly-linear milestones list
ruffly-linear milestones list --project PROJECT_ID

# Get a milestone
ruffly-linear milestones get <milestone-id>

# Create a milestone
ruffly-linear milestones create --name "MVP" --project PROJECT_ID
ruffly-linear milestones create --name "Beta" --project PROJECT_ID --target-date 2024-02-15

# Update a milestone
ruffly-linear milestones update <milestone-id> --name "Updated Name"
ruffly-linear milestones update <milestone-id> --target-date 2024-03-01

# List issues in milestone
ruffly-linear milestones issues <milestone-id>

# Add/remove issues
ruffly-linear milestones add-issue <milestone-id> TEAM-123
ruffly-linear milestones remove-issue TEAM-123

# Delete a milestone
ruffly-linear milestones delete <milestone-id>
```

### Webhooks

```bash
# List webhooks
ruffly-linear webhooks list

# Get webhook details
ruffly-linear webhooks get <webhook-id>

# Create a webhook
ruffly-linear webhooks create --url "https://example.com/webhook"
ruffly-linear webhooks create --url "https://example.com/webhook" --label "My Hook" --team TEAM
ruffly-linear webhooks create --url "https://example.com/webhook" --resource-types "Issue,Comment"

# Update a webhook
ruffly-linear webhooks update <webhook-id> --label "New Label"
ruffly-linear webhooks update <webhook-id> --enabled    # Enable
ruffly-linear webhooks update <webhook-id> --disabled   # Disable

# Delete a webhook
ruffly-linear webhooks delete <webhook-id>
```

### Connection test

```bash
# Test API connection
ruffly-linear test

# Check current user
ruffly-linear whoami
```

## Output format

All commands output JSON:

```json
// ruffly-linear issues get TEAM-123
{
  "id": "abc123",
  "identifier": "TEAM-123",
  "title": "Fix authentication bug",
  "description": "Users are being logged out unexpectedly",
  "priority": 2,
  "priorityLabel": "High",
  "state": {
    "id": "state1",
    "name": "In Progress",
    "type": "started"
  },
  "assignee": {
    "id": "user1",
    "name": "John Doe",
    "email": "john@example.com"
  },
  "team": {
    "id": "team1",
    "name": "Engineering",
    "key": "TEAM"
  },
  "url": "https://linear.app/workspace/issue/TEAM-123"
}

// ruffly-linear projects stats <project-id>
{
  "project_id": "abc123",
  "project_name": "Q1 Release",
  "total_issues": 25,
  "done_issues": 18,
  "completion_percentage": 72.0,
  "by_status": [
    {"status": "Done", "count": 18},
    {"status": "In Progress", "count": 5},
    {"status": "Backlog", "count": 2}
  ]
}
```

## Safety Flags

All destructive commands (delete, archive) support safety flags:

```bash
# Preview what would happen without making changes
ruffly-linear issues delete TEAM-123 --dry-run
ruffly-linear projects delete proj-id --dry-run

# Confirm bulk/destructive operations
ruffly-linear issues delete TEAM-123 --confirm
ruffly-linear milestones delete ms-id --confirm

# Override protected resource checks
ruffly-linear projects delete production-project --force --confirm
```

See [Safety Rules](../_shared/safety-rules.md) for complete guidelines on destructive operations.

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found: ruffly-linear" | Run `pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[linear]"` |
| "gql not installed" | Run `pip install "gql[requests]"` |
| "No Linear API token found" | Run `ruffly-credentials set LINEAR_API_KEY <your-token>` |
| "Authentication failed" | Check your token is valid; get new one from Linear Settings > API |
| "Permission denied" | Personal API keys have full access; check token wasn't revoked |
| "Rate limit exceeded" | Wait a moment and retry; Linear has generous limits |

## Integration with ruffly-credentials

The Linear utility uses ruffly-credentials for authentication. See [Handling Tool Authentication](../handling-tool-auth/SKILL.md) for complete credential management details.

```bash
# Store token in keychain (default)
ruffly-credentials set LINEAR_API_KEY "lin_api_xxxxx"

# Or store in 1Password for team sharing
ruffly-credentials set LINEAR_API_KEY "lin_api_xxxxx" --store 1password

# Check where token is stored
ruffly-credentials which LINEAR_API_KEY
```

## Caching

Reference data (teams, users, states, labels) is cached locally for faster lookups.

```bash
# Check cache status
ruffly-linear cache status

# Clear cache if data seems stale
ruffly-linear cache clear

# Force fresh data on any list command
ruffly-linear teams list --no-cache
```
