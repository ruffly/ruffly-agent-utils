"""Hookdeck webhook management CLI wrapper.

Wraps the Hookdeck CLI to provide JSON output and integration with ruffly-scheduler
for event-triggered prompt execution.
"""

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import click
import yaml

from ruffly_utils.audit import log_operation
from ruffly_utils.safety import (
    confirm_option,
    dry_run_option,
    format_destructive_result,
    run_safety_checks,
)
from ruffly_utils.update_check import add_update_check_to_cli


def output(data: Any, err: bool = False) -> None:
    """Output JSON data to stdout or stderr."""
    click.echo(json.dumps(data, indent=2, default=str), err=err)


def error(message: str, code: int = 1) -> None:
    """Output error and exit."""
    output({"error": message}, err=True)
    sys.exit(code)


def get_hookdeck_path() -> Optional[str]:
    """Get path to hookdeck CLI."""
    return shutil.which("hookdeck")


def run_hookdeck(
    args: list[str],
    capture: bool = True,
    check: bool = True,
    json_output: bool = False,
) -> subprocess.CompletedProcess:
    """Run hookdeck CLI command."""
    hookdeck = get_hookdeck_path()
    if not hookdeck:
        error("Hookdeck CLI not found. Install with: brew install hookdeck/hookdeck/hookdeck")

    cmd = [hookdeck] + args
    if json_output and "--output" not in args:
        cmd.extend(["--output", "json"])

    try:
        result = subprocess.run(
            cmd,
            capture_output=capture,
            text=True,
            check=check,
        )
        return result
    except subprocess.CalledProcessError as e:
        if capture:
            error(f"Hookdeck command failed: {e.stderr or e.stdout or str(e)}")
        raise


def parse_hookdeck_output(result: subprocess.CompletedProcess) -> Any:
    """Parse hookdeck CLI output, attempting JSON first."""
    stdout = result.stdout.strip() if result.stdout else ""

    if not stdout:
        return {"status": "success"}

    # Try JSON parse
    try:
        return json.loads(stdout)
    except json.JSONDecodeError:
        # Return as text
        return {"output": stdout}


def get_ruffly_hookdeck_dir() -> Path:
    """Get ~/.ruffly/hookdeck directory."""
    ruffly_dir = Path.home() / ".ruffly" / "hookdeck"
    ruffly_dir.mkdir(parents=True, exist_ok=True)
    return ruffly_dir


def get_triggers_file() -> Path:
    """Get triggers config file path."""
    return get_ruffly_hookdeck_dir() / "triggers.yaml"


@click.group()
@click.version_option()
def cli():
    """Hookdeck webhook management CLI.

    Wrapper around the Hookdeck CLI with JSON output and integration
    with ruffly-scheduler for event-triggered prompt execution.
    """
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


# =============================================================================
# Auth Commands
# =============================================================================


@cli.group()
def auth():
    """Authentication commands."""
    pass


@auth.command("login")
def auth_login():
    """Login to Hookdeck."""
    hookdeck = get_hookdeck_path()
    if not hookdeck:
        error("Hookdeck CLI not found. Install with: brew install hookdeck/hookdeck/hookdeck")

    # Run login interactively
    result = subprocess.run([hookdeck, "login"])
    if result.returncode == 0:
        output({"status": "success", "message": "Logged in to Hookdeck"})
    else:
        error("Login failed")


@auth.command("logout")
@click.option("--all", "logout_all", is_flag=True, help="Logout from all projects")
def auth_logout(logout_all: bool):
    """Logout from Hookdeck."""
    args = ["logout"]
    if logout_all:
        args.append("--all")

    result = run_hookdeck(args, capture=False, check=False)
    if result.returncode == 0:
        output({"status": "success", "message": "Logged out"})
    else:
        error("Logout failed")


@auth.command("status")
def auth_status():
    """Check authentication status."""
    result = run_hookdeck(["whoami"], check=False)

    if result.returncode != 0:
        output({
            "authenticated": False,
            "message": "Not logged in. Run: ruffly-hookdeck auth login",
        })
        return

    # Parse whoami output
    stdout = result.stdout.strip() if result.stdout else ""
    output({
        "authenticated": True,
        "info": stdout,
    })


