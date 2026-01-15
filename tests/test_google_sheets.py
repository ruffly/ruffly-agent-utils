"""Tests for ruffly-google-sheets CLI."""

import json
import sys
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from ruffly_utils.google_sheets.sheets_utils import (
    cli,
    error_exit,
    output,
    _parse_color,
)

# Test account for mocked API calls
TEST_ACCOUNT = "test@example.com"


@pytest.fixture
def runner():
    """Create a CLI test runner."""
    return CliRunner()


@pytest.fixture
def mock_gspread_client():
    """Create a mock gspread client."""
    client = MagicMock()
    return client


@pytest.fixture
def mock_spreadsheet():
    """Create a mock spreadsheet."""
    spreadsheet = MagicMock()
    spreadsheet.title = "Test Spreadsheet"
    spreadsheet.id = "test-spreadsheet-123"
    spreadsheet.url = "https://docs.google.com/spreadsheets/d/test-spreadsheet-123/edit"

    # Mock worksheets
    worksheet1 = MagicMock()
    worksheet1.title = "Sheet1"
    worksheet1.id = 0
    worksheet1.row_count = 1000
    worksheet1.col_count = 26

    worksheet2 = MagicMock()
    worksheet2.title = "Data"
    worksheet2.id = 123456
    worksheet2.row_count = 500
    worksheet2.col_count = 10

    spreadsheet.worksheets.return_value = [worksheet1, worksheet2]
    spreadsheet.sheet1 = worksheet1
    spreadsheet.worksheet.return_value = worksheet1

    return spreadsheet


class TestHelpers:
    """Tests for helper functions."""

    def test_output_prints_json(self, capsys):
        """Test that output prints valid JSON."""
        data = {"key": "value", "count": 42}
        output(data)
        captured = capsys.readouterr()
        assert json.loads(captured.out) == data

    def test_output_handles_non_serializable(self, capsys):
        """Test that output handles non-JSON-serializable objects."""
        from datetime import datetime

        data = {"timestamp": datetime(2025, 1, 1, 12, 0, 0)}
        output(data)
        captured = capsys.readouterr()
        result = json.loads(captured.out)
        assert "2025-01-01" in result["timestamp"]

    def test_error_exit_raises_system_exit(self):
        """Test that error_exit raises SystemExit."""
        with pytest.raises(SystemExit) as exc_info:
            error_exit("Test error")
        assert exc_info.value.code == 1

    def test_error_exit_custom_code(self):
        """Test that error_exit uses custom exit code."""
        with pytest.raises(SystemExit) as exc_info:
            error_exit("Test error", code=2)
        assert exc_info.value.code == 2

    def test_parse_color_named(self):
        """Test parsing named colors."""
        color = _parse_color("red")
        assert color is not None
        # Red color should have high red value
        assert color.red > 0.9

    def test_parse_color_hex(self):
        """Test parsing hex colors."""
        color = _parse_color("#FF0000")
        assert color is not None
        assert color.red == 1.0
        assert color.green == 0.0
        assert color.blue == 0.0

    def test_parse_color_invalid(self):
        """Test parsing invalid colors."""
        color = _parse_color("notacolor")
        assert color is None

    def test_parse_color_none(self):
        """Test parsing None color."""
        color = _parse_color(None)
        assert color is None


