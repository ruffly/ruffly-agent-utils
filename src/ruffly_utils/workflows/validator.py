"""Validation for workflow definitions."""

import re
from collections import defaultdict
from typing import Optional

from .models import OutputType, ValidationError, Workflow, WorkflowValidationError


def validate_workflow(workflow: Workflow, raise_on_error: bool = False) -> list[ValidationError]:
    """
    Validate a workflow definition.

    Args:
        workflow: Workflow to validate
        raise_on_error: If True, raise WorkflowValidationError on errors

    Returns:
        List of validation errors and warnings

    Raises:
        WorkflowValidationError: If raise_on_error is True and there are errors
    """
    errors: list[ValidationError] = []

    # 1. Required fields (already checked by parser, but double-check)
    if not workflow.name:
        errors.append(ValidationError("name", "Workflow name is required"))

    if not workflow.steps:
        errors.append(ValidationError("steps", "Workflow must have at least one step"))

    # 2. Step ID uniqueness
    step_ids = [s.id for s in workflow.steps]
    seen_ids: set[str] = set()
    for step_id in step_ids:
        if step_id in seen_ids:
            errors.append(ValidationError(f"steps.{step_id}", f"Duplicate step ID: {step_id}"))
        seen_ids.add(step_id)

    # 3. DAG validity (no cycles)
    cycle = detect_cycle(workflow)
    if cycle:
        cycle_str = " -> ".join(cycle)
        errors.append(ValidationError("steps", f"Cycle detected in dependencies: {cycle_str}"))

    # 4. Dependency references exist
    step_id_set = set(step_ids)
    for step in workflow.steps:
        for dep in step.depends_on:
            if dep not in step_id_set:
                errors.append(
                    ValidationError(f"steps.{step.id}.depends_on", f"Unknown dependency: {dep}")
                )

    # 5. Output references are valid
    output_ref_pattern = re.compile(r"\{(\w+)\.(\w+)\}")
    for step in workflow.steps:
        for match in output_ref_pattern.finditer(step.prompt):
            ref_step, ref_output = match.groups()

            # Check step exists
            if ref_step not in step_id_set:
                errors.append(
                    ValidationError(
                        f"steps.{step.id}.prompt",
                        f"Unknown step reference: {{{ref_step}.{ref_output}}}",
                    )
                )
            else:
                # Check output is declared (warning only)
                referenced_step = workflow.get_step(ref_step)
                if referenced_step and ref_output not in referenced_step.outputs:
                    errors.append(
                        ValidationError(
                            f"steps.{step.id}.prompt",
                            f"Referenced output '{ref_output}' not declared in step '{ref_step}'",
                            severity="warning",
                        )
                    )

                # Check reference is in dependency chain (warning only)
                if ref_step not in step.depends_on and not is_transitive_dependency(
                    workflow, step.id, ref_step
                ):
                    errors.append(
                        ValidationError(
                            f"steps.{step.id}.prompt",
                            f"Step '{ref_step}' referenced but not in dependency chain",
                            severity="warning",
                        )
                    )

    # 6. Validate trigger
    if workflow.trigger:
        if workflow.trigger.schedule:
            cron_error = validate_cron(workflow.trigger.schedule.schedule)
            if cron_error:
                errors.append(ValidationError("trigger.schedule", cron_error))

    # 7. Validate output types
    valid_output_types = {t.value for t in OutputType}
    for step in workflow.steps:
        for output_name, output_type in step.outputs.items():
            if isinstance(output_type, str) and output_type not in valid_output_types:
                errors.append(
                    ValidationError(
                        f"steps.{step.id}.outputs.{output_name}",
                        f"Invalid output type: {output_type}. Must be one of: {', '.join(valid_output_types)}",
                    )
                )

    # 8. Validate step IDs are valid identifiers
    for step in workflow.steps:
        if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_-]*$", step.id):
            errors.append(
                ValidationError(
                    f"steps.{step.id}",
                    f"Invalid step ID: must start with letter/underscore, contain only alphanumeric, underscore, hyphen",
                )
            )

    if raise_on_error:
        actual_errors = [e for e in errors if e.severity == "error"]
        if actual_errors:
            raise WorkflowValidationError(actual_errors)

    return errors


