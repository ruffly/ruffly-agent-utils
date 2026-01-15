"""Core audit logging functionality for ruffly CLI tools.

Provides simple append-only audit logging for create, update, and delete
operations across all ruffly utilities.

Storage: ~/.ruffly/audit/<service>/<date>.jsonl

Usage:
    from ruffly_utils.audit import log_operation

    # After a successful create
    log_operation(
        service="chargebee",
        operation="create",
        resource_type="customer",
        resource_id="cust_123",
    )

    # After an update with details
    log_operation(
        service="linear",
        operation="update",
        resource_type="issue",
        resource_id="TEAM-456",
        details={"state": "Done", "assignee": "user_789"},
    )

    # After a delete
    log_operation(
        service="hubspot",
        operation="delete",
        resource_type="contact",
        resource_id="12345",
    )
"""

import json
from datetime import datetime, date
from pathlib import Path
from typing import Any, Optional

# Audit storage location
AUDIT_DIR = Path.home() / ".ruffly" / "audit"


def log_operation(
    service: str,
    operation: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
    success: bool = True,
) -> None:
    """Log a mutation operation to the audit log.

    This function is designed to be non-blocking and fail-safe.
    If logging fails for any reason, it silently continues.

    Args:
        service: Service name (e.g., "chargebee", "linear", "hubspot")
        operation: Operation type ("create", "update", "delete")
        resource_type: Type of resource (e.g., "customer", "issue", "contact")
        resource_id: ID of the affected resource (optional)
        details: Key identifiers/changes (optional, keep minimal)
        success: Whether the operation succeeded
    """
    try:
        # Build log entry
        entry = {
            "ts": datetime.utcnow().isoformat() + "Z",
            "service": service,
            "op": operation,
            "type": resource_type,
        }

        if resource_id:
            entry["id"] = resource_id

        if details:
            entry["details"] = details

        if not success:
            entry["success"] = False

        # Determine file path: ~/.ruffly/audit/<service>/<date>.jsonl
        today = date.today().isoformat()
        service_dir = AUDIT_DIR / service
        service_dir.mkdir(parents=True, exist_ok=True)
        log_file = service_dir / f"{today}.jsonl"

        # Append to log file
        with open(log_file, "a") as f:
            f.write(json.dumps(entry, default=str) + "\n")

    except Exception:
        # Audit logging should never break the main operation
        pass


def get_audit_log(
    service: str,
    days: int = 7,
    operation: Optional[str] = None,
    resource_type: Optional[str] = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Read recent audit log entries for a service.

    Args:
        service: Service name
        days: Number of days to look back (default: 7)
        operation: Filter by operation type (optional)
        resource_type: Filter by resource type (optional)
        limit: Maximum entries to return (default: 100)

    Returns:
        List of audit log entries, newest first.
    """
    service_dir = AUDIT_DIR / service
    if not service_dir.exists():
        return []

    entries = []
    today = date.today()

    # Read log files for the requested number of days
    for i in range(days):
        log_date = date(today.year, today.month, today.day)
        # Calculate date by subtracting days
        from datetime import timedelta
        log_date = today - timedelta(days=i)
        log_file = service_dir / f"{log_date.isoformat()}.jsonl"

        if not log_file.exists():
            continue

        try:
            with open(log_file, "r") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entry = json.loads(line)

                        # Apply filters
                        if operation and entry.get("op") != operation:
                            continue
                        if resource_type and entry.get("type") != resource_type:
                            continue

                        entries.append(entry)
                    except json.JSONDecodeError:
                        continue
        except OSError:
            continue

    # Sort by timestamp descending (newest first)
    entries.sort(key=lambda x: x.get("ts", ""), reverse=True)

    return entries[:limit]


def clear_audit_log(service: str, days_to_keep: int = 30) -> int:
    """Remove old audit log files.

    Args:
        service: Service name
        days_to_keep: Keep logs newer than this many days (default: 30)

    Returns:
        Number of files removed.
    """
    service_dir = AUDIT_DIR / service
    if not service_dir.exists():
        return 0

    from datetime import timedelta
    cutoff = date.today() - timedelta(days=days_to_keep)
    removed = 0

    for log_file in service_dir.glob("*.jsonl"):
        try:
            # Parse date from filename (YYYY-MM-DD.jsonl)
            file_date = date.fromisoformat(log_file.stem)
            if file_date < cutoff:
                log_file.unlink()
                removed += 1
        except (ValueError, OSError):
            continue

    return removed


def get_all_services() -> list[str]:
    """List all services with audit logs."""
    if not AUDIT_DIR.exists():
        return []

    return [
        d.name for d in AUDIT_DIR.iterdir()
        if d.is_dir() and any(d.glob("*.jsonl"))
    ]


def get_audit_stats() -> dict[str, Any]:
    """Get statistics about all audit logs.

    Returns:
        Dict with total entries, size, and per-service breakdown.
    """
    if not AUDIT_DIR.exists():
        return {
            "total_entries": 0,
            "total_size_bytes": 0,
            "services": {},
        }

    services = {}
    total_entries = 0
    total_size = 0

    for service_dir in AUDIT_DIR.iterdir():
        if not service_dir.is_dir():
            continue

        service_entries = 0
        service_size = 0
        oldest_date = None
        newest_date = None

        for log_file in service_dir.glob("*.jsonl"):
            try:
                stat = log_file.stat()
                service_size += stat.st_size

                # Count lines
                with open(log_file, "r") as f:
                    service_entries += sum(1 for line in f if line.strip())

                # Track date range
                file_date = date.fromisoformat(log_file.stem)
                if oldest_date is None or file_date < oldest_date:
                    oldest_date = file_date
                if newest_date is None or file_date > newest_date:
                    newest_date = file_date
            except (OSError, ValueError):
                continue

        if service_entries > 0:
            services[service_dir.name] = {
                "entries": service_entries,
                "size_bytes": service_size,
                "oldest": oldest_date.isoformat() if oldest_date else None,
                "newest": newest_date.isoformat() if newest_date else None,
            }
            total_entries += service_entries
            total_size += service_size

    return {
        "audit_dir": str(AUDIT_DIR),
        "total_entries": total_entries,
        "total_size_bytes": total_size,
        "services": services,
    }
