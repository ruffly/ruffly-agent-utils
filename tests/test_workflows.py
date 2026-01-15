"""Tests for ruffly-workflow module."""

import pytest
from pathlib import Path
import tempfile
import os

from ruffly_utils.workflows import (
    Workflow,
    Step,
    Trigger,
    ScheduleTrigger,
    WebhookTrigger,
    Input,
    InputType,
    OutputType,
    parse_workflow,
    validate_workflow,
    get_execution_order,
    find_workflow,
    list_workflows,
    WorkflowParseError,
    WorkflowNotFoundError,
    WorkflowValidationError,
)


# -----------------------------------------------------------------------------
# Parser Tests
# -----------------------------------------------------------------------------


def test_parse_workflow_from_dict():
    """Test parsing a workflow from a dictionary."""
    data = {
        "name": "Test Workflow",
        "description": "A test workflow",
        "steps": [
            {
                "id": "step1",
                "skill": "using-slack",
                "prompt": "Send a message",
            }
        ],
    }

    workflow = parse_workflow(data)

    assert workflow.name == "Test Workflow"
    assert workflow.description == "A test workflow"
    assert len(workflow.steps) == 1
    assert workflow.steps[0].id == "step1"
    assert workflow.steps[0].skill == "using-slack"


def test_parse_workflow_from_yaml_string():
    """Test parsing a workflow from a YAML string."""
    yaml_str = """
name: YAML Workflow
steps:
  - id: first
    skill: using-linear
    prompt: Create an issue
"""

    workflow = parse_workflow(yaml_str)

    assert workflow.name == "YAML Workflow"
    assert len(workflow.steps) == 1


def test_parse_workflow_with_trigger():
    """Test parsing a workflow with trigger configuration."""
    data = {
        "name": "Scheduled Workflow",
        "trigger": {
            "schedule": "0 9 * * 1-5",
        },
        "steps": [
            {"id": "step1", "skill": "using-slack", "prompt": "Morning update"}
        ],
    }

    workflow = parse_workflow(data)

    assert workflow.trigger is not None
    assert workflow.trigger.schedule is not None
    assert workflow.trigger.schedule.schedule == "0 9 * * 1-5"


def test_parse_workflow_with_inputs():
    """Test parsing a workflow with input parameters."""
    data = {
        "name": "Parameterized Workflow",
        "inputs": {
            "channel": {
                "type": "string",
                "default": "#general",
                "description": "Slack channel",
            },
            "count": {
                "type": "integer",
                "required": True,
            },
        },
        "steps": [
            {"id": "step1", "skill": "using-slack", "prompt": "Send to {channel}"}
        ],
    }

    workflow = parse_workflow(data)

    assert len(workflow.inputs) == 2
    channel_input = next(i for i in workflow.inputs if i.name == "channel")
    assert channel_input.type == InputType.STRING
    assert channel_input.default == "#general"


def test_parse_workflow_with_outputs():
    """Test parsing a workflow with step outputs."""
    data = {
        "name": "Output Workflow",
        "steps": [
            {
                "id": "export",
                "skill": "using-hubspot",
                "prompt": "Export deals",
                "outputs": {
                    "deals.csv": "file",
                    "count": "integer",
                },
            }
        ],
    }

    workflow = parse_workflow(data)

    assert len(workflow.steps[0].outputs) == 2
    assert workflow.steps[0].outputs["deals.csv"] == OutputType.FILE
    assert workflow.steps[0].outputs["count"] == OutputType.INTEGER


def test_parse_workflow_missing_name():
    """Test that parsing fails when name is missing."""
    data = {
        "steps": [{"id": "step1", "skill": "test", "prompt": "test"}]
    }

    with pytest.raises(WorkflowParseError):
        parse_workflow(data)


def test_parse_workflow_missing_steps():
    """Test that parsing fails when steps are missing."""
    data = {"name": "No Steps"}

    with pytest.raises(WorkflowParseError):
        parse_workflow(data)


# -----------------------------------------------------------------------------
# Validator Tests
# -----------------------------------------------------------------------------


def test_validate_workflow_valid():
    """Test validation of a valid workflow."""
    workflow = Workflow(
        name="Valid Workflow",
        steps=[
            Step(id="step1", skill="using-slack", prompt="First step"),
            Step(
                id="step2",
                skill="using-linear",
                prompt="Second step",
                depends_on=["step1"],
            ),
        ],
    )

    errors = validate_workflow(workflow)

    # Should have no errors (warnings are ok)
    actual_errors = [e for e in errors if e.severity == "error"]
    assert len(actual_errors) == 0