def detect_cycle(workflow: Workflow) -> Optional[list[str]]:
    """
    Detect cycles in the workflow dependency graph using DFS.

    Returns:
        List of step IDs forming a cycle, or None if no cycle
    """
    # Build adjacency list
    graph: dict[str, list[str]] = defaultdict(list)
    for step in workflow.steps:
        for dep in step.depends_on:
            graph[dep].append(step.id)

    visited: set[str] = set()
    rec_stack: set[str] = set()
    path: list[str] = []

    def dfs(node: str) -> Optional[list[str]]:
        visited.add(node)
        rec_stack.add(node)
        path.append(node)

        for neighbor in graph.get(node, []):
            if neighbor not in visited:
                result = dfs(neighbor)
                if result:
                    return result
            elif neighbor in rec_stack:
                # Found cycle - return the cycle path
                cycle_start = path.index(neighbor)
                return path[cycle_start:] + [neighbor]

        path.pop()
        rec_stack.remove(node)
        return None

    for step in workflow.steps:
        if step.id not in visited:
            cycle = dfs(step.id)
            if cycle:
                return cycle

    return None


def is_transitive_dependency(workflow: Workflow, step_id: str, target_id: str) -> bool:
    """
    Check if target_id is a transitive dependency of step_id.
    """
    step = workflow.get_step(step_id)
    if not step:
        return False

    visited: set[str] = set()

    def dfs(current_id: str) -> bool:
        if current_id in visited:
            return False
        visited.add(current_id)

        current_step = workflow.get_step(current_id)
        if not current_step:
            return False

        for dep in current_step.depends_on:
            if dep == target_id:
                return True
            if dfs(dep):
                return True

        return False

    return dfs(step_id)


def get_execution_order(workflow: Workflow) -> list[str]:
    """
    Get the topological order for executing workflow steps.

    Returns:
        List of step IDs in execution order
    """
    # Build in-degree map
    in_degree: dict[str, int] = {step.id: 0 for step in workflow.steps}
    for step in workflow.steps:
        for dep in step.depends_on:
            if dep in in_degree:
                in_degree[step.id] += 1

    # Start with steps that have no dependencies
    queue = [step_id for step_id, degree in in_degree.items() if degree == 0]
    result: list[str] = []

    while queue:
        # Sort to ensure deterministic order
        queue.sort()
        current = queue.pop(0)
        result.append(current)

        # Reduce in-degree for dependent steps
        for step in workflow.steps:
            if current in step.depends_on:
                in_degree[step.id] -= 1
                if in_degree[step.id] == 0:
                    queue.append(step.id)

    return result


def validate_cron(cron_expr: str) -> Optional[str]:
    """
    Validate a cron expression.

    Returns:
        Error message if invalid, None if valid
    """
    parts = cron_expr.split()

    if len(parts) != 5:
        return f"Cron expression must have 5 fields (got {len(parts)})"

    field_names = ["minute", "hour", "day of month", "month", "day of week"]
    field_ranges = [
        (0, 59),  # minute
        (0, 23),  # hour
        (1, 31),  # day of month
        (1, 12),  # month
        (0, 7),   # day of week (0 and 7 are both Sunday)
    ]

    for i, (part, name, (min_val, max_val)) in enumerate(
        zip(parts, field_names, field_ranges)
    ):
        if not validate_cron_field(part, min_val, max_val):
            return f"Invalid {name} field: {part}"

    return None


def validate_cron_field(field: str, min_val: int, max_val: int) -> bool:
    """Validate a single cron field."""
    if field == "*":
        return True

    # Handle step values like */5 or 1-10/2
    if "/" in field:
        parts = field.split("/")
        if len(parts) != 2:
            return False
        base, step = parts
        if not step.isdigit():
            return False
        if base != "*":
            return validate_cron_field(base, min_val, max_val)
        return True

    # Handle ranges like 1-5
    if "-" in field:
        parts = field.split("-")
        if len(parts) != 2:
            return False
        try:
            start, end = int(parts[0]), int(parts[1])
            return min_val <= start <= max_val and min_val <= end <= max_val
        except ValueError:
            return False

    # Handle lists like 1,2,3
    if "," in field:
        return all(validate_cron_field(p, min_val, max_val) for p in field.split(","))

    # Handle single values
    try:
        val = int(field)
        return min_val <= val <= max_val
    except ValueError:
        # Handle day names (MON, TUE, etc.) and month names (JAN, FEB, etc.)
        day_names = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"]
        month_names = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
        return field.upper() in day_names or field.upper() in month_names
