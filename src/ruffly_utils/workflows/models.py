"""Data models for ruffly-workflow."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional


class OutputType(str, Enum):
    """Type of step output."""

    FILE = "file"
    STRING = "string"
    INTEGER = "integer"
    BOOLEAN = "boolean"
    JSON = "json"


class InputType(str, Enum):
    """Type of workflow input."""

    STRING = "string"
    INTEGER = "integer"
    BOOLEAN = "boolean"


class RunStatus(str, Enum):
    """Status of a workflow or step run."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"


# -----------------------------------------------------------------------------
# Exceptions
# -----------------------------------------------------------------------------


class WorkflowError(Exception):
    """Base exception for workflow operations."""

    pass


class WorkflowNotFoundError(WorkflowError):
    """Workflow file not found."""

    pass


class WorkflowParseError(WorkflowError):
    """Failed to parse workflow YAML."""

    pass


class WorkflowValidationError(WorkflowError):
    """Workflow failed validation."""

    def __init__(self, errors: list["ValidationError"]):
        self.errors = errors
        super().__init__(f"{len(errors)} validation error(s)")


@dataclass
class ValidationError:
    """A single validation error or warning."""

    field: str
    message: str
    severity: str = "error"  # "error" or "warning"

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "field": self.field,
            "message": self.message,
            "severity": self.severity,
        }


# -----------------------------------------------------------------------------
# Input/Output Models
# -----------------------------------------------------------------------------


@dataclass
class Input:
    """A workflow input parameter."""

    name: str
    type: InputType
    default: Optional[str] = None
    description: Optional[str] = None
    required: bool = False

    def __post_init__(self) -> None:
        """Ensure type is enum."""
        if isinstance(self.type, str):
            self.type = InputType(self.type)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "name": self.name,
            "type": self.type.value,
            "default": self.default,
            "description": self.description,
            "required": self.required,
        }

    @classmethod
    def from_dict(cls, name: str, data: dict) -> "Input":
        """Create Input from dictionary."""
        return cls(
            name=name,
            type=InputType(data.get("type", "string")),
            default=data.get("default"),
            description=data.get("description"),
            required=data.get("required", False),
        )


@dataclass
class StepOutput:
    """A declared step output."""

    name: str
    type: OutputType

    def __post_init__(self) -> None:
        """Ensure type is enum."""
        if isinstance(self.type, str):
            self.type = OutputType(self.type)

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "name": self.name,
            "type": self.type.value,
        }


# -----------------------------------------------------------------------------
# Trigger Models
# -----------------------------------------------------------------------------


@dataclass
class ScheduleTrigger:
    """A cron-based schedule trigger."""

    schedule: str  # cron expression
    catch_up_window: int = 21600  # 6 hours default, in seconds

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "type": "schedule",
            "schedule": self.schedule,
            "catch_up_window": self.catch_up_window,
        }

    @classmethod
    def from_dict(cls, data: dict | str) -> "ScheduleTrigger":
        """Create ScheduleTrigger from dictionary or string."""
        if isinstance(data, str):
            return cls(schedule=data)
        return cls(
            schedule=data.get("schedule", data.get("cron", "")),
            catch_up_window=data.get("catch_up_window", 21600),
        )


@dataclass
class WebhookTrigger:
    """A webhook-based trigger."""

    source: str  # hookdeck source name
    event_filter: Optional[str] = None

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "type": "webhook",
            "source": self.source,
            "event_filter": self.event_filter,
        }

    @classmethod
    def from_dict(cls, data: dict | str) -> "WebhookTrigger":
        """Create WebhookTrigger from dictionary or string."""
        if isinstance(data, str):
            # Format: "source.event" or just "source"
            parts = data.split(".", 1)
            return cls(
                source=parts[0],
                event_filter=parts[1] if len(parts) > 1 else None,
            )
        return cls(
            source=data.get("source", ""),
            event_filter=data.get("event_filter"),
        )


@dataclass
class Trigger:
    """Workflow trigger configuration."""

    schedule: Optional[ScheduleTrigger] = None
    webhook: Optional[WebhookTrigger] = None

    def to_dict(self) -> Optional[dict]:
        """Convert to dictionary."""
        if self.schedule:
            return self.schedule.to_dict()
        if self.webhook:
            return self.webhook.to_dict()
        return None

    @classmethod
    def from_dict(cls, data: dict) -> "Trigger":
        """Create Trigger from dictionary."""
        schedule = None
        webhook = None

        if "schedule" in data:
            schedule = ScheduleTrigger.from_dict(data["schedule"])
        if "webhook" in data:
            webhook = WebhookTrigger.from_dict(data["webhook"])

        return cls(schedule=schedule, webhook=webhook)

    @property
    def trigger_type(self) -> Optional[str]:
        """Get the type of trigger."""
        if self.schedule:
            return "schedule"
        if self.webhook:
            return "webhook"
        return None


# -----------------------------------------------------------------------------
# Step Model
# -----------------------------------------------------------------------------


