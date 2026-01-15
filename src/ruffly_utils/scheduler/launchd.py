"""launchd integration for ruffly-scheduler."""

import os
import plistlib
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional

from .cron import cron_to_launchd_intervals
from .manifest import get_plists_dir
from .models import Schedule, ScheduleType


LAUNCHD_LABEL_PREFIX = "com.ruffly.scheduler"


def get_launch_agents_dir() -> Path:
    """Get the LaunchAgents directory."""
    return Path.home() / "Library" / "LaunchAgents"


def get_plist_label(schedule_id: str) -> str:
    """Get the launchd label for a schedule."""
    return f"{LAUNCHD_LABEL_PREFIX}.{schedule_id}"


def get_plist_filename(schedule_id: str) -> str:
    """Get the plist filename for a schedule."""
    return f"{get_plist_label(schedule_id)}.plist"


def get_plist_path(schedule_id: str) -> Path:
    """Get the path to the plist file in our directory."""
    return get_plists_dir() / get_plist_filename(schedule_id)


def get_launch_agent_path(schedule_id: str) -> Path:
    """Get the path to the symlink in LaunchAgents."""
    return get_launch_agents_dir() / get_plist_filename(schedule_id)


def find_ruffly_scheduler() -> str:
    """Find the ruffly-scheduler executable path."""
    # Try to find in PATH
    result = shutil.which("ruffly-scheduler")
    if result:
        return result

    # Fallback to common locations
    for path in [
        Path.home() / ".local" / "bin" / "ruffly-scheduler",
        Path("/usr/local/bin/ruffly-scheduler"),
        Path("/opt/homebrew/bin/ruffly-scheduler"),
    ]:
        if path.exists():
            return str(path)

    # Last resort - assume it's in PATH
    return "ruffly-scheduler"


def generate_plist(schedule: Schedule) -> dict:
    """
    Generate a launchd plist dictionary for a schedule.

    Returns the plist as a dictionary suitable for plistlib.
    """
    label = get_plist_label(schedule.id)
    ruffly_scheduler = find_ruffly_scheduler()

    plist = {
        "Label": label,
        "ProgramArguments": [
            ruffly_scheduler,
            "_execute",
            schedule.id,
        ],
        "WorkingDirectory": schedule.workspace_path,
        "StandardOutPath": str(get_plists_dir() / f"{schedule.id}.stdout.log"),
        "StandardErrorPath": str(get_plists_dir() / f"{schedule.id}.stderr.log"),
        "EnvironmentVariables": {
            "PATH": "/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin:" + os.environ.get("PATH", ""),
            "HOME": str(Path.home()),
        },
        "RunAtLoad": False,
    }

    if schedule.schedule_type == ScheduleType.CRON:
        # Convert cron to launchd intervals
        intervals = cron_to_launchd_intervals(schedule.schedule)
        plist["StartCalendarInterval"] = intervals
    elif schedule.schedule_type == ScheduleType.ONCE:
        # Parse ISO datetime and use StartDate
        dt = datetime.fromisoformat(schedule.schedule)
        plist["StartDate"] = dt
        plist["LaunchOnlyOnce"] = True

    return plist


def write_plist(schedule: Schedule) -> Path:
    """Write the plist file for a schedule."""
    plist_path = get_plist_path(schedule.id)
    plist = generate_plist(schedule)

    with open(plist_path, "wb") as f:
        plistlib.dump(plist, f)

    return plist_path


def create_symlink(schedule_id: str) -> Path:
    """Create symlink in LaunchAgents directory."""
    launch_agents = get_launch_agents_dir()
    launch_agents.mkdir(parents=True, exist_ok=True)

    source = get_plist_path(schedule_id)
    dest = get_launch_agent_path(schedule_id)

    # Remove existing symlink if present
    if dest.exists() or dest.is_symlink():
        dest.unlink()

    dest.symlink_to(source)
    return dest


def remove_symlink(schedule_id: str) -> bool:
    """Remove symlink from LaunchAgents directory."""
    dest = get_launch_agent_path(schedule_id)
    if dest.exists() or dest.is_symlink():
        dest.unlink()
        return True
    return False


def load_job(schedule_id: str) -> bool:
    """Load a launchd job."""
    plist_path = get_launch_agent_path(schedule_id)
    if not plist_path.exists():
        return False

    try:
        subprocess.run(
            ["launchctl", "load", str(plist_path)],
            capture_output=True,
            check=True,
        )
        return True
    except subprocess.CalledProcessError:
        return False


