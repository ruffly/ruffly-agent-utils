"""Claude Code execution for ruffly-scheduler."""

import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from ruffly_utils.audit import log_operation

from .cron import get_previous_run
from .history import get_latest_run, save_run
from .manifest import disable_schedule, get_schedule
from .models import RunRecord, RunStatus, Schedule, ScheduleType


def execute_workflow_schedule(schedule: Schedule) -> dict[str, Any]:
    """
    Execute a workflow file through ruffly-workflow.

    Returns execution result dict.
    """
    from ruffly_utils.workflows import execute_workflow, parse_workflow

    workflow = parse_workflow(schedule.prompt_path)
    workflow_result = execute_workflow(
        workflow=workflow,
        workspace=Path(schedule.workspace_path),
        inputs=schedule.workflow_inputs,
        max_turns=schedule.max_turns,
    )

    return {
        "workflow_run_id": workflow_result.run_id,
        "workflow_status": workflow_result.status.value,
        "workflow_error": workflow_result.error,
        "success": workflow_result.status.value == "success",
        "exit_code": 0 if workflow_result.status.value == "success" else 1,
        "duration_seconds": workflow_result.duration_seconds,
    }


def check_catch_up_window(
    schedule: Schedule,
    scheduled_time: datetime,
) -> tuple[bool, str, bool]:
    """
    Check if we should run based on catch-up window.

    Returns (should_run, reason, is_catch_up).
    """
    now = datetime.now()
    delta = now - scheduled_time

    # If we're running at or near the scheduled time
    if delta.total_seconds() < 60:
        return True, "on_time", False

    # If we're within the catch-up window
    if delta < timedelta(hours=schedule.catch_up_window_hours):
        hours_late = delta.total_seconds() / 3600
        return True, f"catch_up_{hours_late:.1f}h_late", True

    # Outside catch-up window
    hours_late = delta.total_seconds() / 3600
    return False, f"missed_window_{hours_late:.1f}h_late", True


def get_scheduled_time(schedule: Schedule) -> datetime:
    """
    Determine the scheduled time for this invocation.

    For cron schedules, this is the most recent scheduled time.
    For one-time schedules, this is the configured datetime.
    """
    if schedule.schedule_type == ScheduleType.ONCE:
        return datetime.fromisoformat(schedule.schedule)
    else:
        # For cron, get the previous scheduled run time
        return get_previous_run(schedule.schedule)


def run_claude(
    prompt: str,
    workspace: Path,
    allowed_tools: list[str],
    max_turns: int,
    timeout_minutes: int,
) -> tuple[int, dict]:
    """
    Run Claude Code with the given prompt.

    Returns (exit_code, result_dict).
    """
    cmd = [
        "claude",
        "-p", prompt,
        "--allowedTools", ",".join(allowed_tools),
        "--output-format", "json",
        "--max-turns", str(max_turns),
    ]

    try:
        result = subprocess.run(
            cmd,
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=timeout_minutes * 60,
        )

        output = {}
        if result.stdout:
            try:
                output = json.loads(result.stdout)
            except json.JSONDecodeError:
                output = {"raw_output": result.stdout}

        return result.returncode, {
            "exit_code": result.returncode,
            "output": output,
            "session_id": output.get("session_id"),
            "result": output.get("result", ""),
            "stderr": result.stderr,
        }

    except subprocess.TimeoutExpired:
        return -1, {
            "error": "timeout",
            "timeout_minutes": timeout_minutes,
        }
    except FileNotFoundError:
        return -1, {
            "error": "claude_not_found",
            "message": "Claude Code CLI not found. Install with: npm install -g @anthropic-ai/claude-code",
        }
    except Exception as e:
        return -1, {
            "error": str(e),
        }


