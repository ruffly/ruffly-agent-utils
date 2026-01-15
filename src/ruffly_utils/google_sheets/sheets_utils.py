#!/usr/bin/env python3
"""Google Sheets CLI wrapper using gspread.

Provides a simplified interface to Google Sheets API using the gspread library.
"""

import json
import sys
from functools import wraps
from typing import Any, Optional

import click

from ruffly_utils.audit import log_operation, get_audit_log, clear_audit_log, get_audit_stats
from ruffly_utils.safety import (
    dry_run_option,
    confirm_option,
    force_option,
    max_batch_option,
    run_safety_checks,
    format_destructive_result,
)
from ruffly_utils.update_check import add_update_check_to_cli
from ruffly_utils.google_auth import get_credentials, list_accounts, has_account
from ruffly_utils.google_auth.scopes import get_service_scopes

# Lazy import gspread to allow CLI to work even if gspread isn't installed
# Per-account client cache
_gspread_clients: dict[str, Any] = {}


def output(data) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


def account_option(f):
    """Decorator to add required --account option to commands."""
    @click.option(
        "--account", "-A", "account_email", required=True,
        help="Google account email (required). Run 'ruffly-google-auth list' to see available accounts."
    )
    @wraps(f)
    def wrapper(*args, **kwargs):
        return f(*args, **kwargs)
    return wrapper


def get_client(account_email: str):
    """Get or create gspread client for an account."""
    global _gspread_clients
    if account_email not in _gspread_clients:
        try:
            import gspread
        except ImportError:
            error_exit(
                "gspread not installed. Install with:\n"
                "  pip install gspread gspread-formatting"
            )

        if not has_account(account_email):
            error_exit(
                f"Account not logged in: {account_email}. Run:\n"
                f"  ruffly-google-auth add"
            )

        creds = get_credentials(account_email, scopes=get_service_scopes("sheets"))
        _gspread_clients[account_email] = gspread.authorize(creds)
    return _gspread_clients[account_email]


def handle_api_error(error) -> None:
    """Handle Google API errors with user-friendly messages."""
    message = str(error)

    if "SpreadsheetNotFound" in message or "not found" in message.lower():
        error_exit(f"Spreadsheet not found: {message}")
    elif "WorksheetNotFound" in message:
        error_exit(f"Sheet not found: {message}")
    elif "PERMISSION_DENIED" in message or "403" in message:
        error_exit("Permission denied. Check your access to this spreadsheet.")
    elif "UNAUTHENTICATED" in message or "401" in message:
        error_exit("Authentication failed. Run: ruffly-google-sheets auth login")
    else:
        error_exit(f"API error: {message}")


# --- CLI ---

@click.group()
def cli():
    """Google Sheets CLI for spreadsheet operations."""
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


# --- Auth commands ---

@cli.group()
def auth():
    """Authentication commands."""
    pass


@auth.command("login")
def auth_login():
    """Log in with your Google account.

    Account management is now handled by ruffly-google-auth.
    """
    output({
        "message": "Use ruffly-google-auth to manage Google accounts (shared across all Google services)",
        "commands": {
            "add": "ruffly-google-auth add",
            "list": "ruffly-google-auth list",
            "remove": "ruffly-google-auth remove EMAIL",
            "status": "ruffly-google-auth status EMAIL",
        }
    })


@auth.command("logout")
def auth_logout():
    """Log out and remove stored credentials.

    Account management is now handled by ruffly-google-auth.
    """
    output({
        "message": "Use ruffly-google-auth to manage Google accounts",
        "commands": {
            "remove": "ruffly-google-auth remove EMAIL --confirm",
            "list": "ruffly-google-auth list",
        }
    })


@auth.command("status")
def auth_status():
    """Check authentication status."""
    accounts = list_accounts()
    if not accounts:
        output({
            "logged_in": False,
            "message": "No accounts configured. Run: ruffly-google-auth add"
        })
        return

    output({
        "logged_in": True,
        "count": len(accounts),
        "accounts": [a["email"] for a in accounts],
        "message": "Use --account/-A flag to specify which account to use"
    })


# --- Spreadsheet commands ---

@cli.group()
def spreadsheets():
    """Manage spreadsheets."""
    pass


@spreadsheets.command("list")
@account_option
@click.option("--limit", "-l", default=10, help="Maximum number to return")
def spreadsheets_list(account_email: str, limit: int):
    """List your recent spreadsheets."""
    try:
        gc = get_client(account_email)
        sheets = gc.openall()[:limit]

        results = []
        for sh in sheets:
            results.append({
                "title": sh.title,
                "id": sh.id,
                "url": sh.url,
            })

        output(results)
    except Exception as e:
        handle_api_error(e)


