# Getting Started: HubSpot CRM

Set up HubSpot CRM integration using a private app.

**Time required:** ~10 minutes

## What You'll Set Up

By the end of this guide, you'll be able to:
- List and manage contacts, companies, and deals
- Create and update CRM records
- Search across your HubSpot data
- Have Claude help with CRM tasks

## Requirements

- A HubSpot account (Free or paid)
- **Super admin** access to create private apps

---

## Step 1: Create a Private App

HubSpot uses private apps to authenticate API access. You'll create one in your HubSpot settings.

1. Log in to [HubSpot](https://app.hubspot.com/)
2. Click the **Settings** icon (gear) in the top navigation
3. In the left sidebar, go to **Integrations** → **Private Apps**
4. Click **Create a private app**

### Configure the App

1. **Basic Info tab:**
   - **Name:** Ruffly Utils (or whatever you prefer)
   - **Description:** CLI tools for CRM automation

2. **Scopes tab:** Select the permissions your app needs. For full functionality, enable:

   | Category | Scopes |
   |----------|--------|
   | CRM | `crm.objects.contacts.read`, `crm.objects.contacts.write` |
   | CRM | `crm.objects.companies.read`, `crm.objects.companies.write` |
   | CRM | `crm.objects.deals.read`, `crm.objects.deals.write` |
   | CRM | `crm.objects.custom.read`, `crm.objects.custom.write` (optional) |
   | Settings | `settings.users.read` (for whoami) |

   **Tip:** You can add more scopes later if needed.

3. Click **Create app** in the top right
4. In the confirmation popup, click **Continue creating**

### Copy Your Access Token

1. On your new private app's page, find the **Access token** section
2. Click **Show token**
3. Click **Copy** to copy the token

The token looks like: `pat-na1-xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`

---

## Step 2: Store the Token

Save your token securely:

```bash
ruffly-credentials set "HUBSPOT_API_KEY" "pat-na1-YOUR_TOKEN_HERE"
```

---

## Step 3: Verify It Works

```bash
# Test the connection
ruffly-hubspot test

# Check who you're authenticated as
ruffly-hubspot whoami

# List contacts
ruffly-hubspot contacts list --limit 5
```

You should see your HubSpot data in JSON format.

---

## Common Commands

### Contacts

```bash
# List contacts
ruffly-hubspot contacts list

# Search for a contact
ruffly-hubspot contacts search "john@example.com"

# Create a contact
ruffly-hubspot contacts create \
  --email "newcontact@example.com" \
  --firstname "Jane" \
  --lastname "Smith"

# Get contact details
ruffly-hubspot contacts get CONTACT_ID
```

### Companies

```bash
# List companies
ruffly-hubspot companies list

# Look up by domain
ruffly-hubspot lookup domain "acme.com"

# Create a company
ruffly-hubspot companies create --name "Acme Corp" --domain "acme.com"
```

### Deals

```bash
# List deals
ruffly-hubspot deals list

# Get deal pipelines
ruffly-hubspot deals pipelines

# Create a deal
ruffly-hubspot deals create \
  --name "Enterprise Sale" \
  --pipeline "default" \
  --stage "appointmentscheduled"

# Deal analytics
ruffly-hubspot deals summary
ruffly-hubspot deals velocity --days 90
```

### Activities

```bash
# Get all activities for a contact
ruffly-hubspot timeline get contacts CONTACT_ID

# Create a note
ruffly-hubspot notes create --body "Meeting notes: Discussed pricing options"

# Create a task
ruffly-hubspot tasks create --subject "Follow up on proposal"
```

---

## Token Rotation

For security, rotate your token periodically:

1. Go to your private app in HubSpot Settings
2. Find the **Access token** section
3. Click **Rotate**
4. Update the token in ruffly-utils:

```bash
ruffly-credentials set "HUBSPOT_API_KEY" "pat-na1-NEW_TOKEN_HERE"
```

**Recommendation:** Rotate tokens every 6 months.

---

## Troubleshooting

### "401 Unauthorized" or "Authentication failed"

Your token is invalid, expired, or rotated.

**Fix:** Check your private app in HubSpot and copy the current token:
```bash
ruffly-credentials set "HUBSPOT_API_KEY" "pat-na1-CURRENT_TOKEN"
```

### "403 Forbidden" or "Insufficient scopes"

Your private app doesn't have permission for that action.

**Fix:** Edit your private app in HubSpot and add the required scopes.

### "Private apps aren't available on developer accounts"

Private apps only work in standard HubSpot accounts, not developer/sandbox accounts.

**Fix:** Use a production HubSpot account.

### "You must be a super admin"

Only super admins can create private apps.

**Fix:** Ask a super admin to create the private app for you, or request super admin access.

---

## Next Steps

- [Linear + Slack Setup](getting-started-linear-slack.md) - Add project management
- [Google Workspace Setup](getting-started-google.md) - Add calendar and email
- [Automation Guide](getting-started-automation.md) - Automate CRM tasks

---

## Sources

- [HubSpot Private Apps Overview](https://developers.hubspot.com/docs/apps/legacy-apps/private-apps/overview)
- [Creating Private Apps with Projects](https://developers.hubspot.com/docs/platform/create-private-apps-with-projects)