@dataclass
class Step:
    """A workflow step."""

    id: str
    skill: str
    prompt: str
    depends_on: list[str] = field(default_factory=list)
    outputs: dict[str, OutputType] = field(default_factory=dict)
    timeout: int = 300  # seconds
    working_dir: Optional[str] = None  # relative to workspace

    def __post_init__(self) -> None:
        """Ensure outputs are OutputType enums."""
        converted = {}
        for name, output_type in self.outputs.items():
            if isinstance(output_type, str):
                converted[name] = OutputType(output_type)
            else:
                converted[name] = output_type
        self.outputs = converted

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        result: dict[str, Any] = {
            "id": self.id,
            "skill": self.skill,
            "prompt": self.prompt,
        }
        if self.depends_on:
            result["depends_on"] = self.depends_on
        if self.outputs:
            result["outputs"] = {k: v.value for k, v in self.outputs.items()}
        if self.timeout != 300:
            result["timeout"] = self.timeout
        if self.working_dir:
            result["working_dir"] = self.working_dir
        return result

    @classmethod
    def from_dict(cls, data: dict) -> "Step":
        """Create Step from dictionary."""
        # Handle outputs - can be list or dict
        outputs_data = data.get("outputs", {})
        outputs: dict[str, OutputType] = {}

        if isinstance(outputs_data, list):
            # Old format: ["file.csv", "count"]
            for item in outputs_data:
                outputs[item] = OutputType.FILE  # Default to file
        elif isinstance(outputs_data, dict):
            # New format: {"file.csv": "file", "count": "integer"}
            for name, output_type in outputs_data.items():
                outputs[name] = OutputType(output_type)

        return cls(
            id=data["id"],
            skill=data["skill"],
            prompt=data["prompt"],
            depends_on=data.get("depends_on", []),
            outputs=outputs,
            timeout=data.get("timeout", 300),
            working_dir=data.get("working_dir"),
        )


# -----------------------------------------------------------------------------
# Error Handler Model
# -----------------------------------------------------------------------------


@dataclass
class ErrorHandler:
    """Error handler configuration."""

    skill: str
    prompt: str

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "skill": self.skill,
            "prompt": self.prompt,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ErrorHandler":
        """Create ErrorHandler from dictionary."""
        # Handle nested "notify" structure
        if "notify" in data:
            data = data["notify"]
        return cls(
            skill=data["skill"],
            prompt=data["prompt"],
        )


# -----------------------------------------------------------------------------
# Workflow Model
# -----------------------------------------------------------------------------


@dataclass
class Workflow:
    """A workflow definition."""

    name: str
    steps: list[Step]
    description: Optional[str] = None
    trigger: Optional[Trigger] = None
    inputs: list[Input] = field(default_factory=list)
    on_error: Optional[ErrorHandler] = None

    # Populated by resolver, not from YAML
    path: Optional[str] = None

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        result: dict[str, Any] = {
            "name": self.name,
            "steps": [s.to_dict() for s in self.steps],
        }
        if self.description:
            result["description"] = self.description
        if self.trigger:
            trigger_dict = self.trigger.to_dict()
            if trigger_dict:
                result["trigger"] = trigger_dict
        if self.inputs:
            result["inputs"] = [i.to_dict() for i in self.inputs]
        if self.on_error:
            result["on_error"] = self.on_error.to_dict()
        if self.path:
            result["path"] = self.path
        return result

    @classmethod
    def from_dict(cls, data: dict, path: Optional[str] = None) -> "Workflow":
        """Create Workflow from dictionary."""
        # Parse steps
        steps = [Step.from_dict(s) for s in data.get("steps", [])]

        # Parse trigger
        trigger = None
        if "trigger" in data:
            trigger = Trigger.from_dict(data["trigger"])

        # Parse inputs
        inputs = []
        for name, input_data in data.get("inputs", {}).items():
            inputs.append(Input.from_dict(name, input_data))

        # Parse error handler
        on_error = None
        if "on_error" in data:
            on_error = ErrorHandler.from_dict(data["on_error"])

        return cls(
            name=data["name"],
            description=data.get("description"),
            steps=steps,
            trigger=trigger,
            inputs=inputs,
            on_error=on_error,
            path=path,
        )

    @property
    def step_ids(self) -> list[str]:
        """Get list of all step IDs."""
        return [s.id for s in self.steps]

    def get_step(self, step_id: str) -> Optional[Step]:
        """Get a step by ID."""
        for step in self.steps:
            if step.id == step_id:
                return step
        return None


# -----------------------------------------------------------------------------
# Run Models (Phase 2)
# -----------------------------------------------------------------------------