def test_validate_workflow_duplicate_step_ids():
    """Test validation catches duplicate step IDs."""
    workflow = Workflow(
        name="Duplicate IDs",
        steps=[
            Step(id="step1", skill="using-slack", prompt="First"),
            Step(id="step1", skill="using-linear", prompt="Second"),
        ],
    )

    errors = validate_workflow(workflow)

    assert any("Duplicate step ID" in e.message for e in errors)


def test_validate_workflow_unknown_dependency():
    """Test validation catches unknown dependencies."""
    workflow = Workflow(
        name="Unknown Dep",
        steps=[
            Step(
                id="step1",
                skill="using-slack",
                prompt="First",
                depends_on=["nonexistent"],
            ),
        ],
    )

    errors = validate_workflow(workflow)

    assert any("Unknown dependency" in e.message for e in errors)


def test_validate_workflow_cycle_detection():
    """Test validation detects cycles in dependencies."""
    workflow = Workflow(
        name="Cycle",
        steps=[
            Step(id="a", skill="test", prompt="A", depends_on=["c"]),
            Step(id="b", skill="test", prompt="B", depends_on=["a"]),
            Step(id="c", skill="test", prompt="C", depends_on=["b"]),
        ],
    )

    errors = validate_workflow(workflow)

    assert any("Cycle detected" in e.message for e in errors)


def test_validate_workflow_unknown_output_reference():
    """Test validation catches unknown output references."""
    workflow = Workflow(
        name="Unknown Ref",
        steps=[
            Step(
                id="step1",
                skill="using-slack",
                prompt="Use {nonexistent.output}",
            ),
        ],
    )

    errors = validate_workflow(workflow)

    assert any("Unknown step reference" in e.message for e in errors)


def test_validate_workflow_invalid_cron():
    """Test validation catches invalid cron expressions."""
    workflow = Workflow(
        name="Bad Cron",
        trigger=Trigger(schedule=ScheduleTrigger(schedule="invalid cron")),
        steps=[
            Step(id="step1", skill="test", prompt="Test"),
        ],
    )

    errors = validate_workflow(workflow)

    # Should detect the invalid cron expression
    assert any("trigger.schedule" in e.field for e in errors)
    assert any("Cron" in e.message or "cron" in e.message for e in errors)


# -----------------------------------------------------------------------------
# Execution Order Tests
# -----------------------------------------------------------------------------


def test_execution_order_simple():
    """Test execution order for simple linear workflow."""
    workflow = Workflow(
        name="Linear",
        steps=[
            Step(id="step3", skill="test", prompt="Third", depends_on=["step2"]),
            Step(id="step1", skill="test", prompt="First"),
            Step(id="step2", skill="test", prompt="Second", depends_on=["step1"]),
        ],
    )

    order = get_execution_order(workflow)

    assert order == ["step1", "step2", "step3"]


def test_execution_order_parallel():
    """Test execution order with parallel branches."""
    workflow = Workflow(
        name="Parallel",
        steps=[
            Step(id="start", skill="test", prompt="Start"),
            Step(id="branch_a", skill="test", prompt="Branch A", depends_on=["start"]),
            Step(id="branch_b", skill="test", prompt="Branch B", depends_on=["start"]),
            Step(id="end", skill="test", prompt="End", depends_on=["branch_a", "branch_b"]),
        ],
    )

    order = get_execution_order(workflow)

    assert order[0] == "start"
    assert order[-1] == "end"
    assert set(order[1:3]) == {"branch_a", "branch_b"}


# -----------------------------------------------------------------------------
# Resolver Tests
# -----------------------------------------------------------------------------


def test_find_workflow_by_path(tmp_path):
    """Test finding a workflow by file path."""
    workflow_file = tmp_path / "my-workflow.yaml"
    workflow_file.write_text("name: Test\nsteps:\n  - id: s1\n    skill: test\n    prompt: test")

    path = find_workflow(str(workflow_file))

    assert path == workflow_file.resolve()


