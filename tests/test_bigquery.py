"""Tests for the BigQuery CLI wrapper."""

import json
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.bigquery.bq_utils import (
    cli,
    output,
    error_exit,
    get_default_project,
    set_default_project,
    run_bq,
    run_bq_raw,
    get_project,
)


class TestHelpers:
    """Tests for helper functions."""

    def test_output_json(self, capsys):
        """Should print data as formatted JSON."""
        data = {"status": "ok", "count": 42}
        output(data)
        captured = capsys.readouterr()
        result = json.loads(captured.out)
        assert result["status"] == "ok"
        assert result["count"] == 42

    def test_output_handles_special_types(self, capsys):
        """Should handle non-serializable types via default=str."""
        from datetime import datetime
        data = {"timestamp": datetime(2025, 1, 1, 12, 0)}
        output(data)
        captured = capsys.readouterr()
        result = json.loads(captured.out)
        assert "2025" in result["timestamp"]

    def test_error_exit_prints_to_stderr(self, capsys):
        """Should print error JSON to stderr and exit."""
        with pytest.raises(SystemExit) as exc_info:
            error_exit("Test error", code=1)
        assert exc_info.value.code == 1
        captured = capsys.readouterr()
        result = json.loads(captured.err)
        assert result["error"] == "Test error"


class TestProjectManagement:
    """Tests for project configuration."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    def test_get_default_project_success(self, mock_run):
        """Should retrieve project from ruffly-credentials."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='{"value": "my-project-123", "store": "keychain"}',
        )
        project = get_default_project()
        assert project == "my-project-123"

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    def test_get_default_project_not_found(self, mock_run):
        """Should return None when no project stored."""
        mock_run.return_value = MagicMock(returncode=1, stdout="")
        project = get_default_project()
        assert project is None

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    def test_get_default_project_invalid_json(self, mock_run):
        """Should return None for invalid JSON response."""
        mock_run.return_value = MagicMock(returncode=0, stdout="not json")
        project = get_default_project()
        assert project is None

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    def test_set_default_project_success(self, mock_run):
        """Should store project in ruffly-credentials."""
        mock_run.return_value = MagicMock(returncode=0)
        set_default_project("new-project")
        mock_run.assert_called_once()
        call_args = mock_run.call_args[0][0]
        assert "ruffly-credentials" in call_args
        assert "set" in call_args
        assert "new-project" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.get_default_project")
    def test_get_project_with_explicit(self, mock_default):
        """Should use explicitly provided project."""
        mock_default.return_value = "default-project"
        project = get_project("explicit-project")
        assert project == "explicit-project"
        mock_default.assert_not_called()

    @patch("ruffly_utils.bigquery.bq_utils.get_default_project")
    def test_get_project_falls_back_to_default(self, mock_default):
        """Should use stored default if no explicit project."""
        mock_default.return_value = "stored-project"
        project = get_project(None)
        assert project == "stored-project"

    @patch("ruffly_utils.bigquery.bq_utils.get_default_project")
    def test_get_project_exits_when_none(self, mock_default):
        """Should exit with error when no project available."""
        mock_default.return_value = None
        with pytest.raises(SystemExit):
            get_project(None)


