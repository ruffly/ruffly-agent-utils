# ruffly-hookdeck

Hookdeck webhook management CLI for event-triggered Claude Code prompt execution.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git#egg=ruffly-utils[hookdeck]"
```

Requires the Hookdeck CLI:
```bash
brew install hookdeck/hookdeck/hookdeck
```

## Configuration

Authenticate with Hookdeck:

```bash
ruffly-hookdeck auth login
```

## Auth Type

This utility uses **team** auth type (Hookdeck account via CLI).

## Commands

### Authentication

```bash
# Login to Hookdeck
ruffly-hookdeck auth login

# Check auth status
ruffly-hookdeck auth status

# Logout
ruffly-hookdeck auth logout
```

### Sources

Webhook sources receive events from external services:

```bash
# List sources
ruffly-hookdeck sources list

# Get source details
ruffly-hookdeck sources get src_123

# Create source
ruffly-hookdeck sources create stripe-webhooks

# Delete source
ruffly-hookdeck sources delete src_123 --confirm
```

### Destinations

Where webhooks are forwarded:

```bash
# List destinations
ruffly-hookdeck destinations list

# Get destination
ruffly-hookdeck destinations get des_123

# Create destination
ruffly-hookdeck destinations create my-endpoint --url "http://localhost:8765/webhook"

# Delete destination
ruffly-hookdeck destinations delete des_123 --confirm
```

### Connections

Link sources to destinations:

```bash
# List connections
ruffly-hookdeck connections list

# Get connection
ruffly-hookdeck connections get con_123

# Create connection
ruffly-hookdeck connections create \
  --source src_123 \
  --destination des_123

# Delete connection
ruffly-hookdeck connections delete con_123 --confirm

# Enable/disable
ruffly-hookdeck connections enable con_123
ruffly-hookdeck connections disable con_123
```

### Events

View webhook events:

```bash
# List events
ruffly-hookdeck events list

# Get event
ruffly-hookdeck events get evt_123

# Filter by source
ruffly-hookdeck events list --source stripe
```

### Triggers

Link webhook events to ruffly-scheduler schedules:

```bash
# Create trigger (links source to schedule)
ruffly-hookdeck triggers create stripe-payment \
  --source stripe \
  --schedule-id process-payment

# With event filtering
ruffly-hookdeck triggers create github-pr \
  --source github \
  --schedule-id review-pr \
  --filter-path "$.action" \
  --filter-value "opened"

# List triggers
ruffly-hookdeck triggers list

# Get trigger
ruffly-hookdeck triggers get stripe-payment

# Enable/disable
ruffly-hookdeck triggers enable stripe-payment
ruffly-hookdeck triggers disable stripe-payment

# Delete trigger
ruffly-hookdeck triggers delete stripe-payment --confirm
```

### Listen (Development)

Forward webhooks locally:

```bash
# Forward to local server
ruffly-hookdeck listen 8765

# Forward specific source
ruffly-hookdeck listen 8765 --source stripe
```

### Serve (Webhook Handler)

Run local webhook handler that triggers schedules:

```bash
# Start webhook server
ruffly-hookdeck serve --port 8765

# With custom host
ruffly-hookdeck serve --host 0.0.0.0 --port 8765
```

### Test

Validate setup:

```bash
# Test CLI and auth
ruffly-hookdeck test
```

## Integration with ruffly-scheduler

The typical flow:

1. **Create a schedule** (the "task definition"):
   ```bash
   ruffly-scheduler create process-payment \
     --prompt-file prompts/process-payment.md \
     --schedule "0 0 * * *" \
     --workspace ~/Dev/myproject
   ```

2. **Create a trigger** (links webhook to schedule):
   ```bash
   ruffly-hookdeck triggers create stripe-payment \
     --source stripe \
     --schedule-id process-payment
   ```

3. **Start the handler**:
   ```bash
   # Terminal 1: Start local handler
   ruffly-hookdeck serve --port 8765

   # Terminal 2: Forward webhooks
   ruffly-hookdeck listen 8765 --source stripe
   ```

4. **When webhook arrives**: Handler calls `ruffly-scheduler run process-payment`

## Event Filtering

Filter which events trigger the schedule:

```bash
# Only trigger on specific JSON path value
ruffly-hookdeck triggers create stripe-success \
  --source stripe \
  --schedule-id handle-payment \
  --filter-path "$.type" \
  --filter-value "payment_intent.succeeded"

# Filter by headers
ruffly-hookdeck triggers create github-main \
  --source github \
  --schedule-id deploy \
  --filter-headers "X-GitHub-Event:push"
```

## Storage Locations

```
~/.ruffly/
├── hookdeck/
│   └── triggers.yaml    # Trigger definitions
└── audit/hookdeck/      # Audit logs
```

## Output Format

All commands output JSON:

```json
{
  "id": "stripe-payment",
  "source": "stripe",
  "schedule_id": "process-payment",
  "enabled": true,
  "filter_path": "$.type",
  "filter_value": "payment_intent.succeeded",
  "created_at": "2025-01-15T10:00:00Z"
}
```

## Safety Features

- `--dry-run` to preview deletions
- `--confirm` required for delete operations
- Audit logging of all operations
- Protected resource checks
