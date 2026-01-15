"""Safety utilities for ruffly-utils CLI tools.

This module provides universal safety patterns for destructive operations:

- Confirmation thresholds for bulk operations
- Audit logging of all destructive actions
- Backup snapshots before modifications
- Protected resource detection
- Dry-run result formatting
- Reusable CLI options

Quick Start:
    from ruffly_utils.safety import (
        # CLI options
        dry_run_option,
        confirm_option,
        force_option,
        add_safety_options,
        # Core functions
        audit_log,
        backup_state,
        check_confirmation_required,
        format_dry_run_result,
        format_destructive_result,
        # High-level helpers
        run_safety_checks,
        safe_command,
    )

Example - Manual safety checks:
    @cli.command()
    @dry_run_option
    @confirm_option
    def delete_items(ids, dry_run, confirm):
        items = fetch_items(ids)

        if dry_run:
            output(format_dry_run_result("delete", "item", items))
            return

        confirmation = check_confirmation_required(len(items), "delete", "item")
        if confirmation and not confirm:
            output(confirmation)
            sys.exit(2)

        backup_state("bulk", "item", "my-tool", items, "delete")
        audit_log("delete", "item", "my-tool", {"count": len(items)})

        # ... perform deletion ...

Example - Using safe_command decorator:
    @cli.command()
    @safe_command(operation="delete", resource_type="items", tool="my-tool")
    def delete_items(ids, dry_run, confirm, force, safety_check):
        items = fetch_items(ids)

        blocked = safety_check(items, current_state=items)
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        # ... perform deletion ...
"""

# Core functions
from .core import (
    AUDIT_DIR,
    BACKUP_DIR,
    DEFAULT_BULK_THRESHOLD,
    DEFAULT_DELETE_THRESHOLD,
    DEFAULT_MAX_BATCH,
    RUFFLY_DATA_DIR,
    audit_log,
    backup_state,
    check_confirmation_required,
    check_protected_resource,
    format_destructive_result,
    format_dry_run_result,
    format_item_summary,
    get_audit_dir,
    get_backup_dir,
    is_protected_resource,
)

# CLI helpers
from .cli import (
    add_safety_options,
    confirm_option,
    dry_run_option,
    force_option,
    max_batch_option,
    output_result,
    output_safety_block,
    run_safety_checks,
    safe_command,
)

__all__ = [
    # Constants
    "RUFFLY_DATA_DIR",
    "AUDIT_DIR",
    "BACKUP_DIR",
    "DEFAULT_BULK_THRESHOLD",
    "DEFAULT_DELETE_THRESHOLD",
    "DEFAULT_MAX_BATCH",
    # Core functions
    "get_audit_dir",
    "get_backup_dir",
    "audit_log",
    "backup_state",
    "check_confirmation_required",
    "check_protected_resource",
    "is_protected_resource",
    "format_dry_run_result",
    "format_destructive_result",
    "format_item_summary",
    # CLI options
    "dry_run_option",
    "confirm_option",
    "force_option",
    "max_batch_option",
    "add_safety_options",
    # CLI helpers
    "output_safety_block",
    "output_result",
    "run_safety_checks",
    "safe_command",
]