def test_find_workflow_by_name(tmp_path, monkeypatch):
    """Test finding a workflow by name in local directory."""
    workflows_dir = tmp_path / ".claude" / "workflows"
    workflows_dir.mkdir(parents=True)

    workflow_file = workflows_dir / "my-workflow.yaml"
    workflow_file.write_text("name: Test\nsteps:\n  - id: s1\n    skill: test\n    prompt: test")

    path = find_workflow("my-workflow", workspace=tmp_path)

    assert path == workflow_file.resolve()


def test_find_workflow_not_found():
    """Test error when workflow not found."""
    with pytest.raises(WorkflowNotFoundError):
        find_workflow("nonexistent-workflow-12345")


def test_list_workflows(tmp_path):
    """Test listing workflows."""
    workflows_dir = tmp_path / ".claude" / "workflows"
    workflows_dir.mkdir(parents=True)

    (workflows_dir / "workflow-a.yaml").write_text("name: A\nsteps:\n  - id: s1\n    skill: t\n    prompt: t")
    (workflows_dir / "workflow-b.yaml").write_text("name: B\nsteps:\n  - id: s1\n    skill: t\n    prompt: t")

    workflows = list_workflows(workspace=tmp_path)

    assert len(workflows) == 2
    names = {w["name"] for w in workflows}
    assert names == {"workflow-a", "workflow-b"}


# -----------------------------------------------------------------------------
# Model Tests
# -----------------------------------------------------------------------------


def test_workflow_to_dict():
    """Test converting workflow to dictionary."""
    workflow = Workflow(
        name="Test",
        description="A test",
        steps=[
            Step(
                id="step1",
                skill="using-slack",
                prompt="Send message",
                outputs={"msg_id": OutputType.STRING},
            )
        ],
    )

    data = workflow.to_dict()

    assert data["name"] == "Test"
    assert data["description"] == "A test"
    assert len(data["steps"]) == 1
    assert data["steps"][0]["outputs"] == {"msg_id": "string"}


def test_step_timeout_default():
    """Test that step timeout defaults to 300 seconds."""
    step = Step(id="test", skill="test", prompt="test")

    assert step.timeout == 300


def test_trigger_type_detection():
    """Test trigger type property."""
    schedule_trigger = Trigger(schedule=ScheduleTrigger(schedule="0 9 * * *"))
    webhook_trigger = Trigger(webhook=WebhookTrigger(source="stripe"))
    no_trigger = Trigger()

    assert schedule_trigger.trigger_type == "schedule"
    assert webhook_trigger.trigger_type == "webhook"
    assert no_trigger.trigger_type is None


# -----------------------------------------------------------------------------
# Phase 2: Run Model Tests
# -----------------------------------------------------------------------------


from ruffly_utils.workflows import RunStatus, StepRun, WorkflowRun


def test_step_run_lifecycle():
    """Test StepRun status transitions."""
    step_run = StepRun(step_id="test_step")

    assert step_run.status == RunStatus.PENDING

    step_run.start()
    assert step_run.status == RunStatus.RUNNING
    assert step_run.started_at is not None

    step_run.complete({"result": "success"})
    assert step_run.status == RunStatus.SUCCESS
    assert step_run.ended_at is not None
    assert step_run.duration_seconds is not None
    assert step_run.outputs == {"result": "success"}


def test_step_run_failure():
    """Test StepRun failure."""
    step_run = StepRun(step_id="test_step")
    step_run.start()
    step_run.fail("Something went wrong")

    assert step_run.status == RunStatus.FAILED
    assert step_run.error == "Something went wrong"


def test_workflow_run_lifecycle():
    """Test WorkflowRun status transitions."""
    workflow_run = WorkflowRun(
        workflow_name="test-workflow",
        run_id="2025-01-20T08-00-00",
        workflow_path="/path/to/workflow.yaml",
        workspace="/path/to/workspace",
    )

    assert workflow_run.status == RunStatus.PENDING

    workflow_run.start()
    assert workflow_run.status == RunStatus.RUNNING

    workflow_run.complete()
    assert workflow_run.status == RunStatus.SUCCESS
    assert workflow_run.duration_seconds is not None


