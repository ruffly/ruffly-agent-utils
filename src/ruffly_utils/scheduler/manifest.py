"""Manifest management for ruffly-scheduler."""

import os
from datetime import datetime
from pathlib import Path
from typing import Optional

import yaml

from .models import Schedule


def get_ruffly_dir() -> Path:
    """Get the ~/.ruffly directory, creating if needed."""
    ruffly_dir = Path.home() / ".ruffly"
    ruffly_dir.mkdir(parents=True, exist_ok=True)
    return ruffly_dir


def get_schedules_dir() -> Path:
    """Get the schedules directory, creating if needed."""
    schedules_dir = get_ruffly_dir() / "schedules"
    schedules_dir.mkdir(parents=True, exist_ok=True)
    return schedules_dir


def get_manifest_path() -> Path:
    """Get path to the manifest file."""
    return get_schedules_dir() / "manifest.yaml"


def get_plists_dir() -> Path:
    """Get the plists directory, creating if needed."""
    plists_dir = get_schedules_dir() / "plists"
    plists_dir.mkdir(parents=True, exist_ok=True)
    return plists_dir


def load_manifest() -> dict[str, Schedule]:
    """Load all schedules from the manifest file."""
    manifest_path = get_manifest_path()

    if not manifest_path.exists():
        return {}

    with open(manifest_path) as f:
        data = yaml.safe_load(f) or {}

    schedules = {}
    for schedule_id, schedule_data in data.get("schedules", {}).items():
        # Ensure id is set
        schedule_data["id"] = schedule_id
        schedules[schedule_id] = Schedule.from_dict(schedule_data)

    return schedules


def save_manifest(schedules: dict[str, Schedule]) -> None:
    """Save all schedules to the manifest file."""
    manifest_path = get_manifest_path()

    data = {
        "schedules": {
            schedule_id: schedule.to_dict()
            for schedule_id, schedule in schedules.items()
        }
    }

    with open(manifest_path, "w") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False)


def get_schedule(schedule_id: str) -> Optional[Schedule]:
    """Get a single schedule by ID."""
    schedules = load_manifest()
    return schedules.get(schedule_id)


def create_schedule(schedule: Schedule) -> Schedule:
    """Create a new schedule."""
    schedules = load_manifest()

    if schedule.id in schedules:
        raise ValueError(f"Schedule '{schedule.id}' already exists")

    # Validate workspace exists
    workspace = Path(schedule.workspace_path)
    if not workspace.exists():
        raise ValueError(f"Workspace path does not exist: {workspace}")

    # Validate prompt file exists
    prompt_path = workspace / schedule.prompt_file
    if not prompt_path.exists():
        raise ValueError(f"Prompt file does not exist: {prompt_path}")

    schedule.created_at = datetime.now()
    schedule.updated_at = schedule.created_at

    schedules[schedule.id] = schedule
    save_manifest(schedules)

    return schedule


def update_schedule(schedule_id: str, updates: dict) -> Schedule:
    """Update an existing schedule."""
    schedules = load_manifest()

    if schedule_id not in schedules:
        raise ValueError(f"Schedule '{schedule_id}' not found")

    schedule = schedules[schedule_id]

    # Apply updates
    for key, value in updates.items():
        if hasattr(schedule, key) and key not in ("id", "created_at"):
            setattr(schedule, key, value)

    schedule.updated_at = datetime.now()

    schedules[schedule_id] = schedule
    save_manifest(schedules)

    return schedule


def delete_schedule(schedule_id: str) -> bool:
    """Delete a schedule."""
    schedules = load_manifest()

    if schedule_id not in schedules:
        return False

    del schedules[schedule_id]
    save_manifest(schedules)

    return True


def enable_schedule(schedule_id: str) -> Schedule:
    """Enable a schedule."""
    return update_schedule(schedule_id, {"enabled": True})


def disable_schedule(schedule_id: str) -> Schedule:
    """Disable a schedule."""
    return update_schedule(schedule_id, {"enabled": False})


def list_schedules(
    enabled_only: bool = False,
    disabled_only: bool = False,
) -> list[Schedule]:
    """List all schedules with optional filtering."""
    schedules = load_manifest()

    result = list(schedules.values())

    if enabled_only:
        result = [s for s in result if s.enabled]
    elif disabled_only:
        result = [s for s in result if not s.enabled]

    # Sort by name
    result.sort(key=lambda s: s.name or s.id)

    return result


def validate_schedule_id(schedule_id: str) -> bool:
    """Validate that a schedule ID is valid."""
    # Must be lowercase alphanumeric with hyphens
    import re
    return bool(re.match(r"^[a-z0-9][a-z0-9-]*[a-z0-9]$|^[a-z0-9]$", schedule_id))
