#!/usr/bin/env python3
"""Unified credential management across .env, keychain, and 1Password.

Lookup order: .env → keychain → 1password
Default storage: keychain (local/secure), 1password for team sharing
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

import click

from ruffly_utils.safety import (
    confirm_option,
    dry_run_option,
    force_option,
    format_destructive_result,
    run_safety_checks,
)
from ruffly_utils.update_check import add_update_check_to_cli


# Credential store backends
STORES = ["env", "keychain", "1password"]
DEFAULT_STORE = "keychain"

# Auth type determines lookup order preference
# - "team": Shared credentials (1password → env → keychain)
# - "user": Personal credentials (keychain → env → 1password)
AUTH_TYPES = ["team", "user"]
AUTH_TYPE_LOOKUP_ORDER = {
    "team": ["1password", "env", "keychain"],  # Prefer shared 1Password vault
    "user": ["keychain", "env", "1password"],  # Prefer local keychain
}
DEFAULT_LOOKUP_ORDER = ["env", "keychain", "1password"]  # Original default

# Upstream stores that should be cached to .env
UPSTREAM_STORES = ["keychain", "1password"]


def output(data):
    """Print data as JSON."""
    print(json.dumps(data, indent=2))


def error_exit(message: str, code: int = 1):
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


# --- .env backend ---

def env_get(key: str, env_file: Optional[Path] = None) -> Optional[str]:
    """Get a value from environment or .env file."""
    # Check current environment first
    if key in os.environ:
        return os.environ[key]

    # Check .env file
    env_path = env_file or Path.cwd() / ".env"
    if env_path.exists():
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    if k.strip() == key:
                        # Remove quotes if present
                        v = v.strip()
                        if (v.startswith('"') and v.endswith('"')) or \
                           (v.startswith("'") and v.endswith("'")):
                            v = v[1:-1]
                        return v
    return None


def env_set(key: str, value: str, env_file: Optional[Path] = None):
    """Set a value in .env file."""
    env_path = env_file or Path.cwd() / ".env"
    lines = []

    if env_path.exists():
        with open(env_path) as f:
            lines = f.readlines()

    # Update existing or append
    found = False
    for i, line in enumerate(lines):
        if line.strip() and not line.strip().startswith("#"):
            if "=" in line and line.split("=", 1)[0].strip() == key:
                lines[i] = f'{key}="{value}"\n'
                found = True
                break

    if not found:
        lines.append(f'{key}="{value}"\n')

    with open(env_path, "w") as f:
        f.writelines(lines)


def env_delete(key: str, env_file: Optional[Path] = None) -> bool:
    """Delete a key from .env file."""
    env_path = env_file or Path.cwd() / ".env"
    if not env_path.exists():
        return False

    lines = []
    found = False
    with open(env_path) as f:
        for line in f:
            if line.strip() and not line.strip().startswith("#"):
                if "=" in line and line.split("=", 1)[0].strip() == key:
                    found = True
                    continue
            lines.append(line)

    if found:
        with open(env_path, "w") as f:
            f.writelines(lines)
    return found


# --- Keychain backend (macOS) ---

def keychain_get(service: str, account: str) -> Optional[str]:
    """Get a password from macOS keychain."""
    try:
        result = subprocess.run(
            ["security", "find-generic-password", "-a", account, "-s", service, "-w"],
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()
    except subprocess.CalledProcessError:
        return None


def keychain_set(service: str, account: str, password: str):
    """Set a password in macOS keychain. Updates if exists."""
    # Try to delete existing first (ignore errors)
    subprocess.run(
        ["security", "delete-generic-password", "-a", account, "-s", service],
        capture_output=True,
    )
    # Add new
    result = subprocess.run(
        ["security", "add-generic-password", "-a", account, "-s", service, "-w", password],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        error_exit(f"Failed to store in keychain: {result.stderr.strip()}")


def keychain_delete(service: str, account: str) -> bool:
    """Delete a password from macOS keychain."""
    result = subprocess.run(
        ["security", "delete-generic-password", "-a", account, "-s", service],
        capture_output=True,
    )
    return result.returncode == 0


# --- 1Password backend ---

# Account priority: team account first, then personal
# Override with RUFFLY_OP_ACCOUNTS env var (comma-separated)
DEFAULT_OP_ACCOUNTS = ["team.1password.com", "my.1password.com"]


def get_op_accounts() -> list[str]:
    """Get ordered list of 1Password accounts to check."""
    env_accounts = os.environ.get("RUFFLY_OP_ACCOUNTS")
    if env_accounts:
        return [a.strip() for a in env_accounts.split(",") if a.strip()]
    return DEFAULT_OP_ACCOUNTS


def op_get(
    item: str,
    field: str = "credential",
    vault: Optional[str] = None,
    account: Optional[str] = None,
) -> tuple[Optional[str], Optional[str]]:
    """Get a field from a 1Password item.

    Checks accounts in priority order: team first, then personal.
    Returns (value, account) tuple.
    """
    accounts = [account] if account else get_op_accounts()

    for acct in accounts:
        args = ["op", "item", "get", item, "--field", field, "--account", acct]
        if vault:
            args.extend(["--vault", vault])
        try:
            result = subprocess.run(args, capture_output=True, text=True, check=True)
            return result.stdout.strip(), acct
        except subprocess.CalledProcessError:
            continue
    return None, None


def op_set(
    item: str,
    value: str,
    field: str = "credential",
    vault: Optional[str] = None,
    account: Optional[str] = None,
):
    """Create or update a 1Password item.

    Uses first available account if not specified.
    """
    # Use specified account or first in priority list
    acct = account or get_op_accounts()[0]

    # Try to edit first (item exists)
    args = ["op", "item", "edit", item, f"{field}={value}", "--account", acct]
    if vault:
        args.extend(["--vault", vault])

    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        # Item doesn't exist, create it
        args = [
            "op", "item", "create",
            "--category", "API Credential",
            "--title", item,
            f"{field}={value}",
            "--account", acct,
        ]
        if vault:
            args.extend(["--vault", vault])
        result = subprocess.run(args, capture_output=True, text=True)
        if result.returncode != 0:
            error_exit(f"Failed to store in 1Password: {result.stderr.strip()}")


def op_delete(item: str, vault: Optional[str] = None, account: Optional[str] = None) -> bool:
    """Delete a 1Password item."""
    accounts = [account] if account else get_op_accounts()

    for acct in accounts:
        args = ["op", "item", "delete", item, "--account", acct]
        if vault:
            args.extend(["--vault", vault])
        result = subprocess.run(args, capture_output=True)
        if result.returncode == 0:
            return True
    return False


# --- Smart caching helpers ---


def get_credential(
    name: str,
    auth_type: Optional[str] = None,
    field: str = "credential",
    vault: Optional[str] = None,
    account: Optional[str] = None,
    env_file: Optional[Path] = None,
    cache_to_env: bool = True,
) -> Optional[dict]:
    """Get a credential with automatic caching to .env.

    When a credential is found in keychain or 1Password, it is automatically
    cached to .env for faster subsequent access (no permission prompts).

    Returns dict with keys: name, value, store, cached (if newly cached).
    Returns None if not found.
    """
    if auth_type:
        stores_to_check = AUTH_TYPE_LOOKUP_ORDER[auth_type]
    else:
        stores_to_check = DEFAULT_LOOKUP_ORDER

    for store in stores_to_check:
        value = None
        result_info = {"name": name, "store": store}

        if store == "env":
            value = env_get(name, env_file)
        elif store == "keychain":
            value = keychain_get(name, name)
        elif store == "1password":
            value, found_account = op_get(name, field, vault, account)
            if found_account:
                result_info["account"] = found_account

        if value:
            result_info["value"] = value

            # Auto-cache to .env if found in upstream store
            if cache_to_env and store in UPSTREAM_STORES:
                env_set(name, value, env_file)
                result_info["cached"] = True

            return result_info

    return None


def refresh_credential(
    name: str,
    auth_type: Optional[str] = None,
    field: str = "credential",
    vault: Optional[str] = None,
    account: Optional[str] = None,
    env_file: Optional[Path] = None,
) -> Optional[dict]:
    """Check upstream sources for an updated credential after auth failure.

    Use this when an API returns 401 to check if keychain/1Password
    has a newer credential than what's cached in .env.

    Returns dict with keys: name, value, store, updated (bool).
    Returns None if no credential found in upstream sources.
    """
    current_env_value = env_get(name, env_file)

    # Check upstream stores only (keychain, 1password)
    for store in UPSTREAM_STORES:
        value = None
        result_info = {"name": name, "store": store}

        if store == "keychain":
            value = keychain_get(name, name)
        elif store == "1password":
            value, found_account = op_get(name, field, vault, account)
            if found_account:
                result_info["account"] = found_account

        if value:
            result_info["value"] = value

            # Check if it's different from cached value
            if value != current_env_value:
                env_set(name, value, env_file)
                result_info["updated"] = True
            else:
                result_info["updated"] = False

            return result_info

    return None


def clear_cached_credential(name: str, env_file: Optional[Path] = None) -> bool:
    """Remove a credential from .env cache.

    Use this when you know a credential is stale and want to force
    re-fetching from upstream sources on next access.
    """
    return env_delete(name, env_file)


# --- CLI ---

@click.group()
def cli():
    """Unified credential management across .env, keychain, and 1Password.

    Lookup order: .env → keychain → 1password
    Default storage: keychain
    """
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


@cli.command()
@click.argument("name")
@click.option("--store", "-s", type=click.Choice(STORES), help="Only check this store")
@click.option("--auth-type", "-t", type=click.Choice(AUTH_TYPES), help="Auth type determines lookup order (team: 1password first, user: keychain first)")
@click.option("--field", "-f", default="credential", help="Field name for 1Password (default: credential)")
@click.option("--vault", "-v", help="1Password vault")
@click.option("--account", "-a", help="1Password account (e.g., team.1password.com)")
@click.option("--env-file", type=click.Path(), help="Path to .env file")
@click.option("--no-cache", is_flag=True, help="Don't cache credentials from keychain/1Password to .env")
def get(name: str, store: Optional[str], auth_type: Optional[str], field: str, vault: Optional[str], account: Optional[str], env_file: Optional[str], no_cache: bool):
    """Get a credential by name.

    Checks stores in order based on auth type:
    - Default: .env → keychain → 1password
    - Team (--auth-type team): 1password → .env → keychain
    - User (--auth-type user): keychain → .env → 1password

    When found in keychain or 1Password, credentials are automatically
    cached to .env for faster subsequent access (no permission prompts).
    Use --no-cache to disable this behavior.

    Use --store to check only a specific store.
    """
    env_path = Path(env_file) if env_file else None

    # If specific store requested, use simple lookup without caching
    if store:
        value = None
        result_info = {"name": name, "store": store}

        if store == "env":
            value = env_get(name, env_path)
        elif store == "keychain":
            value = keychain_get(name, name)
        elif store == "1password":
            value, found_account = op_get(name, field, vault, account)
            if found_account:
                result_info["account"] = found_account

        if value:
            result_info["value"] = value
            output(result_info)
            return
        error_exit(f"Credential '{name}' not found in {store}")

    # Use smart caching helper for normal lookup
    result = get_credential(
        name,
        auth_type=auth_type,
        field=field,
        vault=vault,
        account=account,
        env_file=env_path,
        cache_to_env=not no_cache,
    )

    if result:
        output(result)
    else:
        error_exit(f"Credential '{name}' not found in any store")


@cli.command("set")
@click.argument("name")
@click.argument("value")
@click.option("--store", "-s", type=click.Choice(STORES), default=DEFAULT_STORE, help=f"Store to use (default: {DEFAULT_STORE})")
@click.option("--field", "-f", default="credential", help="Field name for 1Password (default: credential)")
@click.option("--vault", "-v", help="1Password vault")
@click.option("--account", "-a", help="1Password account (default: first in priority list)")
@click.option("--env-file", type=click.Path(), help="Path to .env file")
def set_cred(name: str, value: str, store: str, field: str, vault: Optional[str], account: Optional[str], env_file: Optional[str]):
    """Store a credential.

    Defaults to keychain. Use --store to specify where to save.
    For 1Password, defaults to team account.

    If the credential is already cached in .env, the cache is also updated
    to keep it in sync (unless storing directly to .env).
    """
    env_path = Path(env_file) if env_file else None
    result = {"name": name, "store": store, "saved": True}

    if store == "env":
        env_set(name, value, env_path)
    elif store == "keychain":
        keychain_set(name, name, value)
        # Update .env cache if it exists
        if env_get(name, env_path) is not None:
            env_set(name, value, env_path)
            result["cache_updated"] = True
    elif store == "1password":
        op_set(name, value, field, vault, account)
        result["account"] = account or get_op_accounts()[0]
        # Update .env cache if it exists
        if env_get(name, env_path) is not None:
            env_set(name, value, env_path)
            result["cache_updated"] = True

    output(result)


@cli.command()
@click.argument("name")
@click.option("--store", "-s", type=click.Choice(STORES), help="Only delete from this store")
@click.option("--vault", "-v", help="1Password vault")
@click.option("--account", "-a", help="1Password account")
@click.option("--env-file", type=click.Path(), help="Path to .env file")
@dry_run_option
@confirm_option
@force_option
def delete(name: str, store: Optional[str], vault: Optional[str], account: Optional[str], env_file: Optional[str], dry_run: bool, confirm: bool, force: bool):
    """Delete a credential.

    Without --store, deletes from all stores where it exists.
    """
    items = [{"id": name, "type": "credential"}]
    blocked = run_safety_checks(
        operation="delete",
        resource_type="credential",
        tool="ruffly-credentials",
        affected_items=items,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
    )
    if blocked:
        output(blocked)
        sys.exit(2 if blocked.get("status") else 0)

    stores_to_check = [store] if store else STORES
    env_path = Path(env_file) if env_file else None
    deleted_from = []

    for s in stores_to_check:
        success = False
        if s == "env":
            success = env_delete(name, env_path)
        elif s == "keychain":
            success = keychain_delete(name, name)
        elif s == "1password":
            success = op_delete(name, vault, account)

        if success:
            deleted_from.append(s)

    if deleted_from:
        output(format_destructive_result("delete", "credential", items, details={"deleted_from": deleted_from}))
    else:
        error_exit(f"Credential '{name}' not found in any store")


@cli.command()
@click.argument("name")
def which(name: str):
    """Show which stores contain a credential."""
    found_in = []
    details = {}

    if env_get(name):
        found_in.append("env")
    if keychain_get(name, name):
        found_in.append("keychain")

    # Check all 1Password accounts
    op_accounts_found = []
    for acct in get_op_accounts():
        value, _ = op_get(name, account=acct)
        if value:
            op_accounts_found.append(acct)
    if op_accounts_found:
        found_in.append("1password")
        details["1password_accounts"] = op_accounts_found

    result = {"name": name, "found_in": found_in}
    if details:
        result.update(details)
    output(result)


@cli.command()
@click.argument("name")
@click.option("--field", "-f", default="credential", help="Field name for 1Password (default: credential)")
@click.option("--vault", "-v", help="1Password vault")
@click.option("--account", "-a", help="1Password account")
@click.option("--env-file", type=click.Path(), help="Path to .env file")
def refresh(name: str, field: str, vault: Optional[str], account: Optional[str], env_file: Optional[str]):
    """Check upstream sources for an updated credential.

    Use this after an API returns 401 to check if keychain or 1Password
    has a newer credential than what's cached in .env.

    If a different value is found, it updates the .env cache automatically.
    """
    env_path = Path(env_file) if env_file else None

    result = refresh_credential(
        name,
        field=field,
        vault=vault,
        account=account,
        env_file=env_path,
    )

    if result:
        output(result)
    else:
        error_exit(f"Credential '{name}' not found in keychain or 1Password")


@cli.command("clear-cache")
@click.argument("name")
@click.option("--env-file", type=click.Path(), help="Path to .env file")
def clear_cache(name: str, env_file: Optional[str]):
    """Remove a credential from .env cache.

    Use this to force re-fetching from keychain/1Password on next access.
    """
    env_path = Path(env_file) if env_file else None

    if clear_cached_credential(name, env_path):
        output({"name": name, "cleared": True})
    else:
        output({"name": name, "cleared": False, "message": "Not found in .env"})


if __name__ == "__main__":
    cli()
