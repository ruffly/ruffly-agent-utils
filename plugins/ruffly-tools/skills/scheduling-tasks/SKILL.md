---
name: scheduling-tasks
description: Routes async task automation requests to the appropriate tool - ruffly-scheduler for time-based scheduling or ruffly-hookdeck for event-triggered execution. Use when the user asks to automate, schedule, or trigger tasks without specifying which system to use.
---

# Routing Task Automation

Route automation requests to the right tool based on the trigger type.

## When to use this skill

- User asks to "automate" or "schedule" something without specifying how
- User describes a recurring task without mentioning events or webhooks
- User wants something to happen "when X occurs" (event-driven)
- User is unsure which automation approach to use
- User asks about running prompts automatically

## Decision Logic

### Use ruffly-scheduler (Time-Based) when:

| User says... | Example |
|--------------|---------|
| "every Monday", "daily", "weekly" | "Run tests every Monday at 8am" |
| "at 3pm", "at midnight" | "Generate report at midnight" |
| "on the 1st of each month" | "Send invoice summary on the 1st" |
| "once on [date]" | "Run migration on Feb 1st" |
| "periodically", "regularly" | "Check for updates periodically" |
| Uses cron-like language | "0 8 * * 1-5" |

### Use ruffly-hookdeck (Event-Triggered) when:

| User says... | Example |
|--------------|---------|
| "when a payment happens" | "Process order when Stripe payment succeeds" |
| "when a PR is opened" | "Run checks when GitHub PR is created" |
| "when a ticket is created" | "Categorize new Zendesk tickets" |
| "triggered by", "in response to" | "In response to webhook events" |
| "real-time", "immediately when" | "Immediately when customer signs up" |
| Mentions external service events | "When Slack message mentions @bot" |

### Use BOTH when:

- User wants time-based scheduling AND event triggers for the same task
- Example: "Run weekly report AND also when manually triggered via webhook"

## Quick Start

### Time-Based Task

```bash
# 1. Create prompt file
cat > prompts/weekly-report.md << 'EOF'
Generate weekly Zendesk ticket analysis and slack to #reports
EOF

# 2. Create schedule
ruffly-scheduler create weekly-report \
  --prompt-file prompts/weekly-report.md \
  --schedule "0 8 * * 1" \
  --workspace $(pwd)

# 3. Test it
ruffly-scheduler test weekly-report
```

### Event-Triggered Task

```bash
# 1. Create prompt file
cat > prompts/process-payment.md << 'EOF'
Process the incoming Stripe payment event and update records
EOF

# 2. Create schedule (used as target for trigger)
# Note: cron is a placeholder since events trigger execution
ruffly-scheduler create process-payment \
  --prompt-file prompts/process-payment.md \
  --schedule "0 0 * * *" \
  --workspace $(pwd)

# 3. Create trigger linking webhook to schedule
ruffly-hookdeck triggers create stripe-payment \
  --source stripe \
  --schedule-id process-payment

# 4. Start handler
ruffly-hookdeck serve --port 8765 &
ruffly-hookdeck listen 8765 --source stripe
```

## Asking Clarifying Questions

When the user's intent is unclear, ask:

1. **Timing**: "Should this run at specific times (like daily at 9am) or when something happens (like when a payment is received)?"

2. **Trigger source**: "What should trigger this task?"
   - A schedule (time-based)
   - An external event (webhook from Stripe, GitHub, etc.)
   - Both

3. **Frequency**: "How often should this run?"
   - Once at a specific time
   - On a recurring schedule
   - Every time an event occurs

## Common Patterns

### Pattern 1: Weekly Report (Time-Based)

```bash
ruffly-scheduler create weekly-zendesk \
  --prompt-file prompts/weekly-zendesk.md \
  --schedule "0 8 * * 1" \
  --workspace ~/Dev/project
```

### Pattern 2: Event Handler (Event-Triggered)

```bash
# Schedule exists as the "task definition"
ruffly-scheduler create handle-stripe \
  --prompt-file prompts/handle-stripe.md \
  --schedule "0 0 * * *" \
  --workspace ~/Dev/project

# Trigger links events to the task
ruffly-hookdeck triggers create stripe-events \
  --source stripe \
  --schedule-id handle-stripe
```

### Pattern 3: Hybrid (Both Time and Event)

```bash
# Same schedule can be triggered by time AND events
ruffly-scheduler create daily-sync \
  --prompt-file prompts/daily-sync.md \
  --schedule "0 6 * * *" \
  --workspace ~/Dev/project

ruffly-hookdeck triggers create manual-sync \
  --source manual-trigger \
  --schedule-id daily-sync
```

## Comparison Table

| Feature | ruffly-scheduler | ruffly-hookdeck |
|---------|---------------|---------------|
| Trigger | Time-based (cron, once) | Event-based (webhooks) |
| Reliability | launchd with catch-up | Hookdeck delivery guarantees |
| Use case | Periodic reports, maintenance | Real-time processing |
| Requires | macOS launchd | Hookdeck CLI + account |
| Works offline | Yes (catches up when online) | No (needs connection) |

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "Should I use scheduler or hookdeck?" | Ask: is this time-based or event-driven? |
| Both seem applicable | Use scheduler as the task, hookdeck as additional trigger |
| External service integration | Usually hookdeck (webhooks) |
| Internal automation | Usually scheduler (cron) |

## Related Skills

- [Using Scheduler](../using-scheduler/SKILL.md) - Detailed scheduler documentation
- [Using Hookdeck](../using-hookdeck/SKILL.md) - Detailed hookdeck documentation
