"""Data models for ruffly-scheduler."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Optional
import hashlib
import uuid


class ScheduleType(str, Enum):
    """Type of schedule."""

    CRON = "cron"
    ONCE = "once"


class RunStatus(str, Enum):
    """Status of a schedule run."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    ERROR = "error"
    TIMEOUT = "timeout"
    SKIPPED = "skipped"


# Default allowed tools for Claude Code execution
DEFAULT_ALLOWED_TOOLS = [
    "Read",
    "Edit",
    "Write",
    "Bash",
    "Glob",
    "Grep",
]


@dataclass
class Schedule:
    """A scheduled task definition."""

    id: str
    schedule_type: ScheduleType
    schedule: str  # Cron expression or ISO datetime
    workspace_path: str
    prompt_file: str  # Path to prompt (.md) or workflow (.yaml) file, relative to workspace

    # Optional fields with defaults
    name: Optional[str] = None
    description: Optional[str] = None
    allowed_tools: list[str] = field(default_factory=lambda: DEFAULT_ALLOWED_TOOLS.copy())
    max_turns: int = 10
    timeout_minutes: int = 30
    catch_up_window_hours: int = 6
    enabled: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    # Workflow-specific: inputs to pass when prompt_file is a .yaml workflow
    workflow_inputs: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Set defaults after initialization."""
        if self.name is None:
            self.name = self.id
        if self.created_at is None:
            self.created_at = datetime.now()
        if self.updated_at is None:
            self.updated_at = self.created_at
        if isinstance(self.schedule_type, str):
            self.schedule_type = ScheduleType(self.schedule_type)

    @property
    def prompt_path(self) -> Path:
        """Get full path to prompt file."""
        return Path(self.workspace_path) / self.prompt_file

    @property
    def is_workflow(self) -> bool:
        """Check if this schedule points to a workflow file (.yaml/.yml) vs prompt (.md)."""
        return self.prompt_path.suffix.lower() in ('.yaml', '.yml')

    def get_prompt(self) -> str:
        """Read the prompt from the prompt file."""
        return self.prompt_path.read_text()

    def to_dict(self) -> dict:
        """Convert to dictionary for YAML serialization."""
        result = {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "schedule_type": self.schedule_type.value,
            "schedule": self.schedule,
            "workspace_path": self.workspace_path,
            "prompt_file": self.prompt_file,
            "allowed_tools": self.allowed_tools,
            "max_turns": self.max_turns,
            "timeout_minutes": self.timeout_minutes,
            "catch_up_window_hours": self.catch_up_window_hours,
            "enabled": self.enabled,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        # Only include workflow_inputs if non-empty
        if self.workflow_inputs:
            result["workflow_inputs"] = self.workflow_inputs
        return result

    @classmethod
    def from_dict(cls, data: dict) -> "Schedule":
        """Create Schedule from dictionary."""
        # Parse datetime strings
        created_at = data.get("created_at")
        if isinstance(created_at, str):
            created_at = datetime.fromisoformat(created_at)

        updated_at = data.get("updated_at")
        if isinstance(updated_at, str):
            updated_at = datetime.fromisoformat(updated_at)

        return cls(
            id=data["id"],
            name=data.get("name"),
            description=data.get("description"),
            schedule_type=ScheduleType(data["schedule_type"]),
            schedule=data["schedule"],
            workspace_path=data["workspace_path"],
            prompt_file=data["prompt_file"],
            allowed_tools=data.get("allowed_tools", DEFAULT_ALLOWED_TOOLS.copy()),
            max_turns=data.get("max_turns", 10),
            timeout_minutes=data.get("timeout_minutes", 30),
            catch_up_window_hours=data.get("catch_up_window_hours", 6),
            enabled=data.get("enabled", True),
            created_at=created_at,
            updated_at=updated_at,
            workflow_inputs=data.get("workflow_inputs", {}),
        )


@dataclass
class RunRecord:
    """Record of a schedule execution."""

    schedule_id: str
    run_id: str
    scheduled_time: datetime
    actual_start_time: datetime

    # Fields set during/after execution
    end_time: Optional[datetime] = None
    status: RunStatus = RunStatus.PENDING
    exit_code: Optional[int] = None
    duration_seconds: Optional[float] = None
    was_catch_up: bool = False
    output_summary: Optional[str] = None
    output_file: Optional[str] = None
    session_id: Optional[str] = None
    error_message: Optional[str] = None
    workspace_path: str = ""
    prompt_hash: str = ""

    def __post_init__(self) -> None:
        """Ensure status is enum."""
        if isinstance(self.status, str):
            self.status = RunStatus(self.status)

    @classmethod
    def create(
        cls,
        schedule: Schedule,
        scheduled_time: datetime,
        was_catch_up: bool = False,
    ) -> "RunRecord":
        """Create a new run record for a schedule."""
        prompt_content = ""
        try:
            prompt_content = schedule.get_prompt()
        except Exception:
            pass

        return cls(
            schedule_id=schedule.id,
            run_id=str(uuid.uuid4()),
            scheduled_time=scheduled_time,
            actual_start_time=datetime.now(),
            was_catch_up=was_catch_up,
            workspace_path=schedule.workspace_path,
            prompt_hash=hashlib.sha256(prompt_content.encode()).hexdigest()[:16],
            status=RunStatus.RUNNING,
        )

    def complete(
        self,
        exit_code: int,
        output: str = "",
        session_id: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> None:
        """Mark run as complete."""
        self.end_time = datetime.now()
        self.exit_code = exit_code
        self.duration_seconds = (self.end_time - self.actual_start_time).total_seconds()
        self.status = RunStatus.SUCCESS if exit_code == 0 else RunStatus.ERROR
        self.output_summary = output[:500] if output else None
        self.session_id = session_id
        self.error_message = error_message

    def timeout(self) -> None:
        """Mark run as timed out."""
        self.end_time = datetime.now()
        self.status = RunStatus.TIMEOUT
        self.duration_seconds = (self.end_time - self.actual_start_time).total_seconds()
        self.error_message = "Execution timed out"

    def skip(self, reason: str) -> None:
        """Mark run as skipped."""
        self.end_time = datetime.now()
        self.status = RunStatus.SKIPPED
        self.duration_seconds = 0
        self.error_message = reason

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization."""
        return {
            "schedule_id": self.schedule_id,
            "run_id": self.run_id,
            "scheduled_time": self.scheduled_time.isoformat(),
            "actual_start_time": self.actual_start_time.isoformat(),
            "end_time": self.end_time.isoformat() if self.end_time else None,
            "status": self.status.value,
            "exit_code": self.exit_code,
            "duration_seconds": self.duration_seconds,
            "was_catch_up": self.was_catch_up,
            "output_summary": self.output_summary,
            "output_file": self.output_file,
            "session_id": self.session_id,
            "error_message": self.error_message,
            "workspace_path": self.workspace_path,
            "prompt_hash": self.prompt_hash,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "RunRecord":
        """Create RunRecord from dictionary."""

        def parse_dt(val: str | datetime | None) -> datetime | None:
            if val is None:
                return None
            if isinstance(val, datetime):
                return val
            return datetime.fromisoformat(val)

        return cls(
            schedule_id=data["schedule_id"],
            run_id=data["run_id"],
            scheduled_time=parse_dt(data["scheduled_time"]),  # type: ignore
            actual_start_time=parse_dt(data["actual_start_time"]),  # type: ignore
            end_time=parse_dt(data.get("end_time")),
            status=RunStatus(data.get("status", "pending")),
            exit_code=data.get("exit_code"),
            duration_seconds=data.get("duration_seconds"),
            was_catch_up=data.get("was_catch_up", False),
            output_summary=data.get("output_summary"),
            output_file=data.get("output_file"),
            session_id=data.get("session_id"),
            error_message=data.get("error_message"),
            workspace_path=data.get("workspace_path", ""),
            prompt_hash=data.get("prompt_hash", ""),
        )
