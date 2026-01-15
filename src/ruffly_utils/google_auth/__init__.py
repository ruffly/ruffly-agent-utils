"""Google multi-account authentication for ruffly-google-* utilities.

This module provides shared authentication across all Google services:
- Calendar
- Sheets
- Mail
- Slides
- Drive

Usage:
    from ruffly_utils.google_auth import get_credentials, list_accounts

    # Get credentials for an account
    creds = get_credentials("user@example.com")

    # List available accounts
    accounts = list_accounts()
"""

from .oauth_flow import login, get_credentials
from .accounts import (
    list_accounts,
    has_account,
    get_account,
    add_account,
    remove_account,
)
from .credentials import (
    get_stored_token,
    store_token,
    delete_token,
    sanitize_email,
    get_credential_name,
)
from .scopes import get_all_scopes, get_service_scopes, SERVICE_SCOPES
from .config import get_oauth_config

__all__ = [
    # OAuth flow
    "login",
    "get_credentials",
    # Account management
    "list_accounts",
    "has_account",
    "get_account",
    "add_account",
    "remove_account",
    # Credential storage
    "get_stored_token",
    "store_token",
    "delete_token",
    "sanitize_email",
    "get_credential_name",
    # Scopes
    "get_all_scopes",
    "get_service_scopes",
    "SERVICE_SCOPES",
    # Config
    "get_oauth_config",
]
