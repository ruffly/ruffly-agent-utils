---
name: use-tool-auth
description: Manages unified credential lookup and storage across .env files, macOS Keychain, and 1Password. Use when CLI tools need authentication, storing OAuth tokens after setup flows, checking credential locations, debugging auth issues, or configuring credential storage for new service integrations.
---

# Credential Management

Unified credential management across .env files, macOS Keychain, and 1Password.

## Quick Reference

| Operation | Command |
|-----------|---------|
| Get credential | `ruffly-credentials get "API_KEY"` |
| Get with auth type | `ruffly-credentials get "API_KEY" --auth-type team` |
| Set credential | `ruffly-credentials set "API_KEY" "value"` |
| Check locations | `ruffly-credentials which "API_KEY"` |
| Delete credential | `ruffly-credentials delete "API_KEY"` |

## When to use this skill

Use this skill when:
- A CLI tool needs authentication (API tokens, OAuth tokens, passwords)
- You need to store new credentials after setup or OAuth flow
- You need to check where credentials are stored
- You need to set up credential storage for a new tool

## Installation

```bash
# Install all ruffly-utils (provides ruffly-credentials and ruffly-onepassword commands)
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git"

# Or install only what you need
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[creds]"

# Verify installation
ruffly-credentials --help
```

## Auth Types

Different services have different credential sharing requirements. Use the `--auth-type` flag to automatically use the appropriate lookup order:

| Auth Type | Lookup Order | Use For |
|-----------|--------------|---------|
| `team` | 1Password → .env → keychain | Shared team credentials (API keys for team services) |
| `user` | keychain → .env → 1Password | Personal credentials (OAuth tokens, personal accounts) |
| (default) | .env → keychain → 1Password | No preference specified |

```bash
# Get team credential (checks 1Password first)
ruffly-credentials get "HUBSPOT_API_KEY" --auth-type team

# Get user credential (checks keychain first)
ruffly-credentials get "GOOGLE_SHEETS_ACCESS_TOKEN" --auth-type user
```

### Service Auth Types

| Service | Auth Type | Reason |
|---------|-----------|--------|
| HubSpot | team | Shared CRM access |
| Zendesk | team | Shared support platform |
| Linear | team | Shared project management |
| Looker | team | Shared data platform |
| Chargebee | team | Shared billing system |
| Notion | team | Shared workspace |
| BigQuery | team | Shared data warehouse |
| Google Sheets | user | User's personal Google account |
| Google Calendar | user | User's personal calendar |
| Google Mail | user | User's personal email |
| Google Drive | user | User's personal files |
| Google Slides | user | User's personal presentations |
| Slack | user | User's personal Slack identity |
| GitHub | user | User's personal GitHub account |

## Credential lookup order (default)

When retrieving credentials without `--auth-type`, stores are checked in this order:
1. **.env** - Local development overrides (checked first for local dev flexibility)
2. **Keychain** - macOS Keychain (secure, local to machine)
3. **1Password** - Team/shared credentials

## Default storage

- **Keychain** is the default for new credentials (secure, local)
- Use **1Password** when credentials need to be shared across team/machines
- Use **.env** for local development overrides only

## Prerequisites

### 1Password CLI (optional, for team credential sharing)

```bash
# Check if installed
which op && op --version

# Install on macOS
brew install 1password-cli

# Sign in (requires 1Password app with CLI integration enabled)
op signin
```

## Using ruffly-credentials

