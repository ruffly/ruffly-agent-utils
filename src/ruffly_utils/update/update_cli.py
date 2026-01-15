"""CLI for checking and applying ruffly-utils updates.

Usage:
    ruffly-update check      # Check if update is available
    ruffly-update status     # Show current version status
    ruffly-update run        # Run the update command
    ruffly-update clear-cache # Clear the version check cache
"""

from __future__ import annotations

import json
import subprocess
import sys

import click


def output(data: dict) -> None:
    """Output JSON data."""
    click.echo(json.dumps(data, indent=2, default=str))


@click.group()
def cli() -> None:
    """Check for and apply ruffly-utils updates."""
    pass


@cli.command()
@click.option("--force", "-f", is_flag=True, help="Bypass cache and check GitHub directly")
def check(force: bool) -> None:
    """Check if an update is available."""
    from ruffly_utils.update_check import check_for_updates, get_update_command

    update_info = check_for_updates(force=force)

    if update_info:
        output({
            "update_available": True,
            "installed_commit": update_info["installed_commit"],
            "latest_commit": update_info["latest_commit"],
            "update_command": get_update_command(),
            "cached": update_info.get("cached", False),
        })
    else:
        output({
            "update_available": False,
            "message": "You are running the latest version (or unable to check).",
        })


@cli.command()
def status() -> None:
    """Show current version and update check status."""
    from ruffly_utils.update_check import get_status, get_update_command
    from ruffly_utils._version import get_version_info

    version_info = get_version_info()
    check_status = get_status()

    output({
        "version": version_info["version"],
        "installed_commit": check_status["installed_commit"],
        "repo_url": version_info["repo_url"],
        "cache": {
            "file": check_status["cache_file"],
            "exists": check_status["cache_exists"],
            "valid": check_status["cache_valid"],
            "latest_commit": check_status["cached_latest"],
            "age_hours": check_status["cache_age_hours"],
        },
        "update_command": get_update_command(),
    })


@cli.command("clear-cache")
def clear_cache() -> None:
    """Clear the version check cache."""
    from ruffly_utils.update_check import clear_cache as do_clear_cache

    success = do_clear_cache()
    output({
        "success": success,
        "message": "Cache cleared" if success else "Failed to clear cache",
    })


@cli.command()
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt")
def run(yes: bool) -> None:
    """Run the update command to upgrade ruffly-utils."""
    from ruffly_utils.update_check import get_update_command

    cmd = get_update_command()

    if not yes:
        click.echo(f"This will run: {cmd}")
        if not click.confirm("Proceed?"):
            output({"status": "cancelled", "message": "Update cancelled by user"})
            return

    click.echo(f"Running: {cmd}")

    try:
        result = subprocess.run(
            cmd,
            shell=True,
            capture_output=False,  # Show output in real-time
        )
        if result.returncode == 0:
            output({"status": "success", "message": "Update completed successfully"})
        else:
            output({"status": "error", "message": f"Update failed with exit code {result.returncode}"})
            sys.exit(result.returncode)
    except Exception as e:
        output({"status": "error", "message": str(e)})
        sys.exit(1)


if __name__ == "__main__":
    cli()