class TestAuthCommands:
    """Tests for auth CLI commands."""

    @patch("ruffly_utils.google_sheets.sheets_utils.list_accounts")
    def test_auth_status_no_accounts(self, mock_list_accounts, runner):
        """Test auth status with no accounts."""
        mock_list_accounts.return_value = []

        result = runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["logged_in"] is False

    @patch("ruffly_utils.google_sheets.sheets_utils.list_accounts")
    def test_auth_status_with_accounts(self, mock_list_accounts, runner):
        """Test auth status with accounts configured."""
        mock_list_accounts.return_value = [{"email": "test@example.com"}]

        result = runner.invoke(cli, ["auth", "status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["logged_in"] is True
        assert "accounts" in data

    def test_auth_login_redirects(self, runner):
        """Test auth login redirects to ruffly-google-auth."""
        result = runner.invoke(cli, ["auth", "login"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ruffly-google-auth" in data["message"]

    def test_auth_logout_redirects(self, runner):
        """Test auth logout redirects to ruffly-google-auth."""
        result = runner.invoke(cli, ["auth", "logout"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "ruffly-google-auth" in data["message"]


class TestSpreadsheetsCommands:
    """Tests for spreadsheets CLI commands."""

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_spreadsheets_list(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test spreadsheets list command."""
        mock_gspread_client.openall.return_value = [mock_spreadsheet]
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["spreadsheets", "list", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["title"] == "Test Spreadsheet"
        assert data[0]["id"] == "test-spreadsheet-123"

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_spreadsheets_list_with_limit(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test spreadsheets list with limit."""
        mock_gspread_client.openall.return_value = [mock_spreadsheet, mock_spreadsheet]
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["spreadsheets", "list", "-A", TEST_ACCOUNT, "--limit", "1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_spreadsheets_get_by_key(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test spreadsheets get command by key."""
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["spreadsheets", "get", "-A", TEST_ACCOUNT, "abc123xyz789012345678901234567890"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["title"] == "Test Spreadsheet"
        assert data["id"] == "test-spreadsheet-123"
        assert "sheets" in data

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_spreadsheets_get_by_url(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test spreadsheets get command by URL."""
        mock_gspread_client.open_by_url.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(
            cli, ["spreadsheets", "get", "-A", TEST_ACCOUNT, "https://docs.google.com/spreadsheets/d/abc123/edit"]
        )

        assert result.exit_code == 0
        mock_gspread_client.open_by_url.assert_called_once()

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_spreadsheets_create(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test spreadsheets create command."""
        mock_gspread_client.create.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["spreadsheets", "create", "-A", TEST_ACCOUNT, "My New Spreadsheet"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["title"] == "My New Spreadsheet"
        mock_gspread_client.create.assert_called_once_with("My New Spreadsheet", folder_id=None)


class TestSheetsCommands:
    """Tests for sheets (tabs) CLI commands."""

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_sheets_list(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test sheets list command."""
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["sheets", "list", "-A", TEST_ACCOUNT, "spreadsheet-123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2
        assert data[0]["title"] == "Sheet1"
        assert data[1]["title"] == "Data"

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_sheets_add(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test sheets add command."""
        new_worksheet = MagicMock()
        new_worksheet.title = "Summary"
        new_worksheet.id = 999
        mock_spreadsheet.add_worksheet.return_value = new_worksheet
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["sheets", "add", "-A", TEST_ACCOUNT, "spreadsheet-123", "Summary"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["created"] is True
        assert data["title"] == "Summary"

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_sheets_rename(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test sheets rename command."""
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["sheets", "rename", "-A", TEST_ACCOUNT, "spreadsheet-123", "Sheet1", "Overview"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["renamed"] is True
        assert data["old_name"] == "Sheet1"
        assert data["new_name"] == "Overview"

    @patch("ruffly_utils.google_sheets.sheets_utils.run_safety_checks")
    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_sheets_delete(self, mock_get_client, mock_safety, runner, mock_gspread_client, mock_spreadsheet):
        """Test sheets delete command."""
        mock_safety.return_value = None  # No safety block
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["sheets", "delete", "-A", TEST_ACCOUNT, "spreadsheet-123", "Sheet1", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "delete"

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_sheets_delete_dry_run(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test sheets delete with dry-run."""
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["sheets", "delete", "-A", TEST_ACCOUNT, "spreadsheet-123", "Sheet1", "--dry-run"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True
        # Should not have called del_worksheet
        mock_spreadsheet.del_worksheet.assert_not_called()


class TestReadWriteCommands:
    """Tests for read/write CLI commands."""

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_read_range(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test read command."""
        mock_spreadsheet.sheet1.get.return_value = [["Name", "Value"], ["Alice", "100"]]
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["read", "-A", TEST_ACCOUNT, "spreadsheet-123", "A1:B2"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["range"] == "A1:B2"
        assert len(data["values"]) == 2

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_read_range_specific_sheet(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test read command with specific sheet."""
        mock_spreadsheet.worksheet.return_value.get.return_value = [["Data"]]
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["read", "-A", TEST_ACCOUNT, "spreadsheet-123", "A1:B2", "-s", "Data"])

        assert result.exit_code == 0
        mock_spreadsheet.worksheet.assert_called_with("Data")

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_write_range(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test write command."""
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(
            cli, ["write", "-A", TEST_ACCOUNT, "spreadsheet-123", "A1", "-v", '[["Name", "Value"]]']
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["updated"] is True
        mock_spreadsheet.sheet1.update.assert_called_once()

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_write_range_invalid_json(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test write command with invalid JSON."""
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["write", "-A", TEST_ACCOUNT, "spreadsheet-123", "A1", "-v", "not valid json"])

        assert result.exit_code == 1
        assert "Invalid JSON" in result.output

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_append_rows(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test append command."""
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(
            cli, ["append", "-A", TEST_ACCOUNT, "spreadsheet-123", "-v", '[["Alice", 100], ["Bob", 200]]']
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["appended"] is True
        assert data["rows"] == 2

    @patch("ruffly_utils.google_sheets.sheets_utils.run_safety_checks")
    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_clear_range(self, mock_get_client, mock_safety, runner, mock_gspread_client, mock_spreadsheet):
        """Test clear command."""
        mock_safety.return_value = None
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["clear", "-A", TEST_ACCOUNT, "spreadsheet-123", "A1:C10", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "clear"


class TestSortCommand:
    """Tests for sort CLI command."""

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_sort_ascending(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test sort command ascending."""
        mock_spreadsheet.sheet1.get.return_value = [["B", "2"], ["A", "1"], ["C", "3"]]
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["sort", "-A", TEST_ACCOUNT, "spreadsheet-123", "A1:B3", "--by", "A"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["sorted"] is True
        assert data["by"] == "A"
        assert data["order"] == "asc"

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_sort_with_header(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test sort command with header row."""
        mock_spreadsheet.sheet1.get.return_value = [["Name", "Value"], ["Bob", "200"], ["Alice", "100"]]
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["sort", "-A", TEST_ACCOUNT, "spreadsheet-123", "A1:B3", "--by", "A", "--header"])

        assert result.exit_code == 0
        # Verify the update was called with sorted data (header preserved)
        call_args = mock_spreadsheet.sheet1.update.call_args
        sorted_data = call_args[1]["values"]
        assert sorted_data[0] == ["Name", "Value"]  # Header unchanged


class TestFindReplaceCommands:
    """Tests for find and replace CLI commands."""

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_find_text(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test find command."""
        mock_cell = MagicMock()
        mock_cell.address = "A1"
        mock_cell.row = 1
        mock_cell.col = 1
        mock_cell.value = "error found"
        mock_spreadsheet.sheet1.findall.return_value = [mock_cell]
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["find", "-A", TEST_ACCOUNT, "spreadsheet-123", "error"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["found"] == 1
        assert len(data["matches"]) == 1
        assert data["matches"][0]["cell"] == "A1"

    @patch("ruffly_utils.google_sheets.sheets_utils.run_safety_checks")
    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_replace_text(self, mock_get_client, mock_safety, runner, mock_gspread_client, mock_spreadsheet):
        """Test replace command."""
        mock_safety.return_value = None
        mock_cell = MagicMock()
        mock_cell.address = "A1"
        mock_cell.row = 1
        mock_cell.col = 1
        mock_cell.value = "old text"
        mock_spreadsheet.sheet1.findall.return_value = [mock_cell]
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["replace", "-A", TEST_ACCOUNT, "spreadsheet-123", "old", "new", "--confirm"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["operation"] == "replace"

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_replace_dry_run(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test replace command with dry-run."""
        mock_cell = MagicMock()
        mock_cell.address = "A1"
        mock_cell.row = 1
        mock_cell.col = 1
        mock_cell.value = "old text"
        mock_spreadsheet.sheet1.findall.return_value = [mock_cell]
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["replace", "-A", TEST_ACCOUNT, "spreadsheet-123", "old", "new", "--dry-run"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True
        # Should not have called batch_update
        mock_spreadsheet.sheet1.batch_update.assert_not_called()


class TestImportExportCommands:
    """Tests for import/export CLI commands."""

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_import_csv(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test import csv command."""
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        # Create a temporary CSV file
        with runner.isolated_filesystem():
            with open("test.csv", "w") as f:
                f.write("Name,Value\nAlice,100\nBob,200\n")

            result = runner.invoke(cli, ["import", "csv", "-A", TEST_ACCOUNT, "spreadsheet-123", "test.csv"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["imported"] is True
        assert data["rows"] == 3

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_export_csv_to_file(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test export csv to file command."""
        mock_spreadsheet.sheet1.get_all_values.return_value = [["Name", "Value"], ["Alice", "100"]]
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        with runner.isolated_filesystem():
            result = runner.invoke(cli, ["export", "csv", "-A", TEST_ACCOUNT, "spreadsheet-123", "output.csv"])

            assert result.exit_code == 0
            data = json.loads(result.output)
            assert data["exported"] is True
            assert data["rows"] == 2

            # Verify file contents
            with open("output.csv", "r") as f:
                content = f.read()
                assert "Name,Value" in content

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_export_csv_to_stdout(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test export csv to stdout."""
        mock_spreadsheet.sheet1.get_all_values.return_value = [["Name", "Value"], ["Alice", "100"]]
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["export", "csv", "-A", TEST_ACCOUNT, "spreadsheet-123"])

        assert result.exit_code == 0
        # Output should be raw CSV, not JSON
        assert "Name,Value" in result.output


class TestFormatCommands:
    """Tests for format CLI commands."""

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_format_cells_bold(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test format cells with bold."""
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        # Patch the import inside the function
        with patch.dict(sys.modules, {
            "gspread_formatting": MagicMock()
        }):
            result = runner.invoke(cli, ["format", "cells", "-A", TEST_ACCOUNT, "spreadsheet-123", "A1:B5", "--bold"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["formatted"] is True

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_format_freeze(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test format freeze command."""
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        # Patch the import inside the function
        with patch.dict(sys.modules, {
            "gspread_formatting": MagicMock()
        }):
            result = runner.invoke(cli, ["format", "freeze", "-A", TEST_ACCOUNT, "spreadsheet-123", "--rows", "1"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["frozen"] is True
        assert data["rows"] == 1


class TestProtectionCommands:
    """Tests for protection CLI commands."""

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_protection_add(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test protection add command."""
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["protection", "add", "-A", TEST_ACCOUNT, "spreadsheet-123", "A1:C10"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["protected"] is True
        assert data["range"] == "A1:C10"

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_protection_list(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test protection list command."""
        mock_spreadsheet.list_protected_ranges.return_value = [
            {"range": {"startRowIndex": 0, "endRowIndex": 10}, "description": "Protected range"}
        ]
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["protection", "list", "-A", TEST_ACCOUNT, "spreadsheet-123"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert isinstance(data, list)


class TestTestCommand:
    """Tests for test CLI command."""

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_test_connection_success(self, mock_get_client, runner, mock_gspread_client):
        """Test successful connection test."""
        mock_gspread_client.openall.return_value = []
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["test", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["connected"] is True

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_test_connection_failure(self, mock_get_client, runner):
        """Test failed connection test."""
        mock_get_client.side_effect = Exception("Connection failed")

        result = runner.invoke(cli, ["test", "-A", TEST_ACCOUNT])

        assert result.exit_code == 0  # Test command doesn't fail, reports status
        data = json.loads(result.output)
        assert data["connected"] is False
        assert "error" in data


class TestErrorHandling:
    """Tests for error handling."""

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_spreadsheet_not_found(self, mock_get_client, runner, mock_gspread_client):
        """Test handling of spreadsheet not found error."""
        # Import gspread to use its actual exception
        import gspread

        # Use a long ID to ensure open_by_key is called directly (ID length > 30)
        long_id = "nonexistent12345678901234567890123"
        mock_gspread_client.open_by_key.side_effect = gspread.SpreadsheetNotFound("not found")
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["spreadsheets", "get", "-A", TEST_ACCOUNT, long_id])

        # handle_api_error uses error_exit which calls sys.exit(1)
        assert result.exit_code == 1
        assert "not found" in result.output.lower()

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_permission_denied(self, mock_get_client, runner, mock_gspread_client):
        """Test handling of permission denied error."""
        # Use a long ID to ensure open_by_key is called directly
        long_id = "forbidden12345678901234567890123456"

        # Raise an exception with PERMISSION_DENIED in the message
        mock_gspread_client.open_by_key.side_effect = Exception("PERMISSION_DENIED: Access denied")
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["spreadsheets", "get", "-A", TEST_ACCOUNT, long_id])

        assert result.exit_code == 1
        assert "permission" in result.output.lower()


class TestEdgeCases:
    """Tests for edge cases."""

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_read_empty_range(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test reading an empty range."""
        mock_spreadsheet.sheet1.get.return_value = []
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["read", "-A", TEST_ACCOUNT, "spreadsheet-123", "Z99:AA100"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["values"] == []

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_find_no_matches(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test find with no matches."""
        mock_spreadsheet.sheet1.findall.return_value = []
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["find", "-A", TEST_ACCOUNT, "spreadsheet-123", "nonexistent"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["found"] == 0
        assert data["matches"] == []

    @patch("ruffly_utils.google_sheets.sheets_utils.get_client")
    def test_sort_empty_range(self, mock_get_client, runner, mock_gspread_client, mock_spreadsheet):
        """Test sorting an empty range."""
        mock_spreadsheet.sheet1.get.return_value = []
        mock_gspread_client.open_by_key.return_value = mock_spreadsheet
        mock_get_client.return_value = mock_gspread_client

        result = runner.invoke(cli, ["sort", "-A", TEST_ACCOUNT, "spreadsheet-123", "A1:B10", "--by", "A"])

        assert result.exit_code == 1
        assert "No data" in result.output