def test_workflow_run_to_dict_from_dict():
    """Test WorkflowRun serialization round-trip."""
    workflow_run = WorkflowRun(
        workflow_name="test-workflow",
        run_id="2025-01-20T08-00-00",
        workflow_path="/path/to/workflow.yaml",
        workspace="/path/to/workspace",
        inputs={"key": "value"},
    )

    # Add a step run
    step_run = StepRun(step_id="step1")
    step_run.start()
    step_run.complete({"output": "data"})
    workflow_run.step_runs["step1"] = step_run

    # Serialize
    data = workflow_run.to_dict()

    # Deserialize
    restored = WorkflowRun.from_dict(data)

    assert restored.workflow_name == workflow_run.workflow_name
    assert restored.run_id == workflow_run.run_id
    assert restored.inputs == workflow_run.inputs
    assert "step1" in restored.step_runs
    assert restored.step_runs["step1"].outputs == {"output": "data"}


def test_workflow_run_get_completed_steps():
    """Test getting completed steps."""
    workflow_run = WorkflowRun(
        workflow_name="test",
        run_id="test-run",
        workflow_path="/path",
        workspace="/workspace",
    )

    step1 = StepRun(step_id="step1")
    step1.status = RunStatus.SUCCESS

    step2 = StepRun(step_id="step2")
    step2.status = RunStatus.FAILED

    step3 = StepRun(step_id="step3")
    step3.status = RunStatus.PENDING

    workflow_run.step_runs = {"step1": step1, "step2": step2, "step3": step3}

    completed = workflow_run.get_completed_steps()
    assert completed == ["step1"]

    failed = workflow_run.get_failed_step()
    assert failed == "step2"


# -----------------------------------------------------------------------------
# Phase 2: Context Tests
# -----------------------------------------------------------------------------


from ruffly_utils.workflows.context import extract_outputs_from_response


def test_extract_outputs_from_response():
    """Test extracting outputs from Claude's response."""
    response = """
I've completed the task.

<workflow-outputs>
{"row_count": 42, "status": "success"}
</workflow-outputs>
"""

    step = Step(
        id="test",
        skill="test",
        prompt="test",
        outputs={"row_count": OutputType.INTEGER, "status": OutputType.STRING},
    )

    outputs = extract_outputs_from_response(response, step, Path("/tmp"))

    assert outputs["row_count"] == 42
    assert outputs["status"] == "success"


def test_extract_outputs_no_block():
    """Test extraction when no output block present."""
    response = "Just some text without outputs."

    step = Step(id="test", skill="test", prompt="test")

    outputs = extract_outputs_from_response(response, step, Path("/tmp"))

    assert outputs == {}


# -----------------------------------------------------------------------------
# Phase 3: Trigger Data and Integration Tests
# -----------------------------------------------------------------------------


from ruffly_utils.workflows.context import (
    get_trigger_data,
    extract_from_path,
    WorkflowContext,
)


def test_extract_from_path_simple():
    """Test extracting value from nested dict with simple path."""
    data = {"name": "John", "age": 30}

    assert extract_from_path(data, "name") == "John"
    assert extract_from_path(data, "age") == 30
    assert extract_from_path(data, "missing") is None


def test_extract_from_path_nested():
    """Test extracting value from nested dict with dot notation."""
    data = {
        "data": {
            "object": {
                "customer": "cus_123",
                "amount_paid": 9999,
            }
        }
    }

    assert extract_from_path(data, "data.object.customer") == "cus_123"
    assert extract_from_path(data, "data.object.amount_paid") == 9999
    assert extract_from_path(data, "data.object.missing") is None
    assert extract_from_path(data, "data.missing.path") is None


def test_get_trigger_data_from_env():
    """Test get_trigger_data reads from environment variable."""
    import json

    # Save original
    original = os.environ.get("WORKFLOW_TRIGGER_DATA")

    try:
        # Set test data
        test_data = {"event": "payment.success", "amount": 100}
        os.environ["WORKFLOW_TRIGGER_DATA"] = json.dumps(test_data)

        result = get_trigger_data()
        assert result == test_data

        # Test with no env var
        del os.environ["WORKFLOW_TRIGGER_DATA"]
        result = get_trigger_data()
        assert result == {}

    finally:
        # Restore original
        if original:
            os.environ["WORKFLOW_TRIGGER_DATA"] = original
        elif "WORKFLOW_TRIGGER_DATA" in os.environ:
            del os.environ["WORKFLOW_TRIGGER_DATA"]


