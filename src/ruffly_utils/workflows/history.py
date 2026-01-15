"""Workflow run history management."""

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from .context import get_run_dir
from .models import WorkflowRun


def get_runs_base_dir() -> Path:
    """Get the base directory for all workflow runs."""
    return Path.home() / ".ruffly" / "workflow-runs"


def list_workflow_runs(workflow_name: Optional[str] = None, days: int = 7) -> list[WorkflowRun]:
    """
    List workflow runs.

    Args:
        workflow_name: Filter to specific workflow (None for all)
        days: Only include runs from the last N days

    Returns:
        List of WorkflowRun objects, most recent first
    """
    base_dir = get_runs_base_dir()
    if not base_dir.exists():
        return []

    cutoff = datetime.now() - timedelta(days=days)
    runs: list[WorkflowRun] = []

    # Get workflow directories to scan
    if workflow_name:
        workflow_dirs = [base_dir / workflow_name]
    else:
        workflow_dirs = [d for d in base_dir.iterdir() if d.is_dir()]

    for workflow_dir in workflow_dirs:
        if not workflow_dir.exists():
            continue

        for run_dir in workflow_dir.iterdir():
            if not run_dir.is_dir():
                continue

            run_file = run_dir / "run.json"
            if not run_file.exists():
                continue

            try:
                with open(run_file) as f:
                    data = json.load(f)

                run = WorkflowRun.from_dict(data)

                # Filter by date
                if run.started_at and run.started_at >= cutoff:
                    runs.append(run)

            except (json.JSONDecodeError, KeyError, ValueError):
                # Skip malformed run files
                continue

    # Sort by start time, most recent first
    runs.sort(key=lambda r: r.started_at or datetime.min, reverse=True)

    return runs


def get_run(workflow_name: str, run_id: str) -> Optional[WorkflowRun]:
    """
    Get a specific workflow run.

    Args:
        workflow_name: Name of the workflow
        run_id: ID of the run

    Returns:
        WorkflowRun or None if not found
    """
    run_dir = get_run_dir(workflow_name, run_id)
    run_file = run_dir / "run.json"

    if not run_file.exists():
        return None

    try:
        with open(run_file) as f:
            data = json.load(f)
        return WorkflowRun.from_dict(data)
    except (json.JSONDecodeError, KeyError, ValueError):
        return None


def get_latest_run(workflow_name: str) -> Optional[WorkflowRun]:
    """
    Get the most recent run for a workflow.

    Args:
        workflow_name: Name of the workflow

    Returns:
        WorkflowRun or None if no runs exist
    """
    runs = list_workflow_runs(workflow_name, days=365)
    return runs[0] if runs else None


def delete_run(workflow_name: str, run_id: str, confirm: bool = False) -> bool:
    """
    Delete a workflow run.

    Args:
        workflow_name: Name of the workflow
        run_id: ID of the run
        confirm: Must be True to actually delete

    Returns:
        True if deleted, False if not found
    """
    if not confirm:
        return False

    run_dir = get_run_dir(workflow_name, run_id)
    if not run_dir.exists():
        return False

    shutil.rmtree(run_dir)
    return True


def cleanup_old_runs(days: int = 30, confirm: bool = False) -> dict:
    """
    Clean up runs older than N days.

    Args:
        days: Delete runs older than this many days
        confirm: Must be True to actually delete

    Returns:
        Dict with cleanup stats
    """
    base_dir = get_runs_base_dir()
    if not base_dir.exists():
        return {"deleted": 0, "kept": 0, "errors": 0}

    cutoff = datetime.now() - timedelta(days=days)
    stats = {"deleted": 0, "kept": 0, "errors": 0, "dry_run": not confirm}
    deleted_runs: list[str] = []

    for workflow_dir in base_dir.iterdir():
        if not workflow_dir.is_dir():
            continue

        for run_dir in workflow_dir.iterdir():
            if not run_dir.is_dir():
                continue

            run_file = run_dir / "run.json"
            if not run_file.exists():
                continue

            try:
                with open(run_file) as f:
                    data = json.load(f)

                started_at = data.get("started_at")
                if isinstance(started_at, str):
                    started_at = datetime.fromisoformat(started_at)

                if started_at and started_at < cutoff:
                    if confirm:
                        shutil.rmtree(run_dir)
                    deleted_runs.append(f"{workflow_dir.name}/{run_dir.name}")
                    stats["deleted"] += 1
                else:
                    stats["kept"] += 1

            except Exception:
                stats["errors"] += 1

    if deleted_runs:
        stats["deleted_runs"] = deleted_runs

    return stats


def get_run_stats(workflow_name: Optional[str] = None, days: int = 7) -> dict:
    """
    Get statistics about workflow runs.

    Args:
        workflow_name: Filter to specific workflow (None for all)
        days: Include runs from the last N days

    Returns:
        Dict with run statistics
    """
    runs = list_workflow_runs(workflow_name, days)

    if not runs:
        return {
            "total_runs": 0,
            "success": 0,
            "failed": 0,
            "running": 0,
            "workflows": [],
        }

    # Count by status
    status_counts = {}
    for run in runs:
        status = run.status.value
        status_counts[status] = status_counts.get(status, 0) + 1

    # Count by workflow
    workflow_counts = {}
    for run in runs:
        name = run.workflow_name
        workflow_counts[name] = workflow_counts.get(name, 0) + 1

    # Calculate average duration for successful runs
    successful_runs = [r for r in runs if r.status.value == "success" and r.duration_seconds]
    avg_duration = None
    if successful_runs:
        avg_duration = sum(r.duration_seconds for r in successful_runs) / len(successful_runs)

    return {
        "total_runs": len(runs),
        "success": status_counts.get("success", 0),
        "failed": status_counts.get("failed", 0),
        "running": status_counts.get("running", 0),
        "cancelled": status_counts.get("cancelled", 0),
        "avg_duration_seconds": avg_duration,
        "workflows": [
            {"name": name, "runs": count}
            for name, count in sorted(workflow_counts.items(), key=lambda x: -x[1])
        ],
        "days": days,
    }
