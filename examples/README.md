# Example Workflows

Copy-paste workflow templates to get started quickly.

## How to Use These Examples

1. Copy the YAML file to your project's `.claude/workflows/` directory
2. Update any placeholders (email addresses, channel names, etc.)
3. Ensure you have the required credentials set up
4. Run with `ruffly-workflow run <workflow-name>`

---

## Available Examples

| Example | Description | Services Used |
|---------|-------------|---------------|
| [simple-reminder.yaml](simple-reminder.yaml) | Basic scheduled prompt | None |
| [daily-agenda.yaml](daily-agenda.yaml) | Morning calendar summary to Slack | Google Calendar, Slack |
| [linear-standup.yaml](linear-standup.yaml) | Daily standup from Linear issues | Linear, Slack |
| [sheets-report.yaml](sheets-report.yaml) | Weekly spreadsheet summary | Google Sheets, Slack |
| [hubspot-daily-digest.yaml](hubspot-daily-digest.yaml) | CRM activity summary | HubSpot, Slack |

---

## Quick Start

### 1. Simple Reminder (no credentials needed)

```bash
cp examples/simple-reminder.yaml .claude/workflows/
ruffly-workflow run simple-reminder
```

### 2. Daily Agenda (requires Google + Slack)

```bash
# Set up Google first: docs/getting-started-google.md
# Set up Slack first: docs/getting-started-linear-slack.md

cp examples/daily-agenda.yaml .claude/workflows/
# Edit the file to add your email address
ruffly-workflow run daily-agenda
```

### 3. Schedule a Workflow

```bash
ruffly-scheduler create morning-agenda \
  --prompt-file .claude/workflows/daily-agenda.yaml \
  --schedule "0 8 * * 1-5" \
  --workspace $(pwd)
```

---

## Creating Your Own Workflows

See the [Automation Guide](../docs/getting-started-automation.md) for a complete tutorial on writing workflows.

### Basic Structure

```yaml
name: my-workflow
description: What this workflow does

steps:
  - id: step_one
    skill: using-service-name
    prompt: |
      Instructions for Claude...

  - id: step_two
    depends_on: [step_one]
    skill: using-another-service
    prompt: |
      Use output from previous step: {steps.step_one.result}
```

### Passing Data Between Steps

Use `outputs` to extract data and `{steps.id.output}` to reference it:

```yaml
steps:
  - id: get_data
    skill: using-linear
    prompt: Get my issues
    outputs:
      issues:
        type: extract
        value: issues

  - id: post_data
    depends_on: [get_data]
    skill: using-slack
    prompt: |
      Post this to #channel: {steps.get_data.issues}
```

### Error Handling

Add `on_error` to send alerts when a workflow fails:

```yaml
on_error:
  skill: using-slack
  prompt: |
    Workflow failed! Error: {error}
    Post to #alerts
```