def test_workflow_context_trigger_interpolation(tmp_path):
    """Test {trigger.*} variable interpolation in prompts."""
    # Create a simple workflow with trigger reference
    workflow = Workflow(
        name="test-trigger",
        steps=[
            Step(
                id="process",
                skill="test",
                prompt="Process customer {trigger.data.customer_id} for amount {trigger.data.amount}",
            )
        ],
    )

    run = WorkflowRun(
        workflow_name="test-trigger",
        run_id="test-run",
        workflow_path="/path",
        workspace=str(tmp_path),
    )

    trigger_data = {
        "data": {
            "customer_id": "cus_abc123",
            "amount": 500,
        }
    }

    context = WorkflowContext(
        workflow=workflow,
        run=run,
        workspace=tmp_path,
        output_dir=tmp_path,
        trigger_data=trigger_data,
    )

    step = workflow.steps[0]
    interpolated = context.interpolate_prompt(step)

    assert "cus_abc123" in interpolated
    assert "500" in interpolated
    assert "{trigger." not in interpolated


def test_workflow_context_mixed_interpolation(tmp_path):
    """Test interpolation with inputs, step outputs, and trigger data."""
    workflow = Workflow(
        name="test-mixed",
        inputs=[Input(name="project", description="Project name", type=InputType.STRING)],
        steps=[
            Step(
                id="step1",
                skill="test",
                prompt="First step",
                outputs={"result": OutputType.STRING},
            ),
            Step(
                id="step2",
                skill="test",
                prompt="Project: {input.project}, Result: {step1.result}, Event: {trigger.event}",
                depends_on=["step1"],
            ),
        ],
    )

    run = WorkflowRun(
        workflow_name="test-mixed",
        run_id="test-run",
        workflow_path="/path",
        workspace=str(tmp_path),
        inputs={"project": "MyProject"},
    )

    trigger_data = {"event": "webhook.received"}

    context = WorkflowContext(
        workflow=workflow,
        run=run,
        workspace=tmp_path,
        output_dir=tmp_path,
        trigger_data=trigger_data,
    )

    # Simulate step1 output
    context.set_step_outputs("step1", {"result": "OK"})

    step2 = workflow.steps[1]
    interpolated = context.interpolate_prompt(step2)

    assert "MyProject" in interpolated
    assert "OK" in interpolated
    assert "webhook.received" in interpolated


# -----------------------------------------------------------------------------
# Phase 3: Scheduler Workflow Integration Tests
# -----------------------------------------------------------------------------


from ruffly_utils.scheduler.models import Schedule, ScheduleType


def test_schedule_is_workflow_detection():
    """Test is_workflow property detects workflow files."""
    # Prompt file
    prompt_schedule = Schedule(
        id="test-prompt",
        schedule_type=ScheduleType.CRON,
        schedule="0 9 * * *",
        workspace_path="/workspace",
        prompt_file="prompts/report.md",
    )
    assert prompt_schedule.is_workflow is False

    # YAML workflow file
    yaml_schedule = Schedule(
        id="test-workflow",
        schedule_type=ScheduleType.CRON,
        schedule="0 9 * * *",
        workspace_path="/workspace",
        prompt_file="workflows/sync.yaml",
    )
    assert yaml_schedule.is_workflow is True

    # YML workflow file
    yml_schedule = Schedule(
        id="test-workflow-yml",
        schedule_type=ScheduleType.CRON,
        schedule="0 9 * * *",
        workspace_path="/workspace",
        prompt_file="workflows/sync.yml",
    )
    assert yml_schedule.is_workflow is True


def test_schedule_workflow_inputs():
    """Test schedule with workflow inputs."""
    schedule = Schedule(
        id="test-workflow",
        schedule_type=ScheduleType.CRON,
        schedule="0 9 * * *",
        workspace_path="/workspace",
        prompt_file="workflows/sync.yaml",
        workflow_inputs={"week_offset": 0, "notify": True},
    )

    assert schedule.workflow_inputs == {"week_offset": 0, "notify": True}

    # Test serialization
    data = schedule.to_dict()
    assert data["workflow_inputs"] == {"week_offset": 0, "notify": True}

    # Test deserialization
    restored = Schedule.from_dict(data)
    assert restored.workflow_inputs == {"week_offset": 0, "notify": True}


def test_schedule_workflow_inputs_empty_not_serialized():
    """Test that empty workflow_inputs is not included in serialization."""
    schedule = Schedule(
        id="test-prompt",
        schedule_type=ScheduleType.CRON,
        schedule="0 9 * * *",
        workspace_path="/workspace",
        prompt_file="prompts/report.md",
    )

    data = schedule.to_dict()
    assert "workflow_inputs" not in data