def unload_job(schedule_id: str) -> bool:
    """Unload a launchd job."""
    plist_path = get_launch_agent_path(schedule_id)
    if not plist_path.exists():
        return False

    try:
        subprocess.run(
            ["launchctl", "unload", str(plist_path)],
            capture_output=True,
            check=True,
        )
        return True
    except subprocess.CalledProcessError:
        return False


def is_job_loaded(schedule_id: str) -> bool:
    """Check if a launchd job is loaded."""
    label = get_plist_label(schedule_id)
    try:
        result = subprocess.run(
            ["launchctl", "list", label],
            capture_output=True,
            text=True,
        )
        return result.returncode == 0
    except subprocess.CalledProcessError:
        return False


def install_schedule(schedule: Schedule) -> dict:
    """
    Install a schedule into launchd.

    This writes the plist, creates the symlink, and loads the job.
    Returns status information.
    """
    result = {
        "schedule_id": schedule.id,
        "plist_written": False,
        "symlink_created": False,
        "job_loaded": False,
        "errors": [],
    }

    try:
        # Write plist
        plist_path = write_plist(schedule)
        result["plist_written"] = True
        result["plist_path"] = str(plist_path)

        # Create symlink
        symlink_path = create_symlink(schedule.id)
        result["symlink_created"] = True
        result["symlink_path"] = str(symlink_path)

        # Load job if schedule is enabled
        if schedule.enabled:
            if load_job(schedule.id):
                result["job_loaded"] = True
            else:
                result["errors"].append("Failed to load launchd job")

    except Exception as e:
        result["errors"].append(str(e))

    result["success"] = not result["errors"]
    return result


def uninstall_schedule(schedule_id: str) -> dict:
    """
    Uninstall a schedule from launchd.

    This unloads the job, removes the symlink, and deletes the plist.
    Returns status information.
    """
    result = {
        "schedule_id": schedule_id,
        "job_unloaded": False,
        "symlink_removed": False,
        "plist_removed": False,
        "errors": [],
    }

    try:
        # Unload job first
        if is_job_loaded(schedule_id):
            if unload_job(schedule_id):
                result["job_unloaded"] = True
            else:
                result["errors"].append("Failed to unload launchd job")
        else:
            result["job_unloaded"] = True  # Already unloaded

        # Remove symlink
        if remove_symlink(schedule_id):
            result["symlink_removed"] = True
        else:
            result["symlink_removed"] = True  # Already gone

        # Remove plist
        plist_path = get_plist_path(schedule_id)
        if plist_path.exists():
            plist_path.unlink()
            result["plist_removed"] = True
        else:
            result["plist_removed"] = True  # Already gone

        # Clean up log files
        for suffix in [".stdout.log", ".stderr.log"]:
            log_path = get_plists_dir() / f"{schedule_id}{suffix}"
            if log_path.exists():
                log_path.unlink()

    except Exception as e:
        result["errors"].append(str(e))

    result["success"] = not result["errors"]
    return result


def enable_job(schedule_id: str) -> bool:
    """Enable (load) a launchd job."""
    return load_job(schedule_id)


def disable_job(schedule_id: str) -> bool:
    """Disable (unload) a launchd job."""
    return unload_job(schedule_id)


def get_job_status(schedule_id: str) -> dict:
    """Get status of a launchd job."""
    label = get_plist_label(schedule_id)

    status = {
        "schedule_id": schedule_id,
        "label": label,
        "loaded": False,
        "pid": None,
        "last_exit_status": None,
    }

    try:
        result = subprocess.run(
            ["launchctl", "list", label],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            status["loaded"] = True
            # Parse output: PID\tStatus\tLabel
            parts = result.stdout.strip().split("\t")
            if len(parts) >= 2:
                if parts[0] != "-":
                    status["pid"] = int(parts[0])
                if parts[1] != "-":
                    status["last_exit_status"] = int(parts[1])
    except Exception:
        pass

    return status


def list_ruffly_jobs() -> list[dict]:
    """List all ruffly-scheduler launchd jobs."""
    jobs = []

    try:
        result = subprocess.run(
            ["launchctl", "list"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            for line in result.stdout.strip().split("\n")[1:]:  # Skip header
                parts = line.split("\t")
                if len(parts) >= 3 and parts[2].startswith(LAUNCHD_LABEL_PREFIX):
                    label = parts[2]
                    schedule_id = label.replace(f"{LAUNCHD_LABEL_PREFIX}.", "")
                    jobs.append({
                        "schedule_id": schedule_id,
                        "label": label,
                        "pid": int(parts[0]) if parts[0] != "-" else None,
                        "last_exit_status": int(parts[1]) if parts[1] != "-" else None,
                    })
    except Exception:
        pass

    return jobs
