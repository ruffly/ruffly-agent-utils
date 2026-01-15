"""Update check for ruffly-utils.

Checks if there's a newer version available in the GitHub repository.
All failures are silent - this feature gracefully degrades for users
without repo access.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path


# Cache settings
CACHE_DIR = Path.home() / ".ruffly"
CACHE_FILE = CACHE_DIR / "version_check.json"
CACHE_DURATION_HOURS = 24

# GitHub API settings
GITHUB_API_URL = "https://api.github.com/repos/team/internal-agent-utils/commits/main"


def _get_installed_commit() -> str | None:
    """Get the commit hash this installation was built from."""
    try:
        from ruffly_utils._version import COMMIT_HASH
        return COMMIT_HASH
    except ImportError:
        return None


def _get_cache() -> dict | None:
    """Read the version check cache file."""
    try:
        if not CACHE_FILE.exists():
            return None
        with open(CACHE_FILE) as f:
            return json.load(f)
    except Exception:
        return None


def _save_cache(data: dict) -> None:
    """Save data to the version check cache file."""
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        with open(CACHE_FILE, "w") as f:
            json.dump(data, f)
    except Exception:
        pass  # Silent failure


def _is_cache_valid(cache: dict) -> bool:
    """Check if the cache is still valid (within CACHE_DURATION_HOURS)."""
    if not cache or "timestamp" not in cache:
        return False
    age_hours = (time.time() - cache["timestamp"]) / 3600
    return age_hours < CACHE_DURATION_HOURS


def _fetch_latest_commit() -> str | None:
    """Fetch the latest commit hash from GitHub.

    Returns None on any failure (silent failure for users without access).
    """
    try:
        req = urllib.request.Request(
            GITHUB_API_URL,
            headers={
                "Accept": "application/vnd.github.v3+json",
                "User-Agent": "ruffly-utils-update-check",
            },
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            data = json.loads(response.read().decode())
            return data.get("sha")
    except Exception:
        # Silent failure - could be no network, no access, rate limited, etc.
        return None


def check_for_updates(force: bool = False) -> dict | None:
    """Check if there's a newer version available.

    Args:
        force: If True, bypass the cache and check GitHub directly.

    Returns:
        A dict with update info if an update is available, None otherwise.
        Returns None on any failure (silent failure).
    """
    try:
        installed_commit = _get_installed_commit()

        # If we don't have commit info, we can't check for updates
        if not installed_commit:
            return None

        # Check cache first (unless forced)
        if not force:
            cache = _get_cache()
            if _is_cache_valid(cache):
                latest_commit = cache.get("latest_commit")
                if latest_commit and latest_commit != installed_commit:
                    return {
                        "update_available": True,
                        "installed_commit": installed_commit[:8],
                        "latest_commit": latest_commit[:8],
                        "cached": True,
                    }
                return None

        # Fetch latest commit from GitHub
        latest_commit = _fetch_latest_commit()

        # Update cache
        if latest_commit:
            _save_cache({
                "timestamp": time.time(),
                "latest_commit": latest_commit,
                "installed_commit": installed_commit,
            })

        # Compare commits
        if latest_commit and latest_commit != installed_commit:
            return {
                "update_available": True,
                "installed_commit": installed_commit[:8],
                "latest_commit": latest_commit[:8],
                "cached": False,
            }

        return None

    except Exception:
        # Silent failure
        return None


def get_update_command() -> str:
    """Get the command to update ruffly-utils."""
    return 'pip install --upgrade "git+https://github.com/team/internal-agent-utils.git"'


def format_update_warning(update_info: dict) -> str:
    """Format the update warning message."""
    return (
        f"\n[ruffly-utils] Update available: {update_info['installed_commit']} -> {update_info['latest_commit']}\n"
        f"Run: {get_update_command()}\n"
    )


def print_update_warning_if_needed(force: bool = False) -> None:
    """Print an update warning to stderr if an update is available.

    This is designed to be called at the end of CLI commands.
    Prints to stderr so it doesn't interfere with JSON output.
    """
    update_info = check_for_updates(force=force)
    if update_info:
        print(format_update_warning(update_info), file=sys.stderr)


def clear_cache() -> bool:
    """Clear the version check cache."""
    try:
        if CACHE_FILE.exists():
            CACHE_FILE.unlink()
        return True
    except Exception:
        return False


def get_status() -> dict:
    """Get the current update check status for debugging."""
    installed = _get_installed_commit()
    cache = _get_cache()

    return {
        "installed_commit": installed[:8] if installed else None,
        "cache_file": str(CACHE_FILE),
        "cache_exists": CACHE_FILE.exists(),
        "cache_valid": _is_cache_valid(cache) if cache else False,
        "cached_latest": cache.get("latest_commit", "")[:8] if cache and cache.get("latest_commit") else None,
        "cache_age_hours": round((time.time() - cache["timestamp"]) / 3600, 1) if cache and "timestamp" in cache else None,
    }


def add_update_check_to_cli(cli_group):
    """Add update check to a Click CLI group.

    Usage:
        @click.group()
        def cli():
            pass

        add_update_check_to_cli(cli)

    This adds a result_callback that prints an update warning (if available)
    after any subcommand completes.
    """
    @cli_group.result_callback()
    def _check_updates_callback(result, **kwargs):
        # Accept **kwargs to handle CLI groups with options (e.g., --workspace)
        print_update_warning_if_needed()
        return result

    return cli_group