@cli.command("test")
def test_connection():
    """Test Hookdeck CLI availability and auth."""
    hookdeck = get_hookdeck_path()

    if not hookdeck:
        output({
            "cli_installed": False,
            "authenticated": False,
            "message": "Hookdeck CLI not found. Install with: brew install hookdeck/hookdeck/hookdeck",
        })
        return

    # Check auth
    result = run_hookdeck(["whoami"], check=False)
    authenticated = result.returncode == 0

    output({
        "cli_installed": True,
        "cli_path": hookdeck,
        "authenticated": authenticated,
        "message": "Ready" if authenticated else "Not logged in. Run: ruffly-hookdeck auth login",
    })


# =============================================================================
# Project Commands
# =============================================================================


@cli.group()
def projects():
    """Manage Hookdeck projects."""
    pass


@projects.command("list")
def projects_list():
    """List available projects."""
    result = run_hookdeck(["project", "list"], json_output=True)
    data = parse_hookdeck_output(result)
    output(data)


@projects.command("use")
@click.argument("project_name", required=False)
@click.option("--local", is_flag=True, help="Pin project to current directory")
def projects_use(project_name: Optional[str], local: bool):
    """Switch active project."""
    args = ["project", "use"]
    if local:
        args.append("--local")

    # Run interactively if no project specified
    if not project_name:
        subprocess.run([get_hookdeck_path()] + args)
    else:
        args.append(project_name)
        result = run_hookdeck(args, check=False)
        if result.returncode == 0:
            output({"status": "success", "project": project_name})
        else:
            error(f"Failed to switch project: {result.stderr or result.stdout}")


# =============================================================================
# Connection Commands
# =============================================================================


@cli.group()
def connections():
    """Manage webhook connections."""
    pass


@connections.command("list")
@click.option("--source", help="Filter by source name")
@click.option("--destination", help="Filter by destination name")
def connections_list(source: Optional[str], destination: Optional[str]):
    """List all connections."""
    args = ["connection", "list", "--output", "json"]
    if source:
        args.extend(["--source-name", source])
    if destination:
        args.extend(["--destination-name", destination])

    result = run_hookdeck(args)
    data = parse_hookdeck_output(result)
    output(data)


@connections.command("get")
@click.argument("connection_id")
def connections_get(connection_id: str):
    """Get connection details."""
    result = run_hookdeck(["connection", "get", connection_id, "--output", "json"])
    data = parse_hookdeck_output(result)
    output(data)


@connections.command("create")
@click.option("--name", required=True, help="Connection name")
@click.option("--source-name", required=True, help="Source name")
@click.option("--destination-name", help="Destination name")
@click.option("--destination-url", help="Destination URL (for HTTP destinations)")
@click.option("--destination-type", default="cli", help="Destination type (cli, http)")
@click.option("--rate-limit", type=int, help="Rate limit for destination")
@click.option("--rate-limit-period", help="Rate limit period (second, minute, hour)")
@click.option("--dry-run", is_flag=True, help="Preview without creating")
def connections_create(
    name: str,
    source_name: str,
    destination_name: Optional[str],
    destination_url: Optional[str],
    destination_type: str,
    rate_limit: Optional[int],
    rate_limit_period: Optional[str],
    dry_run: bool,
):
    """Create a new connection."""
    args = [
        "connection", "create",
        "--name", name,
        "--source-name", source_name,
        "--destination-type", destination_type,
        "--output", "json",
    ]

    if destination_name:
        args.extend(["--destination-name", destination_name])
    if destination_url:
        args.extend(["--destination-url", destination_url])
    if rate_limit:
        args.extend(["--destination-rate-limit", str(rate_limit)])
    if rate_limit_period:
        args.extend(["--destination-rate-limit-period", rate_limit_period])
    if dry_run:
        args.append("--dry-run")

    result = run_hookdeck(args)
    data = parse_hookdeck_output(result)
    output(data)