def execute_schedule(schedule_id: str) -> dict:
    """
    Execute a scheduled prompt.

    This is the main entry point called by launchd.
    Returns execution result.
    """
    result = {
        "schedule_id": schedule_id,
        "success": False,
        "status": "unknown",
    }

    # Load schedule
    schedule = get_schedule(schedule_id)
    if not schedule:
        result["error"] = f"Schedule '{schedule_id}' not found"
        result["status"] = "not_found"
        return result

    if not schedule.enabled:
        result["error"] = "Schedule is disabled"
        result["status"] = "disabled"
        return result

    # Determine scheduled time
    scheduled_time = get_scheduled_time(schedule)

    # Check catch-up window
    should_run, reason, is_catch_up = check_catch_up_window(schedule, scheduled_time)

    if not should_run:
        # Create a skipped run record
        run = RunRecord.create(schedule, scheduled_time, was_catch_up=is_catch_up)
        run.skip(reason)
        save_run(run)

        result["status"] = "skipped"
        result["reason"] = reason
        result["run_id"] = run.run_id

        log_operation(
            service="scheduler",
            operation="skip",
            resource_type="schedule",
            resource_id=schedule_id,
            details={"reason": reason, "run_id": run.run_id},
        )

        return result

    # Create run record
    run = RunRecord.create(schedule, scheduled_time, was_catch_up=is_catch_up)
    save_run(run)  # Save as "running"

    result["run_id"] = run.run_id
    result["was_catch_up"] = is_catch_up

    # Branch: workflow vs prompt execution
    if schedule.is_workflow:
        # Execute as workflow
        try:
            workflow_result = execute_workflow_schedule(schedule)

            exit_code = workflow_result["exit_code"]
            error_msg = workflow_result.get("workflow_error")

            run.complete(
                exit_code=exit_code,
                output=f"Workflow completed: {workflow_result['workflow_run_id']}",
                error_message=error_msg,
            )
            save_run(run)

            result["success"] = workflow_result["success"]
            result["status"] = "success" if workflow_result["success"] else "error"
            result["exit_code"] = exit_code
            result["duration_seconds"] = run.duration_seconds
            result["workflow_run_id"] = workflow_result["workflow_run_id"]
            result["workflow_status"] = workflow_result["workflow_status"]

            if error_msg:
                result["error"] = error_msg

        except Exception as e:
            run.complete(exit_code=-1, error_message=str(e))
            save_run(run)
            result["error"] = f"Workflow execution failed: {e}"
            result["status"] = "error"
            return result

    else:
        # Execute as prompt (existing logic)
        # Read prompt
        try:
            prompt = schedule.get_prompt()
        except Exception as e:
            run.complete(exit_code=-1, error_message=f"Failed to read prompt: {e}")
            save_run(run)
            result["error"] = f"Failed to read prompt file: {e}"
            result["status"] = "error"
            return result

        # Execute Claude
        exit_code, claude_result = run_claude(
            prompt=prompt,
            workspace=Path(schedule.workspace_path),
            allowed_tools=schedule.allowed_tools,
            max_turns=schedule.max_turns,
            timeout_minutes=schedule.timeout_minutes,
        )

        # Handle timeout
        if claude_result.get("error") == "timeout":
            run.timeout()
            save_run(run)
            result["status"] = "timeout"
            result["duration_seconds"] = run.duration_seconds

            log_operation(
                service="scheduler",
                operation="timeout",
                resource_type="schedule",
                resource_id=schedule_id,
                details={"run_id": run.run_id, "timeout_minutes": schedule.timeout_minutes},
            )

            return result

        # Complete run record
        output_text = ""
        if isinstance(claude_result.get("output"), dict):
            output_text = claude_result["output"].get("result", "")
        elif isinstance(claude_result.get("output"), str):
            output_text = claude_result["output"]

        error_msg = None
        if exit_code != 0:
            error_msg = claude_result.get("error") or claude_result.get("stderr", "")[:500]

        run.complete(
            exit_code=exit_code,
            output=output_text,
            session_id=claude_result.get("session_id"),
            error_message=error_msg,
        )
        save_run(run)

        # Set prompt-specific results
        result["success"] = exit_code == 0
        result["status"] = "success" if exit_code == 0 else "error"
        result["exit_code"] = exit_code
        result["duration_seconds"] = run.duration_seconds
        result["session_id"] = run.session_id

        if error_msg:
            result["error"] = error_msg

    # Log execution
    log_operation(
        service="scheduler",
        operation="execute",
        resource_type="schedule",
        resource_id=schedule_id,
        details={
            "run_id": run.run_id,
            "status": run.status.value,
            "exit_code": result.get("exit_code"),
            "duration_seconds": run.duration_seconds,
            "was_catch_up": is_catch_up,
            "is_workflow": schedule.is_workflow,
            "workflow_run_id": result.get("workflow_run_id"),
        },
    )

    # Handle one-time schedules
    if schedule.schedule_type == ScheduleType.ONCE:
        disable_schedule(schedule_id)

        log_operation(
            service="scheduler",
            operation="disable",
            resource_type="schedule",
            resource_id=schedule_id,
            details={"reason": "one-time schedule completed"},
        )

    return result