@spreadsheets.command("get")
@account_option
@click.argument("identifier")
def spreadsheets_get(account_email: str, identifier: str):
    """Get spreadsheet info by ID, URL, or title.

    Examples:
        ruffly-google-sheets spreadsheets get "My Budget" -A user@example.com
        ruffly-google-sheets spreadsheets get abc123xyz -A user@example.com
    """
    try:
        gc = get_client(account_email)

        # Try by URL first
        if identifier.startswith("http"):
            sh = gc.open_by_url(identifier)
        # Try by key (ID) - IDs are long alphanumeric strings
        elif len(identifier) > 30 and "/" not in identifier:
            sh = gc.open_by_key(identifier)
        # Try by title
        else:
            try:
                sh = gc.open(identifier)
            except Exception:
                # Maybe it's a short key
                sh = gc.open_by_key(identifier)

        worksheets = sh.worksheets()
        output({
            "title": sh.title,
            "id": sh.id,
            "url": sh.url,
            "sheets": [{"title": ws.title, "id": ws.id} for ws in worksheets],
        })
    except Exception as e:
        handle_api_error(e)


@spreadsheets.command("create")
@account_option
@click.argument("title")
@click.option("--folder", "-d", help="Google Drive folder ID (optional)")
def spreadsheets_create(account_email: str, title: str, folder: Optional[str]):
    """Create a new spreadsheet.

    Example:
        ruffly-google-sheets spreadsheets create "My Budget 2025" -A user@example.com
    """
    try:
        gc = get_client(account_email)
        sh = gc.create(title, folder_id=folder)

        log_operation(
            service="google-sheets",
            operation="create",
            resource_type="spreadsheet",
            resource_id=sh.id,
            details={"title": title, "folder": folder},
        )

        output({
            "created": True,
            "title": title,
            "id": sh.id,
            "url": sh.url,
        })
    except Exception as e:
        handle_api_error(e)


# --- Sheet (tab) commands ---

@cli.group()
def sheets():
    """Manage sheets (tabs) within a spreadsheet."""
    pass


@sheets.command("list")
@account_option
@click.argument("spreadsheet_id")
def sheets_list(account_email: str, spreadsheet_id: str):
    """List all sheets in a spreadsheet.

    Example:
        ruffly-google-sheets sheets list abc123 -A user@example.com
    """
    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)
        worksheets = sh.worksheets()

        results = []
        for ws in worksheets:
            results.append({
                "title": ws.title,
                "id": ws.id,
                "rows": ws.row_count,
                "cols": ws.col_count,
            })

        output(results)
    except Exception as e:
        handle_api_error(e)


@sheets.command("add")
@account_option
@click.argument("spreadsheet_id")
@click.argument("title")
@click.option("--rows", default=1000, help="Number of rows")
@click.option("--cols", default=26, help="Number of columns")
def sheets_add(account_email: str, spreadsheet_id: str, title: str, rows: int, cols: int):
    """Add a new sheet (tab) to a spreadsheet.

    Example:
        ruffly-google-sheets sheets add abc123 "Summary" -A user@example.com
    """
    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)
        ws = sh.add_worksheet(title=title, rows=rows, cols=cols)

        log_operation(
            service="google-sheets",
            operation="create",
            resource_type="sheet",
            resource_id=f"{spreadsheet_id}/{ws.id}",
            details={"title": title, "spreadsheet_id": spreadsheet_id},
        )

        output({
            "created": True,
            "title": title,
            "id": ws.id,
            "rows": rows,
            "cols": cols,
        })
    except Exception as e:
        handle_api_error(e)


@sheets.command("rename")
@account_option
@click.argument("spreadsheet_id")
@click.argument("old_name")
@click.argument("new_name")
def sheets_rename(account_email: str, spreadsheet_id: str, old_name: str, new_name: str):
    """Rename a sheet (tab).

    Example:
        ruffly-google-sheets sheets rename abc123 "Sheet1" "Overview" -A user@example.com
    """
    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)
        ws = sh.worksheet(old_name)
        ws.update_title(new_name)

        log_operation(
            service="google-sheets",
            operation="update",
            resource_type="sheet",
            resource_id=f"{spreadsheet_id}/{ws.id}",
            details={"old_name": old_name, "new_name": new_name},
        )

        output({
            "renamed": True,
            "old_name": old_name,
            "new_name": new_name,
        })
    except Exception as e:
        handle_api_error(e)