@dataclass
class StepRun:
    """Record of a single step execution."""

    step_id: str
    status: RunStatus = RunStatus.PENDING
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    outputs: dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    log_file: Optional[str] = None

    def __post_init__(self) -> None:
        """Ensure status is enum."""
        if isinstance(self.status, str):
            self.status = RunStatus(self.status)

    def start(self) -> None:
        """Mark step as started."""
        self.status = RunStatus.RUNNING
        self.started_at = datetime.now()

    def complete(self, outputs: dict[str, Any] | None = None) -> None:
        """Mark step as completed successfully."""
        self.status = RunStatus.SUCCESS
        self.ended_at = datetime.now()
        if self.started_at:
            self.duration_seconds = (self.ended_at - self.started_at).total_seconds()
        if outputs:
            self.outputs = outputs

    def fail(self, error: str) -> None:
        """Mark step as failed."""
        self.status = RunStatus.FAILED
        self.ended_at = datetime.now()
        if self.started_at:
            self.duration_seconds = (self.ended_at - self.started_at).total_seconds()
        self.error = error

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "step_id": self.step_id,
            "status": self.status.value,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "duration_seconds": self.duration_seconds,
            "outputs": self.outputs,
            "error": self.error,
            "log_file": self.log_file,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "StepRun":
        """Create StepRun from dictionary."""
        started_at = data.get("started_at")
        if isinstance(started_at, str):
            started_at = datetime.fromisoformat(started_at)

        ended_at = data.get("ended_at")
        if isinstance(ended_at, str):
            ended_at = datetime.fromisoformat(ended_at)

        return cls(
            step_id=data["step_id"],
            status=RunStatus(data.get("status", "pending")),
            started_at=started_at,
            ended_at=ended_at,
            duration_seconds=data.get("duration_seconds"),
            outputs=data.get("outputs", {}),
            error=data.get("error"),
            log_file=data.get("log_file"),
        )


@dataclass
class WorkflowRun:
    """Record of a workflow execution."""

    workflow_name: str
    run_id: str
    workflow_path: str
    workspace: str
    status: RunStatus = RunStatus.PENDING
    started_at: Optional[datetime] = None
    ended_at: Optional[datetime] = None
    duration_seconds: Optional[float] = None
    inputs: dict[str, Any] = field(default_factory=dict)
    step_runs: dict[str, StepRun] = field(default_factory=dict)
    current_step: Optional[str] = None
    error: Optional[str] = None

    def __post_init__(self) -> None:
        """Ensure status is enum and set start time."""
        if isinstance(self.status, str):
            self.status = RunStatus(self.status)
        if self.started_at is None:
            self.started_at = datetime.now()

    def start(self) -> None:
        """Mark workflow as started."""
        self.status = RunStatus.RUNNING
        self.started_at = datetime.now()

    def complete(self) -> None:
        """Mark workflow as completed successfully."""
        self.status = RunStatus.SUCCESS
        self.ended_at = datetime.now()
        if self.started_at:
            self.duration_seconds = (self.ended_at - self.started_at).total_seconds()

    def fail(self, error: str) -> None:
        """Mark workflow as failed."""
        self.status = RunStatus.FAILED
        self.ended_at = datetime.now()
        if self.started_at:
            self.duration_seconds = (self.ended_at - self.started_at).total_seconds()
        self.error = error

    def get_completed_steps(self) -> list[str]:
        """Get list of successfully completed step IDs."""
        return [
            step_id
            for step_id, step_run in self.step_runs.items()
            if step_run.status == RunStatus.SUCCESS
        ]

    def get_failed_step(self) -> Optional[str]:
        """Get the ID of the failed step, if any."""
        for step_id, step_run in self.step_runs.items():
            if step_run.status == RunStatus.FAILED:
                return step_id
        return None

    def get_all_outputs(self) -> dict[str, dict[str, Any]]:
        """Get outputs from all completed steps."""
        return {
            step_id: step_run.outputs
            for step_id, step_run in self.step_runs.items()
            if step_run.outputs
        }

    def to_dict(self) -> dict:
        """Convert to dictionary."""
        return {
            "workflow_name": self.workflow_name,
            "run_id": self.run_id,
            "workflow_path": self.workflow_path,
            "workspace": self.workspace,
            "status": self.status.value,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "duration_seconds": self.duration_seconds,
            "inputs": self.inputs,
            "step_runs": {k: v.to_dict() for k, v in self.step_runs.items()},
            "current_step": self.current_step,
            "error": self.error,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "WorkflowRun":
        """Create WorkflowRun from dictionary."""
        started_at = data.get("started_at")
        if isinstance(started_at, str):
            started_at = datetime.fromisoformat(started_at)

        ended_at = data.get("ended_at")
        if isinstance(ended_at, str):
            ended_at = datetime.fromisoformat(ended_at)

        step_runs = {}
        for step_id, step_data in data.get("step_runs", {}).items():
            step_runs[step_id] = StepRun.from_dict(step_data)

        return cls(
            workflow_name=data["workflow_name"],
            run_id=data["run_id"],
            workflow_path=data["workflow_path"],
            workspace=data["workspace"],
            status=RunStatus(data.get("status", "pending")),
            started_at=started_at,
            ended_at=ended_at,
            duration_seconds=data.get("duration_seconds"),
            inputs=data.get("inputs", {}),
            step_runs=step_runs,
            current_step=data.get("current_step"),
            error=data.get("error"),
        )
