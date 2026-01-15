# ruffly-credentials

Unified credential management across .env files, macOS Keychain, and 1Password.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Configuration

No configuration required. The tool automatically detects available credential stores.

### 1Password Setup (Optional)

For 1Password integration:

```bash
# Install 1Password CLI
brew install 1password-cli

# Sign in
op signin
```

**Account Priority:** your organization account (`team.1password.com`) is checked first, then personal (`my.1password.com`). Override with `RUFFLY_OP_ACCOUNTS` environment variable.

## Auth Types

Use `--auth-type` to control lookup order based on credential sharing needs:

| Auth Type | Lookup Order | Use Case |
|-----------|--------------|----------|
| `team` | 1Password → .env → keychain | Shared team API keys |
| `user` | keychain → .env → 1Password | Personal OAuth tokens |
| (default) | .env → keychain → 1Password | No preference |

## Commands

### Get Credential

```bash
# Check all stores in order
ruffly-credentials get "API_KEY"

# Use auth-type for appropriate lookup order
ruffly-credentials get "HUBSPOT_API_KEY" --auth-type team
ruffly-credentials get "GOOGLE_ACCESS_TOKEN" --auth-type user

# Check specific store only
ruffly-credentials get "API_KEY" --store keychain
ruffly-credentials get "API_KEY" --store 1password --vault "API Keys"
ruffly-credentials get "API_KEY" --store 1password --account "team.1password.com"

# Get specific field from 1Password
ruffly-credentials get "OAUTH_TOKEN" --store 1password --field access_token
```

### Set Credential

```bash
# Store in keychain (default)
ruffly-credentials set "API_KEY" "secret_value"

# Store in specific location
ruffly-credentials set "API_KEY" "value" --store 1password
ruffly-credentials set "API_KEY" "value" --store env
ruffly-credentials set "API_KEY" "value" --store env --env-file /path/to/.env

# Store with specific field in 1Password
ruffly-credentials set "OAUTH" "$TOKEN" --store 1password --field access_token
```

### Check Locations

```bash
# Show which stores contain a credential
ruffly-credentials which "API_KEY"
```

### Delete Credential

```bash
# Delete from all stores
ruffly-credentials delete "API_KEY"

# Delete from specific store
ruffly-credentials delete "API_KEY" --store keychain

# Preview deletion
ruffly-credentials delete "API_KEY" --dry-run
```

## Output Format

All commands output JSON:

```json
{
  "name": "API_KEY",
  "store": "keychain",
  "value": "secret_value"
}
```

## Naming Conventions

- `<SERVICE>_API_KEY` - API keys (e.g., `LINEAR_API_KEY`)
- `<SERVICE>_ACCESS_TOKEN` - OAuth access tokens
- `<SERVICE>_REFRESH_TOKEN` - OAuth refresh tokens
- `<SERVICE>_CLIENT_ID` / `<SERVICE>_CLIENT_SECRET` - OAuth app credentials
