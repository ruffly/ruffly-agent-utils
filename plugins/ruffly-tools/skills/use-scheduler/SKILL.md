---
name: use-scheduler
description: Manages scheduled Claude Code prompt execution including jobs, schedules, run history, and launchd integration. Use when user needs to schedule recurring tasks, set up automated prompts, view run history, or manage cron-based automation.
---

# Managing Task Scheduler

Schedule autonomous Claude Code prompts to run at specified times with catch-up support for missed jobs.

## When to use this skill

- Creating scheduled tasks that run Claude Code prompts automatically
- Setting up recurring reports or analyses (daily, weekly, monthly)
- Scheduling one-time tasks for future execution
- Viewing run history and execution status
- Testing and validating scheduled prompts before enabling
- Managing launchd integration for reliable local scheduling

## Installation

```bash
# Install with scheduler dependencies
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[scheduler]"

# Verify installation
ruffly-scheduler --help
```

## Core Concepts

### Schedule Types

- **Cron**: Recurring schedules using cron expressions (e.g., `0 8 * * 1-5` for weekdays at 8am)
- **Once**: One-time execution at a specific datetime

### Prompt Files

Prompts are stored in separate `.md` files in the workspace, referenced by the schedule manifest. This keeps prompts version-controlled and easy to edit.

### Catch-Up Window

If your laptop is closed when a job is scheduled, it runs when opened (within a configurable window, default 6 hours).

### launchd Integration

On macOS, schedules are installed into launchd for reliable execution even when the terminal isn't open.

## Quick Start

```bash
# Create a prompt file in your workspace
cat > prompts/weekly-report.md << 'EOF'
Get Zendesk tickets from last week, categorize by feature,
save report to ~/reports/zendesk-$(date +%Y-%m-%d).md,
and slack me the summary in #reports
EOF

# Create a weekly schedule
ruffly-scheduler create weekly-report \
  --prompt-file prompts/weekly-report.md \
  --schedule "0 8 * * 1" \
  --workspace /path/to/project \
  --name "Weekly Zendesk Report"

# Test before enabling
ruffly-scheduler test weekly-report

# Check status
ruffly-scheduler status

# View history
ruffly-scheduler history weekly-report
```

## Commands

### Creating Schedules

```bash
# Create with inline prompt (creates prompts/<id>.md automatically)
ruffly-scheduler create my-task \
  --prompt "Run tests and report failures to Slack" \
  --schedule "0 9 * * *" \
  --workspace ~/Dev/myproject

# Create with prompt file
ruffly-scheduler create weekly-analysis \
  --prompt-file prompts/weekly-analysis.md \
  --schedule "0 8 * * 1" \
  --workspace ~/Dev/project \
  --name "Weekly Analysis" \
  --description "Analyzes metrics and generates report"

# Create one-time schedule
ruffly-scheduler create migration-check \
  --prompt-file prompts/migration.md \
  --schedule "2025-02-01T03:00:00" \
  --workspace ~/Dev/project

# Create with custom options
ruffly-scheduler create complex-task \
  --prompt-file prompts/complex.md \
  --schedule "30 */4 * * *" \
  --workspace ~/Dev/project \
  --allowed-tools "ruffly-linear,ruffly-slack,Read,Edit,Bash" \
  --max-turns 20 \
  --timeout 60 \
  --catch-up-window 12
```

### Listing and Viewing

```bash
# List all schedules
ruffly-scheduler list

# List only enabled schedules
ruffly-scheduler list --enabled

# Get schedule details
ruffly-scheduler get weekly-report
```

### Managing Schedules

```bash
# Update schedule options
ruffly-scheduler update weekly-report --schedule "0 9 * * 1"
ruffly-scheduler update weekly-report --max-turns 15
ruffly-scheduler update weekly-report --name "New Name"

# Enable/disable
ruffly-scheduler enable weekly-report
ruffly-scheduler disable weekly-report

# Delete (requires confirmation)
ruffly-scheduler delete weekly-report --confirm
```