@connections.command("delete")
@click.argument("connection_id")
@dry_run_option
@confirm_option
def connections_delete(connection_id: str, dry_run: bool, confirm: bool):
    """Delete a connection."""
    items = [{"id": connection_id}]

    blocked = run_safety_checks(
        operation="delete",
        resource_type="connection",
        tool="ruffly-hookdeck",
        affected_items=items,
        dry_run=dry_run,
        confirm=confirm,
    )
    if blocked:
        output(blocked)
        sys.exit(2 if blocked.get("status") else 0)

    result = run_hookdeck(["connection", "delete", connection_id, "--output", "json"])
    data = parse_hookdeck_output(result)

    log_operation(
        service="hookdeck",
        operation="delete",
        resource_type="connection",
        resource_id=connection_id,
    )

    output({
        **format_destructive_result("delete", "connection", items),
        "hookdeck_response": data,
    })


@connections.command("enable")
@click.argument("connection_id")
def connections_enable(connection_id: str):
    """Enable a connection."""
    result = run_hookdeck(["connection", "enable", connection_id, "--output", "json"])
    data = parse_hookdeck_output(result)
    output(data)


@connections.command("disable")
@click.argument("connection_id")
def connections_disable(connection_id: str):
    """Disable a connection."""
    result = run_hookdeck(["connection", "disable", connection_id, "--output", "json"])
    data = parse_hookdeck_output(result)
    output(data)


@connections.command("pause")
@click.argument("connection_id")
def connections_pause(connection_id: str):
    """Pause a connection (queues events)."""
    result = run_hookdeck(["connection", "pause", connection_id, "--output", "json"])
    data = parse_hookdeck_output(result)
    output(data)


@connections.command("unpause")
@click.argument("connection_id")
def connections_unpause(connection_id: str):
    """Unpause a connection."""
    result = run_hookdeck(["connection", "unpause", connection_id, "--output", "json"])
    data = parse_hookdeck_output(result)
    output(data)


# =============================================================================
# Listen Command
# =============================================================================


@cli.command("listen")
@click.argument("port", type=int)
@click.option("--source", help="Source name or '*' for all")
@click.option("--path", help="Path to forward events to")
@click.option("--output-mode", type=click.Choice(["interactive", "compact", "quiet"]),
              default="compact", help="Output mode")
@click.option("--filter-body", help="Filter events by body (JSON)")
@click.option("--filter-headers", help="Filter events by headers (JSON)")
def listen(
    port: int,
    source: Optional[str],
    path: Optional[str],
    output_mode: str,
    filter_body: Optional[str],
    filter_headers: Optional[str],
):
    """Start listening for webhooks on a local port.

    This runs the hookdeck CLI listener interactively. Events will be
    forwarded to http://localhost:PORT.

    Example:
        ruffly-hookdeck listen 3000 --source my-source --path /webhooks
    """
    hookdeck = get_hookdeck_path()
    if not hookdeck:
        error("Hookdeck CLI not found. Install with: brew install hookdeck/hookdeck/hookdeck")

    args = [hookdeck, "listen", str(port)]

    if source:
        args.append(source)
    if path:
        args.extend(["--path", path])
    if output_mode:
        args.extend(["--output", output_mode])
    if filter_body:
        args.extend(["--filter-body", filter_body])
    if filter_headers:
        args.extend(["--filter-headers", filter_headers])

    # Run interactively
    try:
        subprocess.run(args)
    except KeyboardInterrupt:
        pass


# =============================================================================
# Trigger Commands (Integration with ruffly-scheduler)
# =============================================================================


@cli.group()
def triggers():
    """Manage event-triggered schedules.

    Link Hookdeck webhook events to ruffly-scheduler prompts for
    event-driven automation.
    """
    pass


