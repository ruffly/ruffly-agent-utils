#!/usr/bin/env python3
"""ruffly-workflow: Declarative workflow orchestration for Claude Code."""

import json
import sys
from pathlib import Path
from typing import Any, Optional

import click

from ruffly_utils.update_check import add_update_check_to_cli

from .context import get_run_dir
from .executor import execute_workflow, load_run, ExecutionError
from .history import get_run, get_run_stats, list_workflow_runs, cleanup_old_runs
from .models import RunStatus, WorkflowError, WorkflowNotFoundError, WorkflowParseError, WorkflowValidationError
from .parser import parse_workflow
from .resolver import find_workflow, get_workflow_source, list_workflows
from .validator import get_execution_order, validate_workflow


def output(data) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


@click.group()
def cli():
    """Declarative workflow orchestration for Claude Code.

    Chain skills, CLIs, and prompts into multi-step automations.
    """
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


# ============================================================================
# VALIDATE
# ============================================================================


@cli.command()
@click.argument("workflow_path")
@click.option("--workspace", "-w", type=click.Path(exists=True), help="Workspace directory")
def validate(workflow_path: str, workspace: Optional[str]):
    """Validate a workflow definition.

    WORKFLOW_PATH can be:
    - A file path (e.g., .claude/workflows/my-workflow.yaml)
    - A workflow name (e.g., my-workflow)

    Examples:
        ruffly-workflow validate weekly-sync
        ruffly-workflow validate .claude/workflows/weekly-sync.yaml
    """
    workspace_path = Path(workspace) if workspace else None

    try:
        # Find and parse the workflow
        try:
            path = find_workflow(workflow_path, workspace_path)
        except WorkflowNotFoundError:
            # If not found by name, try as direct path
            path = Path(workflow_path)
            if not path.exists():
                error_exit(f"Workflow not found: {workflow_path}")

        workflow = parse_workflow(path)

        # Validate
        errors = validate_workflow(workflow)

        # Separate errors and warnings
        actual_errors = [e for e in errors if e.severity == "error"]
        warnings = [e for e in errors if e.severity == "warning"]

        if actual_errors:
            output({
                "valid": False,
                "path": str(path),
                "workflow": workflow.name,
                "errors": [e.to_dict() for e in actual_errors],
                "warnings": [e.to_dict() for e in warnings],
            })
            sys.exit(1)
        else:
            execution_order = get_execution_order(workflow)
            output({
                "valid": True,
                "path": str(path),
                "workflow": workflow.name,
                "steps": len(workflow.steps),
                "execution_order": execution_order,
                "warnings": [e.to_dict() for e in warnings],
            })

    except WorkflowParseError as e:
        output({
            "valid": False,
            "path": workflow_path,
            "errors": [{"field": "yaml", "message": str(e)}],
            "warnings": [],
        })
        sys.exit(1)

    except WorkflowError as e:
        error_exit(str(e))


# ============================================================================
# LIST
# ============================================================================


@cli.command("list")
@click.option("--workspace", "-w", type=click.Path(exists=True), help="Workspace directory")
@click.option("--json-output", "-j", "json_out", is_flag=True, help="Output as JSON array")
def list_cmd(workspace: Optional[str], json_out: bool):
    """List available workflows.

    Lists workflows from:
    - .claude/workflows/ (local, higher priority)
    - ~/.ruffly/workflows/ (global)

    Examples:
        ruffly-workflow list
        ruffly-workflow list --workspace ~/myproject
    """
    workspace_path = Path(workspace) if workspace else None

    try:
        workflows = list_workflows(workspace_path)

        # Enrich with parsed info
        enriched = []
        for wf_info in workflows:
            try:
                workflow = parse_workflow(wf_info["path"])
                trigger_type = None
                if workflow.trigger:
                    trigger_type = workflow.trigger.trigger_type

                enriched.append({
                    "name": wf_info["name"],
                    "path": wf_info["path"],
                    "source": wf_info["source"],
                    "description": workflow.description,
                    "steps": len(workflow.steps),
                    "trigger": trigger_type,
                })
            except Exception:
                # If we can't parse, still include basic info
                enriched.append({
                    "name": wf_info["name"],
                    "path": wf_info["path"],
                    "source": wf_info["source"],
                    "description": None,
                    "steps": None,
                    "trigger": None,
                    "error": "Failed to parse",
                })

        output({"workflows": enriched})

    except WorkflowError as e:
        error_exit(str(e))


