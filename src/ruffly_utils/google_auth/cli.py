#!/usr/bin/env python3
"""Google account authentication CLI for all ruffly-google-* utilities.

Provides commands to manage Google account authentication across
Calendar, Sheets, Mail, Slides, and Drive services.
"""

import json
import sys

import click

from ruffly_utils.update_check import add_update_check_to_cli

from .oauth_flow import login, get_credentials
from .accounts import list_accounts, remove_account, has_account, get_account
from .credentials import delete_token
from .migration import find_legacy_tokens, migrate_legacy_tokens, cleanup_legacy_tokens
from .scopes import get_all_scopes, SERVICE_SCOPES


def output(data) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


@click.group()
def cli():
    """Manage Google account authentication for all ruffly-google-* utilities.

    Add Google accounts that can be used across Calendar, Sheets, Mail,
    Slides, and Drive services.

    Examples:

      # Add a new account
      ruffly-google-auth add

      # List all accounts
      ruffly-google-auth list

      # Check account status
      ruffly-google-auth status user@example.com

      # Remove an account
      ruffly-google-auth remove user@example.com --confirm
    """
    pass


# Add update check hook
add_update_check_to_cli(cli)


@cli.command("add")
@click.option(
    "--service", "-s", "services",
    multiple=True,
    type=click.Choice(list(SERVICE_SCOPES.keys())),
    help="Limit scopes to specific services (default: all)",
)
def auth_add(services):
    """Add a new Google account.

    Opens browser for Google sign-in. By default, requests scopes for all
    services so the account works everywhere.

    Examples:

      # Add with all scopes (recommended)
      ruffly-google-auth add

      # Add with only calendar scopes
      ruffly-google-auth add --service calendar
    """
    try:
        if services:
            # Build scope list from selected services
            scope_list = []
            for service in services:
                scope_list.extend(SERVICE_SCOPES.get(service, []))
            # Always need email scope and openid (Google adds openid automatically)
            scope_list.append("https://www.googleapis.com/auth/userinfo.email")
            scope_list.append("openid")
            scope_list = list(set(scope_list))
        else:
            scope_list = get_all_scopes()

        result = login(scope_list)
        output(result)
    except ImportError as e:
        error_exit(str(e))
    except ValueError as e:
        error_exit(str(e))
    except Exception as e:
        error_exit(f"Login failed: {e}")


@cli.command("list")
def auth_list():
    """List all authenticated Google accounts.

    Shows all accounts that have been added and are available for use
    with ruffly-google-* utilities.
    """
    accounts = list_accounts()
    output({
        "accounts": [a["email"] for a in accounts],
        "count": len(accounts),
        "details": accounts,
    })


@cli.command("remove")
@click.argument("email")
@click.option("--confirm", is_flag=True, help="Confirm removal")
def auth_remove(email: str, confirm: bool):
    """Remove a Google account.

    Removes the account from the registry and deletes the stored token.

    Examples:

      # Remove account (will prompt for confirmation)
      ruffly-google-auth remove user@example.com

      # Remove without prompt
      ruffly-google-auth remove user@example.com --confirm
    """
    if not has_account(email):
        error_exit(f"Account not found: {email}")

    if not confirm:
        output({
            "status": "confirmation_required",
            "message": f"Run with --confirm to remove account: {email}",
        })
        return

    delete_token(email)
    remove_account(email)
    output({"removed": True, "email": email})


@cli.command("status")
@click.argument("email")
def auth_status(email: str):
    """Check authentication status for an account.

    Verifies the account exists and the token is valid.

    Examples:

      ruffly-google-auth status user@example.com
    """
    if not has_account(email):
        output({"email": email, "logged_in": False, "error": "Account not found"})
        return

    account = get_account(email)
    try:
        creds = get_credentials(email)
        # Verify by making a test call
        from googleapiclient.discovery import build
        service = build("oauth2", "v2", credentials=creds)
        user_info = service.userinfo().get().execute()

        output({
            "email": email,
            "logged_in": True,
            "ready": True,
            "display_name": user_info.get("name"),
            "scopes": account.get("scopes", []) if account else [],
            "added_at": account.get("added_at") if account else None,
        })
    except Exception as e:
        output({
            "email": email,
            "logged_in": True,
            "ready": False,
            "error": str(e),
        })


@cli.group("migrate")
def migrate():
    """Migration commands for legacy single-account tokens.

    Use these commands to migrate existing tokens from the old
    single-account format to the new multi-account format.
    """
    pass


@migrate.command("check")
def migrate_check():
    """Check for legacy tokens that can be migrated.

    Looks for tokens stored with the old credential names
    (GOOGLE_CALENDAR_OAUTH, GOOGLE_SHEETS_OAUTH, etc.)
    """
    found = find_legacy_tokens()
    output({
        "legacy_tokens": found,
        "count": len(found),
        "message": "Run 'ruffly-google-auth migrate run' to migrate these tokens"
        if found else "No legacy tokens found",
    })


@migrate.command("run")
def migrate_run():
    """Migrate legacy tokens to multi-account format.

    Converts old single-account tokens to the new multi-account format.
    The old tokens are preserved until you run 'migrate cleanup'.
    """
    try:
        result = migrate_legacy_tokens()
        output(result)
    except ImportError as e:
        error_exit(str(e))
    except Exception as e:
        error_exit(f"Migration failed: {e}")


@migrate.command("cleanup")
@click.option("--confirm", is_flag=True, help="Confirm cleanup")
def migrate_cleanup(confirm: bool):
    """Remove legacy tokens after successful migration.

    Only run this after verifying migration was successful.

    Examples:

      # Check what will be removed
      ruffly-google-auth migrate cleanup

      # Actually remove legacy tokens
      ruffly-google-auth migrate cleanup --confirm
    """
    if not confirm:
        found = find_legacy_tokens()
        output({
            "status": "confirmation_required",
            "message": "Run with --confirm to delete legacy tokens",
            "will_delete": [t["credential"] for t in found],
        })
        return

    removed = cleanup_legacy_tokens()
    output({"removed": removed, "count": len(removed)})


if __name__ == "__main__":
    cli()
