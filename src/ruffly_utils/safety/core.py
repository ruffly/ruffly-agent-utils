#!/usr/bin/env python3
"""Core safety utilities for destructive operations.

This module provides universal safety patterns for all ruffly-utils CLIs:
- Confirmation thresholds for bulk operations
- Audit logging of all destructive actions
- Backup snapshots before modifications
- Dry-run result formatting
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

# Default directories - can be overridden via environment
RUFFLY_DATA_DIR = Path(os.environ.get("RUFFLY_DATA_DIR", Path.home() / ".ruffly"))
AUDIT_DIR = RUFFLY_DATA_DIR / "audit"
BACKUP_DIR = RUFFLY_DATA_DIR / "backups"

# Default thresholds
DEFAULT_BULK_THRESHOLD = 10
DEFAULT_DELETE_THRESHOLD = 5
DEFAULT_MAX_BATCH = 20  # Require explicit override for larger batches


def get_audit_dir() -> Path:
    """Get audit log directory, creating if needed."""
    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    return AUDIT_DIR


def get_backup_dir() -> Path:
    """Get backup directory, creating if needed."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    return BACKUP_DIR


def audit_log(
    operation: str,
    resource_type: str,
    tool: str,
    details: dict,
    dry_run: bool = False,
) -> dict:
    """Log an operation for audit trail.

    Args:
        operation: The operation performed (create, update, delete, etc.)
        resource_type: Type of resource affected (issue, article, row, etc.)
        tool: The CLI tool name (ruffly-linear, ruffly-sheets, etc.)
        details: Operation-specific details (ids, counts, etc.)
        dry_run: Whether this was a dry-run (logged but marked as such)

    Returns:
        The audit entry that was logged
    """
    audit_dir = get_audit_dir()
    entry = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "tool": tool,
        "operation": operation,
        "resource_type": resource_type,
        "dry_run": dry_run,
        **details,
    }

    log_file = audit_dir / f"{datetime.utcnow().strftime('%Y-%m-%d')}.jsonl"
    with open(log_file, "a") as f:
        f.write(json.dumps(entry, default=str) + "\n")

    return entry


def backup_state(
    resource_id: str,
    resource_type: str,
    tool: str,
    state: Any,
    operation: str = "modify",
) -> Path:
    """Snapshot current state before modification.

    Args:
        resource_id: Identifier for the resource being modified
        resource_type: Type of resource (issue, spreadsheet, article, etc.)
        tool: The CLI tool name
        state: Current state to backup (will be JSON serialized)
        operation: The operation about to be performed

    Returns:
        Path to the backup file
    """
    backup_dir = get_backup_dir()
    timestamp = datetime.utcnow().strftime("%Y%m%d_%H%M%S")

    # Sanitize resource_id for filename
    safe_id = "".join(c if c.isalnum() or c in "-_" else "_" for c in str(resource_id))
    backup_file = backup_dir / f"{tool}_{resource_type}_{safe_id}_{timestamp}.json"

    backup_data = {
        "backup_timestamp": datetime.utcnow().isoformat() + "Z",
        "tool": tool,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "operation_pending": operation,
        "state": state,
    }

    with open(backup_file, "w") as f:
        json.dump(backup_data, f, indent=2, default=str)

    return backup_file


def check_confirmation_required(
    affected_count: int,
    operation: str,
    resource_type: str,
    threshold: Optional[int] = None,
    items_preview: Optional[list] = None,
    max_batch: Optional[int] = None,
) -> Optional[dict]:
    """Check if an operation requires confirmation.

    Args:
        affected_count: Number of items that will be affected
        operation: The operation type (delete, update, clear, etc.)
        resource_type: Type of resource being affected
        threshold: Override default threshold (uses operation-specific default if None)
        items_preview: Optional preview of affected items (first N)
        max_batch: Maximum allowed batch size (blocks if exceeded, unless overridden)

    Returns:
        None if confirmation not required, otherwise a dict with confirmation details
    """
    if threshold is None:
        # Use stricter threshold for deletes
        if operation in ("delete", "remove", "clear", "purge"):
            threshold = DEFAULT_DELETE_THRESHOLD
        else:
            threshold = DEFAULT_BULK_THRESHOLD

    # Check max batch limit (stricter than confirmation threshold)
    effective_max_batch = max_batch if max_batch is not None else DEFAULT_MAX_BATCH
    if affected_count > effective_max_batch:
        return {
            "status": "batch_limit_exceeded",
            "message": (
                f"This will {operation} {affected_count} {resource_type}(s), "
                f"which exceeds the batch limit of {effective_max_batch}. "
                f"Pass --max-batch {affected_count} to confirm this scale."
            ),
            "operation": operation,
            "resource_type": resource_type,
            "affected_count": affected_count,
            "max_batch": effective_max_batch,
            "preview": items_preview[:10] if items_preview else None,
        }

    # Use < instead of <= so threshold of 5 means "confirm at 5+", not "confirm at 6+"
    if affected_count < threshold:
        return None

    result = {
        "status": "confirmation_required",
        "message": (
            f"This will {operation} {affected_count} {resource_type}(s). "
            f"Pass --confirm to proceed."
        ),
        "operation": operation,
        "resource_type": resource_type,
        "affected_count": affected_count,
        "threshold": threshold,
    }

    if items_preview:
        result["preview"] = items_preview[:10]
        if len(items_preview) > 10:
            result["preview_truncated"] = True

    return result


