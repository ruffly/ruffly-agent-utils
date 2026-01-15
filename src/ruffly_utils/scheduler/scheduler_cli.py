#!/usr/bin/env python3
"""ruffly-scheduler: Schedule autonomous Claude Code prompts."""

import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import click

from ruffly_utils.audit import log_operation
from ruffly_utils.safety import (
    confirm_option,
    dry_run_option,
    force_option,
    format_destructive_result,
    run_safety_checks,
)
from ruffly_utils.update_check import add_update_check_to_cli

from .cron import describe_cron, get_next_run, validate_cron_expression
from .executor import execute_schedule, test_schedule
from .history import cleanup_old_runs, get_all_runs, get_schedule_runs, get_stats
from .launchd import (
    disable_job,
    enable_job,
    get_job_status,
    install_schedule,
    is_job_loaded,
    list_ruffly_jobs,
    uninstall_schedule,
)
from .manifest import (
    create_schedule,
    delete_schedule,
    enable_schedule,
    disable_schedule as manifest_disable,
    get_schedule,
    list_schedules,
    update_schedule,
    validate_schedule_id,
)
from .models import DEFAULT_ALLOWED_TOOLS, RunStatus, Schedule, ScheduleType


def output(data) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


@click.group()
def cli():
    """Schedule autonomous Claude Code prompts to run at specified times."""
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


# ============================================================================
# CREATE
# ============================================================================


@cli.command()
@click.argument("schedule_id")
@click.option("--prompt", "-p", help="Prompt text (alternative to --prompt-file)")
@click.option("--prompt-file", "-f", help="Path to prompt file (relative to workspace)")
@click.option("--schedule", "-s", required=True, help="Cron expression or ISO datetime")
@click.option("--workspace", "-w", required=True, help="Working directory for execution")
@click.option("--name", "-n", help="Human-readable name")
@click.option("--description", "-d", help="Description of what this does")
@click.option(
    "--allowed-tools",
    help=f"Comma-separated list of allowed tools (default: {','.join(DEFAULT_ALLOWED_TOOLS)})",
)
@click.option("--max-turns", type=int, default=10, help="Maximum turns for Claude (default: 10)")
@click.option("--timeout", type=int, default=30, help="Timeout in minutes (default: 30)")
@click.option("--catch-up-window", type=int, default=6, help="Hours after scheduled time to still run (default: 6)")
@click.option("--disabled", is_flag=True, help="Create in disabled state")
def create(
    schedule_id: str,
    prompt: Optional[str],
    prompt_file: Optional[str],
    schedule: str,
    workspace: str,
    name: Optional[str],
    description: Optional[str],
    allowed_tools: Optional[str],
    max_turns: int,
    timeout: int,
    catch_up_window: int,
    disabled: bool,
):
    """Create a new scheduled task."""
    # Validate schedule_id
    if not validate_schedule_id(schedule_id):
        error_exit(
            "Invalid schedule ID. Use lowercase alphanumeric characters and hyphens only."
        )

    # Must have either prompt or prompt_file
    if not prompt and not prompt_file:
        error_exit("Must specify either --prompt or --prompt-file")

    # Resolve workspace
    workspace_path = Path(workspace).expanduser().resolve()
    if not workspace_path.exists():
        error_exit(f"Workspace does not exist: {workspace_path}")

    # Handle prompt file
    if prompt:
        # Create prompt file from inline prompt
        prompts_dir = workspace_path / "prompts"
        prompts_dir.mkdir(parents=True, exist_ok=True)
        prompt_file_path = prompts_dir / f"{schedule_id}.md"
        prompt_file_path.write_text(prompt)
        prompt_file = f"prompts/{schedule_id}.md"
    else:
        # Verify prompt file exists
        full_prompt_path = workspace_path / prompt_file
        if not full_prompt_path.exists():
            error_exit(f"Prompt file does not exist: {full_prompt_path}")

    # Determine schedule type
    is_valid_cron, cron_error = validate_cron_expression(schedule)
    if is_valid_cron:
        schedule_type = ScheduleType.CRON
    else:
        # Try to parse as datetime
        try:
            datetime.fromisoformat(schedule)
            schedule_type = ScheduleType.ONCE
        except ValueError:
            error_exit(f"Invalid schedule: not a valid cron expression ({cron_error}) or ISO datetime")

    # Parse allowed tools
    tools = DEFAULT_ALLOWED_TOOLS.copy()
    if allowed_tools:
        tools = [t.strip() for t in allowed_tools.split(",")]

    # Create schedule
    try:
        sched = Schedule(
            id=schedule_id,
            name=name,
            description=description,
            schedule_type=schedule_type,
            schedule=schedule,
            workspace_path=str(workspace_path),
            prompt_file=prompt_file,
            allowed_tools=tools,
            max_turns=max_turns,
            timeout_minutes=timeout,
            catch_up_window_hours=catch_up_window,
            enabled=not disabled,
        )

        created = create_schedule(sched)

        # Install into launchd
        install_result = install_schedule(created)

        log_operation(
            service="scheduler",
            operation="create",
            resource_type="schedule",
            resource_id=schedule_id,
            details={"schedule_type": schedule_type.value, "schedule": schedule},
        )

        result = {
            "created": True,
            "schedule": created.to_dict(),
            "launchd": install_result,
        }

        if schedule_type == ScheduleType.CRON:
            result["next_run"] = get_next_run(schedule).isoformat()
            result["description"] = describe_cron(schedule)

        output(result)

    except ValueError as e:
        error_exit(str(e))
    except Exception as e:
        error_exit(f"Failed to create schedule: {e}")


