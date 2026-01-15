"""Account registry management for Google multi-account support."""

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

ACCOUNTS_FILE = Path.home() / ".ruffly" / "google_accounts.json"


def _ensure_accounts_dir() -> None:
    """Ensure the accounts directory exists."""
    ACCOUNTS_FILE.parent.mkdir(parents=True, exist_ok=True)


def get_accounts() -> dict:
    """Get all registered Google accounts.

    Returns:
        Dict mapping email to account metadata
    """
    if ACCOUNTS_FILE.exists():
        try:
            return json.loads(ACCOUNTS_FILE.read_text())
        except json.JSONDecodeError:
            return {}
    return {}


def add_account(email: str, scopes: list[str]) -> None:
    """Add or update an account in the registry.

    Args:
        email: The Google account email address
        scopes: List of OAuth scopes granted to this account
    """
    _ensure_accounts_dir()
    accounts = get_accounts()
    accounts[email] = {
        "email": email,
        "scopes": scopes,
        "added_at": datetime.utcnow().isoformat(),
    }
    ACCOUNTS_FILE.write_text(json.dumps(accounts, indent=2))


def remove_account(email: str) -> bool:
    """Remove an account from the registry.

    Args:
        email: The Google account email address

    Returns:
        True if account was removed, False if it didn't exist
    """
    accounts = get_accounts()
    if email in accounts:
        del accounts[email]
        ACCOUNTS_FILE.write_text(json.dumps(accounts, indent=2))
        return True
    return False


def list_accounts() -> list[dict]:
    """List all registered accounts with their metadata.

    Returns:
        List of account dicts with email, scopes, and added_at
    """
    return list(get_accounts().values())


def has_account(email: str) -> bool:
    """Check if an account is registered.

    Args:
        email: The Google account email address

    Returns:
        True if account exists in registry
    """
    return email in get_accounts()


def get_account(email: str) -> Optional[dict]:
    """Get account metadata.

    Args:
        email: The Google account email address

    Returns:
        Account dict or None if not found
    """
    return get_accounts().get(email)
