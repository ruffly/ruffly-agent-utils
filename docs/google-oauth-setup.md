# Google OAuth Setup Guide

This guide walks you through creating a Google Cloud OAuth application for use with ruffly-google-* CLI utilities.

> **New to ruffly-utils?** Start with the [Google Workspace Getting Started Guide](getting-started-google.md) for a beginner-friendly walkthrough with more context.

## Prerequisites

- A Google account
- Access to [Google Cloud Console](https://console.cloud.google.com/)

## Step 1: Create a Google Cloud Project

1. Go to [Google Cloud Console](https://console.cloud.google.com/)
2. Click the project dropdown at the top of the page
3. Click **New Project**
4. Enter a project name (e.g., "Ruffly Utils")
5. Click **Create**

## Step 2: Enable Required APIs

1. In your new project, go to **APIs & Services > Library**
2. Search for and enable each API you need:
   - **Google Calendar API** (for ruffly-google-calendar)
   - **Google Sheets API** (for ruffly-google-sheets)
   - **Google Drive API** (for ruffly-google-drive, ruffly-google-docs)
   - **Gmail API** (for ruffly-google-mail)
   - **Google Slides API** (for ruffly-google-slides)
   - **Google Docs API** (for ruffly-google-docs)

## Step 3: Configure OAuth Consent Screen

1. Go to **APIs & Services > OAuth consent screen**
2. Select **External** user type (unless you have Google Workspace)
3. Click **Create**
4. Fill in the required fields:
   - **App name**: Ruffly Utils (or your preferred name)
   - **User support email**: Your email
   - **Developer contact email**: Your email
5. Click **Save and Continue**
6. On the **Scopes** page, click **Add or Remove Scopes**
7. Add these scopes (filter by API):
   ```
   https://www.googleapis.com/auth/calendar
   https://www.googleapis.com/auth/spreadsheets
   https://www.googleapis.com/auth/drive
   https://www.googleapis.com/auth/gmail.modify
   https://www.googleapis.com/auth/presentations
   https://www.googleapis.com/auth/documents
   ```
8. Click **Save and Continue**
9. On **Test users**, add your Google account email
10. Click **Save and Continue**

## Step 4: Create OAuth Credentials

1. Go to **APIs & Services > Credentials**
2. Click **Create Credentials > OAuth client ID**
3. Select **Desktop app** as the application type
4. Enter a name (e.g., "Ruffly CLI")
5. Click **Create**
6. You'll see your **Client ID** and **Client Secret** - save these!

## Step 5: Configure ruffly-utils

Add your credentials to the config file:

```bash
# Edit the config file
nano ~/.local/share/ruffly-utils/google_auth/config.yml
```

Or edit the source config directly:

```yaml
# src/ruffly_utils/google_auth/config.yml
oauth_client_id: "YOUR_CLIENT_ID.apps.googleusercontent.com"
oauth_client_secret: "YOUR_CLIENT_SECRET"
```

## Step 6: Authenticate

Run the auth command to complete OAuth flow:

```bash
ruffly-google-auth add
```

This will:
1. Open a browser window for Google sign-in
2. Ask you to authorize the requested scopes
3. Save the refresh token locally

## Publishing Your App (Optional)

By default, your app is in "Testing" mode with a 7-day token expiration. To avoid re-authenticating weekly:

1. Go to **OAuth consent screen**
2. Click **Publish App**
3. Complete the verification process (may require privacy policy URL)

For personal use, you can stay in Testing mode and just re-authenticate when tokens expire.

## Troubleshooting

### "Access blocked: This app's request is invalid"
- Make sure you've added yourself as a test user in the OAuth consent screen

### "Error 403: access_denied"
- Check that you've enabled all required APIs
- Verify the scopes match what's configured

### Token expired
- Run `ruffly-google-auth add` again to re-authenticate
- Consider publishing your app to avoid 7-day expiration

## Security Notes

- Never commit your `oauth_client_secret` to public repositories
- The client secret for desktop apps provides limited security (it's embedded in the app)
- User tokens are stored locally in `~/.ruffly/google_auth/`
- Each user must complete their own OAuth flow