# ============================================================================
# GET
# ============================================================================


@cli.command()
@click.argument("workflow_name")
@click.option("--workspace", "-w", type=click.Path(exists=True), help="Workspace directory")
def get(workflow_name: str, workspace: Optional[str]):
    """Get details of a workflow.

    WORKFLOW_NAME can be:
    - A workflow name (e.g., weekly-sync)
    - A file path (e.g., .claude/workflows/weekly-sync.yaml)

    Examples:
        ruffly-workflow get weekly-sync
        ruffly-workflow get .claude/workflows/weekly-sync.yaml
    """
    workspace_path = Path(workspace) if workspace else None

    try:
        # Find and parse the workflow
        path = find_workflow(workflow_name, workspace_path)
        workflow = parse_workflow(path)

        # Get execution order
        execution_order = get_execution_order(workflow)

        # Get source
        source = get_workflow_source(path, workspace_path)

        # Build response
        result = {
            "name": workflow.name,
            "description": workflow.description,
            "path": str(path),
            "source": source,
        }

        # Trigger info
        if workflow.trigger:
            result["trigger"] = workflow.trigger.to_dict()
        else:
            result["trigger"] = None

        # Inputs
        if workflow.inputs:
            result["inputs"] = [i.to_dict() for i in workflow.inputs]
        else:
            result["inputs"] = []

        # Steps (summarized)
        result["steps"] = []
        for step in workflow.steps:
            step_info = {
                "id": step.id,
                "skill": step.skill,
                "depends_on": step.depends_on,
            }
            if step.outputs:
                step_info["outputs"] = {k: v.value for k, v in step.outputs.items()}
            if step.timeout != 300:
                step_info["timeout"] = step.timeout
            result["steps"].append(step_info)

        result["execution_order"] = execution_order

        # Error handler
        if workflow.on_error:
            result["on_error"] = workflow.on_error.to_dict()

        output(result)

    except WorkflowNotFoundError as e:
        error_exit(str(e))

    except WorkflowParseError as e:
        error_exit(f"Failed to parse workflow: {e}")

    except WorkflowError as e:
        error_exit(str(e))


# ============================================================================
# SHOW (alias for get)
# ============================================================================


@cli.command()
@click.argument("workflow_name")
@click.option("--workspace", "-w", type=click.Path(exists=True), help="Workspace directory")
@click.pass_context
def show(ctx, workflow_name: str, workspace: Optional[str]):
    """Show workflow details (alias for 'get')."""
    ctx.invoke(get, workflow_name=workflow_name, workspace=workspace)


# ============================================================================
# RUN
# ============================================================================


def parse_input(value: str) -> tuple[str, Any]:
    """Parse a key=value input string."""
    if "=" not in value:
        raise click.BadParameter(f"Invalid input format: {value}. Use key=value")
    key, val = value.split("=", 1)
    return key, val


