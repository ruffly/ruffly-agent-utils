# Getting Started: Automation

Schedule Claude Code prompts to run automatically and create multi-step workflows.

**Time required:** ~15 minutes

## What You'll Set Up

By the end of this guide, you'll be able to:
- Schedule Claude to run tasks on a recurring schedule
- Create multi-step workflows that chain tools together
- Run automated tasks without manual intervention

## Requirements

- macOS (scheduler uses launchd)
- Claude Code installed and working
- ruffly-utils installed

No external accounts or credentials needed for the scheduler itself—though individual tasks may use credentials for services like Slack or Linear.

---

## Part 1: Scheduling Claude Prompts

The scheduler runs Claude Code prompts at specified times—like cron for AI.

### Your First Scheduled Task

Let's create a simple daily reminder.

**Step 1: Create a prompt file**

Create a file in your project (e.g., `prompts/daily-reminder.md`):

```markdown
Print "Good morning! Time to check your tasks." to the console.
```

**Step 2: Create the schedule**

```bash
ruffly-scheduler create morning-reminder \
  --prompt-file prompts/daily-reminder.md \
  --schedule "0 9 * * *" \
  --workspace ~/Dev/myproject
```

This runs every day at 9:00 AM.

**Step 3: Verify it was created**

```bash
ruffly-scheduler list
```

You should see your schedule with `next_run` showing the next execution time.

### Test It Immediately

Don't want to wait until 9am? Run it now:

```bash
ruffly-scheduler run morning-reminder
```

### View Run History

```bash
ruffly-scheduler history morning-reminder
```

---

## Cron Schedule Examples

The scheduler uses standard 5-field cron expressions:

```
┌───────────── minute (0-59)
│ ┌───────────── hour (0-23)
│ │ ┌───────────── day of month (1-31)
│ │ │ ┌───────────── month (1-12)
│ │ │ │ ┌───────────── day of week (0-6, Sun=0)
│ │ │ │ │
* * * * *
```

| Schedule | Expression |
|----------|------------|
| Daily at 8am | `0 8 * * *` |
| Weekdays at 9am | `0 9 * * 1-5` |
| Every Monday at 8am | `0 8 * * 1` |
| First of month at 10am | `0 10 1 * *` |
| Every 4 hours | `0 */4 * * *` |
| Every 30 minutes | `*/30 * * * *` |

---

## A Real Example: Daily Standup

Create a prompt that posts your Linear standup to Slack:

**prompts/standup.md:**
```markdown
Generate my daily standup and post it to Slack.

1. Use ruffly-linear to get my issues:
   - Issues I completed yesterday (state: Done, updated in last 24h)
   - Issues I'm working on today (state: In Progress)

2. Format as a standup message:
   **Yesterday:** [completed issues]
   **Today:** [in progress issues]
   **Blockers:** None (or ask me if there are any)

3. Post to #engineering-standup using ruffly-slack
```

**Create the schedule:**
```bash
ruffly-scheduler create daily-standup \
  --prompt-file prompts/standup.md \
  --schedule "0 9 * * 1-5" \
  --workspace ~/Dev/myproject
```

---

## Part 2: Multi-Step Workflows

Workflows let you chain multiple steps together with dependencies, variables, and error handling.

### Where Workflows Live

Workflows are YAML files stored in:
- `.claude/workflows/` (project-specific)
- `~/.ruffly/workflows/` (global)

### Your First Workflow

Create `.claude/workflows/hello-workflow.yaml`:

```yaml
name: hello-workflow
description: A simple test workflow

steps:
  - id: greeting
    skill: general
    prompt: |
      Print "Hello from my first workflow!" to the console.
```

**Run it:**
```bash
ruffly-workflow run hello-workflow
```

### A Real Workflow: Calendar to Slack

Create `.claude/workflows/daily-agenda.yaml`:

