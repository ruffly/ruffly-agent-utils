# ruffly-onepassword

1Password CLI wrapper with JSON output for all operations.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Prerequisites

```bash
# Install 1Password CLI
brew install 1password-cli

# Sign in (requires 1Password app with CLI integration enabled)
op signin
```

## Configuration

**Account Priority:** your organization account is checked first, then personal.

Override with environment variable:
```bash
export RUFFLY_OP_ACCOUNTS="team.1password.com,my.1password.com"
```

## Commands

### Check Auth Status

```bash
ruffly-onepassword whoami
```

### Get Item

```bash
# Get full item
ruffly-onepassword get "Item Name"

# Get specific field
ruffly-onepassword get "Item Name" --field password
ruffly-onepassword get "Item Name" --field username

# Get from specific vault/account
ruffly-onepassword get "Item Name" --vault "Work" --account "team.1password.com"
```

### List Items

```bash
# List all items
ruffly-onepassword list

# Filter by vault or tag
ruffly-onepassword list --vault "API Keys"
ruffly-onepassword list --tag "oauth"
ruffly-onepassword list --vault "Work" --tag "production"
```

### Create Item

```bash
# Create with single field
ruffly-onepassword create "New Token" -f token=xxx

# Create with multiple fields and tags
ruffly-onepassword create "Google OAuth" \
    -v "CLI Tokens" \
    -f access_token="$ACCESS_TOKEN" \
    -f refresh_token="$REFRESH_TOKEN" \
    -f expires_at="$EXPIRES_AT" \
    -t oauth -t google
```

### Edit Item

```bash
# Update field value
ruffly-onepassword edit "Token Name" -f token=new_value

# Update multiple fields
ruffly-onepassword edit "OAuth Creds" \
    -f access_token="$NEW_TOKEN" \
    -f expires_at="$NEW_EXPIRY"
```

### Delete Item

```bash
# Delete (moves to archive by default)
ruffly-onepassword delete "Old Token"

# Permanently delete
ruffly-onepassword delete "Old Token" --permanent
```

## Output Format

All commands output JSON:

```json
{
  "id": "abc123",
  "title": "API Token",
  "vault": "Work",
  "fields": {
    "token": "secret_value"
  }
}
```