@triggers.command("create")
@click.argument("trigger_id")
@click.option("--source", required=True, help="Hookdeck source name to watch")
@click.option("--schedule-id", help="ruffly-scheduler schedule ID to trigger")
@click.option("--workflow", help="Workflow name to trigger directly (alternative to --schedule-id)")
@click.option("--workspace", help="Workspace path (required with --workflow)")
@click.option("--input-mapping", multiple=True, help="Map event field to input (input_name=event.path)")
@click.option("--filter-body", help="Filter events by body (JSON)")
@click.option("--filter-headers", help="Filter events by headers (JSON)")
@click.option("--enabled/--disabled", default=True, help="Whether trigger is active")
def triggers_create(
    trigger_id: str,
    source: str,
    schedule_id: Optional[str],
    workflow: Optional[str],
    workspace: Optional[str],
    input_mapping: tuple[str, ...],
    filter_body: Optional[str],
    filter_headers: Optional[str],
    enabled: bool,
):
    """Create a trigger linking a webhook source to a schedule or workflow.

    When events arrive at the Hookdeck source, the linked ruffly-scheduler
    schedule or workflow will be triggered.

    Examples:
        # Trigger a schedule
        ruffly-hookdeck triggers create stripe-payment \\
            --source stripe \\
            --schedule-id process-payment

        # Trigger a workflow directly
        ruffly-hookdeck triggers create stripe-payment \\
            --source stripe \\
            --workflow process-payment \\
            --workspace ~/Dev/myproject \\
            --input-mapping customer_id=data.object.customer \\
            --input-mapping amount=data.object.amount_paid
    """
    # Validate: must have schedule_id OR workflow (not both, not neither)
    if not schedule_id and not workflow:
        error("Must specify either --schedule-id or --workflow")
    if schedule_id and workflow:
        error("Cannot specify both --schedule-id and --workflow")
    if workflow and not workspace:
        error("--workspace is required when using --workflow")

    triggers_file = get_triggers_file()

    # Load existing triggers
    triggers_data = {"triggers": {}}
    if triggers_file.exists():
        with open(triggers_file) as f:
            triggers_data = yaml.safe_load(f) or {"triggers": {}}

    # Create trigger
    trigger: dict[str, Any] = {
        "source": source,
        "enabled": enabled,
        "created_at": datetime.now().isoformat(),
    }

    if schedule_id:
        trigger["schedule_id"] = schedule_id
    if workflow:
        trigger["workflow"] = workflow
        trigger["workspace"] = str(Path(workspace).expanduser().resolve())
    if input_mapping:
        # Parse input mappings: "input_name=event.path"
        mapping_dict: dict[str, str] = {}
        for mapping in input_mapping:
            if "=" not in mapping:
                error(f"Invalid input-mapping format: {mapping}. Use: input_name=event.path")
            input_name, event_path = mapping.split("=", 1)
            mapping_dict[input_name] = event_path
        trigger["input_mapping"] = mapping_dict
    if filter_body:
        trigger["filter_body"] = filter_body
    if filter_headers:
        trigger["filter_headers"] = filter_headers

    triggers_data["triggers"][trigger_id] = trigger

    # Save
    with open(triggers_file, "w") as f:
        yaml.safe_dump(triggers_data, f, default_flow_style=False)

    log_operation(
        service="hookdeck",
        operation="create",
        resource_type="trigger",
        resource_id=trigger_id,
        details={
            "source": source,
            "schedule_id": schedule_id,
            "workflow": workflow,
        },
    )

    output({
        "status": "success",
        "trigger_id": trigger_id,
        "trigger": trigger,
    })


@triggers.command("list")
def triggers_list():
    """List all triggers."""
    triggers_file = get_triggers_file()

    if not triggers_file.exists():
        output({"triggers": [], "count": 0})
        return

    with open(triggers_file) as f:
        data = yaml.safe_load(f) or {"triggers": {}}

    triggers_out = [
        {"id": tid, **tdata}
        for tid, tdata in data.get("triggers", {}).items()
    ]

    output({
        "triggers": triggers_out,
        "count": len(triggers_out),
    })


@triggers.command("get")
@click.argument("trigger_id")
def triggers_get(trigger_id: str):
    """Get trigger details."""
    triggers_file = get_triggers_file()

    if not triggers_file.exists():
        error(f"Trigger not found: {trigger_id}")

    with open(triggers_file) as f:
        data = yaml.safe_load(f) or {"triggers": {}}

    if trigger_id not in data.get("triggers", {}):
        error(f"Trigger not found: {trigger_id}")

    output({
        "id": trigger_id,
        **data["triggers"][trigger_id],
    })


