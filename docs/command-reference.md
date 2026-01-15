# Command Reference

Complete list of all ruffly-utils commands.

## Core Utilities

| Command | Description | Setup Guide |
|---------|-------------|-------------|
| `ruffly-credentials` | Unified credential management | [Getting Started](getting-started.md) |
| `ruffly-onepassword` | 1Password CLI wrapper | [Getting Started](getting-started.md) |
| `ruffly-update` | Check for and apply updates | Built-in |

## Google Workspace

All Google commands require the `-A/--account` flag to specify which Google account to use.

| Command | Description | Example |
|---------|-------------|---------|
| `ruffly-google-auth` | Manage Google accounts | `ruffly-google-auth add` |
| `ruffly-google-calendar` | Calendar events | `ruffly-google-calendar events list -A you@gmail.com` |
| `ruffly-google-sheets` | Spreadsheets | `ruffly-google-sheets read SHEET_ID "A1:C10" -A you@gmail.com` |
| `ruffly-google-docs` | Documents | `ruffly-google-docs get DOC_ID -A you@gmail.com` |
| `ruffly-google-drive` | File management | `ruffly-google-drive list -A you@gmail.com` |
| `ruffly-google-mail` | Gmail | `ruffly-google-mail messages list -A you@gmail.com` |
| `ruffly-google-slides` | Presentations | `ruffly-google-slides get PRESENTATION_ID -A you@gmail.com` |

**Setup:** [Google Workspace Guide](getting-started-google.md)

## Project Management

| Command | Description | Example |
|---------|-------------|---------|
| `ruffly-linear` | Linear issues & projects | `ruffly-linear issues list --team TEAM` |

**Setup:** [Linear + Slack Guide](getting-started-linear-slack.md)

## Communication

| Command | Description | Example |
|---------|-------------|---------|
| `ruffly-slack` | Slack messaging | `ruffly-slack messages send "#channel" "Hello"` |

**Setup:** [Linear + Slack Guide](getting-started-linear-slack.md)

## CRM & Support

| Command | Description | Example |
|---------|-------------|---------|
| `ruffly-hubspot` | HubSpot CRM | `ruffly-hubspot contacts list` |
| `ruffly-zendesk` | Zendesk support | `ruffly-zendesk tickets list` |

## Analytics

| Command | Description | Example |
|---------|-------------|---------|
| `ruffly-amplitude` | Amplitude analytics | `ruffly-amplitude events query` |
| `ruffly-bigquery` | BigQuery data warehouse | `ruffly-bigquery query "SELECT * FROM dataset.table"` |

## Automation

| Command | Description | Example |
|---------|-------------|---------|
| `ruffly-scheduler` | Schedule Claude Code prompts | `ruffly-scheduler create daily-report --prompt "..." --schedule "0 9 * * *"` |
| `ruffly-hookdeck` | Webhook event triggers | `ruffly-hookdeck connections list` |
| `ruffly-workflow` | Workflow orchestration | `ruffly-workflow run workflow.yaml` |

**Setup:** [Automation Guide](getting-started-automation.md)

## Other

| Command | Description | Example |
|---------|-------------|---------|
| `ruffly-granola` | Meeting transcripts | `ruffly-granola meetings list` |
| `ruffly-chrome` | Browser automation (CDP) | `ruffly-chrome navigate "https://example.com"` |

---

## Common Flags

Most commands support these standard flags:

| Flag | Description |
|------|-------------|
| `--help` | Show help and available subcommands |
| `--dry-run` | Preview what would happen without making changes |
| `--confirm` | Confirm bulk operations |
| `--force` | Override safety checks |

## Output Format

All commands output JSON for easy parsing:

```bash
ruffly-credentials get "API_KEY" | jq '.value'
```

---

## Getting Help for a Command

Every command has built-in help:

```bash
# Top-level help
ruffly-credentials --help

# Subcommand help
ruffly-credentials get --help

# List subcommands
ruffly-linear issues --help
```

---

## Detailed Documentation

Each utility has its own README with full documentation:

- [ruffly-credentials](../src/ruffly_utils/credentials/README.md)
- [ruffly-linear](../src/ruffly_utils/linear/README.md)
- [ruffly-slack](../src/ruffly_utils/slack/README.md)
- [ruffly-scheduler](../src/ruffly_utils/scheduler/README.md)
- [ruffly-workflows](../src/ruffly_utils/workflows/README.md)
- [ruffly-google-calendar](../src/ruffly_utils/google_calendar/README.md)
- [ruffly-zendesk](../src/ruffly_utils/zendesk/README.md)