class TestRunBqCommand:
    """Tests for the run_bq helper."""

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    def test_run_bq_success(self, mock_run):
        """Should parse JSON output from bq command."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout='[{"id": "123", "name": "test"}]',
            stderr="",
        )
        result = run_bq(["ls"], project="my-project")
        assert result == [{"id": "123", "name": "test"}]

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    def test_run_bq_with_project(self, mock_run):
        """Should pass project_id flag to bq."""
        mock_run.return_value = MagicMock(returncode=0, stdout="{}", stderr="")
        run_bq(["query", "SELECT 1"], project="test-project")
        call_args = mock_run.call_args[0][0]
        assert "--project_id" in call_args
        assert "test-project" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    def test_run_bq_non_json_output(self, mock_run):
        """Should wrap non-JSON output in raw_output field."""
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="Dataset created successfully",
            stderr="",
        )
        result = run_bq(["mk", "--dataset", "test"])
        assert result == {"raw_output": "Dataset created successfully"}

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    def test_run_bq_empty_output(self, mock_run):
        """Should return empty dict for empty output."""
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")
        result = run_bq(["rm", "-t", "test"])
        assert result == {}

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    def test_run_bq_command_failure(self, mock_run):
        """Should exit on non-zero return code."""
        mock_run.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="Error: Table not found",
        )
        with pytest.raises(SystemExit):
            run_bq(["show", "nonexistent"])

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    def test_run_bq_command_not_found(self, mock_run):
        """Should exit with helpful message if bq not installed."""
        mock_run.side_effect = FileNotFoundError()
        with pytest.raises(SystemExit):
            run_bq(["version"])


class TestConfigCommands:
    """Tests for config subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.bigquery.bq_utils.set_default_project")
    def test_config_set_project(self, mock_set):
        """Should set default project."""
        result = self.runner.invoke(cli, ["config", "set-project", "my-project"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["set"] is True
        assert data["project"] == "my-project"
        mock_set.assert_called_once_with("my-project")

    @patch("ruffly_utils.bigquery.bq_utils.get_default_project")
    def test_config_show(self, mock_get):
        """Should show current configuration."""
        mock_get.return_value = "configured-project"
        result = self.runner.invoke(cli, ["config", "show"])
        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["default_project"] == "configured-project"


class TestQueryCommand:
    """Tests for the query command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_query_basic(self, mock_get_project, mock_run):
        """Should run a SQL query."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = [{"count": 42}]

        result = self.runner.invoke(cli, ["query", "SELECT COUNT(*) FROM test"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data == [{"count": 42}]

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_query_dry_run(self, mock_get_project, mock_run):
        """Should validate query without executing."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = {"totalBytesProcessed": "1024"}

        result = self.runner.invoke(cli, ["query", "SELECT 1", "--dry-run"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True
        assert data["valid"] is True

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_query_with_max_rows(self, mock_get_project, mock_run):
        """Should respect max-rows option."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = []

        self.runner.invoke(cli, ["query", "SELECT 1", "--max-rows", "500"])

        call_args = mock_run.call_args[0][0]
        assert "--max_rows" in call_args
        assert "500" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_query_legacy_sql(self, mock_get_project, mock_run):
        """Should support legacy SQL dialect."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = []

        self.runner.invoke(cli, ["query", "SELECT 1", "--use-legacy-sql"])

        call_args = mock_run.call_args[0][0]
        assert "--use_legacy_sql" in call_args


class TestDatasetsCommands:
    """Tests for datasets subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_datasets_list(self, mock_get_project, mock_run):
        """Should list datasets."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = [{"datasetId": "dataset1"}, {"datasetId": "dataset2"}]

        result = self.runner.invoke(cli, ["datasets", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_datasets_list_all(self, mock_get_project, mock_run):
        """Should list all datasets with --all flag."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = []

        self.runner.invoke(cli, ["datasets", "list", "--all"])

        call_args = mock_run.call_args[0][0]
        assert "--all" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_datasets_create(self, mock_get_project, mock_run):
        """Should create a dataset."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        result = self.runner.invoke(cli, [
            "datasets", "create", "new_dataset", "-d", "Test description"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["dataset_id"] == "new_dataset"

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_datasets_create_with_location(self, mock_get_project, mock_run):
        """Should create dataset with specified location."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        self.runner.invoke(cli, [
            "datasets", "create", "new_dataset", "--location", "EU"
        ])

        call_args = mock_run.call_args[0][0]
        assert "--location" in call_args
        assert "EU" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_datasets_delete(self, mock_get_project, mock_run):
        """Should delete a dataset."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        result = self.runner.invoke(cli, ["datasets", "delete", "old_dataset", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["deleted"] is True

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_datasets_delete_recursive(self, mock_get_project, mock_run):
        """Should recursively delete dataset with --recursive."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        self.runner.invoke(cli, ["datasets", "delete", "dataset", "--recursive", "--confirm"])

        call_args = mock_run.call_args[0][0]
        assert "-r" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_datasets_delete_dry_run(self, mock_get_project, mock_run):
        """Should preview dataset deletion with --dry-run."""
        mock_get_project.return_value = "test-project"

        result = self.runner.invoke(cli, ["datasets", "delete", "old_dataset", "--dry-run"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True
        # run_bq_raw should not be called
        mock_run.assert_not_called()

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_datasets_show(self, mock_get_project, mock_run):
        """Should show dataset information."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = {"datasetReference": {"datasetId": "my_dataset"}}

        result = self.runner.invoke(cli, ["datasets", "show", "my_dataset"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "datasetReference" in data


class TestTablesCommands:
    """Tests for tables subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_tables_list(self, mock_get_project, mock_run):
        """Should list tables in a dataset."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = [{"tableId": "table1"}, {"tableId": "table2"}]

        result = self.runner.invoke(cli, ["tables", "list", "my_dataset"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_tables_show(self, mock_get_project, mock_run):
        """Should show table information."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = {"tableReference": {"tableId": "my_table"}}

        result = self.runner.invoke(cli, ["tables", "show", "dataset.my_table"])

        assert result.exit_code == 0

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_tables_show_with_project_prefix(self, mock_get_project, mock_run):
        """Should handle table ref with project prefix."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = {}

        self.runner.invoke(cli, ["tables", "show", "other-project:dataset.table"])

        call_args = mock_run.call_args[0][0]
        # Should not double-add project prefix
        assert "other-project:dataset.table" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_tables_head(self, mock_get_project, mock_run):
        """Should preview table rows."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = [{"col1": "a"}, {"col1": "b"}]

        result = self.runner.invoke(cli, ["tables", "head", "dataset.table", "-n", "5"])

        assert result.exit_code == 0
        call_args = mock_run.call_args[0][0]
        assert "-n" in call_args
        assert "5" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_tables_create(self, mock_get_project, mock_run):
        """Should create a table."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        result = self.runner.invoke(cli, [
            "tables", "create", "dataset.new_table",
            "-s", "name:STRING,age:INT64"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_tables_delete(self, mock_get_project, mock_run):
        """Should delete a table."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        result = self.runner.invoke(cli, ["tables", "delete", "dataset.old_table", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["deleted"] is True

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_tables_delete_dry_run(self, mock_get_project, mock_run):
        """Should preview table deletion with --dry-run."""
        mock_get_project.return_value = "test-project"

        result = self.runner.invoke(cli, ["tables", "delete", "dataset.table", "--dry-run"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True
        mock_run.assert_not_called()

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_tables_delete_protected(self, mock_get_project, mock_run):
        """Should block deletion of protected table."""
        mock_get_project.return_value = "test-project"

        result = self.runner.invoke(cli, ["tables", "delete", "production.users"])

        assert result.exit_code == 2
        data = json.loads(result.output)
        assert data["status"] == "protected_resource"
        mock_run.assert_not_called()

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_tables_schema(self, mock_get_project, mock_run):
        """Should get table schema."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = [{"name": "col1", "type": "STRING"}]

        result = self.runner.invoke(cli, ["tables", "schema", "dataset.table"])

        assert result.exit_code == 0


class TestJobsCommands:
    """Tests for jobs subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_jobs_list(self, mock_get_project, mock_run):
        """Should list recent jobs."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = [{"jobId": "job1"}, {"jobId": "job2"}]

        result = self.runner.invoke(cli, ["jobs", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_jobs_list_with_limit(self, mock_get_project, mock_run):
        """Should limit job list results."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = []

        self.runner.invoke(cli, ["jobs", "list", "--limit", "50"])

        call_args = mock_run.call_args[0][0]
        assert "-n" in call_args
        assert "50" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_jobs_show(self, mock_get_project, mock_run):
        """Should show job information."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = {"jobReference": {"jobId": "bqjob_123"}}

        result = self.runner.invoke(cli, ["jobs", "show", "bqjob_123"])

        assert result.exit_code == 0

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_jobs_cancel(self, mock_get_project, mock_run):
        """Should cancel a running job."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        result = self.runner.invoke(cli, ["jobs", "cancel", "bqjob_123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["cancelled"] is True


class TestDataCommands:
    """Tests for data subcommands."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_data_load_csv(self, mock_get_project, mock_run):
        """Should load CSV data into table."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        result = self.runner.invoke(cli, [
            "data", "load", "dataset.table", "data.csv"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["loaded"] is True
        assert data["format"] == "csv"

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_data_load_json(self, mock_get_project, mock_run):
        """Should load JSON data with correct format."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        self.runner.invoke(cli, [
            "data", "load", "dataset.table", "data.json", "-f", "json"
        ])

        call_args = mock_run.call_args[0][0]
        assert "--source_format=NEWLINE_DELIMITED_JSON" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_data_load_replace(self, mock_get_project, mock_run):
        """Should replace existing table data."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        self.runner.invoke(cli, [
            "data", "load", "dataset.table", "data.csv", "--replace"
        ])

        call_args = mock_run.call_args[0][0]
        assert "--replace" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_data_load_skip_rows(self, mock_get_project, mock_run):
        """Should skip header rows in CSV."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        self.runner.invoke(cli, [
            "data", "load", "dataset.table", "data.csv", "--skip-rows", "1"
        ])

        call_args = mock_run.call_args[0][0]
        assert "--skip_leading_rows=1" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_data_export(self, mock_get_project, mock_run):
        """Should export table to GCS."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        result = self.runner.invoke(cli, [
            "data", "export", "dataset.table", "gs://bucket/export.csv"
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["exported"] is True

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_data_export_with_compression(self, mock_get_project, mock_run):
        """Should export with compression."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        self.runner.invoke(cli, [
            "data", "export", "dataset.table", "gs://bucket/export.csv.gz",
            "--compression", "gzip"
        ])

        call_args = mock_run.call_args[0][0]
        assert "--compression=GZIP" in call_args

    @patch("ruffly_utils.bigquery.bq_utils.run_bq_raw")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_data_insert(self, mock_get_project, mock_run):
        """Should insert rows via streaming."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = ""

        result = self.runner.invoke(cli, [
            "data", "insert", "dataset.table",
            "--rows", '[{"name":"Alice","age":30}]'
        ])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["inserted"] is True
        assert data["rows"] == 1

    def test_data_insert_invalid_json(self):
        """Should reject invalid JSON rows."""
        result = self.runner.invoke(cli, [
            "data", "insert", "dataset.table",
            "--rows", "not valid json"
        ])

        # Should exit with error
        assert result.exit_code != 0

    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_data_insert_non_array(self, mock_get_project):
        """Should reject non-array JSON."""
        mock_get_project.return_value = "test-project"

        result = self.runner.invoke(cli, [
            "data", "insert", "dataset.table",
            "--rows", '{"name":"Alice"}'
        ])

        # Should exit with error - rows must be array
        assert result.exit_code != 0


class TestInfoCommand:
    """Tests for the info command."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    @patch("ruffly_utils.bigquery.bq_utils.get_default_project")
    def test_info(self, mock_get_project, mock_run):
        """Should show BigQuery client information."""
        mock_get_project.return_value = "my-project"
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="bq 2.0.85",
        )

        result = self.runner.invoke(cli, ["info"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "bq" in data["bq_version"]
        assert data["default_project"] == "my-project"

    @patch("ruffly_utils.bigquery.bq_utils.subprocess.run")
    @patch("ruffly_utils.bigquery.bq_utils.get_default_project")
    def test_info_bq_not_installed(self, mock_get_project, mock_run):
        """Should handle bq not being installed."""
        mock_get_project.return_value = None
        mock_run.side_effect = FileNotFoundError()

        result = self.runner.invoke(cli, ["info"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["bq_version"] == "not installed"


class TestGlobalProjectOption:
    """Tests for the global --project option."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_default_project")
    def test_global_project_flag(self, mock_default, mock_run):
        """Should use global project flag for all commands."""
        mock_default.return_value = None  # No default stored
        mock_run.return_value = []

        result = self.runner.invoke(cli, [
            "--project", "explicit-project",
            "datasets", "list"
        ])

        assert result.exit_code == 0
        # run_bq is called with positional args (args, project)
        call_args = mock_run.call_args
        # project is passed as second positional arg or as keyword
        project = call_args[0][1] if len(call_args[0]) > 1 else call_args[1].get("project")
        assert project == "explicit-project"


class TestEdgeCases:
    """Tests for edge cases and error handling."""

    def setup_method(self):
        self.runner = CliRunner()

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_empty_results(self, mock_get_project, mock_run):
        """Should handle empty result sets."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = []

        result = self.runner.invoke(cli, ["datasets", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data == []

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_special_characters_in_query(self, mock_get_project, mock_run):
        """Should handle special characters in SQL."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = []

        query = "SELECT * FROM dataset.table WHERE name = 'O\\'Brien'"
        result = self.runner.invoke(cli, ["query", query])

        assert result.exit_code == 0

    @patch("ruffly_utils.bigquery.bq_utils.run_bq")
    @patch("ruffly_utils.bigquery.bq_utils.get_project")
    def test_large_max_rows(self, mock_get_project, mock_run):
        """Should handle large max_rows values."""
        mock_get_project.return_value = "test-project"
        mock_run.return_value = []

        result = self.runner.invoke(cli, ["query", "SELECT 1", "--max-rows", "10000"])

        assert result.exit_code == 0
