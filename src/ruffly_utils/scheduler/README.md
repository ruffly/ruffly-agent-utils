# ruffly-scheduler

Schedule autonomous Claude Code prompts to run at specified times with catch-up support.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git#egg=ruffly-utils[scheduler]"
```

## Configuration

Uses macOS launchd for reliable execution. Schedules and history are stored in `~/.ruffly/`.

## Auth Type

This utility uses **local** storage (no external auth required). Prompts are stored in your workspace.

## Commands

### Create Schedule

```bash
# Create cron-based schedule (daily at 8am)
ruffly-scheduler create weekly-report \
  --prompt-file prompts/weekly-report.md \
  --schedule "0 8 * * 1" \
  --workspace ~/Dev/myproject

# Create one-time schedule
ruffly-scheduler create migration-task \
  --prompt-file prompts/migration.md \
  --schedule "2025-02-01T08:00:00" \
  --type once \
  --workspace ~/Dev/myproject

# With custom options
ruffly-scheduler create daily-sync \
  --prompt-file prompts/sync.md \
  --schedule "0 9 * * *" \
  --workspace ~/Dev/myproject \
  --name "Daily Data Sync" \
  --max-turns 20 \
  --timeout 60 \
  --allowed-tools "Read,Edit,Bash"
```

### List Schedules

```bash
# List all schedules
ruffly-scheduler list

# List with details
ruffly-scheduler list --verbose
```

### Get Schedule Details

```bash
ruffly-scheduler get weekly-report
```

### Update Schedule

```bash
# Update schedule expression
ruffly-scheduler update weekly-report --schedule "0 9 * * 1"

# Update name
ruffly-scheduler update weekly-report --name "Monday Report"

# Update timeout
ruffly-scheduler update weekly-report --timeout 45
```

### Enable/Disable

```bash
# Disable schedule (keeps config, stops execution)
ruffly-scheduler disable weekly-report

# Re-enable schedule
ruffly-scheduler enable weekly-report
```

### Delete Schedule

```bash
# Delete with confirmation
ruffly-scheduler delete weekly-report --confirm

# Dry run to preview
ruffly-scheduler delete weekly-report --dry-run
```

### Manual Execution

```bash
# Run schedule immediately
ruffly-scheduler run weekly-report

# Run synchronously (wait for completion)
ruffly-scheduler run weekly-report --sync
```

### Test Schedule

```bash
# Validate and dry-run (invokes Claude with --dry-run)
ruffly-scheduler test weekly-report
```

### View History

```bash
# View recent runs for all schedules
ruffly-scheduler history

# View runs for specific schedule
ruffly-scheduler history weekly-report

# Limit days
ruffly-scheduler history --days 30
ruffly-scheduler history weekly-report --days 7
```

### Status Check

```bash
# Overall health check
ruffly-scheduler status
```

## Schedule Types

### Cron (recurring)

Standard 5-field cron expressions:

```
┌───────────── minute (0-59)
│ ┌───────────── hour (0-23)
│ │ ┌───────────── day of month (1-31)
│ │ │ ┌───────────── month (1-12)
│ │ │ │ ┌───────────── day of week (0-6, Sun=0)
│ │ │ │ │
* * * * *
```

Examples:
- `0 8 * * *` - Daily at 8am
- `0 8 * * 1-5` - Weekdays at 8am
- `0 9 1 * *` - First of each month at 9am
- `30 */4 * * *` - Every 4 hours at :30

### Once (one-time)

ISO 8601 datetime:
- `2025-02-01T08:00:00` - Feb 1, 2025 at 8am

## Catch-Up Behavior

When your laptop wakes from sleep, launchd triggers missed jobs. The scheduler checks if the job is within the catch-up window (default: 6 hours):

- **Within window**: Job runs with `was_catch_up: true` in history
- **Outside window**: Job is skipped with reason `missed_window_Xh_late`

Configure per schedule:
```bash
ruffly-scheduler create myscheduler \
  --catch-up-window 12 \  # 12 hour window
  ...
```

## Prompt Files

Store prompts in your workspace (e.g., `prompts/weekly-report.md`):

```markdown
# Weekly Report

Generate a summary of Zendesk tickets from the past week.

1. Get all tickets created in the last 7 days
2. Categorize by type and priority
3. Slack the summary to #reports
```

## Storage Locations

```
~/.ruffly/
├── schedules/
│   ├── manifest.yaml          # All schedule definitions
│   └── plists/                # Generated launchd plists
├── schedule-runs/             # Execution history
│   └── <schedule-id>/
│       └── <timestamp>.json   # Individual run records
└── audit/scheduler/           # Audit logs

~/Library/LaunchAgents/
└── com.ruffly.scheduler.<id>.plist  # Symlinks to plists/
```

## Output Format

All commands output JSON:

```json
{
  "id": "weekly-report",
  "name": "Weekly Report",
  "schedule_type": "cron",
  "schedule": "0 8 * * 1",
  "enabled": true,
  "next_run": "2025-01-20T08:00:00",
  "last_run": {
    "status": "success",
    "duration_seconds": 45
  }
}
```

## Safety Features

- `--dry-run` to preview deletions
- `--confirm` required for delete operations
- Audit logging of all operations
- Protected resource checks