```bash
# Get a credential (checks all stores in order)
ruffly-credentials get "LINEAR_API_KEY"

# Get from a specific store only
ruffly-credentials get "LINEAR_API_KEY" --store keychain
ruffly-credentials get "LINEAR_API_KEY" --store 1password --vault "API Keys"

# Get from a specific 1Password account
ruffly-credentials get "LINEAR_API_KEY" --store 1password --account "team.1password.com"

# Get a specific field from 1Password (default: credential)
ruffly-credentials get "OAUTH_TOKEN" --store 1password --field access_token

# Store a credential (defaults to keychain)
ruffly-credentials set "LINEAR_API_KEY" "lin_api_xxxxx"

# Store in a specific location
ruffly-credentials set "LINEAR_API_KEY" "lin_api_xxxxx" --store 1password
ruffly-credentials set "LINEAR_API_KEY" "lin_api_xxxxx" --store env

# Store with a specific field name in 1Password
ruffly-credentials set "OAUTH_TOKEN" "$TOKEN" --store 1password --field access_token

# Use a custom .env file path
ruffly-credentials set "API_KEY" "value" --store env --env-file /path/to/.env

# Check which stores have a credential
ruffly-credentials which "LINEAR_API_KEY"

# Delete a credential
ruffly-credentials delete "LINEAR_API_KEY"
ruffly-credentials delete "LINEAR_API_KEY" --store keychain  # only from keychain
ruffly-credentials delete "LINEAR_API_KEY" --store 1password --vault "API Keys"
```

## Patterns for other CLI tools

### Pattern 1: Get or prompt for credentials

When a CLI needs a token:

```bash
# Try to get existing credential
RESULT=$(ruffly-credentials get "LINEAR_API_KEY" 2>/dev/null)

if [ $? -eq 0 ]; then
    TOKEN=$(echo "$RESULT" | jq -r '.value')
    STORE=$(echo "$RESULT" | jq -r '.store')
    echo "Using LINEAR_API_KEY from $STORE"
else
    echo "No Linear API key found."
    echo "Create one at: https://linear.app/settings/api"
    echo "Then run: ruffly-credentials set LINEAR_API_KEY <your-token>"
    exit 1
fi
```

### Pattern 2: Store OAuth tokens after flow

After completing an OAuth flow:

```bash
# Store in keychain (default, local)
ruffly-credentials set "GOOGLE_SHEETS_ACCESS_TOKEN" "$ACCESS_TOKEN"
ruffly-credentials set "GOOGLE_SHEETS_REFRESH_TOKEN" "$REFRESH_TOKEN"

# Or store in 1Password for team sharing
ruffly-credentials set "GOOGLE_SHEETS_OAUTH" "$ACCESS_TOKEN" --store 1password --field access_token
```

### Pattern 3: Check authentication in Python

```python
import subprocess
import json
import sys

def get_credential(name: str) -> str | None:
    """Get a credential from unified store."""
    result = subprocess.run(
        ["ruffly-credentials", "get", name],
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        data = json.loads(result.stdout)
        return data["value"]
    return None

# Usage
token = get_credential("LINEAR_API_KEY")
if not token:
    print("Please set up Linear API key first")
    sys.exit(1)
```

## 1Password-specific operations (ruffly-onepassword)

For operations that need direct 1Password access (create items with multiple fields, tags, etc.):

```bash
# Create item with multiple fields
ruffly-onepassword create "Google OAuth" \
    -v "CLI Tokens" \
    -f access_token="$ACCESS_TOKEN" \
    -f refresh_token="$REFRESH_TOKEN" \
    -f expires_at="$EXPIRES_AT" \
    -t oauth -t google

# Update specific field
ruffly-onepassword edit "Google OAuth" -f access_token="$NEW_TOKEN"

# List items
ruffly-onepassword list --vault "CLI Tokens" --tag oauth

# Get full item details
ruffly-onepassword get "Google OAuth"
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found: ruffly-credentials" | Run `pip install git+https://github.com/ruffly/ruffly-agent-utils.git` |
| "not found in any store" | Credential doesn't exist; use `set` to create it |
| Keychain access denied | macOS may prompt for permission; approve in Security preferences |
| "account is not signed in" (1Password) | Run `op signin` |
| Wrong credential returned | Use `which` to see all stores, `--store` to target specific one |

## Credential naming conventions

Use consistent naming across tools:
- `<SERVICE>_API_KEY` - API keys (e.g., `LINEAR_API_KEY`, `GITHUB_TOKEN`)
- `<SERVICE>_ACCESS_TOKEN` - OAuth access tokens
- `<SERVICE>_REFRESH_TOKEN` - OAuth refresh tokens
- `<SERVICE>_CLIENT_ID` / `<SERVICE>_CLIENT_SECRET` - OAuth app credentials
