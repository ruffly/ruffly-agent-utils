#!/usr/bin/env python3
"""BigQuery CLI wrapper using the bq command-line tool.

Provides a simplified, JSON-output interface to BigQuery operations.
"""

import json
import subprocess
import sys
from typing import Optional

import click

from ruffly_utils.safety import (
    confirm_option,
    dry_run_option,
    force_option,
    run_safety_checks,
    is_protected_resource,
)
from ruffly_utils.update_check import add_update_check_to_cli

# Auth type for credential lookup (team credentials shared via 1Password)
AUTH_TYPE = "team"

# Credential name for storing default project
CREDENTIAL_NAME = "BIGQUERY_DEFAULT_PROJECT"


def output(data) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


def get_default_project() -> Optional[str]:
    """Get default project from ruffly-credentials."""
    try:
        result = subprocess.run(
            ["ruffly-credentials", "get", CREDENTIAL_NAME],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            return data.get("value")
    except (json.JSONDecodeError, KeyError, FileNotFoundError):
        pass
    return None


def set_default_project(project: str) -> None:
    """Store default project in ruffly-credentials."""
    try:
        subprocess.run(
            ["ruffly-credentials", "set", CREDENTIAL_NAME, project],
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as e:
        error_exit(f"Failed to store project: {e.stderr}")


def run_bq(args: list, project: Optional[str] = None) -> dict:
    """Run bq command and return parsed JSON output.

    Args:
        args: List of arguments to pass to bq
        project: Project ID to use (optional)

    Returns:
        Parsed JSON output from bq command
    """
    cmd = ["bq", "--format=json", "--headless"]

    if project:
        cmd.extend(["--project_id", project])

    cmd.extend(args)

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            error_msg = result.stderr.strip() or result.stdout.strip()
            error_exit(f"bq command failed: {error_msg}")

        # Parse JSON output if present
        stdout = result.stdout.strip()
        if stdout:
            try:
                return json.loads(stdout)
            except json.JSONDecodeError:
                # Some commands return non-JSON output
                return {"raw_output": stdout}
        return {}

    except FileNotFoundError:
        error_exit(
            "bq command not found. Install Google Cloud SDK:\n"
            "  brew install google-cloud-sdk"
        )


def run_bq_raw(args: list, project: Optional[str] = None) -> str:
    """Run bq command and return raw output.

    Args:
        args: List of arguments to pass to bq
        project: Project ID to use (optional)

    Returns:
        Raw stdout from bq command
    """
    cmd = ["bq", "--headless"]

    if project:
        cmd.extend(["--project_id", project])

    cmd.extend(args)

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            error_msg = result.stderr.strip() or result.stdout.strip()
            error_exit(f"bq command failed: {error_msg}")

        return result.stdout.strip()

    except FileNotFoundError:
        error_exit(
            "bq command not found. Install Google Cloud SDK:\n"
            "  brew install google-cloud-sdk"
        )


def get_project(ctx_project: Optional[str]) -> str:
    """Get project ID from context, environment, or stored default."""
    if ctx_project:
        return ctx_project

    # Try stored default
    default = get_default_project()
    if default:
        return default

    error_exit(
        "No project specified. Either:\n"
        "  - Use --project flag\n"
        "  - Run: ruffly-bigquery config set-project <project-id>\n"
        "  - Set GOOGLE_CLOUD_PROJECT environment variable"
    )


# --- CLI ---

@click.group()
@click.option("--project", "-p", help="Google Cloud project ID")
@click.pass_context
def cli(ctx, project: Optional[str]):
    """BigQuery CLI for data warehouse operations.

    A wrapper around the bq command with JSON output.
    """
    ctx.ensure_object(dict)
    ctx.obj["project"] = project


# Add update check after commands complete
add_update_check_to_cli(cli)


# --- Config commands ---

@cli.group()
def config():
    """Configuration commands."""
    pass


@config.command("set-project")
@click.argument("project_id")
def config_set_project(project_id: str):
    """Set the default project ID.

    Example:
        ruffly-bigquery config set-project my-project-123
    """
    set_default_project(project_id)
    output({"set": True, "project": project_id})


@config.command("show")
def config_show():
    """Show current configuration."""
    project = get_default_project()
    output({
        "default_project": project,
    })


# --- Query commands ---

@cli.command("query")
@click.argument("sql")
@click.option("--dry-run", is_flag=True, help="Validate query without running")
@click.option("--max-rows", "-n", default=100, help="Maximum rows to return")
@click.option("--use-legacy-sql", is_flag=True, help="Use legacy SQL dialect")
@click.pass_context
def query(ctx, sql: str, dry_run: bool, max_rows: int, use_legacy_sql: bool):
    """Run a SQL query.

    Examples:
        ruffly-bigquery query "SELECT * FROM dataset.table LIMIT 10"
        ruffly-bigquery query "SELECT COUNT(*) FROM dataset.table" --dry-run
    """
    project = get_project(ctx.obj.get("project"))

    args = ["query"]

    if dry_run:
        args.append("--dry_run")

    args.extend(["--max_rows", str(max_rows)])

    if use_legacy_sql:
        args.append("--use_legacy_sql")
    else:
        args.append("--nouse_legacy_sql")

    args.append(sql)

    result = run_bq(args, project)

    if dry_run:
        # Dry run returns statistics
        output({
            "dry_run": True,
            "valid": True,
            "statistics": result,
        })
    else:
        output(result)


# --- Dataset commands ---

@cli.group()
def datasets():
    """Manage datasets."""
    pass


@datasets.command("list")
@click.option("--all", "-a", "show_all", is_flag=True, help="Show all datasets")
@click.pass_context
def datasets_list(ctx, show_all: bool):
    """List datasets in the project.

    Example:
        ruffly-bigquery datasets list
    """
    project = get_project(ctx.obj.get("project"))

    args = ["ls"]
    if show_all:
        args.append("--all")

    result = run_bq(args, project)
    output(result)


@datasets.command("create")
@click.argument("dataset_id")
@click.option("--description", "-d", help="Dataset description")
@click.option("--location", "-l", default="US", help="Dataset location")
@click.pass_context
def datasets_create(ctx, dataset_id: str, description: Optional[str], location: str):
    """Create a new dataset.

    Example:
        ruffly-bigquery datasets create my_dataset -d "My dataset description"
    """
    project = get_project(ctx.obj.get("project"))

    args = ["mk", "--dataset"]

    if description:
        args.extend(["--description", description])

    args.extend(["--location", location])
    args.append(f"{project}:{dataset_id}")

    run_bq_raw(args, project)
    output({
        "created": True,
        "dataset_id": dataset_id,
        "project": project,
        "location": location,
    })


@datasets.command("delete")
@click.argument("dataset_id")
@click.option("--recursive", "-r", is_flag=True, help="Delete all tables in dataset")
@dry_run_option
@confirm_option
@force_option
@click.pass_context
def datasets_delete(ctx, dataset_id: str, recursive: bool, dry_run: bool, confirm: bool, force: bool):
    """Delete a dataset.

    Example:
        ruffly-bigquery datasets delete my_dataset
        ruffly-bigquery datasets delete my_dataset --recursive
        ruffly-bigquery datasets delete my_dataset --dry-run
    """
    project = get_project(ctx.obj.get("project"))

    # Check protected resource names
    if is_protected_resource(dataset_id) and not force:
        output({
            "status": "protected_resource",
            "message": f"Dataset '{dataset_id}' appears to be protected. Pass --force to override.",
            "dataset_id": dataset_id,
        })
        sys.exit(2)

    # Prepare affected items for safety checks
    affected_items = [{"id": dataset_id, "project": project, "type": "dataset"}]

    blocked = run_safety_checks(
        operation="delete",
        resource_type="dataset",
        tool="ruffly-bigquery",
        affected_items=affected_items,
        resource_name=dataset_id,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
    )

    if blocked:
        output(blocked)
        sys.exit(0 if blocked.get("dry_run") else 2)

    args = ["rm", "-d", "-f"]  # -f to skip bq confirmation prompt

    if recursive:
        args.append("-r")

    args.append(f"{project}:{dataset_id}")

    run_bq_raw(args, project)
    output({
        "deleted": True,
        "dataset_id": dataset_id,
        "project": project,
    })


@datasets.command("show")
@click.argument("dataset_id")
@click.pass_context
def datasets_show(ctx, dataset_id: str):
    """Show dataset information.

    Example:
        ruffly-bigquery datasets show my_dataset
    """
    project = get_project(ctx.obj.get("project"))

    args = ["show", f"{project}:{dataset_id}"]
    result = run_bq(args, project)
    output(result)


# --- Table commands ---

@cli.group()
def tables():
    """Manage tables."""
    pass


@tables.command("list")
@click.argument("dataset_id")
@click.pass_context
def tables_list(ctx, dataset_id: str):
    """List tables in a dataset.

    Example:
        ruffly-bigquery tables list my_dataset
    """
    project = get_project(ctx.obj.get("project"))

    args = ["ls", f"{project}:{dataset_id}"]
    result = run_bq(args, project)
    output(result)


@tables.command("show")
@click.argument("table_ref")
@click.pass_context
def tables_show(ctx, table_ref: str):
    """Show table schema and information.

    TABLE_REF format: dataset.table or project:dataset.table

    Example:
        ruffly-bigquery tables show my_dataset.my_table
    """
    project = get_project(ctx.obj.get("project"))

    # If no project in table_ref, add it
    if ":" not in table_ref:
        table_ref = f"{project}:{table_ref}"

    args = ["show", table_ref]
    result = run_bq(args, project)
    output(result)


@tables.command("head")
@click.argument("table_ref")
@click.option("--rows", "-n", default=10, help="Number of rows to show")
@click.pass_context
def tables_head(ctx, table_ref: str, rows: int):
    """Preview rows from a table.

    TABLE_REF format: dataset.table or project:dataset.table

    Example:
        ruffly-bigquery tables head my_dataset.my_table
        ruffly-bigquery tables head my_dataset.my_table -n 50
    """
    project = get_project(ctx.obj.get("project"))

    # If no project in table_ref, add it
    if ":" not in table_ref:
        table_ref = f"{project}:{table_ref}"

    args = ["head", "-n", str(rows), table_ref]
    result = run_bq(args, project)
    output(result)


@tables.command("create")
@click.argument("table_ref")
@click.option("--schema", "-s", help="Schema as JSON or field:type,field:type")
@click.option("--description", "-d", help="Table description")
@click.pass_context
def tables_create(ctx, table_ref: str, schema: Optional[str], description: Optional[str]):
    """Create a new table.

    TABLE_REF format: dataset.table or project:dataset.table

    Examples:
        ruffly-bigquery tables create my_dataset.my_table -s "name:STRING,age:INT64"
        ruffly-bigquery tables create my_dataset.my_table -s schema.json
    """
    project = get_project(ctx.obj.get("project"))

    # If no project in table_ref, add it
    if ":" not in table_ref:
        table_ref = f"{project}:{table_ref}"

    args = ["mk", "--table"]

    if description:
        args.extend(["--description", description])

    if schema:
        args.append(f"{table_ref}:{schema}")
    else:
        args.append(table_ref)

    run_bq_raw(args, project)

    # Parse table ref for output
    parts = table_ref.replace(":", ".").split(".")
    output({
        "created": True,
        "table_ref": table_ref,
        "project": project,
    })


@tables.command("delete")
@click.argument("table_ref")
@dry_run_option
@confirm_option
@force_option
@click.pass_context
def tables_delete(ctx, table_ref: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a table.

    TABLE_REF format: dataset.table or project:dataset.table

    Example:
        ruffly-bigquery tables delete my_dataset.my_table
        ruffly-bigquery tables delete my_dataset.my_table --dry-run
    """
    project = get_project(ctx.obj.get("project"))

    # If no project in table_ref, add it
    if ":" not in table_ref:
        table_ref = f"{project}:{table_ref}"

    # Check protected resource names
    if is_protected_resource(table_ref) and not force:
        output({
            "status": "protected_resource",
            "message": f"Table '{table_ref}' appears to be protected. Pass --force to override.",
            "table_ref": table_ref,
        })
        sys.exit(2)

    # Prepare affected items for safety checks
    affected_items = [{"id": table_ref, "type": "table"}]

    blocked = run_safety_checks(
        operation="delete",
        resource_type="table",
        tool="ruffly-bigquery",
        affected_items=affected_items,
        resource_name=table_ref,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
    )

    if blocked:
        output(blocked)
        sys.exit(0 if blocked.get("dry_run") else 2)

    args = ["rm", "-t", "-f", table_ref]  # -f to skip bq confirmation prompt
    run_bq_raw(args, project)
    output({
        "deleted": True,
        "table_ref": table_ref,
    })


@tables.command("schema")
@click.argument("table_ref")
@click.pass_context
def tables_schema(ctx, table_ref: str):
    """Get table schema.

    TABLE_REF format: dataset.table or project:dataset.table

    Example:
        ruffly-bigquery tables schema my_dataset.my_table
    """
    project = get_project(ctx.obj.get("project"))

    # If no project in table_ref, add it
    if ":" not in table_ref:
        table_ref = f"{project}:{table_ref}"

    args = ["show", "--schema", table_ref]
    result = run_bq(args, project)
    output(result)


# --- Job commands ---

@cli.group()
def jobs():
    """Manage jobs."""
    pass


@jobs.command("list")
@click.option("--all", "-a", "show_all", is_flag=True, help="Show all jobs")
@click.option("--limit", "-n", default=10, help="Maximum number of jobs")
@click.pass_context
def jobs_list(ctx, show_all: bool, limit: int):
    """List recent jobs.

    Example:
        ruffly-bigquery jobs list
        ruffly-bigquery jobs list --all -n 50
    """
    project = get_project(ctx.obj.get("project"))

    args = ["ls", "-j"]

    if show_all:
        args.append("-a")

    args.extend(["-n", str(limit)])

    result = run_bq(args, project)
    output(result)


@jobs.command("show")
@click.argument("job_id")
@click.pass_context
def jobs_show(ctx, job_id: str):
    """Show job information.

    Example:
        ruffly-bigquery jobs show bqjob_r12345678_000001234567890
    """
    project = get_project(ctx.obj.get("project"))

    args = ["show", "-j", job_id]
    result = run_bq(args, project)
    output(result)


@jobs.command("cancel")
@click.argument("job_id")
@click.pass_context
def jobs_cancel(ctx, job_id: str):
    """Cancel a running job.

    Example:
        ruffly-bigquery jobs cancel bqjob_r12345678_000001234567890
    """
    project = get_project(ctx.obj.get("project"))

    args = ["cancel", job_id]
    run_bq_raw(args, project)
    output({
        "cancelled": True,
        "job_id": job_id,
    })


# --- Data commands ---

@cli.group()
def data():
    """Load and extract data."""
    pass


@data.command("load")
@click.argument("table_ref")
@click.argument("source")
@click.option("--format", "-f", "source_format",
              type=click.Choice(["csv", "json", "avro", "parquet", "orc"]),
              default="csv", help="Source data format")
@click.option("--schema", "-s", help="Schema (auto-detect if not provided)")
@click.option("--replace", is_flag=True, help="Replace existing table data")
@click.option("--append", is_flag=True, help="Append to existing table")
@click.option("--skip-rows", type=int, default=0, help="Skip header rows (CSV)")
@click.pass_context
def data_load(ctx, table_ref: str, source: str, source_format: str,
              schema: Optional[str], replace: bool, append: bool, skip_rows: int):
    """Load data into a table from file or GCS.

    SOURCE can be a local file or gs:// URI.

    Examples:
        ruffly-bigquery data load my_dataset.my_table data.csv
        ruffly-bigquery data load my_dataset.my_table gs://bucket/data.json -f json
        ruffly-bigquery data load my_dataset.my_table data.csv --replace
    """
    project = get_project(ctx.obj.get("project"))

    # If no project in table_ref, add it
    if ":" not in table_ref:
        table_ref = f"{project}:{table_ref}"

    format_map = {
        "csv": "CSV",
        "json": "NEWLINE_DELIMITED_JSON",
        "avro": "AVRO",
        "parquet": "PARQUET",
        "orc": "ORC",
    }

    args = ["load", f"--source_format={format_map[source_format]}"]

    if replace:
        args.append("--replace")
    elif append:
        args.append("--noreplace")

    if skip_rows > 0:
        args.append(f"--skip_leading_rows={skip_rows}")

    if not schema:
        args.append("--autodetect")

    args.append(table_ref)
    args.append(source)

    if schema:
        args.append(schema)

    run_bq_raw(args, project)
    output({
        "loaded": True,
        "table_ref": table_ref,
        "source": source,
        "format": source_format,
    })


@data.command("export")
@click.argument("table_ref")
@click.argument("destination")
@click.option("--format", "-f", "dest_format",
              type=click.Choice(["csv", "json", "avro", "parquet"]),
              default="csv", help="Destination data format")
@click.option("--compression", "-c",
              type=click.Choice(["gzip", "none"]),
              default="none", help="Compression type")
@click.pass_context
def data_export(ctx, table_ref: str, destination: str, dest_format: str,
                compression: str):
    """Export table data to GCS.

    DESTINATION must be a gs:// URI.

    Examples:
        ruffly-bigquery data export my_dataset.my_table gs://bucket/export.csv
        ruffly-bigquery data export my_dataset.my_table gs://bucket/export.json -f json
    """
    project = get_project(ctx.obj.get("project"))

    # If no project in table_ref, add it
    if ":" not in table_ref:
        table_ref = f"{project}:{table_ref}"

    format_map = {
        "csv": "CSV",
        "json": "NEWLINE_DELIMITED_JSON",
        "avro": "AVRO",
        "parquet": "PARQUET",
    }

    args = ["extract", f"--destination_format={format_map[dest_format]}"]

    if compression != "none":
        args.append(f"--compression={compression.upper()}")

    args.append(table_ref)
    args.append(destination)

    run_bq_raw(args, project)
    output({
        "exported": True,
        "table_ref": table_ref,
        "destination": destination,
        "format": dest_format,
    })


@data.command("insert")
@click.argument("table_ref")
@click.option("--rows", "-r", required=True, help="JSON array of rows to insert")
@click.pass_context
def data_insert(ctx, table_ref: str, rows: str):
    """Insert rows into a table (streaming insert).

    Examples:
        ruffly-bigquery data insert my_dataset.my_table -r '[{"name":"Alice","age":30}]'
    """
    project = get_project(ctx.obj.get("project"))

    # If no project in table_ref, add it
    if ":" not in table_ref:
        table_ref = f"{project}:{table_ref}"

    # Validate JSON
    try:
        row_data = json.loads(rows)
        if not isinstance(row_data, list):
            error_exit("Rows must be a JSON array")
    except json.JSONDecodeError as e:
        error_exit(f"Invalid JSON: {e}")

    # Write rows to temp file for bq insert
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
        for row in row_data:
            f.write(json.dumps(row) + '\n')
        temp_path = f.name

    try:
        args = ["insert", table_ref, temp_path]
        run_bq_raw(args, project)
        output({
            "inserted": True,
            "table_ref": table_ref,
            "rows": len(row_data),
        })
    finally:
        import os
        os.unlink(temp_path)


# --- Info command ---

@cli.command("info")
def info():
    """Show BigQuery client information."""
    # Check if bq is available
    try:
        result = subprocess.run(
            ["bq", "version"],
            capture_output=True,
            text=True,
        )
        version = result.stdout.strip() if result.returncode == 0 else "unknown"
    except FileNotFoundError:
        version = "not installed"

    project = get_default_project()

    output({
        "bq_version": version,
        "default_project": project,
    })


if __name__ == "__main__":
    cli()
