---
name: use-workflows
description: Declarative workflow orchestration for Claude Code. Use when user needs to chain multiple CLI operations, create repeatable multi-step automations, or define pipelines with dependencies between steps.
---

# Managing Workflows

Define multi-step automations in YAML that execute skills, CLIs, and prompts in sequence with dependency management.

## When to use this skill

- Chaining multiple ruffly-* CLI operations together
- Creating repeatable multi-step automations
- Defining workflows triggered by webhooks or schedules
- Setting up complex pipelines with dependencies between steps
- Building automations that pass data between steps

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git"
ruffly-workflow --help
```

## Quick Start

```yaml
# .claude/workflows/weekly-sync.yaml
name: use-workflows
description: Sync data from HubSpot to Linear weekly

trigger:
  schedule: "0 8 * * 1"

steps:
  - id: export_deals
    skill: using-hubspot
    prompt: |
      Export deals updated in last 7 days to $WORKFLOW_OUTPUT_DIR/deals.csv
    outputs:
      deals_file:
        type: file
        path: deals.csv

  - id: create_issues
    skill: using-linear
    depends_on: [export_deals]
    prompt: |
      Read {steps.export_deals.deals_file} and create issues for follow-ups.
```

## Commands

```bash
# List workflows
ruffly-workflow list

# View details
ruffly-workflow get weekly-sync

# Validate
ruffly-workflow validate weekly-sync

# Run
ruffly-workflow run weekly-sync
ruffly-workflow run weekly-sync --input week_offset=1
ruffly-workflow run weekly-sync --dry-run

# Resume failed run
ruffly-workflow resume weekly-sync --run-id 2025-01-20T08-00-00

# History
ruffly-workflow history
ruffly-workflow history weekly-sync --days 30

# Status and cleanup
ruffly-workflow status
ruffly-workflow cleanup --days 30 --confirm
```

## YAML Reference

```yaml
name: use-workflows
description: What this workflow does

trigger:
  schedule: "0 8 * * *"  # Cron
  # OR
  webhook:
    source: stripe
    event: payment.success

inputs:
  - name: customer_id
    type: string
    required: true

steps:
  - id: step_one
    skill: using-hubspot
    prompt: |
      Do something with {inputs.customer_id}
    outputs:
      result:
        type: extract
        value: result

  - id: step_two
    skill: using-linear
    depends_on: [step_one]
    timeout: 600
    prompt: |
      Use {steps.step_one.result}

on_error:
  skill: using-slack
  prompt: |
    Workflow failed at {failed_step}: {error}
```

## Variable Interpolation

| Pattern | Description |
|---------|-------------|
| `{inputs.name}` | Workflow input |
| `{steps.step_id.output}` | Previous step output |
| `{trigger.data.path}` | Webhook payload value |
| `$WORKFLOW_OUTPUT_DIR` | Step output directory |

## Output Types

**Extract** - Parse from Claude's response:
```yaml
outputs:
  count:
    type: extract
    value: count
```
Claude outputs: `<<<count>>>42<<</count>>>`

**File** - Reference saved file:
```yaml
outputs:
  report:
    type: file
    path: report.csv
```

## Storage

| Path | Purpose |
|------|---------|
| `.claude/workflows/` | Local definitions |
| `~/.ruffly/workflows/` | Global definitions |
| `~/.ruffly/workflow-runs/` | Run history |

## Related Skills

- [Managing Task Scheduler](../using-scheduler/SKILL.md) - Schedule workflows
- [Managing Webhook Events](../using-hookdeck/SKILL.md) - Trigger from webhooks
