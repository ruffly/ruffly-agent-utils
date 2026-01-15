# ruffly-workflow

Declarative workflow orchestration for Claude Code. Chain skills, CLIs, and prompts into multi-step automations with dependency management, triggers, and error handling.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

Workflows are defined in YAML files stored in `.claude/workflows/` (project) or `~/.ruffly/workflows/` (global). Run history is stored in `~/.ruffly/workflow-runs/`.

## Auth Type

This utility uses **local** storage (no external auth required). Individual workflow steps may invoke skills that require credentials.

## Commands

### List Workflows

```bash
ruffly-workflow list
ruffly-workflow list --verbose
```

### Get Workflow Details

```bash
ruffly-workflow get weekly-sync
```

### Validate Workflow

```bash
ruffly-workflow validate weekly-sync
```

### Run Workflow

```bash
# Run workflow
ruffly-workflow run weekly-sync

# With inputs
ruffly-workflow run weekly-sync --input customer_id=12345

# Dry run (preview without executing)
ruffly-workflow run weekly-sync --dry-run

# Resume failed run
ruffly-workflow resume weekly-sync --run-id 2025-01-20T08-00-00
```

### View History

```bash
# All workflows
ruffly-workflow history

# Specific workflow
ruffly-workflow history weekly-sync --days 30
```

### Status and Cleanup

```bash
ruffly-workflow status
ruffly-workflow cleanup --days 30 --confirm
```

## YAML Reference

```yaml
name: my-workflow
description: What this workflow does

trigger:
  schedule: "0 8 * * *"  # Cron expression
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

## Storage Locations

```
.claude/workflows/          # Project-local definitions
~/.ruffly/workflows/          # Global definitions
~/.ruffly/workflow-runs/      # Run history
```

## Output Format

All commands output JSON:

```json
{
  "name": "weekly-sync",
  "description": "Sync data weekly",
  "trigger": {"schedule": "0 8 * * 1"},
  "steps": 3,
  "last_run": {
    "status": "success",
    "duration_seconds": 120
  }
}
```

## Related

- [ruffly-scheduler](../scheduler/README.md) - Schedule workflow execution
- [ruffly-hookdeck](../hookdeck/README.md) - Trigger workflows from webhooks
