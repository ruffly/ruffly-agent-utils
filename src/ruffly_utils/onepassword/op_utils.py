#!/usr/bin/env python3
"""1Password CLI wrapper for common operations."""

import json
import subprocess
import sys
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


def run_op(args: list[str], format_json: bool = True) -> dict | list | None:
    """Run an op command and return parsed JSON output."""
    cmd = ["op"] + args
    if format_json:
        cmd.extend(["--format", "json"])

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        if format_json and result.stdout.strip():
            return json.loads(result.stdout)
        return None
    except subprocess.CalledProcessError as e:
        error = {"error": e.stderr.strip() or f"Command failed with exit code {e.returncode}"}
        print(json.dumps(error), file=sys.stderr)
        sys.exit(e.returncode)
    except json.JSONDecodeError as e:
        error = {"error": f"Failed to parse JSON: {e}"}
        print(json.dumps(error), file=sys.stderr)
        sys.exit(1)


def output(data):
    """Print data as JSON."""
    print(json.dumps(data, indent=2))


@click.group()
def cli():
    """1Password utilities for common operations."""
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


@cli.command()
@click.argument("item")
@click.option("--vault", "-v", help="Vault to search in")
@click.option("--field", "-f", help="Return only this field")
def get(item: str, vault: Optional[str], field: Optional[str]):
    """Get an item by name or ID."""
    args = ["item", "get", item]
    if vault:
        args.extend(["--vault", vault])
    if field:
        args.extend(["--field", field])
        # Field output is plain text, not JSON
        result = subprocess.run(["op"] + args, capture_output=True, text=True)
        if result.returncode != 0:
            output({"error": result.stderr.strip()})
            sys.exit(result.returncode)
        output({"field": field, "value": result.stdout.strip()})
    else:
        result = run_op(args)
        output(result)


@cli.command()
@click.option("--vault", "-v", help="Filter by vault")
@click.option("--category", "-c", help="Filter by category (login, password, etc.)")
@click.option("--tag", "-t", help="Filter by tag")
def list(vault: Optional[str], category: Optional[str], tag: Optional[str]):
    """List items."""
    args = ["item", "list"]
    if vault:
        args.extend(["--vault", vault])
    if category:
        args.extend(["--categories", category])
    if tag:
        args.extend(["--tags", tag])
    result = run_op(args)
    output(result)


@cli.command()
def vaults():
    """List all vaults."""
    result = run_op(["vault", "list"])
    output(result)


@cli.command()
@click.argument("reference")
def read(reference: str):
    """Read a secret reference (e.g., op://vault/item/field)."""
    result = subprocess.run(
        ["op", "read", reference],
        capture_output=True,
        text=True
    )
    if result.returncode != 0:
        output({"error": result.stderr.strip()})
        sys.exit(result.returncode)
    output({"reference": reference, "value": result.stdout.strip()})


@cli.command()
def whoami():
    """Get info about the signed-in account."""
    result = run_op(["whoami"])
    output(result)


@cli.command()
@click.argument("title")
@click.option("--vault", "-v", help="Vault to create item in")
@click.option("--category", "-c", default="API Credential", help="Item category (default: API Credential)")
@click.option("--tag", "-t", multiple=True, help="Tags to apply (can specify multiple)")
@click.option("--field", "-f", multiple=True, help="Field assignments: name=value or name[type]=value")
@click.option("--notes", "-n", help="Notes to attach to the item")
def create(
    title: str,
    vault: Optional[str],
    category: str,
    tag: tuple[str, ...],
    field: tuple[str, ...],
    notes: Optional[str],
):
    """Create a new item.

    Examples:
        create "Linear API Token" -f credential=lin_api_xxx
        create "Google OAuth" -v Tokens -f access_token=ya29.xxx -f refresh_token=1//xxx -t oauth
    """
    args = ["item", "create", "--category", category, "--title", title]
    if vault:
        args.extend(["--vault", vault])
    if tag:
        args.extend(["--tags", ",".join(tag)])
    if notes:
        args.extend(["--notes", notes])
    for f in field:
        args.append(f)
    result = run_op(args)
    output(result)


@cli.command()
@click.argument("item")
@click.option("--vault", "-v", help="Vault containing the item")
@click.option("--title", "-t", help="New title for the item")
@click.option("--tag", multiple=True, help="Tags to set (replaces existing)")
@click.option("--field", "-f", multiple=True, help="Field assignments: name=value")
def edit(
    item: str,
    vault: Optional[str],
    title: Optional[str],
    tag: tuple[str, ...],
    field: tuple[str, ...],
):
    """Edit an existing item.

    Examples:
        edit "Linear API Token" -f credential=lin_api_newtoken
        edit "Google OAuth" -f access_token=ya29.newtoken
    """
    args = ["item", "edit", item]
    if vault:
        args.extend(["--vault", vault])
    if title:
        args.extend(["--title", title])
    if tag:
        args.extend(["--tags", ",".join(tag)])
    for f in field:
        args.append(f)
    result = run_op(args)
    output(result)


@cli.command()
@click.argument("item")
@click.option("--vault", "-v", help="Vault containing the item")
@click.option("--archive", "-a", is_flag=True, help="Archive instead of permanently deleting")
@dry_run_option
@confirm_option
@force_option
def delete(
    item: str,
    vault: Optional[str],
    archive: bool,
    dry_run: bool,
    confirm: bool,
    force: bool,
):
    """Delete an item.

    Examples:
        delete "Old API Token"
        delete "Expired OAuth" --archive
        delete "Sensitive Token" --dry-run    # Preview without deleting
        delete "Production Key" --force       # Override protected resource check
    """
    operation = "archive" if archive else "delete"
    affected_items = [{"name": item, "vault": vault}]

    # Run safety checks (handles dry-run, protected resources, confirmation)
    blocked = run_safety_checks(
        operation=operation,
        resource_type="item",
        tool="ruffly-onepassword",
        affected_items=affected_items,
        resource_name=item,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
        # Single item operations don't need bulk confirmation threshold
        threshold=2,
    )
    if blocked:
        output(blocked)
        # Exit 0 for dry-run (success), 2 for blocked
        sys.exit(0 if blocked.get("dry_run") else 2)

    # Perform the actual delete/archive
    args = ["item", "delete", item]
    if vault:
        args.extend(["--vault", vault])
    if archive:
        args.append("--archive")
    # Delete doesn't return JSON, just success/failure
    cmd = ["op"] + args
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        output({"error": result.stderr.strip()})
        sys.exit(result.returncode)

    output(
        format_destructive_result(
            operation=operation,
            resource_type="item",
            affected_items=affected_items,
            undo_hint="Archived items can be restored from 1Password trash"
            if archive
            else None,
        )
    )


if __name__ == "__main__":
    cli()