def format_item_summary(item: Any, resource_type: str) -> str:
    """Format a single item as a human-readable summary.

    Extracts common identifiable fields to create a readable description
    that helps users understand what they're affecting.

    Args:
        item: The item to summarize (dict or primitive)
        resource_type: Type of resource for context

    Returns:
        Human-readable summary string
    """
    if not isinstance(item, dict):
        return str(item)

    # Try common identifier fields in order of preference
    id_field = item.get("id") or item.get("identifier") or item.get("key") or ""

    # Try common name/title fields
    name = (
        item.get("title")
        or item.get("name")
        or item.get("subject")
        or item.get("summary")
        or item.get("email")
        or ""
    )

    # Try to get additional context
    context_parts = []

    # Status/state
    if status := item.get("status") or item.get("state"):
        context_parts.append(f"status: {status}")

    # Date info
    if created := item.get("createdAt") or item.get("created_at") or item.get("created"):
        if isinstance(created, str) and len(created) >= 10:
            context_parts.append(f"created: {created[:10]}")

    # Owner/assignee
    if assignee := item.get("assignee") or item.get("owner") or item.get("user"):
        if isinstance(assignee, dict):
            assignee = assignee.get("name") or assignee.get("email") or str(assignee)
        context_parts.append(f"assignee: {assignee}")

    # Build summary
    parts = []
    if id_field:
        parts.append(f"[{id_field}]")
    if name:
        parts.append(name[:60] + "..." if len(name) > 60 else name)
    if context_parts:
        parts.append(f"({', '.join(context_parts[:2])})")

    return " ".join(parts) if parts else str(item)[:100]


def format_dry_run_result(
    operation: str,
    resource_type: str,
    affected_items: list,
    details: Optional[dict] = None,
    include_summaries: bool = True,
) -> dict:
    """Format a standardized dry-run result.

    Args:
        operation: The operation that would be performed
        resource_type: Type of resources affected
        affected_items: List of items that would be affected
        details: Additional operation-specific details
        include_summaries: Whether to include human-readable summaries

    Returns:
        Standardized dry-run result dict
    """
    result = {
        "dry_run": True,
        "operation": operation,
        "resource_type": resource_type,
        "would_affect_count": len(affected_items),
        "would_affect": affected_items[:20],
    }

    # Add human-readable summaries for easier agent/user comprehension
    if include_summaries and affected_items:
        result["summaries"] = [
            format_item_summary(item, resource_type) for item in affected_items[:10]
        ]
        if len(affected_items) > 10:
            result["summaries"].append(f"... and {len(affected_items) - 10} more")

    if len(affected_items) > 20:
        result["preview_truncated"] = True
        result["total_count"] = len(affected_items)

    if details:
        result["details"] = details

    return result


def format_destructive_result(
    operation: str,
    resource_type: str,
    affected_items: list,
    backup_path: Optional[Path] = None,
    undo_hint: Optional[str] = None,
    details: Optional[dict] = None,
) -> dict:
    """Format a standardized result for destructive operations.

    Args:
        operation: The operation performed
        resource_type: Type of resources affected
        affected_items: List of items affected
        backup_path: Path to backup file if created
        undo_hint: Hint for how to undo this operation
        details: Additional operation-specific details

    Returns:
        Standardized destructive operation result dict
    """
    result = {
        "operation": operation,
        "resource_type": resource_type,
        "affected_count": len(affected_items),
        "affected": affected_items[:20],
        "timestamp": datetime.utcnow().isoformat() + "Z",
    }

    if len(affected_items) > 20:
        result["preview_truncated"] = True

    if backup_path:
        result["backup"] = str(backup_path)

    if undo_hint:
        result["undo_hint"] = undo_hint

    if details:
        result.update(details)

    return result


def is_protected_resource(name: str, protected_patterns: Optional[list] = None) -> bool:
    """Check if a resource name matches protected patterns.

    Args:
        name: Resource name to check
        protected_patterns: List of substrings that indicate protection.
            Defaults to common production/sensitive patterns.

    Returns:
        True if resource appears to be protected
    """
    if protected_patterns is None:
        protected_patterns = [
            "prod",
            "production",
            "master",
            "main",
            "financial",
            "billing",
            "payroll",
            "salary",
            "credential",
            "secret",
            "password",
            "live",
        ]

    name_lower = name.lower()
    return any(pattern in name_lower for pattern in protected_patterns)


def check_protected_resource(
    name: str,
    operation: str,
    force: bool = False,
    protected_patterns: Optional[list] = None,
) -> Optional[dict]:
    """Check if operation on a protected resource should be blocked.

    Args:
        name: Resource name
        operation: Operation being attempted
        force: Whether --force flag was passed
        protected_patterns: Custom protection patterns

    Returns:
        None if allowed, otherwise dict with block details
    """
    if not is_protected_resource(name, protected_patterns):
        return None

    if force:
        return None  # User explicitly overrode protection

    return {
        "status": "protected_resource",
        "message": (
            f"Resource '{name}' appears to be protected (matches sensitive pattern). "
            f"Pass --force to override this check."
        ),
        "resource": name,
        "operation": operation,
    }