# ============================================================================
# LIST
# ============================================================================


@cli.command("list")
@click.option("--enabled", "filter_enabled", is_flag=True, help="Show only enabled schedules")
@click.option("--disabled", "filter_disabled", is_flag=True, help="Show only disabled schedules")
def list_cmd(filter_enabled: bool, filter_disabled: bool):
    """List all scheduled tasks."""
    schedules = list_schedules(
        enabled_only=filter_enabled,
        disabled_only=filter_disabled,
    )

    # Get launchd status for each
    loaded_jobs = {job["schedule_id"] for job in list_ruffly_jobs()}

    result = []
    for sched in schedules:
        item = {
            "id": sched.id,
            "name": sched.name,
            "schedule_type": sched.schedule_type.value,
            "schedule": sched.schedule,
            "enabled": sched.enabled,
            "launchd_loaded": sched.id in loaded_jobs,
        }

        if sched.schedule_type == ScheduleType.CRON:
            item["next_run"] = get_next_run(sched.schedule).isoformat()
            item["description"] = describe_cron(sched.schedule)
        else:
            item["scheduled_time"] = sched.schedule

        result.append(item)

    output({"schedules": result, "count": len(result)})


# ============================================================================
# GET
# ============================================================================


@cli.command()
@click.argument("schedule_id")
def get(schedule_id: str):
    """Get details of a scheduled task."""
    sched = get_schedule(schedule_id)
    if not sched:
        error_exit(f"Schedule '{schedule_id}' not found")

    result = sched.to_dict()

    # Add runtime info
    result["launchd_status"] = get_job_status(schedule_id)

    if sched.schedule_type == ScheduleType.CRON:
        result["next_run"] = get_next_run(sched.schedule).isoformat()
        result["description"] = describe_cron(sched.schedule)

    # Add latest run info
    from .history import get_latest_run

    latest = get_latest_run(schedule_id)
    if latest:
        result["last_run"] = {
            "time": latest.actual_start_time.isoformat(),
            "status": latest.status.value,
            "duration_seconds": latest.duration_seconds,
        }

    output(result)


# ============================================================================
# UPDATE
# ============================================================================


