# Getting Started with ruffly-utils

This guide will take you from zero to a working setup in about 10 minutes.

## What is ruffly-utils?

**ruffly-utils** is a collection of command-line tools that let AI assistants (like Claude) interact with your services—Google Calendar, Slack, Linear, and more.

Think of it this way: when you use [Claude Code](https://claude.ai/code) (Anthropic's AI coding assistant), Claude can read your files and run commands. With ruffly-utils, Claude can also:

- Check your calendar and tell you what's coming up
- Send messages to Slack on your behalf
- Create and manage Linear issues
- Read and write Google Sheets
- Run automated workflows on a schedule

**You stay in control.** Claude asks permission before doing anything, and you can review every action.

## Prerequisites

Before you start, make sure you have:

### 1. Python 3.10 or newer

Check your version:
```bash
python3 --version
```

If you need to install Python:
- **macOS:** `brew install python@3.12`
- **Ubuntu/Debian:** `sudo apt install python3`
- **Windows:** Download from [python.org](https://www.python.org/downloads/)

### 2. pip (Python package manager)

Verify pip is installed:
```bash
pip3 --version
```

### 3. Claude Code (recommended)

While you can use ruffly-utils standalone, it's designed to work with Claude Code. If you don't have it yet:
- Install from: https://claude.ai/code
- Or run: `npm install -g @anthropic-ai/claude-code`

### 4. macOS (for some features)

The credential manager uses macOS Keychain by default. Linux users can use `.env` files or 1Password instead.

---

## Installation

Install all utilities with a single command:

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[all]"
```

Verify the installation:

```bash
ruffly-credentials --help
```

You should see the help text for the credential manager.

<details>
<summary>Having trouble? Click here for common fixes</summary>

**"command not found"**
Your Python scripts directory might not be in PATH. Try:
```bash
python3 -m ruffly_utils.credentials --help
```

**Permission denied**
Try installing with `--user`:
```bash
pip install --user "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[all]"
```

**Still stuck?** See the [Troubleshooting Guide](troubleshooting.md).
</details>

---

## Your First Command: Credentials

Before using services like Slack or Linear, you'll need to store API keys. Let's practice with a test credential.

### What are credentials?

Credentials are secret values (API keys, tokens, passwords) that prove you're authorized to use a service. For example:
- A **Linear API key** lets you create issues
- A **Slack token** lets you send messages
- **Google OAuth tokens** let you access your calendar

ruffly-utils stores these securely in macOS Keychain (not in plain text files).

### Store a test credential

```bash
ruffly-credentials set "TEST_KEY" "my-secret-value"
```

You should see:
```json
{
  "name": "TEST_KEY",
  "store": "keychain",
  "created": true
}
```

### Retrieve it

```bash
ruffly-credentials get "TEST_KEY"
```

Output:
```json
{
  "name": "TEST_KEY",
  "store": "keychain",
  "value": "my-secret-value"
}
```

### Check where credentials are stored

```bash
ruffly-credentials which "TEST_KEY"
```

### Clean up the test

```bash
ruffly-credentials delete "TEST_KEY"
```

You now understand the basics of credential management.

---

## How Claude Code Uses These Tools

When you have ruffly-utils installed, Claude Code can run these commands on your behalf. For example:

**You say:** "What's on my calendar today?"

**Claude runs:** `ruffly-google-calendar events list -A you@gmail.com --today`

**Claude tells you:** "You have 3 meetings: standup at 9am, design review at 2pm, and a 1:1 at 4pm."

Claude always shows you what command it's running and asks permission for sensitive operations.

---

## Next Steps

Choose what you want to set up:

### [Google Workspace](getting-started-google.md) (20 min)
Calendar, Sheets, Docs, Drive, Gmail, Slides
- Requires creating a Google Cloud project (one-time setup)
- Best for: personal productivity, automated reports

### [Linear + Slack](getting-started-linear-slack.md) (10 min)
Project management and team communication
- Just needs API keys from each service
- Best for: dev workflows, standups, issue tracking

### [Automation & Scheduling](getting-started-automation.md) (15 min)
Run Claude Code prompts on a schedule
- No external accounts needed
- Best for: daily reports, recurring tasks, automated workflows

---

## Quick Reference

| Task | Command |
|------|---------|
| Store a credential | `ruffly-credentials set "NAME" "value"` |
| Get a credential | `ruffly-credentials get "NAME"` |
| List all commands | See [Command Reference](command-reference.md) |
| Troubleshooting | See [Troubleshooting Guide](troubleshooting.md) |

---

## Getting Help

- **Found a bug?** [Open an issue](https://github.com/ruffly/ruffly-agent-utils/issues)
- **Questions?** [Start a discussion](https://github.com/ruffly/ruffly-agent-utils/discussions)