@sheets.command("delete")
@account_option
@click.argument("spreadsheet_id")
@click.argument("sheet_name")
@dry_run_option
@confirm_option
@force_option
def sheets_delete(account_email: str, spreadsheet_id: str, sheet_name: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a sheet (tab).

    Example:
        ruffly-google-sheets sheets delete abc123 "Sheet2" -A user@example.com
    """
    try:
        items = [{"id": f"{spreadsheet_id}/{sheet_name}", "name": sheet_name, "type": "sheet"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="sheet",
            tool="ruffly-google-sheets",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)
        ws = sh.worksheet(sheet_name)
        sh.del_worksheet(ws)

        log_operation(
            service="google-sheets",
            operation="delete",
            resource_type="sheet",
            resource_id=f"{spreadsheet_id}/{sheet_name}",
            details={"spreadsheet_id": spreadsheet_id, "sheet_name": sheet_name},
        )

        output(format_destructive_result("delete", "sheet", items))
    except Exception as e:
        handle_api_error(e)


# --- Read/Write commands ---

@cli.command("read")
@account_option
@click.argument("spreadsheet_id")
@click.argument("range_notation")
@click.option("--sheet", "-s", help="Sheet name (default: first sheet)")
def read_range(account_email: str, spreadsheet_id: str, range_notation: str, sheet: Optional[str]):
    """Read values from a range.

    Examples:
        ruffly-google-sheets read abc123 "A1:C10" -A user@example.com
        ruffly-google-sheets read abc123 "A1:C10" -s "Sheet2" -A user@example.com
    """
    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)

        if sheet:
            ws = sh.worksheet(sheet)
        else:
            ws = sh.sheet1

        values = ws.get(range_notation)

        output({
            "range": range_notation,
            "sheet": ws.title,
            "values": values if values else [],
        })
    except Exception as e:
        handle_api_error(e)


@cli.command("write")
@account_option
@click.argument("spreadsheet_id")
@click.argument("range_notation")
@click.option("--values", "-v", required=True, help="JSON array of values")
@click.option("--sheet", "-s", help="Sheet name (default: first sheet)")
@click.option("--raw", is_flag=True, help="Write as raw text (don't parse formulas)")
def write_range(account_email: str, spreadsheet_id: str, range_notation: str, values: str,
                sheet: Optional[str], raw: bool):
    """Write values to a range.

    By default, formulas (starting with =) are parsed. Use --raw for literal text.

    Examples:
        ruffly-google-sheets write abc123 "A1" -v '[["Name","Value"]]' -A user@example.com
        ruffly-google-sheets write abc123 "B2" -v '[["=SUM(A1:A10)"]]' -A user@example.com
    """
    try:
        import gspread
        from gspread.utils import ValueInputOption
    except ImportError:
        error_exit("gspread not installed")

    try:
        data = json.loads(values)
    except json.JSONDecodeError as e:
        error_exit(f"Invalid JSON: {e}")

    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)

        if sheet:
            ws = sh.worksheet(sheet)
        else:
            ws = sh.sheet1

        input_option = ValueInputOption.raw if raw else ValueInputOption.user_entered
        ws.update(values=data, range_name=range_notation, value_input_option=input_option)

        log_operation(
            service="google-sheets",
            operation="update",
            resource_type="range",
            resource_id=f"{spreadsheet_id}/{ws.title}/{range_notation}",
            details={"spreadsheet_id": spreadsheet_id, "sheet": ws.title, "range": range_notation},
        )

        output({
            "updated": True,
            "range": range_notation,
            "sheet": ws.title,
        })
    except Exception as e:
        handle_api_error(e)


@cli.command("append")
@account_option
@click.argument("spreadsheet_id")
@click.option("--values", "-v", required=True, help="JSON array of rows to append")
@click.option("--sheet", "-s", help="Sheet name (default: first sheet)")
def append_rows(account_email: str, spreadsheet_id: str, values: str, sheet: Optional[str]):
    """Append rows to the end of a sheet.

    Example:
        ruffly-google-sheets append abc123 -v '[["Alice", 100]]' -A user@example.com
    """
    try:
        data = json.loads(values)
    except json.JSONDecodeError as e:
        error_exit(f"Invalid JSON: {e}")

    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)

        if sheet:
            ws = sh.worksheet(sheet)
        else:
            ws = sh.sheet1

        ws.append_rows(data)

        log_operation(
            service="google-sheets",
            operation="create",
            resource_type="rows",
            resource_id=f"{spreadsheet_id}/{ws.title}",
            details={"spreadsheet_id": spreadsheet_id, "sheet": ws.title, "rows_added": len(data)},
        )

        output({
            "appended": True,
            "rows": len(data),
            "sheet": ws.title,
        })
    except Exception as e:
        handle_api_error(e)


@cli.command("clear")
@account_option
@click.argument("spreadsheet_id")
@click.argument("range_notation")
@click.option("--sheet", "-s", help="Sheet name (default: first sheet)")
@dry_run_option
@confirm_option
@force_option
def clear_range(account_email: str, spreadsheet_id: str, range_notation: str, sheet: Optional[str], dry_run: bool, confirm: bool, force: bool):
    """Clear values from a range.

    Example:
        ruffly-google-sheets clear abc123 "A1:C10" -A user@example.com
    """
    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)

        if sheet:
            ws = sh.worksheet(sheet)
        else:
            ws = sh.sheet1

        items = [{"id": f"{spreadsheet_id}/{ws.title}/{range_notation}", "range": range_notation, "sheet": ws.title}]

        blocked = run_safety_checks(
            operation="clear",
            resource_type="range",
            tool="ruffly-google-sheets",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        ws.batch_clear([range_notation])

        log_operation(
            service="google-sheets",
            operation="delete",
            resource_type="range",
            resource_id=f"{spreadsheet_id}/{ws.title}/{range_notation}",
            details={"spreadsheet_id": spreadsheet_id, "sheet": ws.title, "range": range_notation},
        )

        output(format_destructive_result("clear", "range", items))
    except Exception as e:
        handle_api_error(e)


# --- Formatting commands ---

@cli.group()
def format():
    """Format cells and ranges."""
    pass


@format.command("cells")
@account_option
@click.argument("spreadsheet_id")
@click.argument("range_notation")
@click.option("--sheet", "-s", help="Sheet name (default: first sheet)")
@click.option("--bold", "-b", is_flag=True, help="Bold text")
@click.option("--italic", "-i", is_flag=True, help="Italic text")
@click.option("--text-color", "-c", help="Text color (name or #hex)")
@click.option("--bg-color", "-bg", help="Background color (name or #hex)")
@click.option("--font-size", type=int, help="Font size")
@click.option("--number-format", "-n",
              type=click.Choice(["currency", "percent", "number", "integer", "date"]),
              help="Number format")
@click.option("--align", "-a", type=click.Choice(["left", "center", "right"]),
              help="Horizontal alignment")
def format_cells(account_email: str, spreadsheet_id: str, range_notation: str, sheet: Optional[str],
                 bold: bool, italic: bool, text_color: Optional[str],
                 bg_color: Optional[str], font_size: Optional[int],
                 number_format: Optional[str], align: Optional[str]):
    """Format cells in a range.

    Colors: black, white, red, orange, yellow, green, blue, purple, pink, gray
            or hex like #FF0000

    Examples:
        ruffly-google-sheets format cells abc123 "A1:A10" --bold -A user@example.com
        ruffly-google-sheets format cells abc123 "B2:D5" --number-format currency -A user@example.com
    """
    try:
        from gspread_formatting import (
            CellFormat, Color, TextFormat, NumberFormat, format_cell_range
        )
    except ImportError:
        error_exit(
            "gspread-formatting not installed. Install with:\n"
            "  pip install gspread-formatting"
        )

    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)
        ws = sh.worksheet(sheet) if sheet else sh.sheet1

        # Build text format
        text_fmt_kwargs = {}
        if bold:
            text_fmt_kwargs["bold"] = True
        if italic:
            text_fmt_kwargs["italic"] = True
        if font_size:
            text_fmt_kwargs["fontSize"] = font_size
        if text_color:
            color = _parse_color(text_color)
            if color:
                text_fmt_kwargs["foregroundColor"] = color

        text_format = TextFormat(**text_fmt_kwargs) if text_fmt_kwargs else None

        # Background color
        background = _parse_color(bg_color) if bg_color else None

        # Number format
        num_format = None
        if number_format:
            format_patterns = {
                "currency": NumberFormat(type="CURRENCY", pattern="$#,##0.00"),
                "percent": NumberFormat(type="PERCENT", pattern="0.00%"),
                "number": NumberFormat(type="NUMBER", pattern="#,##0.00"),
                "integer": NumberFormat(type="NUMBER", pattern="#,##0"),
                "date": NumberFormat(type="DATE", pattern="yyyy-mm-dd"),
            }
            num_format = format_patterns.get(number_format)

        # Alignment
        h_alignment = align.upper() if align else None

        cell_format = CellFormat(
            textFormat=text_format,
            backgroundColor=background,
            numberFormat=num_format,
            horizontalAlignment=h_alignment,
        )

        format_cell_range(ws, range_notation, cell_format)

        log_operation(
            service="google-sheets",
            operation="update",
            resource_type="format",
            resource_id=f"{spreadsheet_id}/{ws.title}/{range_notation}",
            details={"spreadsheet_id": spreadsheet_id, "sheet": ws.title, "range": range_notation},
        )

        output({
            "formatted": True,
            "range": range_notation,
            "sheet": ws.title,
        })
    except Exception as e:
        handle_api_error(e)


@format.command("freeze")
@account_option
@click.argument("spreadsheet_id")
@click.option("--sheet", "-s", help="Sheet name (default: first sheet)")
@click.option("--rows", "-r", type=int, default=0, help="Number of rows to freeze")
@click.option("--cols", "-c", type=int, default=0, help="Number of columns to freeze")
def format_freeze(account_email: str, spreadsheet_id: str, sheet: Optional[str], rows: int, cols: int):
    """Freeze rows and/or columns.

    Examples:
        ruffly-google-sheets format freeze abc123 --rows 1 -A user@example.com
        ruffly-google-sheets format freeze abc123 --rows 1 --cols 2 -A user@example.com
    """
    try:
        from gspread_formatting import set_frozen
    except ImportError:
        error_exit("gspread-formatting not installed")

    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)
        ws = sh.worksheet(sheet) if sheet else sh.sheet1

        if rows:
            set_frozen(ws, rows=rows)
        if cols:
            set_frozen(ws, cols=cols)

        log_operation(
            service="google-sheets",
            operation="update",
            resource_type="sheet",
            resource_id=f"{spreadsheet_id}/{ws.title}",
            details={"frozen_rows": rows, "frozen_cols": cols},
        )

        output({
            "frozen": True,
            "rows": rows,
            "cols": cols,
            "sheet": ws.title,
        })
    except Exception as e:
        handle_api_error(e)


@format.command("border")
@account_option
@click.argument("spreadsheet_id")
@click.argument("range_notation")
@click.option("--sheet", "-s", help="Sheet name (default: first sheet)")
@click.option("--style", type=click.Choice(["solid", "dashed", "dotted", "double", "none"]),
              default="solid", help="Border style")
@click.option("--color", "-c", default="black", help="Border color")
def format_border(account_email: str, spreadsheet_id: str, range_notation: str, sheet: Optional[str],
                  style: str, color: str):
    """Add borders to cells.

    Examples:
        ruffly-google-sheets format border abc123 "A1:D10" -A user@example.com
        ruffly-google-sheets format border abc123 "A1:D10" --style dashed -A user@example.com
    """
    try:
        from gspread_formatting import (
            CellFormat, Border, Borders, format_cell_range
        )
    except ImportError:
        error_exit("gspread-formatting not installed")

    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)
        ws = sh.worksheet(sheet) if sheet else sh.sheet1

        border_color = _parse_color(color)

        # Map style names to gspread style values
        style_map = {
            "solid": "SOLID",
            "dashed": "DASHED",
            "dotted": "DOTTED",
            "double": "DOUBLE",
            "none": "NONE",
        }
        border_style = style_map.get(style, "SOLID")

        border = Border(style=border_style, color=border_color)
        borders = Borders(top=border, bottom=border, left=border, right=border)
        cell_format = CellFormat(borders=borders)

        format_cell_range(ws, range_notation, cell_format)

        log_operation(
            service="google-sheets",
            operation="update",
            resource_type="format",
            resource_id=f"{spreadsheet_id}/{ws.title}/{range_notation}",
            details={"spreadsheet_id": spreadsheet_id, "style": style},
        )

        output({
            "bordered": True,
            "range": range_notation,
            "style": style,
            "sheet": ws.title,
        })
    except Exception as e:
        handle_api_error(e)


# --- Protection commands ---

@cli.group()
def protection():
    """Protect ranges from editing."""
    pass


@protection.command("add")
@account_option
@click.argument("spreadsheet_id")
@click.argument("range_notation")
@click.option("--sheet", "-s", help="Sheet name (default: first sheet)")
@click.option("--description", "-d", default="", help="Description for protected range")
@click.option("--warning", "-w", is_flag=True, help="Show warning instead of blocking edits")
def protection_add(account_email: str, spreadsheet_id: str, range_notation: str, sheet: Optional[str],
                   description: str, warning: bool):
    """Protect a range from editing.

    Examples:
        ruffly-google-sheets protection add abc123 "A1:C10" -A user@example.com
        ruffly-google-sheets protection add abc123 "A1:A100" -d "Formula column" -A user@example.com
        ruffly-google-sheets protection add abc123 "B2:D5" --warning -A user@example.com
    """
    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)
        ws = sh.worksheet(sheet) if sheet else sh.sheet1

        ws.add_protected_range(
            range_notation,
            description=description or f"Protected: {range_notation}",
            warning_only=warning,
        )

        log_operation(
            service="google-sheets",
            operation="create",
            resource_type="protection",
            resource_id=f"{spreadsheet_id}/{ws.title}/{range_notation}",
            details={"spreadsheet_id": spreadsheet_id, "range": range_notation},
        )

        output({
            "protected": True,
            "range": range_notation,
            "description": description or f"Protected: {range_notation}",
            "warning_only": warning,
            "sheet": ws.title,
        })
    except Exception as e:
        handle_api_error(e)


@protection.command("list")
@account_option
@click.argument("spreadsheet_id")
def protection_list(account_email: str, spreadsheet_id: str):
    """List protected ranges in a spreadsheet.

    Example:
        ruffly-google-sheets protection list abc123 -A user@example.com
    """
    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)

        all_protected = []
        for ws in sh.worksheets():
            protected = sh.list_protected_ranges(ws.id)
            for p in protected:
                all_protected.append({
                    "sheet": ws.title,
                    "range": p.get("range", {}),
                    "description": p.get("description", ""),
                    "warning_only": p.get("warningOnly", False),
                })

        output(all_protected)
    except Exception as e:
        handle_api_error(e)


# --- Helper functions ---

def _parse_color(color_str: str):
    """Parse color string to gspread Color object."""
    try:
        from gspread_formatting import Color
    except ImportError:
        return None

    if not color_str:
        return None

    color_str = color_str.lower().strip()

    # Named colors
    colors = {
        "black": Color(0, 0, 0),
        "white": Color(1, 1, 1),
        "red": Color(0.92, 0.26, 0.21),
        "orange": Color(0.98, 0.74, 0.02),
        "yellow": Color(1, 0.95, 0.0),
        "green": Color(0.26, 0.62, 0.28),
        "blue": Color(0.16, 0.47, 0.71),
        "purple": Color(0.4, 0.23, 0.72),
        "pink": Color(0.91, 0.12, 0.39),
        "gray": Color(0.62, 0.62, 0.62),
    }

    if color_str in colors:
        return colors[color_str]

    # Hex color
    if color_str.startswith("#") and len(color_str) == 7:
        r = int(color_str[1:3], 16) / 255
        g = int(color_str[3:5], 16) / 255
        b = int(color_str[5:7], 16) / 255
        return Color(r, g, b)

    return None


# --- Import/Export commands ---

@cli.group("import")
def import_cmd():
    """Import data from external sources."""
    pass


@import_cmd.command("csv")
@account_option
@click.argument("spreadsheet_id")
@click.argument("file_path", type=click.Path(exists=True), required=False)
@click.option("--sheet", "-s", help="Sheet name (default: first sheet)")
@click.option("--range", "-r", "range_notation", default="A1", help="Starting cell (default: A1)")
@click.option("--delimiter", "-d", default=",", help="CSV delimiter (default: comma)")
@click.option("--clear", is_flag=True, help="Clear sheet before importing")
def import_csv(account_email: str, spreadsheet_id: str, file_path: Optional[str], sheet: Optional[str],
               range_notation: str, delimiter: str, clear: bool):
    """Import CSV data into a sheet.

    Reads from a file or stdin if no file is provided.

    Examples:
        ruffly-google-sheets import csv abc123 data.csv -A user@example.com
        ruffly-google-sheets import csv abc123 data.csv --sheet "Import" --clear -A user@example.com
        cat data.csv | ruffly-google-sheets import csv abc123 - -A user@example.com
        ruffly-google-sheets import csv abc123 data.tsv --delimiter $'\\t' -A user@example.com
    """
    import csv
    import io

    try:
        # Read from file or stdin
        if file_path is None or file_path == "-":
            content = sys.stdin.read()
            reader = csv.reader(io.StringIO(content), delimiter=delimiter)
        else:
            with open(file_path, "r", newline="", encoding="utf-8") as f:
                reader = csv.reader(f, delimiter=delimiter)
                rows = list(reader)

        if file_path and file_path != "-":
            pass  # rows already set
        else:
            rows = list(reader)

        if not rows:
            error_exit("No data to import")

        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)
        ws = sh.worksheet(sheet) if sheet else sh.sheet1

        if clear:
            ws.clear()

        # Write data starting at specified range
        ws.update(values=rows, range_name=range_notation)

        log_operation(
            service="google-sheets",
            operation="create",
            resource_type="import",
            resource_id=f"{spreadsheet_id}/{ws.title}",
            details={"spreadsheet_id": spreadsheet_id, "rows": len(rows), "cleared": clear},
        )

        output({
            "imported": True,
            "rows": len(rows),
            "cols": max(len(row) for row in rows) if rows else 0,
            "range": range_notation,
            "sheet": ws.title,
        })
    except FileNotFoundError:
        error_exit(f"File not found: {file_path}")
    except Exception as e:
        handle_api_error(e)


@cli.group("export")
def export_cmd():
    """Export data to external formats."""
    pass


@export_cmd.command("csv")
@account_option
@click.argument("spreadsheet_id")
@click.argument("output_file", type=click.Path(), required=False)
@click.option("--sheet", "-s", help="Sheet name (default: first sheet)")
@click.option("--range", "-r", "range_notation", help="Range to export (default: all data)")
@click.option("--delimiter", "-d", default=",", help="CSV delimiter (default: comma)")
def export_csv(account_email: str, spreadsheet_id: str, output_file: Optional[str], sheet: Optional[str],
               range_notation: Optional[str], delimiter: str):
    """Export sheet data to CSV.

    Writes to a file or stdout if no file is provided.

    Examples:
        ruffly-google-sheets export csv abc123 output.csv -A user@example.com
        ruffly-google-sheets export csv abc123 --sheet "Data" -r "A1:D100" -A user@example.com
        ruffly-google-sheets export csv abc123 -A user@example.com > output.csv
        ruffly-google-sheets export csv abc123 data.tsv --delimiter $'\\t' -A user@example.com
    """
    import csv
    import io

    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)
        ws = sh.worksheet(sheet) if sheet else sh.sheet1

        if range_notation:
            values = ws.get(range_notation)
        else:
            values = ws.get_all_values()

        if not values:
            values = []

        # Write to file or stdout
        if output_file:
            with open(output_file, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f, delimiter=delimiter)
                writer.writerows(values)
            output({
                "exported": True,
                "file": output_file,
                "rows": len(values),
                "sheet": ws.title,
            })
        else:
            # Write to stdout as raw CSV (not JSON)
            string_buffer = io.StringIO()
            writer = csv.writer(string_buffer, delimiter=delimiter)
            writer.writerows(values)
            print(string_buffer.getvalue(), end="")

    except Exception as e:
        handle_api_error(e)


# --- Sort command ---

@cli.command("sort")
@account_option
@click.argument("spreadsheet_id")
@click.argument("range_notation")
@click.option("--sheet", "-s", help="Sheet name (default: first sheet)")
@click.option("--by", "-b", "sort_column", required=True, help="Column to sort by (A, B, C, etc.)")
@click.option("--order", "-o", type=click.Choice(["asc", "desc"]), default="asc",
              help="Sort order (default: asc)")
@click.option("--header", "-h", "has_header", is_flag=True,
              help="First row is header (exclude from sort)")
def sort_range(account_email: str, spreadsheet_id: str, range_notation: str, sheet: Optional[str],
               sort_column: str, order: str, has_header: bool):
    """Sort data in a range by a column.

    Examples:
        ruffly-google-sheets sort abc123 "A1:D100" --by A -A user@example.com
        ruffly-google-sheets sort abc123 "A1:D100" --by B --order desc -A user@example.com
        ruffly-google-sheets sort abc123 "A1:D100" --by C --header -A user@example.com
    """
    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)
        ws = sh.worksheet(sheet) if sheet else sh.sheet1

        # Convert column letter to index (A=0, B=1, etc.)
        col_letter = sort_column.upper()
        col_index = 0
        for char in col_letter:
            col_index = col_index * 26 + (ord(char) - ord('A') + 1)
        col_index -= 1  # 0-indexed

        # Get the range to sort
        values = ws.get(range_notation)
        if not values:
            error_exit("No data in range")

        # Separate header if needed
        header = None
        if has_header and len(values) > 0:
            header = values[0]
            values = values[1:]

        # Sort the data
        def sort_key(row):
            if col_index >= len(row):
                return ""
            val = row[col_index]
            # Try numeric sort
            try:
                return (0, float(val.replace(",", "").replace("$", "")))
            except (ValueError, AttributeError):
                return (1, str(val).lower())

        sorted_values = sorted(values, key=sort_key, reverse=(order == "desc"))

        # Reconstruct with header
        if header:
            sorted_values = [header] + sorted_values

        # Write back
        ws.update(values=sorted_values, range_name=range_notation)

        log_operation(
            service="google-sheets",
            operation="update",
            resource_type="sort",
            resource_id=f"{spreadsheet_id}/{ws.title}/{range_notation}",
            details={"column": sort_column, "order": order},
        )

        output({
            "sorted": True,
            "range": range_notation,
            "by": sort_column,
            "order": order,
            "rows": len(sorted_values),
            "sheet": ws.title,
        })
    except Exception as e:
        handle_api_error(e)


# --- Find/Replace commands ---

@cli.command("find")
@account_option
@click.argument("spreadsheet_id")
@click.argument("search_text")
@click.option("--sheet", "-s", help="Sheet name (search all sheets if not specified)")
@click.option("--match-case", "-c", is_flag=True, help="Case-sensitive search")
@click.option("--match-entire", "-e", is_flag=True, help="Match entire cell contents")
def find_text(account_email: str, spreadsheet_id: str, search_text: str, sheet: Optional[str],
              match_case: bool, match_entire: bool):
    """Find cells containing text.

    Examples:
        ruffly-google-sheets find abc123 "error" -A user@example.com
        ruffly-google-sheets find abc123 "Total" --sheet "Summary" -A user@example.com
        ruffly-google-sheets find abc123 "ERROR" --match-case -A user@example.com
    """
    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)

        if sheet:
            worksheets = [sh.worksheet(sheet)]
        else:
            worksheets = sh.worksheets()

        results = []
        for ws in worksheets:
            try:
                if match_entire:
                    cells = ws.findall(search_text, case_sensitive=match_case)
                else:
                    # Use regex for partial match
                    import re
                    flags = 0 if match_case else re.IGNORECASE
                    pattern = re.compile(re.escape(search_text), flags)
                    cells = ws.findall(pattern)

                for cell in cells:
                    results.append({
                        "sheet": ws.title,
                        "cell": cell.address,
                        "row": cell.row,
                        "col": cell.col,
                        "value": cell.value,
                    })
            except Exception:
                # Skip sheets with errors
                continue

        output({
            "found": len(results),
            "search": search_text,
            "matches": results,
        })
    except Exception as e:
        handle_api_error(e)


@cli.command("replace")
@account_option
@click.argument("spreadsheet_id")
@click.argument("search_text")
@click.argument("replacement_text")
@click.option("--sheet", "-s", help="Sheet name (replace in all sheets if not specified)")
@click.option("--match-case", "-c", is_flag=True, help="Case-sensitive search")
@click.option("--match-entire", "-e", is_flag=True, help="Match entire cell contents only")
@dry_run_option
@confirm_option
@force_option
@max_batch_option
def replace_text(account_email: str, spreadsheet_id: str, search_text: str, replacement_text: str,
                 sheet: Optional[str], match_case: bool, match_entire: bool,
                 dry_run: bool, confirm: bool, force: bool, max_batch: int):
    """Find and replace text in cells.

    Examples:
        ruffly-google-sheets replace abc123 "old" "new" -A user@example.com
        ruffly-google-sheets replace abc123 "Draft" "Final" --sheet "Report" -A user@example.com
        ruffly-google-sheets replace abc123 "error" "fixed" --match-case -A user@example.com
    """
    try:
        gc = get_client(account_email)
        sh = gc.open_by_key(spreadsheet_id)

        if sheet:
            worksheets = [sh.worksheet(sheet)]
        else:
            worksheets = sh.worksheets()

        # First pass: discover all matching cells
        all_matches = []
        for ws in worksheets:
            try:
                if match_entire:
                    cells = ws.findall(search_text, case_sensitive=match_case)
                else:
                    import re
                    flags = 0 if match_case else re.IGNORECASE
                    pattern = re.compile(re.escape(search_text), flags)
                    cells = ws.findall(pattern)

                for cell in cells:
                    old_value = cell.value
                    if match_entire:
                        new_value = replacement_text
                    else:
                        if match_case:
                            new_value = old_value.replace(search_text, replacement_text)
                        else:
                            import re
                            new_value = re.sub(
                                re.escape(search_text), replacement_text, old_value,
                                flags=re.IGNORECASE
                            )
                    all_matches.append({
                        "ws": ws,
                        "cell": cell,
                        "old_value": old_value,
                        "new_value": new_value,
                    })
            except Exception:
                continue

        # Build items for safety check
        items = [
            {"id": f"{spreadsheet_id}/{m['ws'].title}/{m['cell'].address}", "cell": m["cell"].address, "sheet": m["ws"].title}
            for m in all_matches
        ]

        blocked = run_safety_checks(
            operation="replace",
            resource_type="cells",
            tool="ruffly-google-sheets",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
            max_batch=max_batch,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        # Second pass: perform updates grouped by worksheet
        total_replaced = 0
        replacements = []
        ws_updates = {}

        for match in all_matches:
            ws = match["ws"]
            if ws.title not in ws_updates:
                ws_updates[ws.title] = {"ws": ws, "updates": []}

            ws_updates[ws.title]["updates"].append({
                "range": match["cell"].address,
                "values": [[match["new_value"]]]
            })
            replacements.append({
                "sheet": ws.title,
                "cell": match["cell"].address,
                "old": match["old_value"],
                "new": match["new_value"],
            })

        for ws_data in ws_updates.values():
            if ws_data["updates"]:
                ws_data["ws"].batch_update(ws_data["updates"])
                total_replaced += len(ws_data["updates"])

        log_operation(
            service="google-sheets",
            operation="update",
            resource_type="replace",
            resource_id=spreadsheet_id,
            details={"search": search_text, "replacement": replacement_text, "cells_replaced": total_replaced},
        )

        output(format_destructive_result("replace", "cells", items, details={
            "replaced": total_replaced,
            "search": search_text,
            "replacement": replacement_text,
            "changes": replacements,
        }))
    except Exception as e:
        handle_api_error(e)


# --- Test command ---

@cli.command("test")
@account_option
def test_connection(account_email: str):
    """Test API connection."""
    try:
        gc = get_client(account_email)
        # Try to list spreadsheets to verify connection
        gc.openall()[:1]
        output({"connected": True, "account": account_email})
    except Exception as e:
        output({"connected": False, "error": str(e)})


# --- Audit commands ---

@cli.group()
def audit():
    """View audit log of mutations."""
    pass


@audit.command("list")
@click.option("--days", "-d", default=7, help="Days to look back")
@click.option("--operation", "-o", type=click.Choice(["create", "update", "delete"]), help="Filter by operation")
@click.option("--type", "-t", "resource_type", help="Filter by resource type")
@click.option("--limit", "-n", default=50, help="Maximum entries")
def audit_list(days: int, operation: Optional[str], resource_type: Optional[str], limit: int):
    """List recent audit log entries."""
    entries = get_audit_log(
        service="google-sheets",
        days=days,
        operation=operation,
        resource_type=resource_type,
        limit=limit,
    )
    output({"entries": entries, "count": len(entries)})


@audit.command("stats")
def audit_stats():
    """Show audit log statistics."""
    stats = get_audit_stats()
    service_stats = stats.get("services", {}).get("google-sheets", {})
    output({
        "service": "google-sheets",
        "entries": service_stats.get("entries", 0),
        "size_bytes": service_stats.get("size_bytes", 0),
        "oldest": service_stats.get("oldest"),
        "newest": service_stats.get("newest"),
    })


@audit.command("cleanup")
@click.option("--days", "-d", default=30, help="Keep logs newer than this many days")
def audit_cleanup(days: int):
    """Remove old audit log files."""
    removed = clear_audit_log(service="google-sheets", days_to_keep=days)
    output({"removed_files": removed, "kept_days": days})


if __name__ == "__main__":
    cli()
