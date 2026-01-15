---
name: use-onepassword
description: Use when storing or retrieving API tokens, OAuth credentials, or secrets from 1Password. Handles vault operations, secret references, and secure credential storage for team-shared credentials.
---

# 1Password CLI Operations

Wrapper for the 1Password CLI (`op`) providing JSON output for all operations.

## Quick Reference

| Operation | Command |
|-----------|---------|
| Check auth | `ruffly-onepassword whoami` |
| Get item | `ruffly-onepassword get "Item Name"` |
| Get field | `ruffly-onepassword get "Item" --field password` |
| List items | `ruffly-onepassword list` |
| List vaults | `ruffly-onepassword vaults` |
| Create item | `ruffly-onepassword create "Title" -f key=value` |
| Edit item | `ruffly-onepassword edit "Item" -f key=newvalue` |
| Delete item | `ruffly-onepassword delete "Item"` |
| Read reference | `ruffly-onepassword read "op://vault/item/field"` |

## Prerequisites

1Password CLI must be installed and authenticated:

```bash
# Check if installed
which op && op --version

# Install on macOS
brew install 1password-cli

# Sign in (requires 1Password app with CLI integration enabled)
op signin
```

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[op]"
```

## Commands

### whoami - Check Authentication

```bash
ruffly-onepassword whoami
```

Output:
```json
{
  "url": "team.1password.com",
  "email": "user@example.com",
  "user_uuid": "ABC123..."
}
```

### get - Retrieve Items

```bash
# Get full item
ruffly-onepassword get "Linear API Token"

# Get from specific vault
ruffly-onepassword get "Linear API Token" --vault "API Keys"

# Get specific field only
ruffly-onepassword get "Google OAuth" --field access_token
```

Field output:
```json
{
  "field": "access_token",
  "value": "ya29.xxx..."
}
```

### list - List Items

```bash
# List all items
ruffly-onepassword list

# Filter by vault
ruffly-onepassword list --vault "Personal"

# Filter by category
ruffly-onepassword list --category "API Credential"

# Filter by tag
ruffly-onepassword list --tag "oauth"
```

### vaults - List Vaults

```bash
ruffly-onepassword vaults
```

Output:
```json
[
  {"id": "v1", "name": "Personal"},
  {"id": "v2", "name": "API Keys"}
]
```

### create - Create New Items

```bash
# Basic creation
ruffly-onepassword create "Linear API Token" -f credential=lin_api_xxx

# With vault and tags
ruffly-onepassword create "Google OAuth" \
    --vault "CLI Tokens" \
    -f access_token="ya29.xxx" \
    -f refresh_token="1//xxx" \
    -t oauth -t google

# With notes
ruffly-onepassword create "Webhook Secret" \
    -f credential=whsec_xxx \
    --notes "Used for Stripe webhooks"

# Custom category
ruffly-onepassword create "Database Password" \
    --category Password \
    -f password=secretvalue
```

### edit - Update Existing Items

```bash
# Update a field
ruffly-onepassword edit "Linear API Token" -f credential=lin_api_newtoken

# Change title
ruffly-onepassword edit "Old Name" --title "New Name"

# Update with vault scope
ruffly-onepassword edit "Token" --vault "API Keys" -f access_token=new_token

# Replace tags
ruffly-onepassword edit "OAuth Token" --tag oauth --tag refreshed
```

### delete - Delete Items

```bash
# Delete an item (uses safety checks)
ruffly-onepassword delete "Old API Token"

# Archive instead of permanently deleting
ruffly-onepassword delete "Expired OAuth" --archive

# Preview what would be deleted
ruffly-onepassword delete "Test Token" --dry-run

# Override protected resource check
ruffly-onepassword delete "Production Key" --force
```

**Safety flags:**
- `--dry-run` - Preview without deleting
- `--force` - Override protected resource check (items with names containing "prod", "secret", etc.)
- `--archive` - Move to archive instead of permanent deletion

See [Safety Rules](../_shared/safety-rules.md) for destructive operation guidelines.

### read - Read Secret References

```bash
# Read using secret reference syntax
ruffly-onepassword read "op://Personal/GitHub Token/credential"

# Use in scripts
TOKEN=$(ruffly-onepassword read "op://vault/item/field" | jq -r '.value')
```

## Common Patterns

### Store OAuth Tokens After Flow

```bash
# Store tokens in 1Password
ruffly-onepassword create "Google Sheets OAuth" \
    --vault "CLI Tokens" \
    -f access_token="$ACCESS_TOKEN" \
    -f refresh_token="$REFRESH_TOKEN" \
    -f expires_at="$EXPIRES_AT" \
    -t oauth -t google-sheets
```

### Refresh Token Update

```bash
ruffly-onepassword edit "Google Sheets OAuth" \
    --vault "CLI Tokens" \
    -f access_token="$NEW_ACCESS_TOKEN"
```

### Use in Environment

```bash
# Export as environment variable
export API_KEY=$(ruffly-onepassword get "Linear API Token" --field credential | jq -r '.value')
```

### Python Integration

```python
import subprocess
import json

def get_1password_field(item: str, field: str) -> str:
    """Get a field value from 1Password."""
    result = subprocess.run(
        ["ruffly-onepassword", "get", item, "--field", field],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"Failed to get {item}: {result.stderr}")
    data = json.loads(result.stdout)
    return data["value"]

# Usage
token = get_1password_field("Linear API Token", "credential")
```

## Output Format

All commands output JSON. Success responses include the requested data. Error responses include:

```json
{
  "error": "item not found"
}
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found: op" | Install 1Password CLI: `brew install 1password-cli` |
| "account is not signed in" | Run `op signin` |
| "item not found" | Check item name/vault spelling, or use `--vault` to scope |
| "protected_resource" block | Item name matches sensitive pattern; use `--force` to override |
| "field not found" | Check field name in `ruffly-onepassword get "Item"` output |

## Related Skills

- [Handling Tool Auth](../handling-tool-auth/SKILL.md) - Unified credential management including 1Password