```yaml
name: daily-agenda
description: Post today's calendar to Slack each morning

steps:
  - id: get_events
    skill: using-google-calendar
    prompt: |
      Get today's calendar events for andy@example.com.
      Format as a bullet list with time and title.
    outputs:
      agenda:
        type: extract
        value: agenda

  - id: post_to_slack
    skill: using-slack
    depends_on: [get_events]
    prompt: |
      Send this message to #daily-standup:

      Good morning! Here's today's agenda:
      <<<agenda>>>{steps.get_events.agenda}<<</agenda>>>
```

**Run it:**
```bash
ruffly-workflow run daily-agenda
```

### Workflow Features

**Dependencies:** Steps run in order based on `depends_on`:
```yaml
steps:
  - id: step1
    # ...

  - id: step2
    depends_on: [step1]  # Waits for step1 to complete
```

**Variables:** Pass data between steps:
```yaml
steps:
  - id: get_data
    outputs:
      count:
        type: extract
        value: count  # Claude outputs: <<<count>>>42<<</count>>>

  - id: use_data
    depends_on: [get_data]
    prompt: |
      The count is {steps.get_data.count}
```

**Inputs:** Accept parameters when running:
```yaml
inputs:
  - name: customer_id
    type: string
    required: true

steps:
  - id: lookup
    prompt: |
      Look up customer {inputs.customer_id}
```

Run with: `ruffly-workflow run my-workflow --input customer_id=12345`

**Error Handling:** Send alerts on failure:
```yaml
on_error:
  skill: using-slack
  prompt: |
    Workflow "{name}" failed at step "{failed_step}": {error}
    Post this to #alerts
```

---

## Combining Scheduler + Workflows

Schedule a workflow to run automatically:

```bash
ruffly-scheduler create morning-agenda \
  --prompt-file .claude/workflows/daily-agenda.yaml \
  --schedule "0 8 * * 1-5" \
  --workspace ~/Dev/myproject
```

Or reference the workflow in your prompt:
```markdown
# prompts/run-agenda.md
Run the daily-agenda workflow using ruffly-workflow run daily-agenda
```

---

## Managing Schedules

```bash
# List all schedules
ruffly-scheduler list

# View details
ruffly-scheduler get daily-standup

# Pause a schedule
ruffly-scheduler disable daily-standup

# Resume
ruffly-scheduler enable daily-standup

# Update schedule time
ruffly-scheduler update daily-standup --schedule "0 10 * * 1-5"

# Delete
ruffly-scheduler delete daily-standup --confirm
```

---

## Catch-Up Behavior

If your laptop is asleep when a scheduled task should run, the scheduler catches up when you wake it:

- **Within 6 hours:** Task runs immediately
- **Over 6 hours late:** Task is skipped (to avoid running stale tasks)

Configure the window:
```bash
ruffly-scheduler create my-task \
  --catch-up-window 12 \  # 12 hour window
  ...
```

---

## Troubleshooting

### Scheduled jobs not running

Check if the launch agent is loaded:
```bash
ruffly-scheduler status
launchctl list | grep ruffly
```

Reload if needed:
```bash
launchctl unload ~/Library/LaunchAgents/com.ruffly.scheduler.*.plist
launchctl load ~/Library/LaunchAgents/com.ruffly.scheduler.*.plist
```

### "Workspace not found"

The workspace path in your schedule doesn't exist.

**Fix:** Update with the correct path:
```bash
ruffly-scheduler update my-task --workspace /correct/path
```

### Workflow step failing

Run with dry-run to see what would happen:
```bash
ruffly-workflow run my-workflow --dry-run
```

Check the history for error details:
```bash
ruffly-workflow history my-workflow
```

---

## Next Steps

- [Example Workflows](../examples/) - Copy-paste workflow templates
- [Google Workspace Setup](getting-started-google.md) - Add calendar integration
- [Linear + Slack Setup](getting-started-linear-slack.md) - Add project management