@triggers.command("delete")
@click.argument("trigger_id")
@dry_run_option
@confirm_option
def triggers_delete(trigger_id: str, dry_run: bool, confirm: bool):
    """Delete a trigger."""
    triggers_file = get_triggers_file()

    if not triggers_file.exists():
        error(f"Trigger not found: {trigger_id}")

    with open(triggers_file) as f:
        data = yaml.safe_load(f) or {"triggers": {}}

    if trigger_id not in data.get("triggers", {}):
        error(f"Trigger not found: {trigger_id}")

    trigger_data = data["triggers"][trigger_id]
    items = [{"id": trigger_id, **trigger_data}]

    blocked = run_safety_checks(
        operation="delete",
        resource_type="trigger",
        tool="ruffly-hookdeck",
        affected_items=items,
        dry_run=dry_run,
        confirm=confirm,
    )
    if blocked:
        output(blocked)
        sys.exit(2 if blocked.get("status") else 0)

    del data["triggers"][trigger_id]

    with open(triggers_file, "w") as f:
        yaml.safe_dump(data, f, default_flow_style=False)

    log_operation(
        service="hookdeck",
        operation="delete",
        resource_type="trigger",
        resource_id=trigger_id,
    )

    output(format_destructive_result("delete", "trigger", items))


@triggers.command("enable")
@click.argument("trigger_id")
def triggers_enable(trigger_id: str):
    """Enable a trigger."""
    _update_trigger_enabled(trigger_id, True)


@triggers.command("disable")
@click.argument("trigger_id")
def triggers_disable(trigger_id: str):
    """Disable a trigger."""
    _update_trigger_enabled(trigger_id, False)


def _update_trigger_enabled(trigger_id: str, enabled: bool):
    """Update trigger enabled status."""
    triggers_file = get_triggers_file()

    if not triggers_file.exists():
        error(f"Trigger not found: {trigger_id}")

    with open(triggers_file) as f:
        data = yaml.safe_load(f) or {"triggers": {}}

    if trigger_id not in data.get("triggers", {}):
        error(f"Trigger not found: {trigger_id}")

    data["triggers"][trigger_id]["enabled"] = enabled

    with open(triggers_file, "w") as f:
        yaml.safe_dump(data, f, default_flow_style=False)

    log_operation(
        service="hookdeck",
        operation="enable" if enabled else "disable",
        resource_type="trigger",
        resource_id=trigger_id,
    )

    output({
        "status": "success",
        "trigger_id": trigger_id,
        "enabled": enabled,
    })


# =============================================================================
# Handler for Event-Triggered Execution
# =============================================================================


def extract_from_event_path(data: dict, path: str) -> Any:
    """Extract value from nested dict using dot notation."""
    parts = path.split(".")
    current = data
    for part in parts:
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


@cli.command("_handle-event", hidden=True)
@click.argument("trigger_id")
@click.option("--event-data", help="Event data as JSON")
def handle_event(trigger_id: str, event_data: Optional[str]):
    """Internal: Handle webhook event and trigger schedule or workflow.

    Called by the listener webhook handler when an event matches a trigger.
    """
    # Load trigger
    triggers_file = get_triggers_file()
    if not triggers_file.exists():
        error(f"Trigger not found: {trigger_id}")

    with open(triggers_file) as f:
        data = yaml.safe_load(f) or {"triggers": {}}

    if trigger_id not in data.get("triggers", {}):
        error(f"Trigger not found: {trigger_id}")

    trigger = data["triggers"][trigger_id]

    if not trigger.get("enabled", True):
        output({
            "status": "skipped",
            "reason": "trigger_disabled",
            "trigger_id": trigger_id,
        })
        return

    # Parse event data
    event_dict: dict[str, Any] = {}
    if event_data:
        try:
            event_dict = json.loads(event_data)
        except json.JSONDecodeError:
            pass

    try:
        if trigger.get("workflow"):
            # Execute workflow directly
            workflow_name = trigger["workflow"]
            workspace = trigger["workspace"]

            # Build input arguments from mapping
            input_args: list[str] = []
            input_mapping = trigger.get("input_mapping", {})
            for input_name, event_path in input_mapping.items():
                value = extract_from_event_path(event_dict, event_path)
                if value is not None:
                    input_args.extend(["--input", f"{input_name}={value}"])

            # Build command
            cmd = ["ruffly-workflow", "run", workflow_name, "--workspace", workspace] + input_args

            # Set trigger data env var
            env = {**os.environ}
            if event_data:
                env["WORKFLOW_TRIGGER_DATA"] = event_data

            result = subprocess.run(cmd, capture_output=True, text=True, env=env)

            output({
                "status": "success" if result.returncode == 0 else "error",
                "trigger_id": trigger_id,
                "workflow": workflow_name,
                "event_data": event_data,
                "workflow_output": result.stdout,
                "workflow_error": result.stderr if result.returncode != 0 else None,
            })

        elif trigger.get("schedule_id"):
            # Trigger the schedule
            schedule_id = trigger["schedule_id"]

            result = subprocess.run(
                ["ruffly-scheduler", "run", schedule_id],
                capture_output=True,
                text=True,
            )

            output({
                "status": "success" if result.returncode == 0 else "error",
                "trigger_id": trigger_id,
                "schedule_id": schedule_id,
                "event_data": event_data,
                "scheduler_output": result.stdout,
                "scheduler_error": result.stderr if result.returncode != 0 else None,
            })
        else:
            error("Trigger has no schedule_id or workflow configured")

    except FileNotFoundError as e:
        error(f"Command not found: {e}. Ensure ruffly-utils is installed.")


