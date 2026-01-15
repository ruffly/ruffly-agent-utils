# Troubleshooting

Common issues and how to fix them.

## Installation Issues

### "command not found: ruffly-credentials"

Your Python scripts directory isn't in your PATH.

**Quick fix:** Use the full Python module path:
```bash
python3 -m ruffly_utils.credentials --help
```

**Permanent fix (macOS/Linux):** Add Python's bin directory to PATH:
```bash
# Find where pip installs scripts
python3 -m site --user-base
# Output like: /Users/you/.local

# Add to your shell config (~/.zshrc or ~/.bashrc)
export PATH="$PATH:$(python3 -m site --user-base)/bin"

# Reload your shell
source ~/.zshrc
```

### "pip: command not found"

Python is installed but pip isn't available separately.

**Fix:** Use `pip3` instead:
```bash
pip3 install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[all]"
```

Or use Python's pip module:
```bash
python3 -m pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[all]"
```

### "Permission denied" during install

You don't have write access to the system Python.

**Fix:** Install to user directory:
```bash
pip install --user "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[all]"
```

Or use a virtual environment (recommended):
```bash
python3 -m venv ~/.ruffly-env
source ~/.ruffly-env/bin/activate
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[all]"
```

### "ERROR: Could not find a version that satisfies the requirement"

Your Python version is too old.

**Check your version:**
```bash
python3 --version
```

**Required:** Python 3.10 or newer

**Fix (macOS):**
```bash
brew install python@3.12
```

---

## Credential Issues

### "Credential not found"

The credential isn't stored in any of the checked locations.

**Check where it might be:**
```bash
ruffly-credentials which "CREDENTIAL_NAME"
```

**Stores checked (in order):**
1. `.env` file in current directory
2. macOS Keychain
3. 1Password (if configured)

**Fix:** Store the credential:
```bash
ruffly-credentials set "CREDENTIAL_NAME" "your-value"
```

### "keychain access denied" or "security: SecKeychainSearchCopyNext"

macOS Keychain is blocking access.

**Fix 1:** Allow access in Keychain Access app
1. Open "Keychain Access" (in Applications/Utilities)
2. Search for the credential name
3. Double-click it → "Access Control" tab
4. Add your terminal app (Terminal, iTerm, etc.)

**Fix 2:** Use `.env` file instead:
```bash
ruffly-credentials set "API_KEY" "value" --store env
```

### "401 Unauthorized" from an API

Your credential is expired or invalid.

**Check the credential:**
```bash
ruffly-credentials get "SERVICE_API_KEY"
```

**Common causes:**
- API key was revoked
- Token expired (OAuth tokens typically expire)
- Wrong credential name (typo)

**Fix:** Get a fresh credential from the service and update:
```bash
ruffly-credentials set "SERVICE_API_KEY" "new-value"
```

---

## Google OAuth Issues

### "Access blocked: This app's request is invalid"

Your OAuth credentials aren't configured correctly.

**Check your config file:**
```bash
cat ~/.local/share/ruffly-utils/google_auth/config.yml
```

Should contain your client ID and secret:
```yaml
oauth_client_id: "123456789.apps.googleusercontent.com"
oauth_client_secret: "GOCSPX-xxxxxxxxxxxxxxxx"
```

**Fix:** Follow the [Google OAuth Setup Guide](google-oauth-setup.md) to create credentials.

### "Token has been expired or revoked"

Google OAuth tokens expire after 7 days in testing mode.

**Fix:** Re-authenticate:
```bash
ruffly-google-auth add --force
```

Then enter your email when prompted and complete the browser flow.

### "Error 403: access_denied"

You're trying to use a scope that isn't enabled.

**Fix:** Make sure you've enabled all required APIs in Google Cloud Console:
- Google Calendar API
- Google Sheets API
- Google Drive API
- Gmail API (if using mail)
- Google Slides API (if using slides)
- Google Docs API (if using docs)

### "This app isn't verified"

This is expected for personal OAuth apps. Click "Advanced" → "Go to [app name] (unsafe)" to continue.

If you're publishing for others, you'll need to go through Google's verification process.

---

## Slack Issues

### "invalid_auth" or "not_authed"

Your Slack token is invalid or expired.

**Fix:** Re-authenticate:
```bash
ruffly-slack auth login
```

### "missing_scope"

The token doesn't have permission for that action.

**Check required scopes** in the Slack API documentation for the specific endpoint you're calling.

**Fix:** You may need to reinstall the Slack app with additional scopes.

---

## Linear Issues

### "401 Unauthorized"

Your Linear API key is invalid.

**Get a new API key:**
1. Go to https://linear.app/settings/api
2. Create a new personal API key
3. Store it:
```bash
ruffly-credentials set "LINEAR_API_KEY" "lin_api_xxxxxxxxxx"
```

---

## Scheduler Issues

### Scheduled jobs not running

The macOS launch agent might not be loaded.

**Check status:**
```bash
ruffly-scheduler status
```

**Check launchd:**
```bash
launchctl list | grep ruffly
```

**Reload the agent:**
```bash
launchctl unload ~/Library/LaunchAgents/com.ruffly.scheduler.plist
launchctl load ~/Library/LaunchAgents/com.ruffly.scheduler.plist
```

### "No such file or directory" for workspace

The workspace path in your schedule doesn't exist.

**Check your schedules:**
```bash
ruffly-scheduler list
```

**Fix:** Update with a valid path:
```bash
ruffly-scheduler update JOB_NAME --workspace /correct/path
```

---

## 1Password Issues

### "op: command not found"

1Password CLI isn't installed.

**Install:**
```bash
brew install 1password-cli
```

**Sign in:**
```bash
op signin
```

### "Sign in to your account to continue"

Your 1Password session expired.

**Fix:**
```bash
op signin
```

---

## Still Stuck?

1. **Check the logs:** Look for error messages in your terminal output
2. **Try verbose mode:** Some commands support `-v` or `--verbose`
3. **Open an issue:** https://github.com/ruffly/ruffly-agent-utils/issues

When reporting issues, include:
- The exact command you ran
- The full error message
- Your OS and Python version (`python3 --version`)
