"""Run history management for ruffly-scheduler."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from .manifest import get_ruffly_dir
from .models import RunRecord, RunStatus


def get_runs_dir() -> Path:
    """Get the schedule-runs directory, creating if needed."""
    runs_dir = get_ruffly_dir() / "schedule-runs"
    runs_dir.mkdir(parents=True, exist_ok=True)
    return runs_dir


def get_schedule_runs_dir(schedule_id: str) -> Path:
    """Get the runs directory for a specific schedule."""
    schedule_dir = get_runs_dir() / schedule_id
    schedule_dir.mkdir(parents=True, exist_ok=True)
    return schedule_dir


def run_filename(run: RunRecord) -> str:
    """Generate filename for a run record."""
    timestamp = run.actual_start_time.strftime("%Y-%m-%dT%H-%M-%S")
    return f"{timestamp}_{run.run_id[:8]}.json"


def save_run(run: RunRecord) -> Path:
    """Save a run record to disk."""
    schedule_dir = get_schedule_runs_dir(run.schedule_id)
    filename = run_filename(run)
    path = schedule_dir / filename

    with open(path, "w") as f:
        json.dump(run.to_dict(), f, indent=2, default=str)

    run.output_file = str(path)

    # Also update latest.json for this schedule
    latest_path = schedule_dir / "latest.json"
    with open(latest_path, "w") as f:
        json.dump(run.to_dict(), f, indent=2, default=str)

    return path


def load_run(path: Path) -> RunRecord:
    """Load a run record from disk."""
    with open(path) as f:
        data = json.load(f)
    return RunRecord.from_dict(data)


def get_latest_run(schedule_id: str) -> Optional[RunRecord]:
    """Get the latest run for a schedule."""
    schedule_dir = get_schedule_runs_dir(schedule_id)
    latest_path = schedule_dir / "latest.json"

    if not latest_path.exists():
        return None

    return load_run(latest_path)


def get_schedule_runs(
    schedule_id: str,
    days: int = 30,
    limit: int = 50,
    status: Optional[RunStatus] = None,
) -> list[RunRecord]:
    """Get run history for a specific schedule."""
    schedule_dir = get_schedule_runs_dir(schedule_id)
    cutoff = datetime.now() - timedelta(days=days)

    runs = []
    for path in sorted(schedule_dir.glob("*.json"), reverse=True):
        if path.name == "latest.json":
            continue

        try:
            run = load_run(path)

            # Filter by date
            if run.actual_start_time < cutoff:
                continue

            # Filter by status
            if status and run.status != status:
                continue

            runs.append(run)

            if len(runs) >= limit:
                break

        except Exception:
            continue

    return runs


def get_all_runs(
    days: int = 7,
    limit: int = 100,
    status: Optional[RunStatus] = None,
) -> list[RunRecord]:
    """Get run history across all schedules."""
    runs_dir = get_runs_dir()
    cutoff = datetime.now() - timedelta(days=days)

    all_runs = []

    for schedule_dir in runs_dir.iterdir():
        if not schedule_dir.is_dir():
            continue

        for path in schedule_dir.glob("*.json"):
            if path.name == "latest.json":
                continue

            try:
                run = load_run(path)

                # Filter by date
                if run.actual_start_time < cutoff:
                    continue

                # Filter by status
                if status and run.status != status:
                    continue

                all_runs.append(run)

            except Exception:
                continue

    # Sort by start time descending
    all_runs.sort(key=lambda r: r.actual_start_time, reverse=True)

    return all_runs[:limit]


def get_run_by_id(schedule_id: str, run_id: str) -> Optional[RunRecord]:
    """Get a specific run by its ID."""
    schedule_dir = get_schedule_runs_dir(schedule_id)

    for path in schedule_dir.glob(f"*_{run_id[:8]}.json"):
        try:
            run = load_run(path)
            if run.run_id == run_id:
                return run
        except Exception:
            continue

    return None


def get_stats(schedule_id: Optional[str] = None, days: int = 30) -> dict:
    """Get statistics for run history."""
    if schedule_id:
        runs = get_schedule_runs(schedule_id, days=days, limit=1000)
    else:
        runs = get_all_runs(days=days, limit=1000)

    if not runs:
        return {
            "total": 0,
            "success": 0,
            "error": 0,
            "timeout": 0,
            "skipped": 0,
            "success_rate": 0,
            "avg_duration_seconds": 0,
        }

    success = sum(1 for r in runs if r.status == RunStatus.SUCCESS)
    error = sum(1 for r in runs if r.status == RunStatus.ERROR)
    timeout = sum(1 for r in runs if r.status == RunStatus.TIMEOUT)
    skipped = sum(1 for r in runs if r.status == RunStatus.SKIPPED)

    durations = [r.duration_seconds for r in runs if r.duration_seconds]
    avg_duration = sum(durations) / len(durations) if durations else 0

    return {
        "total": len(runs),
        "success": success,
        "error": error,
        "timeout": timeout,
        "skipped": skipped,
        "success_rate": round(success / len(runs) * 100, 1) if runs else 0,
        "avg_duration_seconds": round(avg_duration, 1),
    }


def cleanup_old_runs(days: int = 90) -> int:
    """Delete run records older than specified days."""
    runs_dir = get_runs_dir()
    cutoff = datetime.now() - timedelta(days=days)
    deleted = 0

    for schedule_dir in runs_dir.iterdir():
        if not schedule_dir.is_dir():
            continue

        for path in schedule_dir.glob("*.json"):
            if path.name == "latest.json":
                continue

            try:
                # Parse timestamp from filename
                filename = path.stem
                timestamp_str = filename.split("_")[0]
                timestamp = datetime.strptime(timestamp_str, "%Y-%m-%dT%H-%M-%S")

                if timestamp < cutoff:
                    path.unlink()
                    deleted += 1

            except Exception:
                continue

    return deleted
