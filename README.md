# ruffly-utils

CLI tools that let Claude work across your services — not just within them.

```text
You: "Prep me for my 1:1 with Sarah"

Claude: *checks Google Docs for last meeting notes*
        *pulls Sarah's recent Linear issues*
        *summarizes relevant Slack threads*
        "Here's what you should know..."
```

This works because Claude has CLI access to each service. It figures out the orchestration.

---

## What you can actually do

**Cross-service workflows:**

- Turn Linear issues into a Google Slides deck, post the link to Slack
- Summarize Zendesk tickets into a Google Doc, share it with the team
- Check calendar + Linear to prioritize your day

**Multi-account Google:**

```bash
ruffly-google-calendar events list -A work@company.com --today
ruffly-google-calendar events list -A personal@gmail.com --today
```

**Scheduled prompts:**

```bash
ruffly-scheduler create standup \
  --prompt-file prompts/standup.md \
  --schedule "0 9 * * 1-5"
```

Claude runs your prompt every weekday at 9am. No server to maintain.

**Safe bulk operations:**

```bash
ruffly-hubspot contacts delete --query "unsubscribed:true" --dry-run  # preview
ruffly-hubspot contacts delete --query "unsubscribed:true" --confirm  # execute
```

All destructive operations logged to `~/.ruffly/audit/`

---

## Why not individual MCP servers?

You could set up separate MCP servers for Google, Slack, Linear, etc. But:

- Each needs separate auth configuration
- No multi-account support (pick one Google account)
- No built-in scheduling
- No cross-server orchestration
- You're limited to what each author exposed

ruffly-utils is one coherent toolkit. Same credential system, same safety patterns, same output format. And it's Python — you can modify it.

---

## Quick start

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[all]"
ruffly-credentials --help  # verify install
```

Then set up what you need:

| Service | Guide | Time |
| ------- | ----- | ---- |
| Google Calendar, Sheets, Drive | [Google Workspace](docs/getting-started-google.md) | 20 min |
| Linear + Slack | [Linear + Slack](docs/getting-started-linear-slack.md) | 10 min |
| HubSpot CRM | [HubSpot](docs/getting-started-hubspot.md) | 10 min |
| Scheduled prompts | [Automation](docs/getting-started-automation.md) | 15 min |

New to Claude Code? Start with the [Getting Started Guide](docs/getting-started.md).

---

## Available tools

**Core:**

- `ruffly-credentials` — Unified secrets (.env → Keychain → 1Password)
- `ruffly-scheduler` — Cron-style prompt scheduling
- `ruffly-workflow` — Multi-step YAML workflows

**Google Workspace** (all support `-A email@example.com`):

- `ruffly-google-calendar` · `ruffly-google-sheets` · `ruffly-google-drive`
- `ruffly-google-mail` · `ruffly-google-docs` · `ruffly-google-slides`

**Dev & Business:**

- `ruffly-linear` · `ruffly-slack` · `ruffly-hubspot` · `ruffly-zendesk` · `ruffly-amplitude`

[Full command reference →](docs/command-reference.md)

---

## Example prompts

Once you've set up a few services:

> "Every weekday at 9am, check my Linear issues and calendar, then post my standup to #engineering."

> "I have a call with Acme Corp in 30 minutes. Pull their HubSpot activity and recent Zendesk tickets."

> "Create a Google Slides presentation from our completed Linear issues this sprint, grouped by epic."

> "Summarize this week's Zendesk tickets, identify patterns, write it up in a Google Doc, and Slack it to #support."

---

## Example workflows

Copy to `.claude/workflows/` and run with `ruffly-workflow run <name>`:

- [daily-agenda.yaml](examples/daily-agenda.yaml) — Calendar → Slack
- [linear-standup.yaml](examples/linear-standup.yaml) — Linear → standup post
- [sheets-report.yaml](examples/sheets-report.yaml) — Sheets → summary
- [hubspot-digest.yaml](examples/hubspot-daily-digest.yaml) — CRM → digest

[All examples →](examples/)

---

## Requirements

- Python 3.10+
- macOS (scheduler uses launchd; other features work on Linux)
- [Claude Code](https://claude.ai/code) recommended

---

## Docs

- [Getting Started](docs/getting-started.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Command Reference](docs/command-reference.md)

---

## Active development

This project is under active development. Expect things to change.

- **Bug or issue?** [Open an issue](https://github.com/ruffly/ruffly-agent-utils/issues)
- **Question?** [Start a discussion](https://github.com/ruffly/ruffly-agent-utils/discussions)
- **Want to contribute?** PRs welcome — see [CLAUDE.md](CLAUDE.md) for patterns

---

MIT · Andy Ruff ([@ruffly](https://github.com/ruffly))
