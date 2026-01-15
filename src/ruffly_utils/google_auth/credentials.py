"""Multi-account credential storage for Google OAuth tokens."""

import json
import subprocess
from typing import Optional


def sanitize_email(email: str) -> str:
    """Convert email to valid credential key.

    Replaces special characters with underscores for safe storage.
    """
    return email.replace("@", "_").replace(".", "_").replace("+", "_").lower()


def get_credential_name(email: str) -> str:
    """Get the credential storage key for an account."""
    return f"GOOGLE_OAUTH_{sanitize_email(email)}"


def get_stored_token(email: str) -> dict | None:
    """Get OAuth token for a specific account.

    Args:
        email: The Google account email address

    Returns:
        Token dict with access_token and refresh_token, or None if not found
    """
    cred_name = get_credential_name(email)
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


def store_token(email: str, token_data: dict) -> None:
    """Store OAuth token for a specific account.

    Args:
        email: The Google account email address
        token_data: Dict containing access_token and refresh_token
    """
    cred_name = get_credential_name(email)
    subprocess.run(
        ["ruffly-credentials", "set", cred_name, json.dumps(token_data)],
        capture_output=True,
        text=True,
        check=True,
    )


def delete_token(email: str) -> bool:
    """Delete OAuth token for a specific account.

    Args:
        email: The Google account email address

    Returns:
        True if token was deleted, False if it didn't exist
    """
    cred_name = get_credential_name(email)
    result = subprocess.run(
        ["ruffly-credentials", "delete", cred_name],
        capture_output=True,
        text=True,
    )
    return result.returncode == 0
