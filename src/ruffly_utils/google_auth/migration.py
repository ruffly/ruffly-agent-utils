"""Migration utilities for legacy single-account Google tokens."""

import json
import subprocess
from typing import Optional

from .credentials import store_token
from .accounts import add_account, has_account
from .scopes import get_all_scopes
from .config import get_oauth_config

# Legacy credential names from each service
LEGACY_CREDENTIALS = {
    "GOOGLE_CALENDAR_OAUTH": "calendar",
    "GOOGLE_SHEETS_OAUTH": "sheets",
    "GOOGLE_MAIL_OAUTH": "mail",
    "GOOGLE_SLIDES_OAUTH": "slides",
    "GOOGLE_DRIVE_OAUTH": "drive",
}


def check_legacy_token(cred_name: str) -> dict | None:
    """Check if a legacy token exists.

    Args:
        cred_name: The legacy credential name

    Returns:
        Token dict or None if not found
    """
    try:
        result = subprocess.run(
            ["ruffly-credentials", "get", cred_name],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            return json.loads(data["value"])
    except (json.JSONDecodeError, KeyError, FileNotFoundError):
        pass
    return None


def get_email_from_token(token_data: dict) -> Optional[str]:
    """Get email address from a token by making an API call.

    Args:
        token_data: Dict with access_token and refresh_token

    Returns:
        Email address or None if could not be determined
    """
    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        config = get_oauth_config()
        creds = Credentials(
            token=token_data.get("access_token"),
            refresh_token=token_data.get("refresh_token"),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=config["client_id"],
            client_secret=config["client_secret"],
        )

        # Use userinfo endpoint
        service = build("oauth2", "v2", credentials=creds)
        user_info = service.userinfo().get().execute()
        return user_info.get("email")
    except Exception:
        return None


def find_legacy_tokens() -> list[dict]:
    """Find all legacy tokens that can be migrated.

    Returns:
        List of dicts with credential name, service, and token status
    """
    found = []
    for cred_name, service in LEGACY_CREDENTIALS.items():
        token = check_legacy_token(cred_name)
        if token:
            found.append({
                "credential": cred_name,
                "service": service,
                "has_token": True,
            })
    return found


def migrate_legacy_tokens() -> dict:
    """Migrate all legacy tokens to multi-account format.

    Returns:
        Dict with migrated accounts and any errors
    """
    migrated = []
    errors = []

    for cred_name, service in LEGACY_CREDENTIALS.items():
        token_data = check_legacy_token(cred_name)
        if token_data:
            email = get_email_from_token(token_data)
            if email:
                if not has_account(email):
                    store_token(email, token_data)
                    # Assume all scopes since we don't know what was granted
                    add_account(email, get_all_scopes())
                    migrated.append({
                        "email": email,
                        "from": cred_name,
                        "service": service,
                    })
                else:
                    migrated.append({
                        "email": email,
                        "from": cred_name,
                        "service": service,
                        "already_exists": True,
                    })
            else:
                errors.append({
                    "credential": cred_name,
                    "service": service,
                    "error": "Could not determine email from token",
                })

    return {"migrated": migrated, "errors": errors}


def cleanup_legacy_tokens() -> list[str]:
    """Remove legacy tokens after migration.

    Returns:
        List of credential names that were removed
    """
    removed = []
    for cred_name in LEGACY_CREDENTIALS:
        result = subprocess.run(
            ["ruffly-credentials", "delete", cred_name],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            removed.append(cred_name)
    return removed