# =============================================================================
# Webhook Handler Server (for receiving events locally)
# =============================================================================


@cli.command("serve")
@click.option("--port", default=8765, help="Port to listen on")
@click.option("--host", default="127.0.0.1", help="Host to bind to")
def serve(port: int, host: str):
    """Start webhook handler server.

    Runs a local HTTP server that receives webhook events from Hookdeck
    and triggers linked ruffly-scheduler schedules.

    Use with 'ruffly-hookdeck listen' to forward events:
        Terminal 1: ruffly-hookdeck serve --port 8765
        Terminal 2: ruffly-hookdeck listen 8765

    Example webhook flow:
        External service -> Hookdeck -> ruffly-hookdeck serve -> ruffly-scheduler run
    """
    from http.server import HTTPServer, BaseHTTPRequestHandler

    triggers_file = get_triggers_file()

    class WebhookHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            # Read body
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8") if content_length else ""

            # Parse source from headers or path
            source = self.headers.get("X-Hookdeck-Source-Name", "unknown")

            # Parse event data
            event_dict: dict = {}
            if body:
                try:
                    event_dict = json.loads(body)
                except json.JSONDecodeError:
                    pass

            # Find matching triggers
            if triggers_file.exists():
                with open(triggers_file) as f:
                    data = yaml.safe_load(f) or {"triggers": {}}

                for tid, trigger in data.get("triggers", {}).items():
                    if trigger.get("source") == source and trigger.get("enabled", True):
                        try:
                            if trigger.get("workflow"):
                                # Execute workflow directly
                                workflow_name = trigger["workflow"]
                                workspace = trigger["workspace"]

                                # Build input arguments from mapping
                                input_args: list[str] = []
                                input_mapping = trigger.get("input_mapping", {})
                                for input_name, event_path in input_mapping.items():
                                    value = extract_from_event_path(event_dict, event_path)
                                    if value is not None:
                                        input_args.extend(["--input", f"{input_name}={value}"])

                                # Build command
                                cmd = ["ruffly-workflow", "run", workflow_name, "--workspace", workspace] + input_args

                                # Set trigger data env var
                                env = {**os.environ}
                                if body:
                                    env["WORKFLOW_TRIGGER_DATA"] = body

                                subprocess.Popen(
                                    cmd,
                                    env=env,
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL,
                                )
                                print(f"Triggered workflow: {workflow_name} (from {source})")

                            elif trigger.get("schedule_id"):
                                # Trigger the schedule
                                schedule_id = trigger["schedule_id"]
                                subprocess.Popen(
                                    ["ruffly-scheduler", "run", schedule_id],
                                    stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL,
                                )
                                print(f"Triggered schedule: {schedule_id} (from {source})")

                        except Exception as e:
                            print(f"Error triggering {tid}: {e}")

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "ok"}')

        def log_message(self, format, *args):
            print(f"[{datetime.now().isoformat()}] {format % args}")

    click.echo(f"Starting webhook handler on {host}:{port}")
    click.echo("Use 'ruffly-hookdeck listen {port}' in another terminal to forward events")
    click.echo("Press Ctrl+C to stop")

    try:
        server = HTTPServer((host, port), WebhookHandler)
        server.serve_forever()
    except KeyboardInterrupt:
        click.echo("\nStopping server...")


if __name__ == "__main__":
    cli()
