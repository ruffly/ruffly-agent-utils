# ruffly-update

Check for and apply updates to ruffly-utils.

## Installation

Included with ruffly-utils:

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

## Auth Type

This utility uses **local** storage (no external auth required). Requires GitHub access for version checks.

## Commands

### Check for Updates

```bash
# Check if update available (uses 24hr cache)
ruffly-update check

# Force fresh check (bypass cache)
ruffly-update check --force
```

### View Status

```bash
# Show version and cache status
ruffly-update status
```

### Run Update

```bash
# Run update command (with confirmation)
ruffly-update run

# Skip confirmation
ruffly-update run --yes
```

### Clear Cache

```bash
# Clear version check cache
ruffly-update clear-cache
```

## Automatic Update Notifications

All ruffly-* CLI tools automatically check for updates after commands complete:

- Checks are cached for 24 hours to avoid excessive API calls
- Warnings are printed to stderr so they don't interfere with JSON output
- Update checks fail silently for users without repo access

Example notification:
```
[ruffly-utils] Update available! Run: pip install --upgrade "git+https://github.com/..."
```

## Cache Location

Version check cache is stored at:
```
~/.ruffly/cache/update_check.json
```

## Output Format

All commands output JSON:

```json
{
  "update_available": true,
  "installed_commit": "abc1234",
  "latest_commit": "def5678",
  "update_command": "pip install --upgrade \"git+https://github.com/ruffly/ruffly-utils.git\"",
  "cached": false
}
```

## Status Output

```json
{
  "version": "0.1.0",
  "installed_commit": "abc1234",
  "repo_url": "https://github.com/ruffly/ruffly-utils",
  "cache": {
    "file": "/Users/user/.ruffly/cache/update_check.json",
    "exists": true,
    "valid": true,
    "latest_commit": "def5678",
    "age_hours": 2.5
  },
  "update_command": "pip install --upgrade \"git+https://github.com/ruffly/ruffly-utils.git\""
}
```
