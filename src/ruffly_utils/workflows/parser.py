"""YAML parsing for workflow definitions."""

from pathlib import Path
from typing import Union

import yaml

from .models import Workflow, WorkflowParseError


def parse_workflow(source: Union[str, Path, dict]) -> Workflow:
    """
    Parse a workflow from YAML file, string, or dictionary.

    Args:
        source: Path to YAML file, YAML string, or dictionary

    Returns:
        Parsed Workflow object

    Raises:
        WorkflowParseError: If parsing fails
    """
    path: str | None = None
    data: dict

    try:
        if isinstance(source, dict):
            # Already a dictionary
            data = source
        elif isinstance(source, Path) or (
            isinstance(source, str) and (Path(source).exists() or source.endswith(".yaml") or source.endswith(".yml"))
        ):
            # File path
            file_path = Path(source)
            if not file_path.exists():
                raise WorkflowParseError(f"Workflow file not found: {file_path}")

            path = str(file_path)
            with open(file_path) as f:
                data = yaml.safe_load(f)

            if data is None:
                raise WorkflowParseError(f"Empty workflow file: {file_path}")
        else:
            # YAML string
            data = yaml.safe_load(source)

            if data is None:
                raise WorkflowParseError("Empty workflow content")

    except yaml.YAMLError as e:
        raise WorkflowParseError(f"Invalid YAML: {e}")

    # Validate required fields
    if not isinstance(data, dict):
        raise WorkflowParseError("Workflow must be a YAML mapping")

    if "name" not in data:
        raise WorkflowParseError("Workflow missing required field: name")

    if "steps" not in data:
        raise WorkflowParseError("Workflow missing required field: steps")

    if not isinstance(data["steps"], list):
        raise WorkflowParseError("Workflow 'steps' must be a list")

    if len(data["steps"]) == 0:
        raise WorkflowParseError("Workflow must have at least one step")

    # Validate each step has required fields
    for i, step in enumerate(data["steps"]):
        if not isinstance(step, dict):
            raise WorkflowParseError(f"Step {i} must be a mapping")

        if "id" not in step:
            raise WorkflowParseError(f"Step {i} missing required field: id")

        if "skill" not in step:
            raise WorkflowParseError(f"Step '{step.get('id', i)}' missing required field: skill")

        if "prompt" not in step:
            raise WorkflowParseError(f"Step '{step.get('id', i)}' missing required field: prompt")

    try:
        return Workflow.from_dict(data, path=path)
    except Exception as e:
        raise WorkflowParseError(f"Failed to parse workflow: {e}")


def parse_workflow_file(file_path: Union[str, Path]) -> Workflow:
    """
    Parse a workflow from a YAML file.

    Args:
        file_path: Path to YAML file

    Returns:
        Parsed Workflow object

    Raises:
        WorkflowParseError: If parsing fails
    """
    return parse_workflow(Path(file_path))


def workflow_to_yaml(workflow: Workflow) -> str:
    """
    Convert a Workflow to YAML string.

    Args:
        workflow: Workflow object

    Returns:
        YAML string representation
    """
    data = workflow.to_dict()

    # Remove path from output (it's metadata, not part of the definition)
    data.pop("path", None)

    return yaml.dump(data, default_flow_style=False, sort_keys=False, allow_unicode=True)