def test_schedule(schedule_id: str) -> dict:
    """
    Test a schedule configuration without full execution.

    This performs a full dry-run including Claude invocation with a simple prompt.
    """
    result = {
        "schedule_id": schedule_id,
        "valid": True,
        "checks": [],
        "warnings": [],
        "errors": [],
    }

    # Load schedule
    schedule = get_schedule(schedule_id)
    if not schedule:
        result["valid"] = False
        result["errors"].append(f"Schedule '{schedule_id}' not found")
        return result

    result["checks"].append("Schedule found in manifest")

    # Check workspace exists
    workspace = Path(schedule.workspace_path)
    if workspace.exists():
        result["checks"].append(f"Workspace exists: {workspace}")
    else:
        result["valid"] = False
        result["errors"].append(f"Workspace does not exist: {workspace}")

    # Check prompt file exists
    prompt_path = schedule.prompt_path
    if prompt_path.exists():
        result["checks"].append(f"Prompt file exists: {prompt_path}")

        # Read prompt and check for issues
        try:
            prompt = schedule.get_prompt()
            result["prompt_length"] = len(prompt)

            # Check for potentially dangerous patterns
            dangerous_patterns = [
                ("rm -rf", "Contains 'rm -rf'"),
                ("drop database", "Contains 'drop database'"),
                ("sudo", "Contains 'sudo'"),
            ]
            for pattern, warning in dangerous_patterns:
                if pattern.lower() in prompt.lower():
                    result["warnings"].append(warning)

        except Exception as e:
            result["valid"] = False
            result["errors"].append(f"Failed to read prompt: {e}")
    else:
        result["valid"] = False
        result["errors"].append(f"Prompt file does not exist: {prompt_path}")

    # Validate cron expression or datetime
    if schedule.schedule_type == ScheduleType.CRON:
        from .cron import get_next_run, validate_cron_expression

        valid, error = validate_cron_expression(schedule.schedule)
        if valid:
            result["checks"].append(f"Valid cron expression: {schedule.schedule}")
            next_run = get_next_run(schedule.schedule)
            result["next_run"] = next_run.isoformat()
        else:
            result["valid"] = False
            result["errors"].append(f"Invalid cron expression: {error}")
    else:
        try:
            dt = datetime.fromisoformat(schedule.schedule)
            result["checks"].append(f"Valid datetime: {schedule.schedule}")
            if dt < datetime.now():
                result["warnings"].append("Scheduled time is in the past")
            result["scheduled_time"] = dt.isoformat()
        except ValueError as e:
            result["valid"] = False
            result["errors"].append(f"Invalid datetime: {e}")

    # Test Claude invocation with a simple prompt
    if result["valid"] and workspace.exists():
        result["checks"].append("Testing Claude Code invocation...")

        exit_code, claude_result = run_claude(
            prompt="Reply with exactly: TEST_OK",
            workspace=workspace,
            allowed_tools=["Read"],  # Minimal tools for test
            max_turns=1,
            timeout_minutes=1,
        )

        if exit_code == 0:
            result["checks"].append("Claude Code invocation successful")
            result["claude_available"] = True
        else:
            error = claude_result.get("error", "Unknown error")
            if error == "claude_not_found":
                result["valid"] = False
                result["errors"].append("Claude Code CLI not found")
            else:
                result["warnings"].append(f"Claude invocation returned non-zero: {error}")
            result["claude_available"] = False

    return result
