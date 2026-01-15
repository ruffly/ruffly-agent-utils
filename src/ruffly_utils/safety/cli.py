#!/usr/bin/env python3
"""CLI helpers for safety features.

This module provides reusable Click options and decorators for adding
safety features to ruffly-utils CLI commands.

Usage:
    from ruffly_utils.safety.cli import dry_run_option, confirm_option, safe_command

    @cli.command()
    @dry_run_option
    @confirm_option
    def delete_items(dry_run, confirm):
        # Implementation
        pass

    # Or use the decorator for automatic handling:
    @cli.command()
    @safe_command(operation="delete", resource_type="issues")
    def delete_issues(dry_run, confirm, force):
        # Implementation - safety checks done automatically
        pass
"""

import json
import sys
from functools import wraps
from typing import Callable, Optional

import click

from .core import (
    audit_log,
    backup_state,
    check_confirmation_required,
    check_protected_resource,
    format_destructive_result,
    format_dry_run_result,
)


# =============================================================================
# Reusable CLI Options
# =============================================================================

dry_run_option = click.option(
    "--dry-run",
    is_flag=True,
    help="Show what would happen without making changes",
)

confirm_option = click.option(
    "--confirm",
    is_flag=True,
    help="Confirm bulk/destructive operations",
)

force_option = click.option(
    "--force",
    is_flag=True,
    help="Override protection checks (use with caution)",
)

max_batch_option = click.option(
    "--max-batch",
    type=int,
    default=None,
    help="Override max batch size limit (default: 20)",
)


def add_safety_options(func: Callable) -> Callable:
    """Add all safety options (dry-run, confirm, force, max-batch) to a command."""
    func = dry_run_option(func)
    func = confirm_option(func)
    func = force_option(func)
    func = max_batch_option(func)
    return func


# =============================================================================
# Output Helpers
# =============================================================================


def output_safety_block(data: dict) -> None:
    """Output a safety-related response (confirmation required, protected, etc.)."""
    print(json.dumps(data, indent=2, default=str))
    # Exit with code 2 to indicate "blocked but not error"
    sys.exit(2)


def output_result(data: dict) -> None:
    """Output operation result as JSON."""
    print(json.dumps(data, indent=2, default=str))


# =============================================================================
# Safety Check Functions
# =============================================================================


def run_safety_checks(
    operation: str,
    resource_type: str,
    tool: str,
    affected_items: list,
    resource_name: Optional[str] = None,
    dry_run: bool = False,
    confirm: bool = False,
    force: bool = False,
    threshold: Optional[int] = None,
    max_batch: Optional[int] = None,
    protected_patterns: Optional[list] = None,
    current_state: Optional[dict] = None,
) -> Optional[dict]:
    """Run all safety checks and handle blocking conditions.

    This function performs:
    1. Protected resource check (if resource_name provided)
    2. Dry-run handling
    3. Batch size limit check
    4. Bulk operation confirmation check
    5. Audit logging
    6. Backup creation (if current_state provided)

    Args:
        operation: Operation type (delete, update, clear, etc.)
        resource_type: Type of resource (issue, article, row, etc.)
        tool: CLI tool name for audit logging
        affected_items: List of items that will be affected
        resource_name: Name to check against protection patterns
        dry_run: Whether this is a dry-run
        confirm: Whether user confirmed bulk operation
        force: Whether to override protection checks
        threshold: Custom threshold for confirmation requirement
        max_batch: Override max batch size limit
        protected_patterns: Custom protection patterns
        current_state: State to backup before modification

    Returns:
        None if checks pass, otherwise dict with block/dry-run details
    """
    affected_count = len(affected_items)

    # Check protected resource
    if resource_name:
        blocked = check_protected_resource(
            resource_name, operation, force, protected_patterns
        )
        if blocked:
            audit_log(
                operation=operation,
                resource_type=resource_type,
                tool=tool,
                details={"blocked": "protected_resource", "resource": resource_name},
                dry_run=True,
            )
            return blocked

    # Handle dry-run
    if dry_run:
        result = format_dry_run_result(operation, resource_type, affected_items)
        audit_log(
            operation=operation,
            resource_type=resource_type,
            tool=tool,
            details={"affected_count": affected_count},
            dry_run=True,
        )
        return result

    # Check confirmation/batch limits (--confirm bypasses threshold but not batch limit)
    # max_batch being set means user explicitly approved that scale
    # If confirmed, set threshold higher than count to skip threshold check
    effective_threshold = threshold if not confirm else affected_count + 1
    confirmation = check_confirmation_required(
        affected_count,
        operation,
        resource_type,
        effective_threshold,
        affected_items,
        max_batch,
    )
    if confirmation:
        audit_log(
            operation=operation,
            resource_type=resource_type,
            tool=tool,
            details={
                "blocked": confirmation.get("status", "confirmation_required"),
                "affected_count": affected_count,
            },
            dry_run=True,
        )
        return confirmation

    # Create backup if state provided
    backup_path = None
    if current_state is not None:
        # Use first item's ID or "bulk" for backup naming
        resource_id = (
            affected_items[0].get("id", affected_items[0])
            if affected_items and isinstance(affected_items[0], dict)
            else "bulk"
        )
        backup_path = backup_state(
            resource_id=str(resource_id),
            resource_type=resource_type,
            tool=tool,
            state=current_state,
            operation=operation,
        )

    # Log the operation (will proceed)
    audit_log(
        operation=operation,
        resource_type=resource_type,
        tool=tool,
        details={
            "affected_count": affected_count,
            "backup": str(backup_path) if backup_path else None,
        },
        dry_run=False,
    )

    # Return None to indicate checks passed
    return None