@cli.command()
@click.argument("schedule_id")
@click.option("--name", "-n", help="Update name")
@click.option("--description", "-d", help="Update description")
@click.option("--schedule", "-s", help="Update schedule (cron or datetime)")
@click.option("--prompt-file", "-f", help="Update prompt file path")
@click.option("--allowed-tools", help="Update allowed tools (comma-separated)")
@click.option("--max-turns", type=int, help="Update max turns")
@click.option("--timeout", type=int, help="Update timeout in minutes")
@click.option("--catch-up-window", type=int, help="Update catch-up window in hours")
def update(
    schedule_id: str,
    name: Optional[str],
    description: Optional[str],
    schedule: Optional[str],
    prompt_file: Optional[str],
    allowed_tools: Optional[str],
    max_turns: Optional[int],
    timeout: Optional[int],
    catch_up_window: Optional[int],
):
    """Update a scheduled task."""
    sched = get_schedule(schedule_id)
    if not sched:
        error_exit(f"Schedule '{schedule_id}' not found")

    updates = {}

    if name is not None:
        updates["name"] = name
    if description is not None:
        updates["description"] = description
    if prompt_file is not None:
        updates["prompt_file"] = prompt_file
    if allowed_tools is not None:
        updates["allowed_tools"] = [t.strip() for t in allowed_tools.split(",")]
    if max_turns is not None:
        updates["max_turns"] = max_turns
    if timeout is not None:
        updates["timeout_minutes"] = timeout
    if catch_up_window is not None:
        updates["catch_up_window_hours"] = catch_up_window

    if schedule is not None:
        is_valid_cron, _ = validate_cron_expression(schedule)
        if is_valid_cron:
            updates["schedule_type"] = ScheduleType.CRON
            updates["schedule"] = schedule
        else:
            try:
                datetime.fromisoformat(schedule)
                updates["schedule_type"] = ScheduleType.ONCE
                updates["schedule"] = schedule
            except ValueError:
                error_exit("Invalid schedule: not a valid cron expression or ISO datetime")

    if not updates:
        error_exit("No updates specified")

    try:
        updated = update_schedule(schedule_id, updates)

        # Reinstall if schedule changed
        if "schedule" in updates or "schedule_type" in updates:
            uninstall_schedule(schedule_id)
            install_result = install_schedule(updated)
        else:
            install_result = {"unchanged": True}

        log_operation(
            service="scheduler",
            operation="update",
            resource_type="schedule",
            resource_id=schedule_id,
            details={"updates": list(updates.keys())},
        )

        output({
            "updated": True,
            "schedule": updated.to_dict(),
            "launchd": install_result,
        })

    except ValueError as e:
        error_exit(str(e))


# ============================================================================
# DELETE
# ============================================================================


