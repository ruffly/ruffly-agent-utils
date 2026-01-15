"""Workflow resolution - finding workflows by name or path."""

from pathlib import Path
from typing import Optional

from .models import WorkflowNotFoundError


def get_local_workflows_dir(workspace: Optional[Path] = None) -> Path:
    """Get the local workflows directory for a workspace."""
    workspace = workspace or Path.cwd()
    return workspace / ".claude" / "workflows"


def get_global_workflows_dir() -> Path:
    """Get the global workflows directory."""
    return Path.home() / ".ruffly" / "workflows"


def find_workflow(name_or_path: str, workspace: Optional[Path] = None) -> Path:
    """
    Find a workflow by name or path.

    Resolution order:
    1. If path exists, use directly
    2. Check workspace/.claude/workflows/<name>.yaml
    3. Check workspace/.claude/workflows/<name>.yml
    4. Check ~/.ruffly/workflows/<name>.yaml
    5. Check ~/.ruffly/workflows/<name>.yml

    Args:
        name_or_path: Workflow name or path to YAML file
        workspace: Workspace directory (defaults to cwd)

    Returns:
        Path to the workflow file

    Raises:
        WorkflowNotFoundError: If workflow not found
    """
    workspace = workspace or Path.cwd()

    # 1. Check if it's an existing path
    path = Path(name_or_path)
    if path.exists():
        return path.resolve()

    # Also check if it's a path relative to workspace
    workspace_relative = workspace / name_or_path
    if workspace_relative.exists():
        return workspace_relative.resolve()

    # 2. Check local workflows directory
    local_dir = get_local_workflows_dir(workspace)
    for ext in [".yaml", ".yml"]:
        local_path = local_dir / f"{name_or_path}{ext}"
        if local_path.exists():
            return local_path.resolve()

    # 3. Check global workflows directory
    global_dir = get_global_workflows_dir()
    for ext in [".yaml", ".yml"]:
        global_path = global_dir / f"{name_or_path}{ext}"
        if global_path.exists():
            return global_path.resolve()

    # Not found - build helpful error message
    searched = [
        str(path),
        str(local_dir / f"{name_or_path}.yaml"),
        str(global_dir / f"{name_or_path}.yaml"),
    ]
    raise WorkflowNotFoundError(
        f"Workflow '{name_or_path}' not found. Searched:\n  " + "\n  ".join(searched)
    )


def list_workflows(workspace: Optional[Path] = None) -> list[dict]:
    """
    List all available workflows.

    Args:
        workspace: Workspace directory (defaults to cwd)

    Returns:
        List of workflow info dicts with keys: name, path, source
    """
    workspace = workspace or Path.cwd()
    workflows: list[dict] = []
    seen_names: set[str] = set()

    # Local workflows (higher priority)
    local_dir = get_local_workflows_dir(workspace)
    if local_dir.exists():
        for path in sorted(local_dir.glob("*.yaml")) + sorted(local_dir.glob("*.yml")):
            name = path.stem
            if name not in seen_names:
                workflows.append({
                    "name": name,
                    "path": str(path),
                    "source": "local",
                })
                seen_names.add(name)

    # Global workflows (lower priority, won't override local)
    global_dir = get_global_workflows_dir()
    if global_dir.exists():
        for path in sorted(global_dir.glob("*.yaml")) + sorted(global_dir.glob("*.yml")):
            name = path.stem
            if name not in seen_names:
                workflows.append({
                    "name": name,
                    "path": str(path),
                    "source": "global",
                })
                seen_names.add(name)

    return workflows


def ensure_workflows_dir(workspace: Optional[Path] = None) -> Path:
    """
    Ensure the local workflows directory exists.

    Args:
        workspace: Workspace directory (defaults to cwd)

    Returns:
        Path to the workflows directory
    """
    local_dir = get_local_workflows_dir(workspace)
    local_dir.mkdir(parents=True, exist_ok=True)
    return local_dir


def get_workflow_source(path: Path, workspace: Optional[Path] = None) -> str:
    """
    Determine if a workflow path is local or global.

    Args:
        path: Path to workflow file
        workspace: Workspace directory (defaults to cwd)

    Returns:
        "local" or "global" or "external"
    """
    workspace = workspace or Path.cwd()
    path = path.resolve()

    local_dir = get_local_workflows_dir(workspace).resolve()
    global_dir = get_global_workflows_dir().resolve()

    try:
        path.relative_to(local_dir)
        return "local"
    except ValueError:
        pass

    try:
        path.relative_to(global_dir)
        return "global"
    except ValueError:
        pass

    return "external"