### Testing and Running

```bash
# Test configuration (validates and does dry-run Claude invocation)
ruffly-scheduler test weekly-report

# Manually trigger now
ruffly-scheduler run weekly-report

# Run synchronously and see output
ruffly-scheduler run weekly-report --sync
```

### History and Status

```bash
# View overall status
ruffly-scheduler status

# View all run history (last 7 days)
ruffly-scheduler history

# View history for specific schedule
ruffly-scheduler history weekly-report --days 30

# Filter by status
ruffly-scheduler history --status error
ruffly-scheduler history --status success

# Get specific run details
ruffly-scheduler history weekly-report --run-id abc12345
```

### Maintenance

```bash
# Clean up old run history
ruffly-scheduler cleanup --days 90

# Preview cleanup
ruffly-scheduler cleanup --days 90 --dry-run
```

## Cron Expression Examples

| Expression | Description |
|------------|-------------|
| `0 8 * * *` | Daily at 8:00 AM |
| `0 8 * * 1-5` | Weekdays at 8:00 AM |
| `0 8 * * 1` | Mondays at 8:00 AM |
| `0 17 * * 5` | Fridays at 5:00 PM |
| `30 9 1 * *` | 1st of month at 9:30 AM |
| `0 */4 * * *` | Every 4 hours |
| `0 8,12,17 * * *` | 8 AM, 12 PM, 5 PM daily |

## Output Format

```json
{
  "schedules": [
    {
      "id": "weekly-report",
      "name": "Weekly Zendesk Report",
      "schedule_type": "cron",
      "schedule": "0 8 * * 1",
      "enabled": true,
      "launchd_loaded": true,
      "next_run": "2025-01-20T08:00:00",
      "description": "Mondays at 8:00 AM"
    }
  ],
  "count": 1
}
```

## Storage Locations

| Path | Purpose |
|------|---------|
| `~/.ruffly/schedules/manifest.yaml` | All schedule definitions |
| `~/.ruffly/schedules/plists/` | Generated launchd plist files |
| `~/.ruffly/schedule-runs/<id>/` | Run history (JSON per run) |
| `~/Library/LaunchAgents/com.ruffly.scheduler.*.plist` | Symlinks to plists |

## Writing Effective Prompts

Scheduled prompts must be **fully autonomous** - they run without human interaction. Guidelines:

1. **Be specific about outputs**: Where to save files, which Slack channel, etc.
2. **Handle errors gracefully**: Include fallback behavior in the prompt
3. **Don't require interaction**: No confirmation prompts or user input
4. **Use available tools**: Reference ruffly-* CLIs and standard tools

Example prompt:

```markdown
# Weekly Zendesk Analysis

1. Use ruffly-zendesk to get all tickets opened in the last 7 days
2. Categorize tickets by the feature they relate to
3. Generate a markdown summary with:
   - Total ticket count
   - Breakdown by feature
   - Top 5 most common issues
4. Save the report to ~/reports/zendesk-$(date +%Y-%m-%d).md
5. Use ruffly-slack to send a summary to #support-metrics channel

If any step fails, log the error and continue with remaining steps.
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Schedule not running | Check `ruffly-scheduler status` for launchd issues |
| Job shows as "skipped" | Laptop was closed too long (outside catch-up window) |
| Claude not found | Ensure `claude` CLI is in PATH |
| Auth failures | Check credentials with `ruffly-credentials which <KEY>` |
| Prompt file not found | Verify path is relative to workspace |

## Safety

Destructive operations (delete) require `--confirm` flag. See [Safety Rules](../_shared/safety-rules.md).

## Related Skills

- [Routing Task Automation](../scheduling-tasks/SKILL.md) - Decide between scheduler and hookdeck
- [Managing Webhook Events](../using-hookdeck/SKILL.md) - Event-triggered automation
- [Handling Tool Auth](../handling-tool-auth/SKILL.md) - Credential management for scheduled tasks
- [Using Slack](../using-slack/SKILL.md) - Sending notifications from scheduled tasks
