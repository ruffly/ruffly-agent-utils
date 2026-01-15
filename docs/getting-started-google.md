# Getting Started: Google Workspace

Set up Google Calendar, Sheets, Docs, Drive, Gmail, and Slides integration.

**Time required:** ~20 minutes (one-time setup)

## What You'll Set Up

By the end of this guide, you'll be able to:
- Ask Claude to check your calendar
- Read and write Google Sheets
- Access files in Google Drive
- Send emails through Gmail
- Create and edit Google Slides and Docs

## Why You Need Your Own OAuth App

Unlike simple API keys, Google requires an OAuth application to access your personal data. You'll create a free Google Cloud project that authorizes ruffly-utils to act on your behalf.

**This is a one-time setup.** Once configured, it works for all Google services.

---

## Quick Setup (if you've done OAuth before)

If you're familiar with Google Cloud Console:

1. Create a project and enable Calendar, Sheets, Drive, Gmail, Slides, and Docs APIs
2. Configure OAuth consent screen (External, add yourself as test user)
3. Create Desktop app credentials
4. Add to `~/.local/share/ruffly-utils/google_auth/config.yml`:
   ```yaml
   oauth_client_id: "YOUR_CLIENT_ID.apps.googleusercontent.com"
   oauth_client_secret: "YOUR_CLIENT_SECRET"
   ```
5. Run `ruffly-google-auth add`

For detailed steps, see the [OAuth Setup Guide](google-oauth-setup.md).

---

## Step-by-Step Setup (for beginners)

### What is OAuth?

OAuth lets you grant apps limited access to your Google account without sharing your password. When you click "Sign in with Google" on websites, that's OAuth.

For ruffly-utils, you'll create your own mini-app that has permission to access your calendar, sheets, etc.

### Step 1: Create a Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Sign in with your Google account
3. Click the project dropdown (top left, might say "Select a project")
4. Click **New Project**
5. Name it something like "Ruffly Utils" or "My CLI Tools"
6. Click **Create**

Wait a few seconds for the project to be created, then make sure it's selected in the dropdown.

### Step 2: Enable the APIs

You need to turn on each Google API you want to use:

1. In the left sidebar, click **APIs & Services** → **Library**
2. Search for and enable each of these (click each one, then click **Enable**):
   - Google Calendar API
   - Google Sheets API
   - Google Drive API
   - Gmail API
   - Google Slides API
   - Google Docs API

**Tip:** You can skip APIs you don't need (e.g., skip Gmail if you only want Calendar).

### Step 3: Set Up OAuth Consent Screen

This tells Google what your app is called and what it wants to access:

1. Go to **APIs & Services** → **OAuth consent screen**
2. Choose **External** (unless you have Google Workspace admin access)
3. Click **Create**
4. Fill in:
   - **App name:** Ruffly Utils
   - **User support email:** Your email
   - **Developer contact email:** Your email
5. Click **Save and Continue**
6. On the Scopes page, click **Add or Remove Scopes**
7. Add these scopes (you can search/filter):
   - `calendar` - Google Calendar
   - `spreadsheets` - Google Sheets
   - `drive` - Google Drive
   - `gmail.modify` - Gmail
   - `presentations` - Google Slides
   - `documents` - Google Docs
8. Click **Save and Continue**
9. On **Test users**, click **Add Users** and enter your Google email
10. Click **Save and Continue**

### Step 4: Create Credentials

Now you'll get the actual keys your app needs:

1. Go to **APIs & Services** → **Credentials**
2. Click **Create Credentials** → **OAuth client ID**
3. For Application type, choose **Desktop app**
4. Name it "Ruffly CLI"
5. Click **Create**
6. **Copy both values** - the Client ID and Client Secret

### Step 5: Add Credentials to ruffly-utils

Create the config file:

```bash
mkdir -p ~/.local/share/ruffly-utils/google_auth
nano ~/.local/share/ruffly-utils/google_auth/config.yml
```

Paste this (replacing with your actual values):

```yaml
oauth_client_id: "123456789-xxxx.apps.googleusercontent.com"
oauth_client_secret: "GOCSPX-xxxxxxxxxxxxxxxxxxxx"
```

Save and exit (`Ctrl+X`, then `Y`, then `Enter` in nano).

### Step 6: Authenticate

Now connect your Google account:

```bash
ruffly-google-auth add
```

1. A browser window will open
2. Sign in with your Google account
3. Click through the "This app isn't verified" warning (click Advanced → Go to Ruffly Utils)
4. Grant the requested permissions
5. Close the browser tab when done

You should see a success message in your terminal.

---

## Verify It Works

Test each service you enabled:

```bash
# List your calendar events for today
ruffly-google-calendar events list -A you@gmail.com --today

# List your recent Google Drive files
ruffly-google-drive list -A you@gmail.com --limit 5

# List your Gmail labels
ruffly-google-mail labels list -A you@gmail.com
```

Replace `you@gmail.com` with the email you authenticated with.

---

## Multi-Account Support

You can add multiple Google accounts:

```bash
# Add work account
ruffly-google-auth add
# (sign in with work@company.com)

# Add personal account
ruffly-google-auth add
# (sign in with personal@gmail.com)

# Use either account with -A flag
ruffly-google-calendar events list -A work@company.com
ruffly-google-calendar events list -A personal@gmail.com
```

List your authenticated accounts:
```bash
ruffly-google-auth list
```

---

## Common Tasks

### Check today's calendar

```bash
ruffly-google-calendar events list -A you@gmail.com --today
```

### Read a Google Sheet

```bash
# Get the sheet ID from the URL: docs.google.com/spreadsheets/d/SHEET_ID/edit
ruffly-google-sheets read "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms" "A1:C10" -A you@gmail.com
```

### List Drive files in a folder

```bash
ruffly-google-drive list -A you@gmail.com --folder "FOLDER_ID"
```

### Create a calendar event

```bash
ruffly-google-calendar events create -A you@gmail.com \
  --title "Team meeting" \
  --start "2025-01-20T14:00:00" \
  --end "2025-01-20T15:00:00"
```

---

## Token Expiration

If you're in "Testing" mode (the default), your tokens expire after 7 days. When they expire, just re-authenticate:

```bash
ruffly-google-auth add --force
```

To avoid this, you can publish your app (requires privacy policy URL and Google review for some scopes). For personal use, re-authenticating weekly is usually fine.

---

## Troubleshooting

### "Access blocked: This app's request is invalid"

- Make sure you added yourself as a test user in the OAuth consent screen
- Double-check the client ID and secret in your config file

### "Error 403: access_denied"

- Verify you enabled the required API (e.g., Google Calendar API)
- Check that the scopes match

### "Token expired"

Re-authenticate: `ruffly-google-auth add --force`

See the full [Troubleshooting Guide](troubleshooting.md) for more help.

---

## Next Steps

- [Linear + Slack Setup](getting-started-linear-slack.md) - Add project management and messaging
- [Automation Guide](getting-started-automation.md) - Schedule Claude to check your calendar daily
- [Example Workflows](../examples/) - Copy-paste workflow templates
