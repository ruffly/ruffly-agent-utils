---
name: use-hookdeck
description: Manages Hookdeck webhook infrastructure for receiving, routing, and processing external events. Use when user needs to set up webhook receivers, create event-driven triggers, test webhooks locally, or integrate external service events with scheduled prompts.
---

# Managing Webhook Events

Receive and process webhook events from external services with reliable delivery and event-triggered automation.

## When to use this skill

- Setting up webhook receivers for external service integrations
- Creating event-driven automation that triggers Claude prompts
- Testing webhooks locally during development
- Managing webhook connections and routing rules
- Integrating webhook events with ruffly-scheduler for automation

## Prerequisites

```bash
# Install Hookdeck CLI
brew install hookdeck/hookdeck/hookdeck

# Install ruffly-hookdeck wrapper
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[hookdeck]"

# Login to Hookdeck
ruffly-hookdeck auth login
```

## Core Concepts

### Sources
A Source is an endpoint where external services send webhooks. Each Source gets a unique Hookdeck URL that you configure in the sending service.

### Destinations
A Destination is where Hookdeck forwards events. Can be:
- **CLI**: Local development (via `hookdeck listen`)
- **HTTP**: Production endpoints

### Connections
A Connection routes events from a Source to a Destination with optional rules for filtering, transforming, and rate limiting.

### Triggers (ruffly-hookdeck specific)
A Trigger links a Hookdeck source to a ruffly-scheduler schedule, enabling event-driven prompt execution.

## Quick Start

```bash
# Check connection status
ruffly-hookdeck test

# Start listening for webhooks locally on port 3000
ruffly-hookdeck listen 3000

# Create a trigger to run a schedule when events arrive
ruffly-hookdeck triggers create stripe-events \
  --source stripe \
  --schedule-id process-stripe-payment
```

## Commands

### Authentication

```bash
ruffly-hookdeck auth login                    # Login to Hookdeck
ruffly-hookdeck auth logout                   # Logout
ruffly-hookdeck auth logout --all             # Logout from all projects
ruffly-hookdeck auth status                   # Check auth status
ruffly-hookdeck test                          # Test CLI and auth
```

### Projects

```bash
ruffly-hookdeck projects list                 # List projects
ruffly-hookdeck projects use my-project       # Switch project
ruffly-hookdeck projects use --local          # Pin project to directory
```

### Connections

```bash
# List connections
ruffly-hookdeck connections list
ruffly-hookdeck connections list --source stripe

# Get connection details
ruffly-hookdeck connections get <connection-id>

# Create connection
ruffly-hookdeck connections create \
  --name stripe-to-local \
  --source-name stripe \
  --destination-type cli

# Create with HTTP destination
ruffly-hookdeck connections create \
  --name stripe-to-prod \
  --source-name stripe \
  --destination-url https://api.example.com/webhooks \
  --destination-type http \
  --rate-limit 100 \
  --rate-limit-period minute

# Manage connection state
ruffly-hookdeck connections enable <id>
ruffly-hookdeck connections disable <id>
ruffly-hookdeck connections pause <id>        # Queue events
ruffly-hookdeck connections unpause <id>      # Resume processing

# Delete connection
ruffly-hookdeck connections delete <id> --confirm
```

### Listening (Local Development)

```bash
# Basic listening
ruffly-hookdeck listen 3000

# Listen for specific source
ruffly-hookdeck listen 3000 --source stripe

# Forward to specific path
ruffly-hookdeck listen 3000 --path /webhooks/stripe

# Filter events
ruffly-hookdeck listen 3000 --filter-body '{"type": "payment_intent.succeeded"}'

# Output modes
ruffly-hookdeck listen 3000 --output-mode interactive  # Full TUI (default)
ruffly-hookdeck listen 3000 --output-mode compact      # Simple logs
ruffly-hookdeck listen 3000 --output-mode quiet        # Minimal output
```

### Triggers (Event-Driven Automation)

Link webhook events to ruffly-scheduler prompts:

```bash
# Create trigger
ruffly-hookdeck triggers create payment-processor \
  --source stripe \
  --schedule-id process-payment

# Create with filters
ruffly-hookdeck triggers create subscription-handler \
  --source stripe \
  --schedule-id handle-subscription \
  --filter-body '{"type": "customer.subscription.*"}'

# List triggers
ruffly-hookdeck triggers list

# Get trigger details
ruffly-hookdeck triggers get payment-processor

# Enable/disable triggers
ruffly-hookdeck triggers enable payment-processor
ruffly-hookdeck triggers disable payment-processor

# Delete trigger
ruffly-hookdeck triggers delete payment-processor --confirm
```

