"""Context management for workflow execution.

Handles variable interpolation, output storage, and run context.
"""

import json
import os
import re
from pathlib import Path
from typing import Any, Optional

from .models import OutputType, Step, Workflow, WorkflowRun


def get_trigger_data() -> dict[str, Any]:
    """
    Get trigger data from environment variable.

    When workflows are triggered by webhooks, the event payload is passed
    via the WORKFLOW_TRIGGER_DATA environment variable as JSON.
    """
    trigger_json = os.environ.get("WORKFLOW_TRIGGER_DATA")
    if trigger_json:
        try:
            return json.loads(trigger_json)
        except json.JSONDecodeError:
            pass
    return {}


def extract_from_path(data: dict, path: str) -> Any:
    """
    Extract value from nested dict using dot notation.

    Example: extract_from_path({"a": {"b": 1}}, "a.b") -> 1
    """
    parts = path.split(".")
    current = data
    for part in parts:
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


# Instruction appended to step prompts for output extraction
OUTPUT_INSTRUCTION = """

---
If this step produces output values (not files), write them at the end in this exact format:
<workflow-outputs>
{"key": "value"}
</workflow-outputs>
"""


class WorkflowContext:
    """Manages context for a workflow execution."""

    def __init__(
        self,
        workflow: Workflow,
        run: WorkflowRun,
        workspace: Path,
        output_dir: Path,
        trigger_data: Optional[dict[str, Any]] = None,
    ):
        self.workflow = workflow
        self.run = run
        self.workspace = workspace
        self.output_dir = output_dir

        # Trigger data from webhook events (loaded from env if not provided)
        self.trigger_data = trigger_data if trigger_data is not None else get_trigger_data()

        # Cached outputs from completed steps
        self._step_outputs: dict[str, dict[str, Any]] = {}

        # Load any existing outputs from the run
        for step_id, step_run in run.step_runs.items():
            if step_run.outputs:
                self._step_outputs[step_id] = step_run.outputs

    def get_step_output_dir(self, step_id: str) -> Path:
        """Get the output directory for a specific step."""
        step_dir = self.output_dir / "outputs" / step_id
        step_dir.mkdir(parents=True, exist_ok=True)
        return step_dir

    def get_step_log_file(self, step_id: str) -> Path:
        """Get the log file path for a specific step."""
        log_dir = self.output_dir / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        return log_dir / f"{step_id}.log"

    def set_step_outputs(self, step_id: str, outputs: dict[str, Any]) -> None:
        """Store outputs from a completed step."""
        self._step_outputs[step_id] = outputs

    def get_step_outputs(self, step_id: str) -> dict[str, Any]:
        """Get outputs from a step."""
        return self._step_outputs.get(step_id, {})

    def get_all_outputs(self) -> dict[str, dict[str, Any]]:
        """Get all step outputs."""
        return self._step_outputs.copy()

    def interpolate_prompt(self, step: Step) -> str:
        """
        Interpolate variables in a step's prompt.

        Supports:
        - {input.name} - workflow input parameters
        - {step_id.output_name} - outputs from previous steps
        - {trigger.field.path} - webhook trigger event data
        - $WORKFLOW_OUTPUT_DIR - replaced with actual path
        """
        prompt = step.prompt

        # Replace $WORKFLOW_OUTPUT_DIR with actual path
        step_output_dir = self.get_step_output_dir(step.id)
        prompt = prompt.replace("$WORKFLOW_OUTPUT_DIR", str(step_output_dir))

        # Replace input references: {input.name}
        for input_def in self.workflow.inputs:
            pattern = f"{{input.{input_def.name}}}"
            value = self.run.inputs.get(input_def.name, input_def.default or "")
            prompt = prompt.replace(pattern, str(value))

        # Replace trigger references: {trigger.field.path}
        if self.trigger_data:
            trigger_pattern = re.compile(r"\{trigger\.([a-zA-Z_][a-zA-Z0-9_]*(?:\.[a-zA-Z_][a-zA-Z0-9_]*)*)\}")
            for match in trigger_pattern.finditer(prompt):
                path = match.group(1)
                full_ref = match.group(0)
                value = extract_from_path(self.trigger_data, path)
                if value is not None:
                    prompt = prompt.replace(full_ref, str(value))

        # Replace step output references: {step_id.output_name}
        # Must check that ref_step is not a reserved word like "input" or "trigger"
        output_ref_pattern = re.compile(r"\{(\w+)\.(\w+)\}")
        for match in output_ref_pattern.finditer(prompt):
            ref_step, ref_output = match.groups()

            # Skip reserved namespaces
            if ref_step in ("input", "trigger"):
                continue

            full_ref = f"{{{ref_step}.{ref_output}}}"

            step_outputs = self._step_outputs.get(ref_step, {})
            if ref_output in step_outputs:
                value = step_outputs[ref_output]
                prompt = prompt.replace(full_ref, str(value))

        return prompt

    def prepare_step_prompt(self, step: Step) -> str:
        """
        Prepare the full prompt for a step execution.

        Includes interpolated prompt plus output instruction if step has outputs.
        """
        prompt = self.interpolate_prompt(step)

        # Add output instruction if step declares non-file outputs
        has_value_outputs = any(
            ot != OutputType.FILE for ot in step.outputs.values()
        )
        if has_value_outputs:
            prompt += OUTPUT_INSTRUCTION

        return prompt


def extract_outputs_from_response(
    response: str,
    step: Step,
    output_dir: Path,
) -> dict[str, Any]:
    """
    Extract outputs from Claude's response.

    - File outputs: Check if file exists in output_dir
    - Value outputs: Parse <workflow-outputs> block from response
    """
    outputs: dict[str, Any] = {}

    # Extract value outputs from <workflow-outputs> block
    match = re.search(
        r"<workflow-outputs>\s*\n?(.*?)\n?\s*</workflow-outputs>",
        response,
        re.DOTALL,
    )
    if match:
        try:
            value_outputs = json.loads(match.group(1).strip())
            if isinstance(value_outputs, dict):
                outputs.update(value_outputs)
        except json.JSONDecodeError:
            pass  # Ignore malformed output block

    # Check for file outputs
    for output_name, output_type in step.outputs.items():
        if output_type == OutputType.FILE:
            file_path = output_dir / output_name
            if file_path.exists():
                outputs[output_name] = str(file_path)

    return outputs


def validate_step_outputs(
    step: Step,
    outputs: dict[str, Any],
    output_dir: Path,
) -> list[str]:
    """
    Validate that all declared outputs were produced.

    Returns list of missing output names.
    """
    missing: list[str] = []

    for output_name, output_type in step.outputs.items():
        if output_type == OutputType.FILE:
            file_path = output_dir / output_name
            if not file_path.exists():
                missing.append(output_name)
        elif output_name not in outputs:
            # Value output not found
            missing.append(output_name)

    return missing


def get_run_dir(workflow_name: str, run_id: Optional[str] = None) -> Path:
    """
    Get the directory for a workflow run.

    If run_id is None, returns the workflow's run directory (parent).
    """
    base_dir = Path.home() / ".ruffly" / "workflow-runs" / workflow_name
    if run_id:
        return base_dir / run_id
    return base_dir


def ensure_run_dir(workflow_name: str, run_id: str) -> Path:
    """Create and return the run directory."""
    run_dir = get_run_dir(workflow_name, run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    return run_dir