@cli.command()
@click.argument("workflow_name")
@click.option("--workspace", "-w", type=click.Path(exists=True), default=".", help="Workspace directory")
@click.option("--input", "-i", "inputs", multiple=True, help="Input parameter (key=value)")
@click.option("--dry-run", is_flag=True, help="Preview execution without running")
@click.option("--step", "single_step", help="Run only a single step")
@click.option("--max-turns", type=int, default=10, help="Maximum Claude turns per step")
@click.option("--trigger-data", "trigger_data_json", help="Webhook trigger event data (JSON)")
def run(
    workflow_name: str,
    workspace: str,
    inputs: tuple[str, ...],
    dry_run: bool,
    single_step: Optional[str],
    max_turns: int,
    trigger_data_json: Optional[str],
):
    """Run a workflow.

    WORKFLOW_NAME is the name of the workflow to run.

    Examples:
        ruffly-workflow run weekly-sync
        ruffly-workflow run weekly-sync --dry-run
        ruffly-workflow run weekly-sync --input week_offset=1
        ruffly-workflow run weekly-sync --step export_deals
        ruffly-workflow run webhook-handler --trigger-data '{"event": "payment.success"}'
    """
    workspace_path = Path(workspace).resolve()

    try:
        # Find and parse the workflow
        path = find_workflow(workflow_name, workspace_path)
        workflow = parse_workflow(path)

        # Parse inputs
        input_dict: dict[str, Any] = {}
        for inp in inputs:
            key, val = parse_input(inp)
            input_dict[key] = val

        # Validate workflow first
        errors = validate_workflow(workflow)
        actual_errors = [e for e in errors if e.severity == "error"]
        if actual_errors:
            output({
                "error": "Workflow validation failed",
                "errors": [e.to_dict() for e in actual_errors],
            })
            sys.exit(1)

        # Parse trigger data if provided
        trigger_data = None
        if trigger_data_json:
            try:
                trigger_data = json.loads(trigger_data_json)
            except json.JSONDecodeError as e:
                error_exit(f"Invalid trigger data JSON: {e}")

        # Execute workflow
        run_result = execute_workflow(
            workflow=workflow,
            workspace=workspace_path,
            inputs=input_dict,
            dry_run=dry_run,
            single_step=single_step,
            max_turns=max_turns,
            trigger_data=trigger_data,
        )

        # Format output
        if dry_run:
            output({
                "workflow": workflow.name,
                "dry_run": True,
                "execution_order": get_execution_order(workflow),
                "steps": [
                    {
                        "id": step.id,
                        "skill": step.skill,
                        "prompt_preview": run_result.step_runs.get(step.id, {}).outputs.get("_prompt_preview", step.prompt[:100] + "...") if hasattr(run_result.step_runs.get(step.id), 'outputs') else step.prompt[:100] + "...",
                        "outputs": {k: v.value for k, v in step.outputs.items()} if step.outputs else {},
                    }
                    for step in workflow.steps
                ],
            })
        else:
            output({
                "workflow": run_result.workflow_name,
                "run_id": run_result.run_id,
                "status": run_result.status.value,
                "duration_seconds": run_result.duration_seconds,
                "steps": [
                    {
                        "id": step_id,
                        "status": step_run.status.value,
                        "duration": step_run.duration_seconds,
                        "error": step_run.error,
                    }
                    for step_id, step_run in run_result.step_runs.items()
                ],
                "outputs": run_result.get_all_outputs(),
                "error": run_result.error,
            })

            if run_result.status == RunStatus.FAILED:
                sys.exit(1)

    except WorkflowNotFoundError as e:
        error_exit(str(e))

    except WorkflowParseError as e:
        error_exit(f"Failed to parse workflow: {e}")

    except ExecutionError as e:
        error_exit(str(e))

    except WorkflowError as e:
        error_exit(str(e))


# ============================================================================
# RESUME
# ============================================================================


