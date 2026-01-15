"""Workflow execution engine.

Runs workflows step-by-step using Claude Code subprocesses.
"""

import json
import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from .context import (
    WorkflowContext,
    ensure_run_dir,
    extract_outputs_from_response,
    validate_step_outputs,
)
from .models import (
    RunStatus,
    Step,
    StepRun,
    Workflow,
    WorkflowRun,
)
from .validator import get_execution_order


class ExecutionError(Exception):
    """Error during workflow execution."""

    def __init__(self, message: str, step_id: Optional[str] = None):
        self.step_id = step_id
        super().__init__(message)


def generate_run_id() -> str:
    """Generate a run ID based on current timestamp."""
    return datetime.now().strftime("%Y-%m-%dT%H-%M-%S")


def execute_workflow(
    workflow: Workflow,
    workspace: Path,
    inputs: dict[str, Any] | None = None,
    dry_run: bool = False,
    single_step: str | None = None,
    resume_from: WorkflowRun | None = None,
    max_turns: int = 10,
    trigger_data: dict[str, Any] | None = None,
) -> WorkflowRun:
    """
    Execute a workflow.

    Args:
        workflow: The workflow to execute
        workspace: Working directory for execution
        inputs: Input parameters for the workflow
        dry_run: If True, show what would be executed without running
        single_step: If set, only execute this step (with mocked inputs)
        resume_from: Previous run to resume from
        max_turns: Maximum Claude turns per step
        trigger_data: Event data from webhook trigger (for {trigger.*} interpolation)

    Returns:
        WorkflowRun with execution results
    """
    inputs = inputs or {}

    # Generate or reuse run ID
    if resume_from:
        run_id = resume_from.run_id
        run = resume_from
    else:
        run_id = generate_run_id()
        run = WorkflowRun(
            workflow_name=workflow.name,
            run_id=run_id,
            workflow_path=workflow.path or "",
            workspace=str(workspace),
            inputs=inputs,
        )

    # Set up run directory
    run_dir = ensure_run_dir(workflow.name, run_id)
    output_dir = run_dir

    # Create execution context
    context = WorkflowContext(
        workflow=workflow,
        run=run,
        workspace=workspace,
        output_dir=output_dir,
        trigger_data=trigger_data,
    )

    # Get execution order
    execution_order = get_execution_order(workflow)

    # Filter to single step if requested
    if single_step:
        if single_step not in execution_order:
            raise ExecutionError(f"Step '{single_step}' not found in workflow")
        execution_order = [single_step]

    # Skip completed steps if resuming
    if resume_from:
        completed = set(resume_from.get_completed_steps())
        execution_order = [s for s in execution_order if s not in completed]

    # Dry run - just show what would be executed
    if dry_run:
        return _dry_run(workflow, context, execution_order, run)

    # Start execution
    run.start()
    save_run(run, run_dir)

    try:
        for step_id in execution_order:
            step = workflow.get_step(step_id)
            if not step:
                raise ExecutionError(f"Step '{step_id}' not found", step_id)

            run.current_step = step_id
            save_run(run, run_dir)

            step_run = execute_step(step, context, max_turns)
            run.step_runs[step_id] = step_run

            save_run(run, run_dir)

            if step_run.status == RunStatus.FAILED:
                run.fail(f"Step '{step_id}' failed: {step_run.error}")
                save_run(run, run_dir)

                # Run error handler if defined
                if workflow.on_error:
                    _run_error_handler(workflow, context, step_id, step_run.error or "Unknown error")

                return run

            # Store outputs for next steps
            if step_run.outputs:
                context.set_step_outputs(step_id, step_run.outputs)

        # All steps completed
        run.current_step = None
        run.complete()
        save_run(run, run_dir)

    except Exception as e:
        run.fail(str(e))
        save_run(run, run_dir)
        raise

    return run