@cli.command()
@click.argument("schedule_id")
@dry_run_option
@confirm_option
@force_option
def delete(schedule_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a scheduled task."""
    sched = get_schedule(schedule_id)
    if not sched:
        error_exit(f"Schedule '{schedule_id}' not found")

    items = [{"id": schedule_id, "name": sched.name, "enabled": sched.enabled}]

    blocked = run_safety_checks(
        operation="delete",
        resource_type="schedule",
        tool="ruffly-scheduler",
        affected_items=items,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
    )
    if blocked:
        output(blocked)
        sys.exit(2 if blocked.get("status") else 0)

    # Uninstall from launchd
    uninstall_result = uninstall_schedule(schedule_id)

    # Delete from manifest
    delete_schedule(schedule_id)

    log_operation(
        service="scheduler",
        operation="delete",
        resource_type="schedule",
        resource_id=schedule_id,
    )

    output({
        **format_destructive_result("delete", "schedule", items),
        "launchd": uninstall_result,
    })


# ============================================================================
# RUN
# ============================================================================


@cli.command()
@click.argument("schedule_id")
@click.option("--sync", is_flag=True, help="Wait for completion and show output")
def run(schedule_id: str, sync: bool):
    """Manually trigger a scheduled task now."""
    sched = get_schedule(schedule_id)
    if not sched:
        error_exit(f"Schedule '{schedule_id}' not found")

    output({"status": "starting", "schedule_id": schedule_id})

    result = execute_schedule(schedule_id)
    output(result)


# ============================================================================
# TEST
# ============================================================================


@cli.command()
@click.argument("schedule_id")
def test(schedule_id: str):
    """Validate a schedule configuration with full dry-run."""
    result = test_schedule(schedule_id)
    output(result)

    if not result["valid"]:
        sys.exit(1)


# ============================================================================
# ENABLE / DISABLE
# ============================================================================


@cli.command()
@click.argument("schedule_id")
def enable(schedule_id: str):
    """Enable a scheduled task."""
    sched = get_schedule(schedule_id)
    if not sched:
        error_exit(f"Schedule '{schedule_id}' not found")

    if sched.enabled:
        output({"message": "Schedule is already enabled", "schedule_id": schedule_id})
        return

    enable_schedule(schedule_id)
    enable_job(schedule_id)

    log_operation(
        service="scheduler",
        operation="enable",
        resource_type="schedule",
        resource_id=schedule_id,
    )

    output({
        "enabled": True,
        "schedule_id": schedule_id,
        "launchd_loaded": is_job_loaded(schedule_id),
    })


@cli.command()
@click.argument("schedule_id")
def disable(schedule_id: str):
    """Disable a scheduled task."""
    sched = get_schedule(schedule_id)
    if not sched:
        error_exit(f"Schedule '{schedule_id}' not found")

    if not sched.enabled:
        output({"message": "Schedule is already disabled", "schedule_id": schedule_id})
        return

    manifest_disable(schedule_id)
    disable_job(schedule_id)

    log_operation(
        service="scheduler",
        operation="disable",
        resource_type="schedule",
        resource_id=schedule_id,
    )

    output({
        "disabled": True,
        "schedule_id": schedule_id,
        "launchd_loaded": is_job_loaded(schedule_id),
    })


# ============================================================================
# HISTORY
# ============================================================================


@cli.command()
@click.argument("schedule_id", required=False)
@click.option("--days", "-d", type=int, default=7, help="Days of history to show (default: 7)")
@click.option("--limit", "-l", type=int, default=50, help="Maximum runs to show (default: 50)")
@click.option(
    "--status",
    type=click.Choice(["success", "error", "timeout", "skipped"]),
    help="Filter by status",
)
@click.option("--run-id", help="Get details for specific run")
def history(
    schedule_id: Optional[str],
    days: int,
    limit: int,
    status: Optional[str],
    run_id: Optional[str],
):
    """View execution history."""
    status_enum = RunStatus(status) if status else None

    if run_id and schedule_id:
        from .history import get_run_by_id

        run = get_run_by_id(schedule_id, run_id)
        if run:
            output(run.to_dict())
        else:
            error_exit(f"Run '{run_id}' not found for schedule '{schedule_id}'")
        return

    if schedule_id:
        runs = get_schedule_runs(schedule_id, days=days, limit=limit, status=status_enum)
    else:
        runs = get_all_runs(days=days, limit=limit, status=status_enum)

    result = {
        "runs": [r.to_dict() for r in runs],
        "count": len(runs),
        "days": days,
    }

    if schedule_id:
        result["schedule_id"] = schedule_id
        result["stats"] = get_stats(schedule_id, days=days)
    else:
        result["stats"] = get_stats(days=days)

    output(result)


# ============================================================================
# STATUS
# ============================================================================


@cli.command()
def status():
    """Show overall scheduler health."""
    schedules = list_schedules()
    loaded_jobs = list_ruffly_jobs()
    loaded_ids = {job["schedule_id"] for job in loaded_jobs}

    enabled_count = sum(1 for s in schedules if s.enabled)
    disabled_count = len(schedules) - enabled_count

    # Find next scheduled run
    next_run = None
    next_schedule = None
    for sched in schedules:
        if sched.enabled and sched.schedule_type == ScheduleType.CRON:
            sched_next = get_next_run(sched.schedule)
            if next_run is None or sched_next < next_run:
                next_run = sched_next
                next_schedule = sched.id

    # Get recent stats
    stats = get_stats(days=7)

    # Check launchd health
    launchd_healthy = True
    launchd_issues = []
    for sched in schedules:
        if sched.enabled and sched.id not in loaded_ids:
            launchd_healthy = False
            launchd_issues.append(f"{sched.id} enabled but not loaded")

    result = {
        "total_schedules": len(schedules),
        "enabled": enabled_count,
        "disabled": disabled_count,
        "launchd_jobs_loaded": len(loaded_jobs),
        "launchd_healthy": launchd_healthy,
        "recent_stats_7d": stats,
    }

    if next_run:
        result["next_run"] = {
            "schedule_id": next_schedule,
            "time": next_run.isoformat(),
        }

    if launchd_issues:
        result["launchd_issues"] = launchd_issues

    output(result)


# ============================================================================
# INTERNAL: _execute (called by launchd)
# ============================================================================


@cli.command("_execute", hidden=True)
@click.argument("schedule_id")
def execute(schedule_id: str):
    """Internal: Execute a scheduled prompt. Called by launchd."""
    result = execute_schedule(schedule_id)

    # Write result to stdout for logging
    output(result)

    # Exit with appropriate code
    if result.get("status") == "success":
        sys.exit(0)
    elif result.get("status") == "skipped":
        sys.exit(0)
    else:
        sys.exit(1)


# ============================================================================
# CLEANUP
# ============================================================================


@cli.command()
@click.option("--days", "-d", type=int, default=90, help="Delete runs older than N days (default: 90)")
@dry_run_option
def cleanup(days: int, dry_run: bool):
    """Clean up old run history."""
    if dry_run:
        output({
            "dry_run": True,
            "would_delete_runs_older_than_days": days,
        })
        return

    deleted = cleanup_old_runs(days=days)

    log_operation(
        service="scheduler",
        operation="cleanup",
        resource_type="history",
        resource_id="all",
        details={"days": days, "deleted_count": deleted},
    )

    output({
        "deleted_runs": deleted,
        "older_than_days": days,
    })


if __name__ == "__main__":
    cli()