@cli.command()
@click.argument("workflow_name")
@click.option("--run-id", "-r", required=True, help="Run ID to resume")
@click.option("--workspace", "-w", type=click.Path(exists=True), default=".", help="Workspace directory")
@click.option("--max-turns", type=int, default=10, help="Maximum Claude turns per step")
def resume(
    workflow_name: str,
    run_id: str,
    workspace: str,
    max_turns: int,
):
    """Resume a failed workflow run.

    Examples:
        ruffly-workflow resume weekly-sync --run-id 2025-01-20T08-00-00
    """
    workspace_path = Path(workspace).resolve()

    try:
        # Find the previous run
        previous_run = get_run(workflow_name, run_id)
        if not previous_run:
            error_exit(f"Run '{run_id}' not found for workflow '{workflow_name}'")

        # Load the workflow
        path = find_workflow(workflow_name, workspace_path)
        workflow = parse_workflow(path)

        # Get completed and failed steps
        completed_steps = previous_run.get_completed_steps()
        failed_step = previous_run.get_failed_step()

        # Resume execution
        run_result = execute_workflow(
            workflow=workflow,
            workspace=workspace_path,
            inputs=previous_run.inputs,
            resume_from=previous_run,
            max_turns=max_turns,
        )

        output({
            "workflow": run_result.workflow_name,
            "run_id": run_result.run_id,
            "resumed_from": failed_step or "unknown",
            "skipped_steps": completed_steps,
            "status": run_result.status.value,
            "duration_seconds": run_result.duration_seconds,
            "steps": [
                {
                    "id": step_id,
                    "status": step_run.status.value,
                    "duration": step_run.duration_seconds,
                }
                for step_id, step_run in run_result.step_runs.items()
                if step_id not in completed_steps
            ],
            "error": run_result.error,
        })

        if run_result.status == RunStatus.FAILED:
            sys.exit(1)

    except WorkflowNotFoundError as e:
        error_exit(str(e))

    except WorkflowParseError as e:
        error_exit(f"Failed to parse workflow: {e}")

    except ExecutionError as e:
        error_exit(str(e))

    except WorkflowError as e:
        error_exit(str(e))


# ============================================================================
# HISTORY
# ============================================================================


@cli.command()
@click.argument("workflow_name", required=False)
@click.option("--days", type=int, default=7, help="Show runs from last N days")
@click.option("--status", type=click.Choice(["success", "failed", "running"]), help="Filter by status")
def history(
    workflow_name: Optional[str],
    days: int,
    status: Optional[str],
):
    """View workflow run history.

    Examples:
        ruffly-workflow history
        ruffly-workflow history weekly-sync
        ruffly-workflow history --days 30
        ruffly-workflow history --status failed
    """
    try:
        runs = list_workflow_runs(workflow_name, days)

        # Filter by status if specified
        if status:
            runs = [r for r in runs if r.status.value == status]

        output({
            "runs": [
                {
                    "workflow": r.workflow_name,
                    "run_id": r.run_id,
                    "status": r.status.value,
                    "started_at": r.started_at.isoformat() if r.started_at else None,
                    "duration_seconds": r.duration_seconds,
                    "error": r.error,
                }
                for r in runs
            ],
            "total": len(runs),
            "days": days,
        })

    except Exception as e:
        error_exit(str(e))


# ============================================================================
# STATUS
# ============================================================================


@cli.command()
@click.argument("workflow_name", required=False)
@click.option("--days", type=int, default=7, help="Include runs from last N days")
def status(workflow_name: Optional[str], days: int):
    """Get workflow run statistics.

    Examples:
        ruffly-workflow status
        ruffly-workflow status weekly-sync
    """
    try:
        stats = get_run_stats(workflow_name, days)
        output(stats)

    except Exception as e:
        error_exit(str(e))


# ============================================================================
# CLEANUP
# ============================================================================


@cli.command()
@click.option("--days", type=int, default=30, help="Delete runs older than N days")
@click.option("--confirm", is_flag=True, help="Actually delete (default is dry-run)")
def cleanup(days: int, confirm: bool):
    """Clean up old workflow runs.

    Examples:
        ruffly-workflow cleanup --days 30
        ruffly-workflow cleanup --days 30 --confirm
    """
    try:
        result = cleanup_old_runs(days, confirm)
        output(result)

    except Exception as e:
        error_exit(str(e))


if __name__ == "__main__":
    cli()