# =============================================================================
# Decorator for Automatic Safety Handling
# =============================================================================


def safe_command(
    operation: str,
    resource_type: str,
    tool: str,
    threshold: Optional[int] = None,
    protected_patterns: Optional[list] = None,
):
    """Decorator that adds safety options and handles common patterns.

    This decorator:
    1. Adds --dry-run, --confirm, --force, --max-batch options
    2. Passes these to the wrapped function
    3. Provides helper functions via context

    The wrapped function receives additional kwargs:
    - dry_run: bool
    - confirm: bool
    - force: bool
    - max_batch: Optional[int]
    - safety_check: callable for running safety checks

    Usage:
        @cli.command()
        @safe_command(operation="delete", resource_type="issues", tool="ruffly-linear")
        @click.argument("issue_ids", nargs=-1)
        def delete_issues(issue_ids, dry_run, confirm, force, max_batch, safety_check):
            items = [get_issue(id) for id in issue_ids]

            # Run safety checks - returns dict if blocked, None if OK
            blocked = safety_check(items, resource_name="project-name")
            if blocked:
                output_safety_block(blocked)
                return

            # Proceed with deletion
            for item in items:
                delete_issue(item)

            output_result(format_destructive_result(...))
    """

    def decorator(func: Callable) -> Callable:
        @add_safety_options
        @wraps(func)
        def wrapper(
            *args, dry_run=False, confirm=False, force=False, max_batch=None, **kwargs
        ):
            # Create a bound safety check function
            def safety_check(
                affected_items: list,
                resource_name: Optional[str] = None,
                current_state: Optional[dict] = None,
                custom_threshold: Optional[int] = None,
            ) -> Optional[dict]:
                return run_safety_checks(
                    operation=operation,
                    resource_type=resource_type,
                    tool=tool,
                    affected_items=affected_items,
                    resource_name=resource_name,
                    dry_run=dry_run,
                    confirm=confirm,
                    force=force,
                    threshold=custom_threshold or threshold,
                    max_batch=max_batch,
                    protected_patterns=protected_patterns,
                    current_state=current_state,
                )

            return func(
                *args,
                dry_run=dry_run,
                confirm=confirm,
                force=force,
                max_batch=max_batch,
                safety_check=safety_check,
                **kwargs,
            )

        return wrapper

    return decorator