### Webhook Handler Server

Run a local server that processes webhook events and triggers schedules:

```bash
# Terminal 1: Start webhook handler
ruffly-hookdeck serve --port 8765

# Terminal 2: Forward events to handler
ruffly-hookdeck listen 8765
```

## Event-Driven Automation

### Architecture

```
External Service (Stripe, GitHub, etc.)
        │
        ▼
   Hookdeck Source (webhook URL)
        │
        ▼
   Hookdeck Connection (routing)
        │
        ▼
   ruffly-hookdeck serve (webhook handler)
        │
        ▼
   ruffly-scheduler run <schedule-id>
        │
        ▼
   Claude Code executes prompt
```

### Example: Stripe Payment Processing

1. Create the prompt file:

```markdown
# Process Stripe Payment

A new Stripe payment event was received.

1. Log the payment details to ~/payments/log.md
2. If amount > $1000, send a Slack message to #high-value-payments
3. Update the payments spreadsheet with ruffly-google-sheets

Handle any errors gracefully and continue with remaining steps.
```

2. Create the schedule:

```bash
ruffly-scheduler create process-stripe-payment \
  --prompt-file prompts/process-payment.md \
  --workspace ~/Dev/payments \
  --schedule "0 0 * * *"  # Placeholder cron (triggered by events)
```

3. Create the trigger:

```bash
ruffly-hookdeck triggers create stripe-payment \
  --source stripe \
  --schedule-id process-stripe-payment
```

4. Configure Stripe webhook URL in Stripe Dashboard:
   - Get your Hookdeck source URL from Hookdeck dashboard
   - Add it to Stripe webhook settings

5. Start the handler:

```bash
# Terminal 1: Start handler
ruffly-hookdeck serve --port 8765

# Terminal 2: Forward events from Hookdeck
ruffly-hookdeck listen 8765 --source stripe
```

## Output Format

```json
{
  "triggers": [
    {
      "id": "stripe-payment",
      "source": "stripe",
      "schedule_id": "process-stripe-payment",
      "enabled": true,
      "created_at": "2025-01-15T10:00:00"
    }
  ],
  "count": 1
}
```

## Storage Locations

| Path | Purpose |
|------|---------|
| `~/.ruffly/hookdeck/triggers.yaml` | Trigger definitions |
| `~/.hookdeck/` | Hookdeck CLI configuration |

## Common Patterns

### GitHub PR Events

```bash
# Create trigger for PR events
ruffly-hookdeck triggers create github-pr \
  --source github \
  --schedule-id review-pr \
  --filter-headers '{"X-GitHub-Event": "pull_request"}'
```

### Zendesk Ticket Events

```bash
# Create trigger for new tickets
ruffly-hookdeck triggers create zendesk-ticket \
  --source zendesk \
  --schedule-id categorize-ticket \
  --filter-body '{"current": {"status": "new"}}'
```

### Multi-Source Handling

```bash
# Create separate triggers for each source
ruffly-hookdeck triggers create handle-stripe --source stripe --schedule-id process-stripe
ruffly-hookdeck triggers create handle-github --source github --schedule-id process-github
ruffly-hookdeck triggers create handle-zendesk --source zendesk --schedule-id process-zendesk
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| Hookdeck CLI not found | Install: `brew install hookdeck/hookdeck/hookdeck` |
| Not authenticated | Run: `ruffly-hookdeck auth login` |
| Events not triggering | Check: `ruffly-hookdeck triggers list` to verify enabled |
| ruffly-scheduler not found | Install: `pip install ruffly-utils[scheduler]` |
| Events queued but not delivered | Check connection: `ruffly-hookdeck connections unpause <id>` |

## Interactive Mode Keyboard Shortcuts

When using `ruffly-hookdeck listen` in interactive mode:

| Key | Action |
|-----|--------|
| `↑/↓` or `k/j` | Navigate events |
| `r` | Retry event |
| `o` | Open in Hookdeck dashboard |
| `d` | Show request/response details |
| `i` | Toggle connection header |
| `q` | Quit |

## Safety

Destructive operations (delete) require `--confirm` flag. See [Safety Rules](../_shared/safety-rules.md).

## Related Skills

- [Routing Task Automation](../scheduling-tasks/SKILL.md) - Decide between scheduler and hookdeck
- [Managing Task Scheduler](../using-scheduler/SKILL.md) - Schedule-based prompt execution
- [Using Slack](../using-slack/SKILL.md) - Sending notifications from event handlers