def execute_step(
    step: Step,
    context: WorkflowContext,
    max_turns: int = 10,
) -> StepRun:
    """
    Execute a single workflow step.

    Args:
        step: The step to execute
        context: Workflow execution context
        max_turns: Maximum Claude turns

    Returns:
        StepRun with execution results
    """
    step_run = StepRun(step_id=step.id)
    step_run.start()

    # Get output directory for this step
    step_output_dir = context.get_step_output_dir(step.id)
    log_file = context.get_step_log_file(step.id)
    step_run.log_file = str(log_file)

    # Prepare the prompt
    prompt = context.prepare_step_prompt(step)

    # Build Claude command input
    claude_input = f"/skill {step.skill}\n\n{prompt}"

    # Set up environment
    env = {
        **os.environ,
        "WORKFLOW_OUTPUT_DIR": str(step_output_dir),
        "WORKFLOW_RUN_ID": context.run.run_id,
        "WORKFLOW_STEP_ID": step.id,
    }

    try:
        # Run Claude
        result = subprocess.run(
            ["claude", "--print", "--dangerously-skip-permissions", "--max-turns", str(max_turns)],
            input=claude_input,
            capture_output=True,
            text=True,
            cwd=str(context.workspace),
            env=env,
            timeout=step.timeout,
        )

        # Save output to log file
        with open(log_file, "w") as f:
            f.write(f"=== STDOUT ===\n{result.stdout}\n\n")
            f.write(f"=== STDERR ===\n{result.stderr}\n\n")
            f.write(f"=== EXIT CODE ===\n{result.returncode}\n")

        # Check for failure
        if result.returncode != 0:
            step_run.fail(f"Claude exited with code {result.returncode}: {result.stderr[:500]}")
            return step_run

        # Extract outputs
        outputs = extract_outputs_from_response(result.stdout, step, step_output_dir)

        # Validate outputs (warn but don't fail if missing)
        missing = validate_step_outputs(step, outputs, step_output_dir)
        if missing:
            # Log warning but continue
            with open(log_file, "a") as f:
                f.write(f"\n=== MISSING OUTPUTS ===\n{missing}\n")

        step_run.complete(outputs)

    except subprocess.TimeoutExpired:
        step_run.fail(f"Step timed out after {step.timeout} seconds")

    except FileNotFoundError:
        step_run.fail("Claude CLI not found. Is 'claude' in your PATH?")

    except Exception as e:
        step_run.fail(str(e))

    return step_run


def _dry_run(
    workflow: Workflow,
    context: WorkflowContext,
    execution_order: list[str],
    run: WorkflowRun,
) -> WorkflowRun:
    """Generate dry run output."""
    # Mark as a dry run by setting a special status
    run.status = RunStatus.SUCCESS  # Pretend success for dry run

    for step_id in execution_order:
        step = workflow.get_step(step_id)
        if step:
            step_run = StepRun(step_id=step_id)
            step_run.status = RunStatus.PENDING
            # Store the interpolated prompt for display
            step_run.outputs = {
                "_dry_run": True,
                "_prompt_preview": context.interpolate_prompt(step)[:200] + "...",
            }
            run.step_runs[step_id] = step_run

    return run


def _run_error_handler(
    workflow: Workflow,
    context: WorkflowContext,
    failed_step: str,
    error: str,
) -> None:
    """Run the workflow's error handler."""
    if not workflow.on_error:
        return

    # Interpolate error handler prompt
    prompt = workflow.on_error.prompt
    prompt = prompt.replace("{failed_step}", failed_step)
    prompt = prompt.replace("{error}", error)

    try:
        subprocess.run(
            ["claude", "--print", "--dangerously-skip-permissions", "--max-turns", "5"],
            input=f"/skill {workflow.on_error.skill}\n\n{prompt}",
            capture_output=True,
            text=True,
            cwd=str(context.workspace),
            timeout=60,
        )
    except Exception:
        pass  # Error handler failure is not fatal


def save_run(run: WorkflowRun, run_dir: Path) -> None:
    """Save workflow run state to disk."""
    run_file = run_dir / "run.json"
    with open(run_file, "w") as f:
        json.dump(run.to_dict(), f, indent=2, default=str)


def load_run(run_dir: Path) -> Optional[WorkflowRun]:
    """Load workflow run state from disk."""
    run_file = run_dir / "run.json"
    if not run_file.exists():
        return None

    with open(run_file) as f:
        data = json.load(f)

    return WorkflowRun.from_dict(data)
