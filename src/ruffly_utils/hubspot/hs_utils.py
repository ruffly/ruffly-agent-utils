#!/usr/bin/env python3
"""HubSpot CLI wrapper for CRM operations.

Provides a simplified interface to HubSpot API using the official Python SDK.
"""

import json
import subprocess
import sys
from typing import Optional

import click

from ruffly_utils.cache import Cache
from ruffly_utils.audit import log_operation
from ruffly_utils.safety import (
    dry_run_option,
    confirm_option,
    force_option,
    max_batch_option,
    run_safety_checks,
    format_destructive_result,
)
from ruffly_utils.update_check import add_update_check_to_cli

# Auth type for credential lookup (team credentials shared via 1Password)
AUTH_TYPE = "team"

# OAuth constants
HUBSPOT_AUTH_URL = "https://app.hubspot.com/oauth/authorize"
HUBSPOT_TOKEN_URL = "https://api.hubapi.com/oauth/v1/token"

# OAuth credential keys (stored in keychain)
CREDENTIAL_OAUTH_ACCESS_TOKEN = "HUBSPOT_OAUTH_ACCESS_TOKEN"
CREDENTIAL_OAUTH_REFRESH_TOKEN = "HUBSPOT_OAUTH_REFRESH_TOKEN"

# Required OAuth scopes for CRM access
HUBSPOT_OAUTH_SCOPES = [
    "oauth",
    "crm.objects.contacts.read",
    "crm.objects.contacts.write",
    "crm.objects.companies.read",
    "crm.objects.companies.write",
    "crm.objects.deals.read",
    "crm.objects.deals.write",
    "tickets",
    "crm.schemas.contacts.read",
    "sales-email-read",
]

# Lazy import hubspot to allow CLI to work even if hubspot isn't installed
_hubspot_client = None

# Cache configuration
cache = Cache("hubspot")

# TTL constants (in seconds) - HubSpot reference data is fairly stable
FIVE_DAYS = 5 * 24 * 60 * 60  # 432000 seconds

TTL_PIPELINES = FIVE_DAYS  # Pipelines/stages rarely change
TTL_OWNERS = FIVE_DAYS  # Owners (users) rarely change


# --- Default properties for each object type ---

DEFAULT_PROPERTIES = {
    "contacts": ["firstname", "lastname", "email", "lifecyclestage", "createdate"],
    "companies": ["name", "domain", "industry", "numberofemployees", "createdate"],
    "deals": ["dealname", "amount", "dealstage", "closedate", "pipeline", "createdate"],
    "products": ["name", "price", "hs_sku", "description"],
    "lineitems": ["name", "quantity", "price", "amount"],
    "tickets": ["subject", "content", "hs_ticket_priority", "hs_pipeline_stage", "createdate"],
    "notes": ["hs_note_body", "hs_timestamp", "hubspot_owner_id"],
    "tasks": ["hs_task_subject", "hs_task_body", "hs_task_status", "hs_timestamp",
              "hubspot_owner_id", "hs_task_priority"],
    "calls": ["hs_call_title", "hs_call_body", "hs_call_status", "hs_call_duration",
              "hs_timestamp", "hubspot_owner_id"],
    "emails": ["hs_email_subject", "hs_email_text", "hs_email_status", "hs_timestamp",
               "hubspot_owner_id", "hs_email_direction"],
    "meetings": ["hs_meeting_title", "hs_meeting_body", "hs_meeting_start_time",
                 "hs_meeting_end_time", "hs_timestamp", "hubspot_owner_id"],
}


