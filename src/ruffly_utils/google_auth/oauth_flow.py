"""OAuth flow implementation for Google multi-account authentication."""

from typing import Optional

from .config import get_oauth_config
from .credentials import get_stored_token, store_token
from .accounts import add_account
from .scopes import get_all_scopes


def login(scopes: list[str] | None = None) -> dict:
    """Perform OAuth login and return account info.

    Opens a browser for Google sign-in. By default, requests all scopes
    to enable the account across all Google services.

    Args:
        scopes: Optional list of scopes. If None, requests all scopes.

    Returns:
        Dict with email, scopes, and success status
    """
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        raise ImportError(
            "google-auth-oauthlib not installed. Install with:\n"
            "  pip install google-auth-oauthlib"
        )

    if scopes is None:
        scopes = get_all_scopes()

    config = get_oauth_config()
    if not config["client_id"]:
        raise ValueError("OAuth client_id not configured")

    client_config = {
        "installed": {
            "client_id": config["client_id"],
            "client_secret": config["client_secret"],
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": ["http://localhost"],
        }
    }

    flow = InstalledAppFlow.from_client_config(client_config, scopes)
    creds = flow.run_local_server(port=0)

    # Get email from userinfo endpoint
    try:
        from googleapiclient.discovery import build
        service = build("oauth2", "v2", credentials=creds)
        user_info = service.userinfo().get().execute()
        email = user_info["email"]
    except Exception as e:
        raise ValueError(f"Could not retrieve email from Google: {e}")

    # Store the token
    store_token(email, {
        "access_token": creds.token,
        "refresh_token": creds.refresh_token,
    })

    # Register the account
    add_account(email, scopes)

    return {
        "email": email,
        "scopes": scopes,
        "logged_in": True,
    }


def get_credentials(email: str, scopes: list[str] | None = None):
    """Get valid credentials for an account, refreshing if needed.

    Args:
        email: The account email address
        scopes: Optional scopes to use (for validation)

    Returns:
        Valid google.oauth2.credentials.Credentials object

    Raises:
        ValueError: If account not found or token invalid
    """
    try:
        from google.oauth2.credentials import Credentials
        from google.auth.transport.requests import Request
    except ImportError:
        raise ImportError(
            "google-auth not installed. Install with:\n"
            "  pip install google-auth google-auth-oauthlib"
        )

    token_data = get_stored_token(email)
    if not token_data:
        raise ValueError(f"Account not logged in: {email}. Run: ruffly-google-auth add")

    config = get_oauth_config()
    creds = Credentials(
        token=token_data.get("access_token"),
        refresh_token=token_data.get("refresh_token"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=config["client_id"],
        client_secret=config["client_secret"],
        scopes=scopes,
    )

    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        store_token(email, {
            "access_token": creds.token,
            "refresh_token": creds.refresh_token,
        })

    return creds
