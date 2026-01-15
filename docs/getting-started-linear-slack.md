# Getting Started: Linear + Slack

Set up Linear project management and Slack messaging.

**Time required:** ~10 minutes

## What You'll Set Up

By the end of this guide, you'll be able to:
- List and create Linear issues
- Send Slack messages and read channels
- Have Claude manage your dev workflow

---

## Part 1: Linear Setup (5 minutes)

### Get Your API Key

1. Go to [Linear Settings → API](https://linear.app/settings/api)
2. Click **Create Key**
3. Give it a name like "ruffly-utils"
4. Copy the key (starts with `lin_api_`)

### Store the API Key

```bash
ruffly-credentials set "LINEAR_API_KEY" "lin_api_YOUR_KEY_HERE"
```

### Verify It Works

```bash
# Check who you're authenticated as
ruffly-linear whoami

# List your teams
ruffly-linear teams list
```

You should see your Linear user info and teams in JSON format.

### Common Linear Commands

```bash
# List issues assigned to you
ruffly-linear issues list --assignee "@me"

# List issues by team
ruffly-linear issues list --team TEAM-KEY

# Create an issue
ruffly-linear issues create --title "Fix login bug" --team TEAM-KEY

# Get issue details
ruffly-linear issues get TEAM-123

# List projects
ruffly-linear projects list
```

---

## Part 2: Slack Setup (5 minutes)

### Authenticate with Slack

Slack uses OAuth (browser-based sign-in):

```bash
ruffly-slack auth login
```

This will:
1. Open your browser to Slack's authorization page
2. Ask you to select a workspace and grant permissions
3. Store your token securely in your keychain

### Verify It Works

```bash
# Check who you're authenticated as
ruffly-slack users me

# List your workspaces
ruffly-slack auth workspaces

# List channels
ruffly-slack channels list
```

### Common Slack Commands

```bash
# Send a message to a channel
ruffly-slack messages send "#general" "Hello from ruffly-utils!"

# Send a DM
ruffly-slack messages send "@username" "Hey, quick question..."

# Get channel history
ruffly-slack channels history "#general" --limit 10

# Set your status
ruffly-slack status set "In a meeting" ":calendar:"

# Search messages
ruffly-slack search "quarterly report"
```

### Multiple Workspaces

If you're in multiple Slack workspaces:

```bash
# Login to another workspace
ruffly-slack auth login

# List all workspaces
ruffly-slack auth workspaces

# Switch default workspace
ruffly-slack auth switch WORKSPACE_ID
```

---

## Putting It Together

Now Claude can help with your dev workflow. Here are some example prompts:

**"What issues are assigned to me in Linear?"**
```bash
ruffly-linear issues list --assignee "@me"
```

**"Create a bug report for the login page crash"**
```bash
ruffly-linear issues create --title "Login page crash" --team TEAM --description "..."
```

**"Tell the team in #engineering that the deploy is done"**
```bash
ruffly-slack messages send "#engineering" "Deploy complete! :rocket:"
```

**"What's the latest in #general?"**
```bash
ruffly-slack channels history "#general" --limit 5
```

---

## Example: Daily Standup Workflow

Here's a workflow that posts your Linear standup to Slack:

```yaml
# examples/linear-slack-standup.yaml
name: daily-standup
description: Post Linear standup to Slack

steps:
  - id: get_completed
    run: ruffly-linear issues list --assignee "@me" --state "Done"

  - id: get_in_progress
    run: ruffly-linear issues list --assignee "@me" --state "In Progress"

  - id: post_standup
    run: |
      ruffly-slack messages send "#standup" "
      *Yesterday:* Completed issues from Linear
      *Today:* In progress issues from Linear
      *Blockers:* None
      "
```

See more examples in the [examples/](../examples/) directory.

---

## Troubleshooting

### Linear: "401 Unauthorized"

Your API key is invalid or expired.

**Fix:** Get a new key from [Linear Settings](https://linear.app/settings/api) and update:
```bash
ruffly-credentials set "LINEAR_API_KEY" "lin_api_NEW_KEY"
```

### Slack: "invalid_auth"

Your Slack token is invalid or expired.

**Fix:** Re-authenticate:
```bash
ruffly-slack auth login
```

### Slack: "channel_not_found"

You're not a member of that channel, or the channel name is wrong.

**Fix:** Use the channel ID instead of name, or join the channel first:
```bash
ruffly-slack channels join CHANNEL_ID
```

See the full [Troubleshooting Guide](troubleshooting.md) for more help.

---

## Next Steps

- [Google Workspace Setup](getting-started-google.md) - Add calendar and sheets
- [Automation Guide](getting-started-automation.md) - Schedule daily standups
- [Example Workflows](../examples/) - Copy-paste workflow templates