def get_api_token() -> str:
    """Get HubSpot API token using OAuth or Private App token.

    Priority:
    1. OAuth access token (with automatic refresh)
    2. Private App token (HUBSPOT_API_KEY)
    3. Environment variables
    """
    # First, try OAuth access token
    oauth_token = get_credential(CREDENTIAL_OAUTH_ACCESS_TOKEN)
    if oauth_token:
        # Try to use it; if it fails, we'll refresh
        return oauth_token

    # Check for refresh token and try to refresh
    refresh_token = get_credential(CREDENTIAL_OAUTH_REFRESH_TOKEN)
    if refresh_token:
        refreshed = _refresh_oauth_token()
        if refreshed:
            return refreshed

    # Try Private App token via ruffly-credentials
    try:
        result = subprocess.run(
            ["ruffly-credentials", "get", "HUBSPOT_API_KEY"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            return data["value"]
    except (json.JSONDecodeError, KeyError, FileNotFoundError):
        pass

    # Fallback to environment variable
    import os
    token = os.environ.get("HUBSPOT_API_KEY") or os.environ.get("HUBSPOT_ACCESS_TOKEN")
    if token:
        return token

    error_exit(
        "No HubSpot API token found. Authenticate with:\n"
        "  ruffly-hubspot auth login          # OAuth (recommended)\n"
        "  ruffly-credentials set HUBSPOT_API_KEY <token>  # Private App token"
    )
    return ""  # Never reached


def get_client():
    """Get or create HubSpot client."""
    global _hubspot_client
    if _hubspot_client is None:
        try:
            from hubspot import HubSpot
        except ImportError:
            error_exit(
                "hubspot-api-client not installed. Install with:\n"
                "  pip install hubspot-api-client"
            )

        token = get_api_token()
        _hubspot_client = HubSpot(access_token=token)
    return _hubspot_client


def output(data) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


def handle_api_error(error) -> None:
    """Handle HubSpot API errors with user-friendly messages."""
    status = getattr(error, "status", None)
    message = str(error)

    if status == 401:
        error_exit(
            "Authentication failed. Check your API token.\n"
            "Try: ruffly-credentials refresh HUBSPOT_API_KEY  # Check for updates\n"
            "Or:  ruffly-hubspot auth login  # Re-authenticate with OAuth"
        )
    elif status == 403:
        error_exit(
            "Permission denied. Your API token may lack required scopes.\n"
            "Check your OAuth app or private app configuration in HubSpot."
        )
    elif status == 429:
        error_exit("Rate limit exceeded. Please wait before retrying.")
    else:
        error_exit(f"HubSpot API error: {message}")


# --- OAuth Credential Helpers ---

def store_credential(key: str, value: str) -> None:
    """Store a credential in keychain via ruffly-credentials."""
    try:
        subprocess.run(
            ["ruffly-credentials", "set", key, value],
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError:
        pass


def get_credential(key: str) -> Optional[str]:
    """Get a credential from keychain via ruffly-credentials."""
    try:
        result = subprocess.run(
            ["ruffly-credentials", "get", key, "--store", "keychain"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            return data.get("value")
    except (json.JSONDecodeError, FileNotFoundError):
        pass
    return None


def delete_credential(key: str) -> None:
    """Delete a credential from keychain via ruffly-credentials."""
    try:
        subprocess.run(
            ["ruffly-credentials", "delete", key, "--store", "keychain"],
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError:
        pass


def _get_oauth_client_credentials() -> tuple[str, str]:
    """Get OAuth client_id and client_secret from 1Password.

    Returns (client_id, client_secret) tuple.
    """
    client_id = ""
    client_secret = ""
    op_accounts = ["team.1password.com", "my.1password.com"]

    # Try to get client_id from 1Password
    for account in op_accounts:
        if client_id:
            break
        for field in ["password", "credential"]:
            try:
                result = subprocess.run(
                    ["op", "item", "get", "HUBSPOT_OAUTH_CLIENT_ID",
                     "--field", field, "--account", account, "--reveal"],
                    capture_output=True, text=True,
                )
                if result.returncode == 0 and result.stdout.strip():
                    client_id = result.stdout.strip()
                    break
            except Exception:
                pass

    # Try to get client_secret from 1Password
    for account in op_accounts:
        if client_secret:
            break
        for field in ["password", "credential"]:
            try:
                result = subprocess.run(
                    ["op", "item", "get", "HUBSPOT_OAUTH_CLIENT_SECRET",
                     "--field", field, "--account", account, "--reveal"],
                    capture_output=True, text=True,
                )
                if result.returncode == 0 and result.stdout.strip():
                    client_secret = result.stdout.strip()
                    break
            except Exception:
                pass

    return client_id, client_secret


def _refresh_oauth_token() -> Optional[str]:
    """Refresh the OAuth access token using the refresh token.

    Returns new access token if successful, None otherwise.
    """
    import requests

    refresh_token = get_credential(CREDENTIAL_OAUTH_REFRESH_TOKEN)
    if not refresh_token:
        return None

    client_id, client_secret = _get_oauth_client_credentials()
    if not client_id or not client_secret:
        return None

    try:
        response = requests.post(
            HUBSPOT_TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
            },
        )

        if response.status_code == 200:
            token_data = response.json()
            access_token = token_data.get("access_token")
            new_refresh_token = token_data.get("refresh_token")

            if access_token:
                store_credential(CREDENTIAL_OAUTH_ACCESS_TOKEN, access_token)
            if new_refresh_token:
                store_credential(CREDENTIAL_OAUTH_REFRESH_TOKEN, new_refresh_token)

            return access_token
    except Exception:
        pass

    return None


def format_object(obj) -> dict:
    """Format a HubSpot object for output."""
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    return obj


def format_objects(objects) -> list:
    """Format a list of HubSpot objects for output."""
    return [format_object(obj) for obj in objects]


def format_pipelines(response) -> list:
    """Format pipeline response for output."""
    pipelines = []
    for pipeline in response.results:
        stages = []
        for stage in pipeline.stages:
            stages.append({
                "id": stage.id,
                "label": stage.label,
                "display_order": stage.display_order,
                "metadata": stage.metadata,
            })
        pipelines.append({
            "id": pipeline.id,
            "label": pipeline.label,
            "display_order": pipeline.display_order,
            "stages": stages,
        })
    return pipelines


def get_properties(object_type: str, custom_props: Optional[str]) -> list:
    """Get property list for an object type."""
    if custom_props:
        return custom_props.split(",")
    return DEFAULT_PROPERTIES.get(object_type, [])


def generic_object_list(object_type: str, limit: int, properties: Optional[str]) -> None:
    """List generic objects (notes, tasks, calls, emails, meetings)."""
    try:
        client = get_client()
        prop_list = get_properties(object_type, properties)

        response = client.crm.objects.basic_api.get_page(
            object_type=object_type,
            limit=min(limit, 100),
            properties=prop_list,
        )

        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


def generic_object_get(object_type: str, object_id: str, properties: Optional[str]) -> None:
    """Get a generic object by ID."""
    try:
        client = get_client()
        prop_list = properties.split(",") if properties else None

        obj = client.crm.objects.basic_api.get_by_id(
            object_type=object_type,
            object_id=object_id,
            properties=prop_list,
        )

        output(format_object(obj))

    except Exception as e:
        handle_api_error(e)


def generic_object_search(
    object_type: str,
    query: str,
    search_property: str,
    result_properties: list,
    limit: int,
) -> None:
    """Search generic objects."""
    try:
        client = get_client()

        search_request = {
            "filter_groups": [{
                "filters": [{
                    "propertyName": search_property,
                    "operator": "CONTAINS_TOKEN",
                    "value": query,
                }]
            }],
            "properties": result_properties,
            "limit": min(limit, 100),
        }

        response = client.crm.objects.search_api.do_search(
            object_type=object_type,
            public_object_search_request=search_request,
        )
        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


def parse_properties(props_str: str) -> dict:
    """Parse comma-separated key=value pairs into a dict."""
    if not props_str:
        return {}
    properties = {}
    for item in props_str.split(","):
        if "=" in item:
            key, value = item.split("=", 1)
            properties[key.strip()] = value.strip()
    return properties


def generic_object_create(object_type: str, properties: dict) -> None:
    """Create a generic object."""
    try:
        client = get_client()

        response = client.crm.objects.basic_api.create(
            object_type=object_type,
            simple_public_object_input_for_create={"properties": properties},
        )

        log_operation(
            service="hubspot",
            operation="create",
            resource_type=object_type,
            resource_id=response.id,
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


def generic_object_update(object_type: str, object_id: str, properties: dict) -> None:
    """Update a generic object."""
    try:
        client = get_client()

        response = client.crm.objects.basic_api.update(
            object_type=object_type,
            object_id=object_id,
            simple_public_object_input={"properties": properties},
        )

        log_operation(
            service="hubspot",
            operation="update",
            resource_type=object_type,
            resource_id=object_id,
            details=properties,
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


def generic_object_delete(object_type: str, object_id: str) -> None:
    """Delete a generic object."""
    try:
        client = get_client()

        client.crm.objects.basic_api.archive(
            object_type=object_type,
            object_id=object_id,
        )

        log_operation(
            service="hubspot",
            operation="delete",
            resource_type=object_type,
            resource_id=object_id,
        )

        output({"deleted": True, "id": object_id, "object_type": object_type})

    except Exception as e:
        handle_api_error(e)


# --- CLI ---

@click.group()
def cli():
    """HubSpot CLI for CRM operations."""
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


# --- Auth commands ---

@cli.command()
def whoami():
    """Check authentication status and account info."""
    try:
        client = get_client()
        # Get account info
        account = client.settings.users.users_api.get_page()
        output({
            "authenticated": True,
            "users": format_objects(account.results) if account.results else [],
        })
    except Exception as e:
        handle_api_error(e)


@cli.command()
def test():
    """Test API connection."""
    try:
        client = get_client()
        # Try to fetch 1 contact to verify connection
        client.crm.contacts.basic_api.get_page(limit=1)
        output({"connected": True, "message": "API connection successful"})
    except Exception as e:
        handle_api_error(e)


@cli.group()
def auth():
    """Manage authentication."""
    pass


@auth.command("login")
def auth_login():
    """Login via browser OAuth (recommended for users).

    Opens browser for HubSpot sign-in. OAuth app credentials must be in 1Password.
    """
    import http.server
    import secrets
    import urllib.parse
    import webbrowser

    # Get OAuth client credentials
    client_id, client_secret = _get_oauth_client_credentials()
    if not client_id or not client_secret:
        error_exit(
            "OAuth client credentials not configured.\n"
            "Admin must store in 1Password:\n"
            "  - HUBSPOT_OAUTH_CLIENT_ID\n"
            "  - HUBSPOT_OAUTH_CLIENT_SECRET\n\n"
            "Or use Private App token:\n"
            "  ruffly-credentials set HUBSPOT_API_KEY <token>"
        )

    redirect_uri = "http://localhost:8080/callback"

    # Generate state for CSRF protection
    state = secrets.token_urlsafe(16)

    # Build authorization URL
    scope = " ".join(HUBSPOT_OAUTH_SCOPES)
    auth_params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": scope,
        "state": state,
    }
    auth_url = f"{HUBSPOT_AUTH_URL}?" + urllib.parse.urlencode(auth_params)

    # Store for callback handler
    received_code = {"code": None, "error": None, "state": None}

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass  # Suppress logging

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            params = urllib.parse.parse_qs(parsed.query)

            if parsed.path == "/callback":
                received_code["code"] = params.get("code", [None])[0]
                received_code["error"] = params.get("error", [None])[0]
                received_code["state"] = params.get("state", [None])[0]

                self.send_response(200)
                self.send_header("Content-type", "text/html")
                self.end_headers()

                if received_code["error"]:
                    self.wfile.write(b"<h1>Authentication Failed</h1><p>You can close this window.</p>")
                else:
                    self.wfile.write(b"<h1>Authentication Successful</h1><p>You can close this window.</p>")
            else:
                self.send_response(404)
                self.end_headers()

    # Start local server
    try:
        server = http.server.HTTPServer(("localhost", 8080), CallbackHandler)
    except OSError as e:
        error_exit(f"Could not start callback server on port 8080: {e}")

    print("Opening browser for HubSpot login...", file=sys.stderr)
    webbrowser.open(auth_url)

    # Wait for callback (with timeout)
    server.timeout = 120  # 2 minutes
    server.handle_request()
    server.server_close()

    # Validate response
    if received_code["error"]:
        error_exit(f"OAuth error: {received_code['error']}")

    if not received_code["code"]:
        error_exit("No authorization code received")

    if received_code["state"] != state:
        error_exit("State mismatch - possible CSRF attack")

    # Exchange code for token
    try:
        import requests
    except ImportError:
        error_exit("requests package required. Run: pip install requests")

    try:
        token_response = requests.post(
            HUBSPOT_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "code": received_code["code"],
            },
        )

        if token_response.status_code != 200:
            error_exit(f"Token exchange failed: {token_response.text}")

        token_result = token_response.json()
        access_token = token_result.get("access_token")
        refresh_token = token_result.get("refresh_token", "")

        if not access_token:
            error_exit("No access token in response")

        # Store tokens
        store_credential(CREDENTIAL_OAUTH_ACCESS_TOKEN, access_token)
        if refresh_token:
            store_credential(CREDENTIAL_OAUTH_REFRESH_TOKEN, refresh_token)

        # Get user info
        try:
            from hubspot import HubSpot
            client = HubSpot(access_token=access_token)
            account = client.settings.users.users_api.get_page()
            if account.results:
                user = account.results[0]
                user_email = getattr(user, "email", "")
                output({
                    "logged_in": True,
                    "user": user_email,
                    "message": f"Successfully logged in as {user_email}",
                })
            else:
                output({
                    "logged_in": True,
                    "message": "Successfully logged in",
                })
        except Exception:
            output({
                "logged_in": True,
                "message": "Successfully logged in",
            })

    except Exception as e:
        error_exit(f"Token exchange failed: {str(e)}")


@auth.command("logout")
def auth_logout():
    """Logout and remove stored credentials."""
    # Remove OAuth tokens
    oauth_token = get_credential(CREDENTIAL_OAUTH_ACCESS_TOKEN)
    if oauth_token:
        delete_credential(CREDENTIAL_OAUTH_ACCESS_TOKEN)
        delete_credential(CREDENTIAL_OAUTH_REFRESH_TOKEN)
        output({"logged_out": True, "type": "oauth"})
        return

    output({"logged_out": False, "message": "Not logged in via OAuth"})


@auth.command("status")
def auth_status():
    """Check current authentication status."""
    # Check OAuth tokens
    oauth_token = get_credential(CREDENTIAL_OAUTH_ACCESS_TOKEN)
    if oauth_token:
        # Verify token is still valid
        try:
            from hubspot import HubSpot
            client = HubSpot(access_token=oauth_token)
            account = client.settings.users.users_api.get_page()
            if account.results:
                user = account.results[0]
                output({
                    "authenticated": True,
                    "type": "oauth",
                    "user": getattr(user, "email", "unknown"),
                })
                return
        except Exception:
            # Token might be expired, try refresh
            refreshed = _refresh_oauth_token()
            if refreshed:
                output({
                    "authenticated": True,
                    "type": "oauth",
                    "message": "Token refreshed",
                })
                return

    # Check Private App token
    try:
        result = subprocess.run(
            ["ruffly-credentials", "get", "HUBSPOT_API_KEY"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            output({
                "authenticated": True,
                "type": "private_app",
                "message": "Using Private App token",
            })
            return
    except Exception:
        pass

    output({
        "authenticated": False,
        "message": "Not authenticated. Run: ruffly-hubspot auth login",
    })


# --- Contacts commands ---

@cli.group()
def contacts():
    """Manage HubSpot contacts."""
    pass


@contacts.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of contacts")
@click.option("--email", help="Filter by email (contains)")
@click.option("--firstname", help="Filter by first name")
@click.option("--lastname", help="Filter by last name")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def contacts_list(
    limit: int,
    email: Optional[str],
    firstname: Optional[str],
    lastname: Optional[str],
    properties: Optional[str],
):
    """List contacts with optional filters."""
    try:
        client = get_client()

        prop_list = (
            properties.split(",") if properties
            else ["firstname", "lastname", "email", "lifecyclestage", "createdate"]
        )

        # Build filters if any provided
        filters = []
        if email:
            filters.append({"propertyName": "email", "operator": "CONTAINS_TOKEN", "value": email})
        if firstname:
            filters.append({"propertyName": "firstname", "operator": "CONTAINS_TOKEN", "value": firstname})
        if lastname:
            filters.append({"propertyName": "lastname", "operator": "CONTAINS_TOKEN", "value": lastname})

        if filters:
            # Use search API
            search_request = {
                "filter_groups": [{"filters": filters}],
                "properties": prop_list,
                "limit": min(limit, 100),
            }
            response = client.crm.contacts.search_api.do_search(search_request)
        else:
            # Use basic list API
            response = client.crm.contacts.basic_api.get_page(
                limit=min(limit, 100),
                properties=prop_list,
            )

        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


@contacts.command("get")
@click.argument("contact_id")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def contacts_get(contact_id: str, properties: Optional[str]):
    """Get a contact by ID."""
    try:
        client = get_client()

        prop_list = properties.split(",") if properties else None

        contact = client.crm.contacts.basic_api.get_by_id(
            contact_id,
            properties=prop_list,
        )

        output(format_object(contact))

    except Exception as e:
        handle_api_error(e)


@contacts.command("search")
@click.argument("query")
@click.option("--limit", "-l", default=10, help="Maximum results")
def contacts_search(query: str, limit: int):
    """Search contacts by email."""
    try:
        client = get_client()

        search_request = {
            "filter_groups": [{
                "filters": [{
                    "propertyName": "email",
                    "operator": "CONTAINS_TOKEN",
                    "value": query,
                }]
            }],
            "properties": ["firstname", "lastname", "email", "lifecyclestage"],
            "limit": min(limit, 100),
        }

        response = client.crm.contacts.search_api.do_search(search_request)
        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


@contacts.command("count")
@click.option("--lifecycle", help="Filter by lifecycle stage")
def contacts_count(lifecycle: Optional[str]):
    """Count total contacts."""
    try:
        client = get_client()

        # Use search to count (limited to 10000)
        filters = []
        if lifecycle:
            filters.append({"propertyName": "lifecyclestage", "operator": "EQ", "value": lifecycle})

        total = 0
        after = None

        while True:
            search_request = {
                "filter_groups": [{"filters": filters}] if filters else [],
                "properties": ["email"],
                "limit": 100,
            }
            if after:
                search_request["after"] = after

            response = client.crm.contacts.search_api.do_search(search_request)
            total += len(response.results)

            if not response.paging or not response.paging.next:
                break
            after = response.paging.next.after

            if total >= 10000:
                break

        result = {"count": total}
        if lifecycle:
            result["lifecycle"] = lifecycle
        if total >= 10000:
            result["note"] = "Count limited to 10000"

        output(result)

    except Exception as e:
        handle_api_error(e)


@contacts.command("create")
@click.option("--email", required=True, help="Contact email address")
@click.option("--firstname", help="Contact first name")
@click.option("--lastname", help="Contact last name")
@click.option("--props", help="Additional properties as key=value,key=value")
def contacts_create(email: str, firstname: Optional[str], lastname: Optional[str],
                    props: Optional[str]):
    """Create a new contact."""
    try:
        client = get_client()

        properties = {"email": email}
        if firstname:
            properties["firstname"] = firstname
        if lastname:
            properties["lastname"] = lastname
        if props:
            properties.update(parse_properties(props))

        response = client.crm.contacts.basic_api.create(
            simple_public_object_input_for_create={"properties": properties}
        )

        log_operation(
            service="hubspot",
            operation="create",
            resource_type="contact",
            resource_id=response.id,
            details={"email": email},
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@contacts.command("update")
@click.argument("contact_id")
@click.option("--props", "-p", required=True, help="Properties to update as key=value,key=value")
def contacts_update(contact_id: str, props: str):
    """Update a contact."""
    try:
        client = get_client()

        properties = parse_properties(props)
        if not properties:
            error_exit("No valid properties provided. Use format: key=value,key=value")

        response = client.crm.contacts.basic_api.update(
            contact_id=contact_id,
            simple_public_object_input={"properties": properties}
        )

        log_operation(
            service="hubspot",
            operation="update",
            resource_type="contact",
            resource_id=contact_id,
            details=properties,
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@contacts.command("delete")
@click.argument("contact_id")
@dry_run_option
@confirm_option
@force_option
def contacts_delete(contact_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a contact."""
    try:
        items = [{"id": contact_id, "type": "contact"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="contact",
            tool="ruffly-hubspot",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_client()
        client.crm.contacts.basic_api.archive(contact_id=contact_id)

        log_operation(
            service="hubspot",
            operation="delete",
            resource_type="contact",
            resource_id=contact_id,
        )

        output(format_destructive_result("delete", "contact", items))

    except Exception as e:
        handle_api_error(e)


# --- Companies commands ---

@cli.group()
def companies():
    """Manage HubSpot companies."""
    pass


@companies.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of companies")
@click.option("--name", help="Filter by company name (contains)")
@click.option("--domain", help="Filter by domain")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def companies_list(
    limit: int,
    name: Optional[str],
    domain: Optional[str],
    properties: Optional[str],
):
    """List companies with optional filters."""
    try:
        client = get_client()

        prop_list = (
            properties.split(",") if properties
            else ["name", "domain", "industry", "numberofemployees", "createdate"]
        )

        filters = []
        if name:
            filters.append({"propertyName": "name", "operator": "CONTAINS_TOKEN", "value": name})
        if domain:
            filters.append({"propertyName": "domain", "operator": "EQ", "value": domain})

        if filters:
            search_request = {
                "filter_groups": [{"filters": filters}],
                "properties": prop_list,
                "limit": min(limit, 100),
            }
            response = client.crm.companies.search_api.do_search(search_request)
        else:
            response = client.crm.companies.basic_api.get_page(
                limit=min(limit, 100),
                properties=prop_list,
            )

        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


@companies.command("get")
@click.argument("company_id")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def companies_get(company_id: str, properties: Optional[str]):
    """Get a company by ID."""
    try:
        client = get_client()

        prop_list = properties.split(",") if properties else None

        company = client.crm.companies.basic_api.get_by_id(
            company_id,
            properties=prop_list,
        )

        output(format_object(company))

    except Exception as e:
        handle_api_error(e)


@companies.command("create")
@click.option("--name", required=True, help="Company name")
@click.option("--domain", help="Company domain")
@click.option("--props", help="Additional properties as key=value,key=value")
def companies_create(name: str, domain: Optional[str], props: Optional[str]):
    """Create a new company."""
    try:
        client = get_client()

        properties = {"name": name}
        if domain:
            properties["domain"] = domain
        if props:
            properties.update(parse_properties(props))

        response = client.crm.companies.basic_api.create(
            simple_public_object_input_for_create={"properties": properties}
        )

        log_operation(
            service="hubspot",
            operation="create",
            resource_type="company",
            resource_id=response.id,
            details={"name": name, "domain": domain},
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@companies.command("update")
@click.argument("company_id")
@click.option("--props", "-p", required=True, help="Properties to update as key=value,key=value")
def companies_update(company_id: str, props: str):
    """Update a company."""
    try:
        client = get_client()

        properties = parse_properties(props)
        if not properties:
            error_exit("No valid properties provided. Use format: key=value,key=value")

        response = client.crm.companies.basic_api.update(
            company_id=company_id,
            simple_public_object_input={"properties": properties}
        )

        log_operation(
            service="hubspot",
            operation="update",
            resource_type="company",
            resource_id=company_id,
            details=properties,
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@companies.command("delete")
@click.argument("company_id")
@dry_run_option
@confirm_option
@force_option
def companies_delete(company_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a company."""
    try:
        items = [{"id": company_id, "type": "company"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="company",
            tool="ruffly-hubspot",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_client()
        client.crm.companies.basic_api.archive(company_id=company_id)

        log_operation(
            service="hubspot",
            operation="delete",
            resource_type="company",
            resource_id=company_id,
        )

        output(format_destructive_result("delete", "company", items))

    except Exception as e:
        handle_api_error(e)


# --- Deals commands ---

@cli.group()
def deals():
    """Manage HubSpot deals."""
    pass


@deals.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of deals")
@click.option("--stage", help="Filter by deal stage")
@click.option("--pipeline", help="Filter by pipeline")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def deals_list(
    limit: int,
    stage: Optional[str],
    pipeline: Optional[str],
    properties: Optional[str],
):
    """List deals with optional filters."""
    try:
        client = get_client()

        prop_list = (
            properties.split(",") if properties
            else ["dealname", "amount", "dealstage", "closedate", "pipeline", "createdate"]
        )

        filters = []
        if stage:
            filters.append({"propertyName": "dealstage", "operator": "EQ", "value": stage})
        if pipeline:
            filters.append({"propertyName": "pipeline", "operator": "EQ", "value": pipeline})

        if filters:
            search_request = {
                "filter_groups": [{"filters": filters}],
                "properties": prop_list,
                "limit": min(limit, 100),
            }
            response = client.crm.deals.search_api.do_search(search_request)
        else:
            response = client.crm.deals.basic_api.get_page(
                limit=min(limit, 100),
                properties=prop_list,
            )

        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


@deals.command("get")
@click.argument("deal_id")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def deals_get(deal_id: str, properties: Optional[str]):
    """Get a deal by ID."""
    try:
        client = get_client()

        prop_list = properties.split(",") if properties else None

        deal = client.crm.deals.basic_api.get_by_id(
            deal_id,
            properties=prop_list,
        )

        output(format_object(deal))

    except Exception as e:
        handle_api_error(e)


@deals.command("pipelines")
@click.option("--no-cache", is_flag=True, help="Bypass cache and fetch fresh data")
def deals_pipelines(no_cache: bool):
    """List deal pipelines with stages."""
    try:
        cache_key = "deals_pipelines"

        # Check cache first (unless bypassed)
        if not no_cache:
            cached = cache.get(cache_key)
            if cached:
                output(cached)
                return

        client = get_client()
        response = client.crm.pipelines.pipelines_api.get_all("deals")
        pipelines_data = format_pipelines(response)

        # Cache the result
        cache.set(cache_key, pipelines_data, TTL_PIPELINES)

        output(pipelines_data)

    except Exception as e:
        handle_api_error(e)


@deals.command("summary")
@click.option("--pipeline", help="Filter by pipeline")
def deals_summary(pipeline: Optional[str]):
    """Summarize deals by stage."""
    try:
        client = get_client()

        # Get all deals
        filters = []
        if pipeline:
            filters.append({"propertyName": "pipeline", "operator": "EQ", "value": pipeline})

        all_deals = []
        after = None

        while True:
            if filters:
                search_request = {
                    "filter_groups": [{"filters": filters}],
                    "properties": ["dealname", "amount", "dealstage", "pipeline"],
                    "limit": 100,
                }
                if after:
                    search_request["after"] = after
                response = client.crm.deals.search_api.do_search(search_request)
            else:
                response = client.crm.deals.basic_api.get_page(
                    limit=100,
                    properties=["dealname", "amount", "dealstage", "pipeline"],
                    after=after,
                )

            all_deals.extend(response.results)

            if not response.paging or not response.paging.next:
                break
            after = response.paging.next.after

            if len(all_deals) >= 1000:
                break

        # Group by stage
        by_stage = {}
        total_amount = 0

        for deal in all_deals:
            stage = deal.properties.get("dealstage", "Unknown")
            amount = float(deal.properties.get("amount") or 0)

            if stage not in by_stage:
                by_stage[stage] = {"count": 0, "total_amount": 0}

            by_stage[stage]["count"] += 1
            by_stage[stage]["total_amount"] += amount
            total_amount += amount

        summary = {
            "total_deals": len(all_deals),
            "total_amount": total_amount,
            "by_stage": [
                {
                    "stage": stage,
                    "count": data["count"],
                    "total_amount": data["total_amount"],
                    "avg_amount": data["total_amount"] / data["count"] if data["count"] > 0 else 0,
                }
                for stage, data in by_stage.items()
            ],
        }

        output(summary)

    except Exception as e:
        handle_api_error(e)


@deals.command("create")
@click.option("--dealname", required=True, help="Deal name")
@click.option("--amount", help="Deal amount")
@click.option("--stage", help="Deal stage")
@click.option("--pipeline", help="Pipeline ID")
@click.option("--props", help="Additional properties as key=value,key=value")
def deals_create(dealname: str, amount: Optional[str], stage: Optional[str],
                 pipeline: Optional[str], props: Optional[str]):
    """Create a new deal."""
    try:
        client = get_client()

        properties = {"dealname": dealname}
        if amount:
            properties["amount"] = amount
        if stage:
            properties["dealstage"] = stage
        if pipeline:
            properties["pipeline"] = pipeline
        if props:
            properties.update(parse_properties(props))

        response = client.crm.deals.basic_api.create(
            simple_public_object_input_for_create={"properties": properties}
        )

        log_operation(
            service="hubspot",
            operation="create",
            resource_type="deal",
            resource_id=response.id,
            details={"dealname": dealname, "amount": amount, "stage": stage},
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@deals.command("update")
@click.argument("deal_id")
@click.option("--props", "-p", required=True, help="Properties to update as key=value,key=value")
def deals_update(deal_id: str, props: str):
    """Update a deal."""
    try:
        client = get_client()

        properties = parse_properties(props)
        if not properties:
            error_exit("No valid properties provided. Use format: key=value,key=value")

        response = client.crm.deals.basic_api.update(
            deal_id=deal_id,
            simple_public_object_input={"properties": properties}
        )

        log_operation(
            service="hubspot",
            operation="update",
            resource_type="deal",
            resource_id=deal_id,
            details=properties,
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@deals.command("delete")
@click.argument("deal_id")
@dry_run_option
@confirm_option
@force_option
def deals_delete(deal_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a deal."""
    try:
        items = [{"id": deal_id, "type": "deal"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="deal",
            tool="ruffly-hubspot",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_client()
        client.crm.deals.basic_api.archive(deal_id=deal_id)

        log_operation(
            service="hubspot",
            operation="delete",
            resource_type="deal",
            resource_id=deal_id,
        )

        output(format_destructive_result("delete", "deal", items))

    except Exception as e:
        handle_api_error(e)


# --- Products commands ---

@cli.group()
def products():
    """Manage HubSpot products."""
    pass


@products.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of products")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def products_list(limit: int, properties: Optional[str]):
    """List products."""
    try:
        client = get_client()

        prop_list = (
            properties.split(",") if properties
            else ["name", "price", "hs_sku", "description"]
        )

        response = client.crm.products.basic_api.get_page(
            limit=min(limit, 100),
            properties=prop_list,
        )

        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


@products.command("get")
@click.argument("product_id")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def products_get(product_id: str, properties: Optional[str]):
    """Get a product by ID."""
    try:
        client = get_client()

        prop_list = properties.split(",") if properties else None

        product = client.crm.products.basic_api.get_by_id(
            product_id,
            properties=prop_list,
        )

        output(format_object(product))

    except Exception as e:
        handle_api_error(e)


# --- Line Items commands ---

@cli.group()
def lineitems():
    """Manage HubSpot line items."""
    pass


@lineitems.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of line items")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def lineitems_list(limit: int, properties: Optional[str]):
    """List line items."""
    try:
        client = get_client()

        prop_list = (
            properties.split(",") if properties
            else ["name", "quantity", "price", "amount"]
        )

        response = client.crm.line_items.basic_api.get_page(
            limit=min(limit, 100),
            properties=prop_list,
        )

        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


@lineitems.command("get")
@click.argument("lineitem_id")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def lineitems_get(lineitem_id: str, properties: Optional[str]):
    """Get a line item by ID."""
    try:
        client = get_client()

        prop_list = properties.split(",") if properties else None

        item = client.crm.line_items.basic_api.get_by_id(
            lineitem_id,
            properties=prop_list,
        )

        output(format_object(item))

    except Exception as e:
        handle_api_error(e)


# --- Owners commands ---

@cli.group()
def owners():
    """Manage HubSpot owners (users)."""
    pass


@owners.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of owners")
@click.option("--email", help="Filter by email")
@click.option("--no-cache", is_flag=True, help="Bypass cache and fetch fresh data")
def owners_list(limit: int, email: Optional[str], no_cache: bool):
    """List owners."""
    try:
        cache_key = f"owners_list_{limit}_{email or 'all'}"

        # Check cache first (unless bypassed)
        if not no_cache:
            cached = cache.get(cache_key)
            if cached:
                output(cached)
                return

        client = get_client()

        response = client.crm.owners.owners_api.get_page(
            limit=min(limit, 100),
            email=email,
        )

        owners_data = format_objects(response.results)

        # Cache the result
        cache.set(cache_key, owners_data, TTL_OWNERS)

        output(owners_data)

    except Exception as e:
        handle_api_error(e)


@owners.command("get")
@click.argument("owner_id")
def owners_get(owner_id: str):
    """Get an owner by ID."""
    try:
        client = get_client()

        owner = client.crm.owners.owners_api.get_by_id(owner_id)
        output(format_object(owner))

    except Exception as e:
        handle_api_error(e)


# --- Lists commands ---

@cli.group()
def lists():
    """Manage HubSpot lists."""
    pass


@lists.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of lists")
def lists_list(limit: int):
    """List all HubSpot lists."""
    try:
        client = get_client()

        response = client.crm.lists.lists_api.get_all(limit=min(limit, 100))
        lists_data = response.lists if hasattr(response, "lists") else response.results

        output(format_objects(lists_data) if lists_data else [])

    except Exception as e:
        handle_api_error(e)


@lists.command("get")
@click.argument("list_id")
def lists_get(list_id: str):
    """Get a list by ID."""
    try:
        client = get_client()

        list_obj = client.crm.lists.lists_api.get_by_id(list_id)
        output(format_object(list_obj))

    except Exception as e:
        handle_api_error(e)


@lists.command("members")
@click.argument("list_id")
@click.option("--limit", "-l", default=100, help="Maximum number of members")
def lists_members(list_id: str, limit: int):
    """Get members of a list."""
    try:
        client = get_client()

        response = client.crm.lists.memberships_api.get_page(
            list_id,
            limit=min(limit, 100),
        )

        members = response.results if hasattr(response, "results") else []
        output(format_objects(members) if members else [])

    except Exception as e:
        handle_api_error(e)


# --- Tickets commands ---

@cli.group()
def tickets():
    """Manage HubSpot tickets."""
    pass


@tickets.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of tickets")
@click.option("--status", help="Filter by ticket status")
@click.option("--priority", help="Filter by priority")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def tickets_list(
    limit: int,
    status: Optional[str],
    priority: Optional[str],
    properties: Optional[str],
):
    """List tickets with optional filters."""
    try:
        client = get_client()

        prop_list = (
            properties.split(",") if properties
            else ["subject", "content", "hs_ticket_priority", "hs_pipeline_stage", "createdate"]
        )

        filters = []
        if status:
            filters.append({"propertyName": "hs_pipeline_stage", "operator": "EQ", "value": status})
        if priority:
            filters.append({
                "propertyName": "hs_ticket_priority",
                "operator": "EQ",
                "value": priority,
            })

        if filters:
            search_request = {
                "filter_groups": [{"filters": filters}],
                "properties": prop_list,
                "limit": min(limit, 100),
            }
            response = client.crm.tickets.search_api.do_search(search_request)
        else:
            response = client.crm.tickets.basic_api.get_page(
                limit=min(limit, 100),
                properties=prop_list,
            )

        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


@tickets.command("get")
@click.argument("ticket_id")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def tickets_get(ticket_id: str, properties: Optional[str]):
    """Get a ticket by ID."""
    try:
        client = get_client()

        prop_list = properties.split(",") if properties else None

        ticket = client.crm.tickets.basic_api.get_by_id(
            ticket_id,
            properties=prop_list,
        )

        output(format_object(ticket))

    except Exception as e:
        handle_api_error(e)


@tickets.command("search")
@click.argument("query")
@click.option("--limit", "-l", default=10, help="Maximum results")
def tickets_search(query: str, limit: int):
    """Search tickets by subject."""
    try:
        client = get_client()

        search_request = {
            "filter_groups": [{
                "filters": [{
                    "propertyName": "subject",
                    "operator": "CONTAINS_TOKEN",
                    "value": query,
                }]
            }],
            "properties": ["subject", "content", "hs_ticket_priority", "hs_pipeline_stage"],
            "limit": min(limit, 100),
        }

        response = client.crm.tickets.search_api.do_search(search_request)
        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


@tickets.command("pipelines")
def tickets_pipelines():
    """List ticket pipelines with stages."""
    try:
        client = get_client()
        response = client.crm.pipelines.pipelines_api.get_all("tickets")
        output(format_pipelines(response))

    except Exception as e:
        handle_api_error(e)


@tickets.command("create")
@click.option("--subject", required=True, help="Ticket subject")
@click.option("--content", help="Ticket content/description")
@click.option("--priority", help="Ticket priority (HIGH, MEDIUM, LOW)")
@click.option("--pipeline", help="Pipeline ID")
@click.option("--stage", help="Pipeline stage")
@click.option("--props", help="Additional properties as key=value,key=value")
def tickets_create(subject: str, content: Optional[str], priority: Optional[str],
                   pipeline: Optional[str], stage: Optional[str], props: Optional[str]):
    """Create a new ticket."""
    try:
        client = get_client()

        properties = {"subject": subject}
        if content:
            properties["content"] = content
        if priority:
            properties["hs_ticket_priority"] = priority
        if pipeline:
            properties["hs_pipeline"] = pipeline
        if stage:
            properties["hs_pipeline_stage"] = stage
        if props:
            properties.update(parse_properties(props))

        response = client.crm.tickets.basic_api.create(
            simple_public_object_input_for_create={"properties": properties}
        )

        log_operation(
            service="hubspot",
            operation="create",
            resource_type="ticket",
            resource_id=response.id,
            details={"subject": subject},
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@tickets.command("update")
@click.argument("ticket_id")
@click.option("--props", "-p", required=True, help="Properties to update as key=value,key=value")
def tickets_update(ticket_id: str, props: str):
    """Update a ticket."""
    try:
        client = get_client()

        properties = parse_properties(props)
        if not properties:
            error_exit("No valid properties provided. Use format: key=value,key=value")

        response = client.crm.tickets.basic_api.update(
            ticket_id=ticket_id,
            simple_public_object_input={"properties": properties}
        )

        log_operation(
            service="hubspot",
            operation="update",
            resource_type="ticket",
            resource_id=ticket_id,
            details=properties,
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@tickets.command("delete")
@click.argument("ticket_id")
@dry_run_option
@confirm_option
@force_option
def tickets_delete(ticket_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a ticket."""
    try:
        items = [{"id": ticket_id, "type": "ticket"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="ticket",
            tool="ruffly-hubspot",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_client()
        client.crm.tickets.basic_api.archive(ticket_id=ticket_id)

        log_operation(
            service="hubspot",
            operation="delete",
            resource_type="ticket",
            resource_id=ticket_id,
        )

        output(format_destructive_result("delete", "ticket", items))

    except Exception as e:
        handle_api_error(e)


# --- Notes commands ---

@cli.group()
def notes():
    """Manage HubSpot notes."""
    pass


@notes.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of notes")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def notes_list(limit: int, properties: Optional[str]):
    """List notes."""
    generic_object_list("notes", limit, properties)


@notes.command("get")
@click.argument("note_id")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def notes_get(note_id: str, properties: Optional[str]):
    """Get a note by ID."""
    generic_object_get("notes", note_id, properties)


@notes.command("search")
@click.argument("query")
@click.option("--limit", "-l", default=10, help="Maximum results")
def notes_search(query: str, limit: int):
    """Search notes by content."""
    generic_object_search("notes", query, "hs_note_body", DEFAULT_PROPERTIES["notes"], limit)


@notes.command("create")
@click.option("--body", required=True, help="Note body/content")
@click.option("--props", help="Additional properties as key=value,key=value")
def notes_create(body: str, props: Optional[str]):
    """Create a new note."""
    properties = {"hs_note_body": body}
    if props:
        properties.update(parse_properties(props))
    generic_object_create("notes", properties)


@notes.command("update")
@click.argument("note_id")
@click.option("--props", "-p", required=True, help="Properties to update as key=value,key=value")
def notes_update(note_id: str, props: str):
    """Update a note."""
    properties = parse_properties(props)
    if not properties:
        error_exit("No valid properties provided. Use format: key=value,key=value")
    generic_object_update("notes", note_id, properties)


@notes.command("delete")
@click.argument("note_id")
@dry_run_option
@confirm_option
@force_option
def notes_delete(note_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a note."""
    items = [{"id": note_id, "type": "note"}]

    blocked = run_safety_checks(
        operation="delete",
        resource_type="note",
        tool="ruffly-hubspot",
        affected_items=items,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
    )
    if blocked:
        output(blocked)
        sys.exit(2 if blocked.get("status") else 0)

    generic_object_delete("notes", note_id)


# --- Tasks commands ---

@cli.group()
def tasks():
    """Manage HubSpot tasks."""
    pass


@tasks.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of tasks")
@click.option("--status", help="Filter by task status (NOT_STARTED, IN_PROGRESS, COMPLETED)")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def tasks_list(limit: int, status: Optional[str], properties: Optional[str]):
    """List tasks."""
    if status:
        # Use search API for filtering
        try:
            client = get_client()
            prop_list = get_properties("tasks", properties)
            search_request = {
                "filter_groups": [{"filters": [
                    {"propertyName": "hs_task_status", "operator": "EQ", "value": status}
                ]}],
                "properties": prop_list,
                "limit": min(limit, 100),
            }
            response = client.crm.objects.search_api.do_search(
                object_type="tasks",
                public_object_search_request=search_request,
            )
            output(format_objects(response.results))
        except Exception as e:
            handle_api_error(e)
    else:
        generic_object_list("tasks", limit, properties)


@tasks.command("get")
@click.argument("task_id")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def tasks_get(task_id: str, properties: Optional[str]):
    """Get a task by ID."""
    generic_object_get("tasks", task_id, properties)


@tasks.command("search")
@click.argument("query")
@click.option("--limit", "-l", default=10, help="Maximum results")
def tasks_search(query: str, limit: int):
    """Search tasks by subject."""
    generic_object_search("tasks", query, "hs_task_subject", DEFAULT_PROPERTIES["tasks"][:4], limit)


@tasks.command("create")
@click.option("--subject", required=True, help="Task subject")
@click.option("--body", help="Task body/description")
@click.option("--status", help="Task status (NOT_STARTED, IN_PROGRESS, COMPLETED)")
@click.option("--priority", help="Task priority (HIGH, MEDIUM, LOW)")
@click.option("--props", help="Additional properties as key=value,key=value")
def tasks_create(subject: str, body: Optional[str], status: Optional[str],
                 priority: Optional[str], props: Optional[str]):
    """Create a new task."""
    properties = {"hs_task_subject": subject}
    if body:
        properties["hs_task_body"] = body
    if status:
        properties["hs_task_status"] = status
    if priority:
        properties["hs_task_priority"] = priority
    if props:
        properties.update(parse_properties(props))
    generic_object_create("tasks", properties)


@tasks.command("update")
@click.argument("task_id")
@click.option("--props", "-p", required=True, help="Properties to update as key=value,key=value")
def tasks_update(task_id: str, props: str):
    """Update a task."""
    properties = parse_properties(props)
    if not properties:
        error_exit("No valid properties provided. Use format: key=value,key=value")
    generic_object_update("tasks", task_id, properties)


@tasks.command("delete")
@click.argument("task_id")
@dry_run_option
@confirm_option
@force_option
def tasks_delete(task_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a task."""
    items = [{"id": task_id, "type": "task"}]

    blocked = run_safety_checks(
        operation="delete",
        resource_type="task",
        tool="ruffly-hubspot",
        affected_items=items,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
    )
    if blocked:
        output(blocked)
        sys.exit(2 if blocked.get("status") else 0)

    generic_object_delete("tasks", task_id)


# --- Calls commands ---

@cli.group()
def calls():
    """Manage HubSpot calls."""
    pass


@calls.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of calls")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def calls_list(limit: int, properties: Optional[str]):
    """List calls."""
    generic_object_list("calls", limit, properties)


@calls.command("get")
@click.argument("call_id")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def calls_get(call_id: str, properties: Optional[str]):
    """Get a call by ID."""
    generic_object_get("calls", call_id, properties)


@calls.command("create")
@click.option("--title", required=True, help="Call title")
@click.option("--body", help="Call notes/description")
@click.option("--status", help="Call status (COMPLETED, BUSY, NO_ANSWER, etc.)")
@click.option("--duration", help="Call duration in milliseconds")
@click.option("--props", help="Additional properties as key=value,key=value")
def calls_create(title: str, body: Optional[str], status: Optional[str],
                 duration: Optional[str], props: Optional[str]):
    """Create a new call record."""
    properties = {"hs_call_title": title}
    if body:
        properties["hs_call_body"] = body
    if status:
        properties["hs_call_status"] = status
    if duration:
        properties["hs_call_duration"] = duration
    if props:
        properties.update(parse_properties(props))
    generic_object_create("calls", properties)


@calls.command("update")
@click.argument("call_id")
@click.option("--props", "-p", required=True, help="Properties to update as key=value,key=value")
def calls_update(call_id: str, props: str):
    """Update a call record."""
    properties = parse_properties(props)
    if not properties:
        error_exit("No valid properties provided. Use format: key=value,key=value")
    generic_object_update("calls", call_id, properties)


@calls.command("delete")
@click.argument("call_id")
@dry_run_option
@confirm_option
@force_option
def calls_delete(call_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a call record."""
    items = [{"id": call_id, "type": "call"}]

    blocked = run_safety_checks(
        operation="delete",
        resource_type="call",
        tool="ruffly-hubspot",
        affected_items=items,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
    )
    if blocked:
        output(blocked)
        sys.exit(2 if blocked.get("status") else 0)

    generic_object_delete("calls", call_id)


# --- Emails commands ---

@cli.group()
def emails():
    """Manage HubSpot emails."""
    pass


@emails.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of emails")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def emails_list(limit: int, properties: Optional[str]):
    """List emails."""
    generic_object_list("emails", limit, properties)


@emails.command("get")
@click.argument("email_id")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def emails_get(email_id: str, properties: Optional[str]):
    """Get an email by ID."""
    generic_object_get("emails", email_id, properties)


@emails.command("create")
@click.option("--subject", required=True, help="Email subject")
@click.option("--text", help="Email body text")
@click.option("--direction", help="Email direction (INCOMING_EMAIL, FORWARDED_EMAIL, EMAIL)")
@click.option("--props", help="Additional properties as key=value,key=value")
def emails_create(subject: str, text: Optional[str], direction: Optional[str],
                  props: Optional[str]):
    """Create a new email record."""
    properties = {"hs_email_subject": subject}
    if text:
        properties["hs_email_text"] = text
    if direction:
        properties["hs_email_direction"] = direction
    if props:
        properties.update(parse_properties(props))
    generic_object_create("emails", properties)


@emails.command("update")
@click.argument("email_id")
@click.option("--props", "-p", required=True, help="Properties to update as key=value,key=value")
def emails_update(email_id: str, props: str):
    """Update an email record."""
    properties = parse_properties(props)
    if not properties:
        error_exit("No valid properties provided. Use format: key=value,key=value")
    generic_object_update("emails", email_id, properties)


@emails.command("delete")
@click.argument("email_id")
@dry_run_option
@confirm_option
@force_option
def emails_delete(email_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete an email record."""
    items = [{"id": email_id, "type": "email"}]

    blocked = run_safety_checks(
        operation="delete",
        resource_type="email",
        tool="ruffly-hubspot",
        affected_items=items,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
    )
    if blocked:
        output(blocked)
        sys.exit(2 if blocked.get("status") else 0)

    generic_object_delete("emails", email_id)


# --- Meetings commands ---

@cli.group()
def meetings():
    """Manage HubSpot meetings."""
    pass


@meetings.command("list")
@click.option("--limit", "-l", default=100, help="Maximum number of meetings")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def meetings_list(limit: int, properties: Optional[str]):
    """List meetings."""
    generic_object_list("meetings", limit, properties)


@meetings.command("get")
@click.argument("meeting_id")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def meetings_get(meeting_id: str, properties: Optional[str]):
    """Get a meeting by ID."""
    generic_object_get("meetings", meeting_id, properties)


@meetings.command("create")
@click.option("--title", required=True, help="Meeting title")
@click.option("--body", help="Meeting description/notes")
@click.option("--start-time", help="Meeting start time (ISO8601 or timestamp)")
@click.option("--end-time", help="Meeting end time (ISO8601 or timestamp)")
@click.option("--props", help="Additional properties as key=value,key=value")
def meetings_create(title: str, body: Optional[str], start_time: Optional[str],
                    end_time: Optional[str], props: Optional[str]):
    """Create a new meeting record."""
    properties = {"hs_meeting_title": title}
    if body:
        properties["hs_meeting_body"] = body
    if start_time:
        properties["hs_meeting_start_time"] = start_time
    if end_time:
        properties["hs_meeting_end_time"] = end_time
    if props:
        properties.update(parse_properties(props))
    generic_object_create("meetings", properties)


@meetings.command("update")
@click.argument("meeting_id")
@click.option("--props", "-p", required=True, help="Properties to update as key=value,key=value")
def meetings_update(meeting_id: str, props: str):
    """Update a meeting record."""
    properties = parse_properties(props)
    if not properties:
        error_exit("No valid properties provided. Use format: key=value,key=value")
    generic_object_update("meetings", meeting_id, properties)


@meetings.command("delete")
@click.argument("meeting_id")
@dry_run_option
@confirm_option
@force_option
def meetings_delete(meeting_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a meeting record."""
    items = [{"id": meeting_id, "type": "meeting"}]

    blocked = run_safety_checks(
        operation="delete",
        resource_type="meeting",
        tool="ruffly-hubspot",
        affected_items=items,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
    )
    if blocked:
        output(blocked)
        sys.exit(2 if blocked.get("status") else 0)

    generic_object_delete("meetings", meeting_id)


# --- Associations commands ---

@cli.group()
def associations():
    """Manage associations between HubSpot objects."""
    pass


@associations.command("list")
@click.argument("from_object_type")
@click.argument("from_object_id")
@click.argument("to_object_type")
def associations_list(from_object_type: str, from_object_id: str, to_object_type: str):
    """List associations from an object to another object type.

    Example: ruffly-hs associations list contacts 123 companies
    """
    try:
        client = get_client()

        response = client.crm.associations.v4.basic_api.get_page(
            object_type=from_object_type,
            object_id=from_object_id,
            to_object_type=to_object_type,
        )

        associations_data = []
        for result in response.results:
            assoc = {
                "to_object_id": result.to_object_id,
            }
            if hasattr(result, "association_types") and result.association_types:
                assoc["association_types"] = [
                    {"type_id": at.type_id, "label": getattr(at, "label", None)}
                    for at in result.association_types
                ]
            associations_data.append(assoc)

        output(associations_data)

    except Exception as e:
        handle_api_error(e)


@associations.command("create")
@click.argument("from_object_type")
@click.argument("from_object_id")
@click.argument("to_object_type")
@click.argument("to_object_id")
@click.option("--type-id", type=int, help="Association type ID (optional, uses default if not provided)")
def associations_create(from_object_type: str, from_object_id: str, to_object_type: str,
                        to_object_id: str, type_id: Optional[int]):
    """Create an association between two objects.

    Example: ruffly-hs associations create contacts 123 companies 456
    """
    try:
        client = get_client()

        # Build association spec
        association_spec = []
        if type_id:
            association_spec.append({"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": type_id})

        response = client.crm.associations.v4.basic_api.create(
            object_type=from_object_type,
            object_id=from_object_id,
            to_object_type=to_object_type,
            to_object_id=to_object_id,
            association_spec=association_spec if association_spec else None,
        )

        log_operation(
            service="hubspot",
            operation="create",
            resource_type="association",
            details={
                "from_type": from_object_type,
                "from_id": from_object_id,
                "to_type": to_object_type,
                "to_id": to_object_id,
            },
        )

        output({
            "created": True,
            "from_object": {"type": from_object_type, "id": from_object_id},
            "to_object": {"type": to_object_type, "id": to_object_id},
            "result": format_object(response) if response else None,
        })

    except Exception as e:
        handle_api_error(e)


@associations.command("delete")
@click.argument("from_object_type")
@click.argument("from_object_id")
@click.argument("to_object_type")
@click.argument("to_object_id")
@dry_run_option
@confirm_option
@force_option
def associations_delete(from_object_type: str, from_object_id: str, to_object_type: str,
                        to_object_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete an association between two objects.

    Example: ruffly-hs associations delete contacts 123 companies 456
    """
    try:
        items = [{
            "id": f"{from_object_id}->{to_object_id}",
            "from": {"type": from_object_type, "id": from_object_id},
            "to": {"type": to_object_type, "id": to_object_id},
            "type": "association",
        }]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="association",
            tool="ruffly-hubspot",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_client()

        client.crm.associations.v4.basic_api.archive(
            object_type=from_object_type,
            object_id=from_object_id,
            to_object_type=to_object_type,
            to_object_id=to_object_id,
        )

        log_operation(
            service="hubspot",
            operation="delete",
            resource_type="association",
            details={
                "from_type": from_object_type,
                "from_id": from_object_id,
                "to_type": to_object_type,
                "to_id": to_object_id,
            },
        )

        output(format_destructive_result("delete", "association", items))

    except Exception as e:
        handle_api_error(e)


@associations.command("types")
@click.argument("from_object_type")
@click.argument("to_object_type")
def associations_types(from_object_type: str, to_object_type: str):
    """List available association types between two object types.

    Example: ruffly-hs associations types contacts companies
    """
    try:
        client = get_client()

        response = client.crm.associations.v4.schema.definitions_api.get_all(
            from_object_type=from_object_type,
            to_object_type=to_object_type,
        )

        types_data = []
        for result in response.results:
            types_data.append({
                "type_id": result.type_id,
                "label": getattr(result, "label", None),
                "category": getattr(result, "category", None),
            })

        output(types_data)

    except Exception as e:
        handle_api_error(e)


# --- Properties commands ---

@cli.group()
def properties():
    """Manage HubSpot object properties (schema)."""
    pass


@properties.command("list")
@click.argument("object_type")
def properties_list(object_type: str):
    """List all properties for an object type.

    Example: ruffly-hs properties list contacts
    """
    try:
        client = get_client()

        response = client.crm.properties.core_api.get_all(object_type=object_type)

        props_data = []
        for prop in response.results:
            props_data.append({
                "name": prop.name,
                "label": prop.label,
                "type": prop.type,
                "field_type": getattr(prop, "field_type", None),
                "group_name": getattr(prop, "group_name", None),
                "description": getattr(prop, "description", None),
            })

        output(props_data)

    except Exception as e:
        handle_api_error(e)


@properties.command("get")
@click.argument("object_type")
@click.argument("property_name")
def properties_get(object_type: str, property_name: str):
    """Get details of a specific property.

    Example: ruffly-hs properties get contacts email
    """
    try:
        client = get_client()

        prop = client.crm.properties.core_api.get_by_name(
            object_type=object_type,
            property_name=property_name,
        )

        output(format_object(prop))

    except Exception as e:
        handle_api_error(e)


@properties.command("groups")
@click.argument("object_type")
def properties_groups(object_type: str):
    """List property groups for an object type.

    Example: ruffly-hs properties groups contacts
    """
    try:
        client = get_client()

        response = client.crm.properties.groups_api.get_all(object_type=object_type)

        groups_data = []
        for group in response.results:
            groups_data.append({
                "name": group.name,
                "label": group.label,
                "display_order": getattr(group, "display_order", None),
            })

        output(groups_data)

    except Exception as e:
        handle_api_error(e)


# --- Batch commands ---

@cli.group()
def batch():
    """Batch operations for HubSpot objects."""
    pass


@batch.command("read")
@click.argument("object_type")
@click.argument("ids")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def batch_read(object_type: str, ids: str, properties: Optional[str]):
    """Read multiple objects by ID in a single request.

    IDS should be comma-separated: 123,456,789

    Example: ruffly-hs batch read contacts 123,456,789
    """
    try:
        client = get_client()

        id_list = [id.strip() for id in ids.split(",")]
        prop_list = properties.split(",") if properties else None

        inputs = [{"id": obj_id} for obj_id in id_list]

        # Different object types use different SDK methods
        if object_type == "contacts":
            response = client.crm.contacts.batch_api.read(
                batch_read_input_simple_public_object_id={
                    "inputs": inputs,
                    "properties": prop_list,
                }
            )
        elif object_type == "companies":
            response = client.crm.companies.batch_api.read(
                batch_read_input_simple_public_object_id={
                    "inputs": inputs,
                    "properties": prop_list,
                }
            )
        elif object_type == "deals":
            response = client.crm.deals.batch_api.read(
                batch_read_input_simple_public_object_id={
                    "inputs": inputs,
                    "properties": prop_list,
                }
            )
        elif object_type == "tickets":
            response = client.crm.tickets.batch_api.read(
                batch_read_input_simple_public_object_id={
                    "inputs": inputs,
                    "properties": prop_list,
                }
            )
        else:
            # Use generic objects API for other types
            response = client.crm.objects.batch_api.read(
                object_type=object_type,
                batch_read_input_simple_public_object_id={
                    "inputs": inputs,
                    "properties": prop_list,
                }
            )

        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


@batch.command("create")
@click.argument("object_type")
@click.argument("data_file", type=click.Path(exists=True))
def batch_create(object_type: str, data_file: str):
    """Create multiple objects from a JSON file.

    The JSON file should contain an array of objects with properties.

    Example: ruffly-hs batch create contacts data.json

    Where data.json contains:
    [{"email": "a@test.com", "firstname": "A"}, {"email": "b@test.com"}]
    """
    try:
        import json as json_module

        with open(data_file, "r") as f:
            records = json_module.load(f)

        if not isinstance(records, list):
            error_exit("JSON file must contain an array of objects")

        client = get_client()

        inputs = [{"properties": record} for record in records]

        if object_type == "contacts":
            response = client.crm.contacts.batch_api.create(
                batch_input_simple_public_object_input_for_create={"inputs": inputs}
            )
        elif object_type == "companies":
            response = client.crm.companies.batch_api.create(
                batch_input_simple_public_object_input_for_create={"inputs": inputs}
            )
        elif object_type == "deals":
            response = client.crm.deals.batch_api.create(
                batch_input_simple_public_object_input_for_create={"inputs": inputs}
            )
        elif object_type == "tickets":
            response = client.crm.tickets.batch_api.create(
                batch_input_simple_public_object_input_for_create={"inputs": inputs}
            )
        else:
            response = client.crm.objects.batch_api.create(
                object_type=object_type,
                batch_input_simple_public_object_input_for_create={"inputs": inputs}
            )

        output({
            "created": len(response.results),
            "results": format_objects(response.results),
        })

    except Exception as e:
        handle_api_error(e)


@batch.command("archive")
@click.argument("object_type")
@click.argument("ids")
@dry_run_option
@confirm_option
@force_option
@max_batch_option
def batch_archive(object_type: str, ids: str, dry_run: bool, confirm: bool, force: bool, max_batch: int):
    """Delete multiple objects by ID.

    IDS should be comma-separated: 123,456,789

    Example: ruffly-hs batch archive contacts 123,456,789
    """
    try:
        id_list = [id.strip() for id in ids.split(",")]
        items = [{"id": obj_id, "type": object_type} for obj_id in id_list]

        blocked = run_safety_checks(
            operation="archive",
            resource_type=object_type,
            tool="ruffly-hubspot",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
            max_batch=max_batch,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_client()
        inputs = [{"id": obj_id} for obj_id in id_list]

        if object_type == "contacts":
            client.crm.contacts.batch_api.archive(
                batch_input_simple_public_object_id={"inputs": inputs}
            )
        elif object_type == "companies":
            client.crm.companies.batch_api.archive(
                batch_input_simple_public_object_id={"inputs": inputs}
            )
        elif object_type == "deals":
            client.crm.deals.batch_api.archive(
                batch_input_simple_public_object_id={"inputs": inputs}
            )
        elif object_type == "tickets":
            client.crm.tickets.batch_api.archive(
                batch_input_simple_public_object_id={"inputs": inputs}
            )
        else:
            client.crm.objects.batch_api.archive(
                object_type=object_type,
                batch_input_simple_public_object_id={"inputs": inputs}
            )

        output(format_destructive_result("archive", object_type, items))

    except Exception as e:
        handle_api_error(e)


# --- Search command (generic) ---

@cli.command()
@click.argument("object_type")
@click.argument("query")
@click.option("--property", "-p", "search_property", help="Property to search on")
@click.option("--limit", "-l", default=10, help="Maximum results")
@click.option("--properties", help="Comma-separated properties to retrieve in results")
def search(object_type: str, query: str, search_property: Optional[str],
           limit: int, properties: Optional[str]):
    """Search any object type with a query.

    Example: ruffly-hs search contacts "john@" --property email
    """
    try:
        client = get_client()

        # Default search properties by object type
        default_search_props = {
            "contacts": "email",
            "companies": "name",
            "deals": "dealname",
            "tickets": "subject",
        }
        prop_to_search = search_property or default_search_props.get(object_type, "name")
        result_props = properties.split(",") if properties else get_properties(object_type, None)

        search_request = {
            "filter_groups": [{
                "filters": [{
                    "propertyName": prop_to_search,
                    "operator": "CONTAINS_TOKEN",
                    "value": query,
                }]
            }],
            "properties": result_props,
            "limit": min(limit, 100),
        }

        # Use type-specific search or generic
        if object_type == "contacts":
            response = client.crm.contacts.search_api.do_search(search_request)
        elif object_type == "companies":
            response = client.crm.companies.search_api.do_search(search_request)
        elif object_type == "deals":
            response = client.crm.deals.search_api.do_search(search_request)
        elif object_type == "tickets":
            response = client.crm.tickets.search_api.do_search(search_request)
        else:
            response = client.crm.objects.search_api.do_search(
                object_type=object_type,
                public_object_search_request=search_request,
            )

        output(format_objects(response.results))

    except Exception as e:
        handle_api_error(e)


# --- Activity Timeline commands ---

@cli.group()
def timeline():
    """Get activity timeline for CRM objects."""
    pass


@timeline.command("get")
@click.argument("object_type", type=click.Choice(["contacts", "companies", "deals"]))
@click.argument("object_id")
@click.option("--limit", "-l", default=50, help="Maximum activities to retrieve")
def timeline_get(object_type: str, object_id: str, limit: int):
    """Get all activities (notes, calls, emails, meetings, tasks) for an object.

    Example: ruffly-hubspot timeline get contacts 12345
    """
    try:
        client = get_client()

        # Activity types to fetch
        activity_types = ["notes", "calls", "emails", "meetings", "tasks"]
        all_activities = []

        for activity_type in activity_types:
            try:
                # Get associations from the object to this activity type
                response = client.crm.associations.v4.basic_api.get_page(
                    object_type=object_type,
                    object_id=object_id,
                    to_object_type=activity_type,
                    limit=min(limit, 100),
                )

                if response.results:
                    # Get the actual activity objects
                    activity_ids = [r.to_object_id for r in response.results]
                    if activity_ids:
                        props = DEFAULT_PROPERTIES.get(activity_type, [])
                        for aid in activity_ids[:limit]:
                            try:
                                activity = client.crm.objects.basic_api.get_by_id(
                                    object_type=activity_type,
                                    object_id=aid,
                                    properties=props,
                                )
                                act_data = format_object(activity)
                                act_data["activity_type"] = activity_type
                                all_activities.append(act_data)
                            except Exception:
                                continue
            except Exception:
                continue

        # Sort by timestamp (most recent first)
        def get_timestamp(act):
            props = act.get("properties", {})
            ts = props.get("hs_timestamp") or props.get("createdate") or ""
            return ts

        all_activities.sort(key=get_timestamp, reverse=True)

        output({
            "object_type": object_type,
            "object_id": object_id,
            "activities": all_activities[:limit],
            "count": len(all_activities[:limit]),
        })

    except Exception as e:
        handle_api_error(e)


# --- Export CSV commands ---

@cli.group("export")
def export_cmd():
    """Export CRM data to CSV files."""
    pass


@export_cmd.command("csv")
@click.argument("object_type", type=click.Choice(["contacts", "companies", "deals", "tickets"]))
@click.argument("output_file", type=click.Path())
@click.option("--properties", "-p", help="Comma-separated properties to export")
@click.option("--limit", "-l", default=1000, help="Maximum records to export")
@click.option("--filter-property", help="Property to filter on")
@click.option("--filter-value", help="Value to filter for")
def export_csv(object_type: str, output_file: str, properties: Optional[str],
               limit: int, filter_property: Optional[str], filter_value: Optional[str]):
    """Export CRM objects to a CSV file.

    Examples:
        ruffly-hubspot export csv contacts contacts.csv
        ruffly-hubspot export csv deals deals.csv --properties "dealname,amount,dealstage"
        ruffly-hubspot export csv contacts customers.csv --filter-property lifecyclestage --filter-value customer
    """
    import csv

    try:
        client = get_client()

        prop_list = properties.split(",") if properties else get_properties(object_type, None)
        all_records = []
        after = None

        # Build filter if provided
        filters = []
        if filter_property and filter_value:
            filters.append({
                "propertyName": filter_property,
                "operator": "EQ",
                "value": filter_value
            })

        while len(all_records) < limit:
            remaining = limit - len(all_records)
            batch_size = min(remaining, 100)

            if filters:
                search_request = {
                    "filter_groups": [{"filters": filters}],
                    "properties": prop_list,
                    "limit": batch_size,
                }
                if after:
                    search_request["after"] = after

                if object_type == "contacts":
                    response = client.crm.contacts.search_api.do_search(search_request)
                elif object_type == "companies":
                    response = client.crm.companies.search_api.do_search(search_request)
                elif object_type == "deals":
                    response = client.crm.deals.search_api.do_search(search_request)
                else:
                    response = client.crm.tickets.search_api.do_search(search_request)
            else:
                if object_type == "contacts":
                    response = client.crm.contacts.basic_api.get_page(
                        limit=batch_size, properties=prop_list, after=after)
                elif object_type == "companies":
                    response = client.crm.companies.basic_api.get_page(
                        limit=batch_size, properties=prop_list, after=after)
                elif object_type == "deals":
                    response = client.crm.deals.basic_api.get_page(
                        limit=batch_size, properties=prop_list, after=after)
                else:
                    response = client.crm.tickets.basic_api.get_page(
                        limit=batch_size, properties=prop_list, after=after)

            for obj in response.results:
                record = {"id": obj.id}
                record.update(obj.properties)
                all_records.append(record)

            if not response.paging or not response.paging.next:
                break
            after = response.paging.next.after

        # Write to CSV
        if all_records:
            # Get all unique keys
            all_keys = set()
            for record in all_records:
                all_keys.update(record.keys())
            fieldnames = ["id"] + sorted([k for k in all_keys if k != "id"])

            with open(output_file, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                writer.writerows(all_records)

        output({
            "exported": True,
            "file": output_file,
            "object_type": object_type,
            "records": len(all_records),
        })

    except Exception as e:
        handle_api_error(e)


# --- Import CSV commands ---

@cli.group("import")
def import_cmd():
    """Import CRM data from CSV files."""
    pass


@import_cmd.command("csv")
@click.argument("object_type", type=click.Choice(["contacts", "companies", "deals"]))
@click.argument("input_file", type=click.Path(exists=True))
@click.option("--dry-run", is_flag=True, help="Preview import without creating records")
@click.option("--update-existing", is_flag=True, help="Update existing records by email/domain")
def import_csv(object_type: str, input_file: str, dry_run: bool, update_existing: bool):
    """Import CRM objects from a CSV file.

    CSV must have header row with property names.

    Examples:
        ruffly-hubspot import csv contacts contacts.csv
        ruffly-hubspot import csv contacts contacts.csv --dry-run
        ruffly-hubspot import csv companies companies.csv --update-existing
    """
    import csv

    try:
        with open(input_file, "r", newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            records = list(reader)

        if not records:
            error_exit("No records found in CSV file")

        if dry_run:
            output({
                "dry_run": True,
                "object_type": object_type,
                "records_to_import": len(records),
                "sample_properties": list(records[0].keys()) if records else [],
                "first_record": records[0] if records else None,
            })
            return

        client = get_client()
        created = 0
        updated = 0
        errors = []

        for i, record in enumerate(records):
            # Remove empty values and 'id' column
            properties = {k: v for k, v in record.items() if v and k != "id"}

            try:
                if update_existing:
                    # Try to find existing record
                    existing_id = None
                    if object_type == "contacts" and "email" in properties:
                        try:
                            search_req = {
                                "filter_groups": [{"filters": [{
                                    "propertyName": "email",
                                    "operator": "EQ",
                                    "value": properties["email"]
                                }]}],
                                "limit": 1,
                            }
                            resp = client.crm.contacts.search_api.do_search(search_req)
                            if resp.results:
                                existing_id = resp.results[0].id
                        except Exception:
                            pass
                    elif object_type == "companies" and "domain" in properties:
                        try:
                            search_req = {
                                "filter_groups": [{"filters": [{
                                    "propertyName": "domain",
                                    "operator": "EQ",
                                    "value": properties["domain"]
                                }]}],
                                "limit": 1,
                            }
                            resp = client.crm.companies.search_api.do_search(search_req)
                            if resp.results:
                                existing_id = resp.results[0].id
                        except Exception:
                            pass

                    if existing_id:
                        # Update existing
                        if object_type == "contacts":
                            client.crm.contacts.basic_api.update(
                                contact_id=existing_id,
                                simple_public_object_input={"properties": properties}
                            )
                        elif object_type == "companies":
                            client.crm.companies.basic_api.update(
                                company_id=existing_id,
                                simple_public_object_input={"properties": properties}
                            )
                        elif object_type == "deals":
                            client.crm.deals.basic_api.update(
                                deal_id=existing_id,
                                simple_public_object_input={"properties": properties}
                            )
                        updated += 1
                        continue

                # Create new record
                if object_type == "contacts":
                    client.crm.contacts.basic_api.create(
                        simple_public_object_input_for_create={"properties": properties}
                    )
                elif object_type == "companies":
                    client.crm.companies.basic_api.create(
                        simple_public_object_input_for_create={"properties": properties}
                    )
                elif object_type == "deals":
                    client.crm.deals.basic_api.create(
                        simple_public_object_input_for_create={"properties": properties}
                    )
                created += 1

            except Exception as e:
                errors.append({"row": i + 2, "error": str(e)})

        output({
            "imported": True,
            "object_type": object_type,
            "created": created,
            "updated": updated,
            "errors": len(errors),
            "error_details": errors[:10] if errors else [],
        })

    except Exception as e:
        handle_api_error(e)


# --- Lookup commands ---

@cli.group()
def lookup():
    """Direct lookup of CRM objects by unique identifiers."""
    pass


@lookup.command("email")
@click.argument("email")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def lookup_email(email: str, properties: Optional[str]):
    """Look up a contact by email address.

    Example: ruffly-hubspot lookup email john@example.com
    """
    try:
        client = get_client()

        prop_list = properties.split(",") if properties else None

        search_request = {
            "filter_groups": [{
                "filters": [{
                    "propertyName": "email",
                    "operator": "EQ",
                    "value": email,
                }]
            }],
            "properties": prop_list or ["firstname", "lastname", "email", "lifecyclestage"],
            "limit": 1,
        }

        response = client.crm.contacts.search_api.do_search(search_request)

        if response.results:
            output(format_object(response.results[0]))
        else:
            output({"found": False, "email": email})

    except Exception as e:
        handle_api_error(e)


@lookup.command("domain")
@click.argument("domain")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def lookup_domain(domain: str, properties: Optional[str]):
    """Look up a company by domain.

    Example: ruffly-hubspot lookup domain acme.com
    """
    try:
        client = get_client()

        prop_list = properties.split(",") if properties else None

        search_request = {
            "filter_groups": [{
                "filters": [{
                    "propertyName": "domain",
                    "operator": "EQ",
                    "value": domain,
                }]
            }],
            "properties": prop_list or ["name", "domain", "industry", "numberofemployees"],
            "limit": 1,
        }

        response = client.crm.companies.search_api.do_search(search_request)

        if response.results:
            output(format_object(response.results[0]))
        else:
            output({"found": False, "domain": domain})

    except Exception as e:
        handle_api_error(e)


# --- Deal Velocity Analytics ---

@deals.command("velocity")
@click.option("--pipeline", "-p", help="Filter by pipeline ID")
@click.option("--days", "-d", default=90, help="Look back period in days")
def deals_velocity(pipeline: Optional[str], days: int):
    """Analyze deal velocity: time in stage, conversion rates.

    Example: ruffly-hubspot deals velocity --days 90
    """
    from datetime import datetime, timedelta

    try:
        client = get_client()

        # Get pipeline stages
        pipeline_response = client.crm.pipelines.pipelines_api.get_all("deals")
        pipelines_data = format_pipelines(pipeline_response)

        # Build stage mapping
        stage_map = {}
        for pl in pipelines_data:
            if pipeline and pl["id"] != pipeline:
                continue
            for stage in pl["stages"]:
                stage_map[stage["id"]] = {
                    "label": stage["label"],
                    "pipeline": pl["label"],
                    "order": stage["display_order"],
                }

        # Get recent deals with stage history
        cutoff_date = datetime.now() - timedelta(days=days)
        cutoff_str = cutoff_date.strftime("%Y-%m-%d")

        filters = [{
            "propertyName": "createdate",
            "operator": "GTE",
            "value": cutoff_str
        }]
        if pipeline:
            filters.append({
                "propertyName": "pipeline",
                "operator": "EQ",
                "value": pipeline
            })

        all_deals = []
        after = None

        while True:
            search_request = {
                "filter_groups": [{"filters": filters}],
                "properties": ["dealname", "amount", "dealstage", "pipeline",
                               "createdate", "closedate", "hs_deal_stage_probability"],
                "limit": 100,
            }
            if after:
                search_request["after"] = after

            response = client.crm.deals.search_api.do_search(search_request)
            all_deals.extend(response.results)

            if not response.paging or not response.paging.next or len(all_deals) >= 500:
                break
            after = response.paging.next.after

        # Analyze deals by stage
        stage_stats = {}
        total_won = 0
        total_lost = 0
        total_open = 0
        won_amounts = []

        for deal in all_deals:
            stage = deal.properties.get("dealstage", "unknown")
            amount = float(deal.properties.get("amount") or 0)

            if stage not in stage_stats:
                stage_stats[stage] = {
                    "label": stage_map.get(stage, {}).get("label", stage),
                    "count": 0,
                    "total_amount": 0,
                }
            stage_stats[stage]["count"] += 1
            stage_stats[stage]["total_amount"] += amount

            # Check if won/lost (common stage names)
            stage_lower = stage.lower()
            if "won" in stage_lower or "closed" in stage_lower:
                total_won += 1
                won_amounts.append(amount)
            elif "lost" in stage_lower:
                total_lost += 1
            else:
                total_open += 1

        # Calculate conversion rate
        total_closed = total_won + total_lost
        win_rate = (total_won / total_closed * 100) if total_closed > 0 else 0
        avg_deal_size = sum(won_amounts) / len(won_amounts) if won_amounts else 0

        output({
            "period_days": days,
            "total_deals": len(all_deals),
            "deals_won": total_won,
            "deals_lost": total_lost,
            "deals_open": total_open,
            "win_rate_percent": round(win_rate, 1),
            "avg_won_deal_size": round(avg_deal_size, 2),
            "total_won_value": sum(won_amounts),
            "by_stage": [
                {
                    "stage_id": stage,
                    "label": data["label"],
                    "count": data["count"],
                    "total_amount": data["total_amount"],
                }
                for stage, data in sorted(stage_stats.items(), key=lambda x: x[1]["count"], reverse=True)
            ],
        })

    except Exception as e:
        handle_api_error(e)


# --- Engagement Summary ---

@contacts.command("engagements")
@click.argument("contact_id")
def contacts_engagements(contact_id: str):
    """Get engagement summary for a contact.

    Shows counts and last dates for all activity types.

    Example: ruffly-hubspot contacts engagements 12345
    """
    try:
        client = get_client()

        activity_types = ["notes", "calls", "emails", "meetings", "tasks"]
        summary = {}

        for activity_type in activity_types:
            try:
                response = client.crm.associations.v4.basic_api.get_page(
                    object_type="contacts",
                    object_id=contact_id,
                    to_object_type=activity_type,
                    limit=100,
                )
                count = len(response.results) if response.results else 0

                # Get most recent activity
                last_date = None
                if response.results:
                    aid = response.results[0].to_object_id
                    try:
                        activity = client.crm.objects.basic_api.get_by_id(
                            object_type=activity_type,
                            object_id=aid,
                            properties=["hs_timestamp", "createdate"],
                        )
                        last_date = (activity.properties.get("hs_timestamp") or
                                     activity.properties.get("createdate"))
                    except Exception:
                        pass

                summary[activity_type] = {
                    "count": count,
                    "last_activity": last_date,
                }
            except Exception:
                summary[activity_type] = {"count": 0, "last_activity": None}

        # Get contact info
        contact = client.crm.contacts.basic_api.get_by_id(
            contact_id,
            properties=["firstname", "lastname", "email", "createdate"],
        )

        total_engagements = sum(s["count"] for s in summary.values())

        output({
            "contact_id": contact_id,
            "email": contact.properties.get("email"),
            "name": f"{contact.properties.get('firstname', '')} {contact.properties.get('lastname', '')}".strip(),
            "total_engagements": total_engagements,
            "engagements": summary,
        })

    except Exception as e:
        handle_api_error(e)


# --- Merge Duplicates ---

@cli.group()
def merge():
    """Merge duplicate CRM records."""
    pass


@merge.command("contacts")
@click.argument("primary_id", type=str)
@click.argument("secondary_id", type=str)
def merge_contacts(primary_id: str, secondary_id: str):
    """Merge two contacts, keeping the primary and archiving the secondary.

    The secondary contact's data will be merged into the primary.

    Example: ruffly-hubspot merge contacts 12345 67890
    """
    try:
        client = get_client()

        # Merge using the merge endpoint
        response = client.crm.contacts.public_object_api.merge(
            public_merge_input={
                "primary_object_id": primary_id,
                "object_id_to_merge": secondary_id,
            }
        )

        log_operation(
            service="hubspot",
            operation="update",
            resource_type="contact",
            resource_id=primary_id,
            details={"action": "merge", "merged_id": secondary_id},
        )

        output({
            "merged": True,
            "primary_id": primary_id,
            "merged_id": secondary_id,
            "result": format_object(response),
        })

    except Exception as e:
        handle_api_error(e)


@merge.command("companies")
@click.argument("primary_id", type=str)
@click.argument("secondary_id", type=str)
def merge_companies(primary_id: str, secondary_id: str):
    """Merge two companies, keeping the primary and archiving the secondary.

    Example: ruffly-hubspot merge companies 12345 67890
    """
    try:
        client = get_client()

        response = client.crm.companies.public_object_api.merge(
            public_merge_input={
                "primary_object_id": primary_id,
                "object_id_to_merge": secondary_id,
            }
        )

        log_operation(
            service="hubspot",
            operation="update",
            resource_type="company",
            resource_id=primary_id,
            details={"action": "merge", "merged_id": secondary_id},
        )

        output({
            "merged": True,
            "primary_id": primary_id,
            "merged_id": secondary_id,
            "result": format_object(response),
        })

    except Exception as e:
        handle_api_error(e)


# --- Products CRUD ---

@products.command("create")
@click.option("--name", required=True, help="Product name")
@click.option("--price", help="Product price")
@click.option("--sku", help="Product SKU")
@click.option("--description", help="Product description")
@click.option("--props", help="Additional properties as key=value,key=value")
def products_create(name: str, price: Optional[str], sku: Optional[str],
                    description: Optional[str], props: Optional[str]):
    """Create a new product.

    Example: ruffly-hubspot products create --name "Enterprise Plan" --price 999
    """
    try:
        client = get_client()

        properties = {"name": name}
        if price:
            properties["price"] = price
        if sku:
            properties["hs_sku"] = sku
        if description:
            properties["description"] = description
        if props:
            properties.update(parse_properties(props))

        response = client.crm.products.basic_api.create(
            simple_public_object_input_for_create={"properties": properties}
        )

        log_operation(
            service="hubspot",
            operation="create",
            resource_type="product",
            resource_id=response.id,
            details={"name": name, "price": price},
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@products.command("update")
@click.argument("product_id")
@click.option("--props", "-p", required=True, help="Properties to update as key=value,key=value")
def products_update(product_id: str, props: str):
    """Update a product.

    Example: ruffly-hubspot products update 12345 --props "price=1299,name=Premium Plan"
    """
    try:
        client = get_client()

        properties = parse_properties(props)
        if not properties:
            error_exit("No valid properties provided. Use format: key=value,key=value")

        response = client.crm.products.basic_api.update(
            product_id=product_id,
            simple_public_object_input={"properties": properties}
        )

        log_operation(
            service="hubspot",
            operation="update",
            resource_type="product",
            resource_id=product_id,
            details=properties,
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@products.command("delete")
@click.argument("product_id")
@dry_run_option
@confirm_option
@force_option
def products_delete(product_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a product.

    Example: ruffly-hubspot products delete 12345
    """
    try:
        items = [{"id": product_id, "type": "product"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="product",
            tool="ruffly-hubspot",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_client()
        client.crm.products.basic_api.archive(product_id=product_id)

        log_operation(
            service="hubspot",
            operation="delete",
            resource_type="product",
            resource_id=product_id,
        )

        output(format_destructive_result("delete", "product", items))

    except Exception as e:
        handle_api_error(e)


# --- Line Items CRUD ---

@lineitems.command("create")
@click.option("--name", required=True, help="Line item name")
@click.option("--quantity", default="1", help="Quantity")
@click.option("--price", help="Unit price")
@click.option("--product-id", help="Associated product ID")
@click.option("--deal-id", help="Deal to associate with")
@click.option("--props", help="Additional properties as key=value,key=value")
def lineitems_create(name: str, quantity: str, price: Optional[str],
                     product_id: Optional[str], deal_id: Optional[str],
                     props: Optional[str]):
    """Create a new line item.

    Example: ruffly-hubspot lineitems create --name "Support Package" --quantity 2 --price 500
    """
    try:
        client = get_client()

        properties = {"name": name, "quantity": quantity}
        if price:
            properties["price"] = price
        if product_id:
            properties["hs_product_id"] = product_id
        if props:
            properties.update(parse_properties(props))

        response = client.crm.line_items.basic_api.create(
            simple_public_object_input_for_create={"properties": properties}
        )

        # Associate with deal if specified
        if deal_id:
            try:
                client.crm.associations.v4.basic_api.create(
                    object_type="line_items",
                    object_id=response.id,
                    to_object_type="deals",
                    to_object_id=deal_id,
                )
            except Exception:
                pass  # Association may fail but item was created

        log_operation(
            service="hubspot",
            operation="create",
            resource_type="lineitem",
            resource_id=response.id,
            details={"name": name, "quantity": quantity, "deal_id": deal_id},
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@lineitems.command("update")
@click.argument("lineitem_id")
@click.option("--props", "-p", required=True, help="Properties to update as key=value,key=value")
def lineitems_update(lineitem_id: str, props: str):
    """Update a line item.

    Example: ruffly-hubspot lineitems update 12345 --props "quantity=5,price=400"
    """
    try:
        client = get_client()

        properties = parse_properties(props)
        if not properties:
            error_exit("No valid properties provided. Use format: key=value,key=value")

        response = client.crm.line_items.basic_api.update(
            line_item_id=lineitem_id,
            simple_public_object_input={"properties": properties}
        )

        log_operation(
            service="hubspot",
            operation="update",
            resource_type="lineitem",
            resource_id=lineitem_id,
            details=properties,
        )

        output(format_object(response))

    except Exception as e:
        handle_api_error(e)


@lineitems.command("delete")
@click.argument("lineitem_id")
@dry_run_option
@confirm_option
@force_option
def lineitems_delete(lineitem_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a line item.

    Example: ruffly-hubspot lineitems delete 12345
    """
    try:
        items = [{"id": lineitem_id, "type": "lineitem"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="lineitem",
            tool="ruffly-hubspot",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_client()
        client.crm.line_items.basic_api.archive(line_item_id=lineitem_id)

        log_operation(
            service="hubspot",
            operation="delete",
            resource_type="lineitem",
            resource_id=lineitem_id,
        )

        output(format_destructive_result("delete", "lineitem", items))

    except Exception as e:
        handle_api_error(e)


# --- Recent Changes ---

@cli.command("recent")
@click.argument("object_type", type=click.Choice(["contacts", "companies", "deals", "tickets"]))
@click.option("--days", "-d", default=7, help="Number of days to look back")
@click.option("--limit", "-l", default=100, help="Maximum records to return")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def recent_changes(object_type: str, days: int, limit: int, properties: Optional[str]):
    """Get recently modified objects.

    Example: ruffly-hubspot recent contacts --days 3
    """
    from datetime import datetime, timedelta

    try:
        client = get_client()

        cutoff = datetime.now() - timedelta(days=days)
        cutoff_ms = int(cutoff.timestamp() * 1000)

        prop_list = properties.split(",") if properties else get_properties(object_type, None)

        search_request = {
            "filter_groups": [{
                "filters": [{
                    "propertyName": "hs_lastmodifieddate",
                    "operator": "GTE",
                    "value": str(cutoff_ms),
                }]
            }],
            "sorts": [{"propertyName": "hs_lastmodifieddate", "direction": "DESCENDING"}],
            "properties": prop_list + ["hs_lastmodifieddate"],
            "limit": min(limit, 100),
        }

        if object_type == "contacts":
            response = client.crm.contacts.search_api.do_search(search_request)
        elif object_type == "companies":
            response = client.crm.companies.search_api.do_search(search_request)
        elif object_type == "deals":
            response = client.crm.deals.search_api.do_search(search_request)
        else:
            response = client.crm.tickets.search_api.do_search(search_request)

        output({
            "object_type": object_type,
            "days": days,
            "count": len(response.results),
            "results": format_objects(response.results),
        })

    except Exception as e:
        handle_api_error(e)


# --- Pagination support ---

@cli.command("page")
@click.argument("object_type", type=click.Choice(["contacts", "companies", "deals", "tickets"]))
@click.option("--after", "-a", help="Cursor for next page (from previous response)")
@click.option("--limit", "-l", default=100, help="Page size")
@click.option("--properties", "-p", help="Comma-separated properties to retrieve")
def get_page(object_type: str, after: Optional[str], limit: int, properties: Optional[str]):
    """Get a page of objects with pagination cursor.

    Use the 'next_cursor' from the response as --after for the next page.

    Examples:
        ruffly-hubspot page contacts
        ruffly-hubspot page contacts --after "ABC123XYZ"
    """
    try:
        client = get_client()

        prop_list = properties.split(",") if properties else get_properties(object_type, None)

        if object_type == "contacts":
            response = client.crm.contacts.basic_api.get_page(
                limit=min(limit, 100), properties=prop_list, after=after)
        elif object_type == "companies":
            response = client.crm.companies.basic_api.get_page(
                limit=min(limit, 100), properties=prop_list, after=after)
        elif object_type == "deals":
            response = client.crm.deals.basic_api.get_page(
                limit=min(limit, 100), properties=prop_list, after=after)
        else:
            response = client.crm.tickets.basic_api.get_page(
                limit=min(limit, 100), properties=prop_list, after=after)

        next_cursor = None
        if response.paging and response.paging.next:
            next_cursor = response.paging.next.after

        output({
            "results": format_objects(response.results),
            "count": len(response.results),
            "next_cursor": next_cursor,
            "has_more": next_cursor is not None,
        })

    except Exception as e:
        handle_api_error(e)


# --- Cache commands ---

@cli.group("cache")
def cache_group():
    """Manage local cache for faster lookups."""
    pass


@cache_group.command("status")
def cache_status():
    """Show cache statistics."""
    stats = cache.stats()
    output(stats)


@cache_group.command("clear")
@click.argument("cache_type", required=False)
def cache_clear(cache_type: Optional[str]):
    """Clear cached data.

    CACHE_TYPE can be: pipelines, owners, or omit to clear all.
    """
    if cache_type:
        valid_types = ["pipelines", "deals_pipelines", "owners"]
        if cache_type not in valid_types:
            error_exit(f"Unknown cache type: {cache_type}. Valid: {', '.join(valid_types)}")

        count = cache.invalidate_pattern(f"{cache_type}")
        output({
            "cleared": True,
            "type": cache_type,
            "entries_removed": count,
        })
    else:
        count = cache.clear()
        output({
            "cleared": True,
            "type": "all",
            "entries_removed": count,
        })


@cache_group.command("cleanup")
def cache_cleanup():
    """Remove expired cache entries."""
    count = cache.cleanup()
    output({
        "cleaned": True,
        "expired_entries_removed": count,
    })


# --- Audit commands ---

from ruffly_utils.audit import get_audit_log, clear_audit_log, get_audit_stats


@cli.group()
def audit():
    """View audit log of mutations."""
    pass


@audit.command("list")
@click.option("--days", "-d", default=7, help="Days to look back")
@click.option("--operation", "-o", type=click.Choice(["create", "update", "delete"]), help="Filter by operation")
@click.option("--type", "-t", "resource_type", help="Filter by resource type")
@click.option("--limit", "-n", default=50, help="Maximum entries")
def audit_list(days: int, operation: Optional[str], resource_type: Optional[str], limit: int):
    """List recent audit log entries."""
    entries = get_audit_log(
        service="hubspot",
        days=days,
        operation=operation,
        resource_type=resource_type,
        limit=limit,
    )
    output({"entries": entries, "count": len(entries)})


@audit.command("stats")
def audit_stats():
    """Show audit log statistics."""
    stats = get_audit_stats()
    if "hubspot" in stats.get("services", {}):
        output(stats["services"]["hubspot"])
    else:
        output({"entries": 0, "message": "No audit logs for hubspot"})


@audit.command("cleanup")
@click.option("--days", "-d", default=30, help="Keep logs newer than this many days")
def audit_cleanup(days: int):
    """Remove old audit log files."""
    removed = clear_audit_log(service="hubspot", days_to_keep=days)
    output({"removed_files": removed, "kept_days": days})


if __name__ == "__main__":
    cli()
