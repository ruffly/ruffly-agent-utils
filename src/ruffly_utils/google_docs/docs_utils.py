#!/usr/bin/env python3
"""Google Docs CLI for document management.

Provides commands to create, manage, share, and format Google Docs.
Supports markdown conversion, comments, revisions, and template variables.
"""

import csv
import difflib
import io
import json
import re
import sys
from functools import wraps
from pathlib import Path
from typing import Any, Optional

import click

from ruffly_utils.audit import log_operation, get_audit_log, clear_audit_log, get_audit_stats
from ruffly_utils.google_auth import get_credentials, list_accounts, has_account
from ruffly_utils.google_auth.scopes import get_service_scopes
from ruffly_utils.safety import (
    confirm_option,
    dry_run_option,
    force_option,
    format_destructive_result,
    run_safety_checks,
)
from ruffly_utils.update_check import add_update_check_to_cli

# Per-account service caches
_docs_services: dict[str, Any] = {}
_drive_services: dict[str, Any] = {}

# MIME types
GOOGLE_DOC_MIME_TYPE = "application/vnd.google-apps.document"

# Export formats
EXPORT_MIME_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "txt": "text/plain",
    "html": "text/html",
    "rtf": "application/rtf",
    "odt": "application/vnd.oasis.opendocument.text",
}

# Named paragraph styles
PARAGRAPH_STYLES = [
    "NORMAL_TEXT",
    "TITLE",
    "SUBTITLE",
    "HEADING_1",
    "HEADING_2",
    "HEADING_3",
    "HEADING_4",
    "HEADING_5",
    "HEADING_6",
]


def output(data: Any) -> None:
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


def get_docs_service(account_email: str):
    """Get or create Google Docs API service for an account."""
    global _docs_services
    if account_email not in _docs_services:
        try:
            from googleapiclient.discovery import build
        except ImportError:
            error_exit(
                "google-api-python-client not installed. Install with:\n"
                "  pip install google-api-python-client"
            )

        if not has_account(account_email):
            error_exit(
                f"Account not logged in: {account_email}. Run:\n"
                "  ruffly-google-auth add"
            )

        creds = get_credentials(account_email, scopes=get_service_scopes("docs"))
        _docs_services[account_email] = build("docs", "v1", credentials=creds)

    return _docs_services[account_email]


def get_drive_service(account_email: str):
    """Get or create Google Drive API service for an account."""
    global _drive_services
    if account_email not in _drive_services:
        try:
            from googleapiclient.discovery import build
        except ImportError:
            error_exit(
                "google-api-python-client not installed. Install with:\n"
                "  pip install google-api-python-client"
            )

        if not has_account(account_email):
            error_exit(
                f"Account not logged in: {account_email}. Run:\n"
                "  ruffly-google-auth add"
            )

        creds = get_credentials(account_email, scopes=get_service_scopes("docs"))
        _drive_services[account_email] = build("drive", "v3", credentials=creds)

    return _drive_services[account_email]


def get_document_url(document_id: str) -> str:
    """Get the web URL for a document."""
    return f"https://docs.google.com/document/d/{document_id}/edit"


def handle_api_error(error) -> None:
    """Handle Google API errors with user-friendly messages."""
    message = str(error)

    if "not found" in message.lower() or "404" in message:
        error_exit(f"Document not found: {message}")
    elif "PERMISSION_DENIED" in message or "403" in message:
        error_exit("Permission denied. Check your access to this document.")
    elif "UNAUTHENTICATED" in message or "401" in message:
        error_exit("Authentication failed. Run: ruffly-google-auth add")
    else:
        error_exit(f"API error: {message}")


def hex_to_rgb_color(hex_color: str) -> dict:
    """Convert hex color to Google Docs RGB format (0-1 range)."""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) != 6:
        error_exit(f"Invalid hex color: {hex_color}. Use format: #RRGGBB")
    r = int(hex_color[0:2], 16) / 255.0
    g = int(hex_color[2:4], 16) / 255.0
    b = int(hex_color[4:6], 16) / 255.0
    return {"red": r, "green": g, "blue": b}


def extract_text_from_document(document: dict) -> str:
    """Extract plain text from document structure."""
    text_parts = []

    def extract_from_content(content: list) -> None:
        for element in content:
            if "paragraph" in element:
                for elem in element["paragraph"].get("elements", []):
                    if "textRun" in elem:
                        text_parts.append(elem["textRun"].get("content", ""))
            elif "table" in element:
                for row in element["table"].get("tableRows", []):
                    for cell in row.get("tableCells", []):
                        cell_content = cell.get("content", [])
                        extract_from_content(cell_content)
            elif "tableOfContents" in element:
                toc_content = element["tableOfContents"].get("content", [])
                extract_from_content(toc_content)

    body_content = document.get("body", {}).get("content", [])
    extract_from_content(body_content)
    return "".join(text_parts)


def extract_markdown_from_document(document: dict) -> str:
    """Convert document structure to markdown."""
    md_parts = []

    def get_style_prefix(paragraph: dict) -> str:
        """Get markdown prefix for paragraph style."""
        style = paragraph.get("paragraphStyle", {}).get("namedStyleType", "NORMAL_TEXT")
        style_map = {
            "TITLE": "# ",
            "HEADING_1": "# ",
            "HEADING_2": "## ",
            "HEADING_3": "### ",
            "HEADING_4": "#### ",
            "HEADING_5": "##### ",
            "HEADING_6": "###### ",
        }
        return style_map.get(style, "")

    def format_text_run(text_run: dict) -> str:
        """Format text run with inline markdown."""
        content = text_run.get("content", "")
        style = text_run.get("textStyle", {})

        # Don't format whitespace-only content
        if not content.strip():
            return content

        if style.get("bold"):
            content = f"**{content.strip()}**"
        if style.get("italic"):
            content = f"*{content.strip()}*"
        if style.get("strikethrough"):
            content = f"~~{content.strip()}~~"
        if style.get("link", {}).get("url"):
            url = style["link"]["url"]
            content = f"[{content.strip()}]({url})"

        return content

    def extract_from_content(content: list) -> None:
        for element in content:
            if "paragraph" in element:
                para = element["paragraph"]
                prefix = get_style_prefix(para)
                para_text = ""

                # Check for bullet/list
                bullet = para.get("bullet")
                if bullet:
                    nesting = bullet.get("nestingLevel", 0)
                    indent = "  " * nesting
                    prefix = f"{indent}- "

                for elem in para.get("elements", []):
                    if "textRun" in elem:
                        para_text += format_text_run(elem["textRun"])

                if para_text.strip():
                    md_parts.append(f"{prefix}{para_text.rstrip()}")
                else:
                    md_parts.append("")

            elif "table" in element:
                # Simple table conversion
                table = element["table"]
                rows = table.get("tableRows", [])
                if rows:
                    for row_idx, row in enumerate(rows):
                        row_cells = []
                        for cell in row.get("tableCells", []):
                            cell_text = ""
                            for content_elem in cell.get("content", []):
                                if "paragraph" in content_elem:
                                    for elem in content_elem["paragraph"].get("elements", []):
                                        if "textRun" in elem:
                                            cell_text += elem["textRun"].get("content", "").strip()
                            row_cells.append(cell_text)
                        md_parts.append("| " + " | ".join(row_cells) + " |")
                        if row_idx == 0:
                            # Add header separator
                            md_parts.append("|" + "|".join(["---"] * len(row_cells)) + "|")
                md_parts.append("")

    body_content = document.get("body", {}).get("content", [])
    extract_from_content(body_content)
    return "\n".join(md_parts)


def find_text_ranges(document: dict, search_text: str, match_case: bool = False) -> list[tuple[int, int]]:
    """Find all occurrences of text and return their index ranges."""
    ranges = []
    full_text = extract_text_from_document(document)

    if not match_case:
        search_lower = search_text.lower()
        text_lower = full_text.lower()
        start = 0
        while True:
            idx = text_lower.find(search_lower, start)
            if idx == -1:
                break
            # Offset by 1 because Google Docs indices start at 1
            ranges.append((idx + 1, idx + 1 + len(search_text)))
            start = idx + 1
    else:
        start = 0
        while True:
            idx = full_text.find(search_text, start)
            if idx == -1:
                break
            ranges.append((idx + 1, idx + 1 + len(search_text)))
            start = idx + 1

    return ranges


def get_tables_from_document(document: dict) -> list[dict]:
    """Extract table information from document structure."""
    tables = []
    content = document.get("body", {}).get("content", [])

    for i, element in enumerate(content):
        if "table" in element:
            table = element["table"]
            tables.append({
                "index": len(tables),
                "content_index": i,
                "start_index": element.get("startIndex"),
                "end_index": element.get("endIndex"),
                "rows": table.get("rows"),
                "columns": table.get("columns"),
            })

    return tables


def get_images_from_document(document: dict) -> list[dict]:
    """Extract image information from document structure."""
    images = []

    def find_images(content: list) -> None:
        for element in content:
            if "paragraph" in element:
                for elem in element["paragraph"].get("elements", []):
                    if "inlineObjectElement" in elem:
                        obj_id = elem["inlineObjectElement"].get("inlineObjectId")
                        if obj_id:
                            inline_objects = document.get("inlineObjects", {})
                            obj = inline_objects.get(obj_id, {})
                            embedded = obj.get("inlineObjectProperties", {}).get("embeddedObject", {})
                            images.append({
                                "id": obj_id,
                                "start_index": elem.get("startIndex"),
                                "end_index": elem.get("endIndex"),
                                "title": embedded.get("title"),
                                "description": embedded.get("description"),
                                "source_uri": embedded.get("imageProperties", {}).get("sourceUri"),
                                "size": {
                                    "width": embedded.get("size", {}).get("width", {}).get("magnitude"),
                                    "height": embedded.get("size", {}).get("height", {}).get("magnitude"),
                                },
                            })
            elif "table" in element:
                for row in element["table"].get("tableRows", []):
                    for cell in row.get("tableCells", []):
                        find_images(cell.get("content", []))

    body_content = document.get("body", {}).get("content", [])
    find_images(body_content)
    return images


def format_document_info(doc: dict, drive_info: Optional[dict] = None) -> dict:
    """Format document info for output."""
    result = {
        "id": doc.get("documentId"),
        "title": doc.get("title"),
        "url": get_document_url(doc.get("documentId")),
    }

    if drive_info:
        result.update({
            "created_time": drive_info.get("createdTime"),
            "modified_time": drive_info.get("modifiedTime"),
            "owners": [o.get("emailAddress") for o in drive_info.get("owners", [])],
            "shared": drive_info.get("shared"),
            "starred": drive_info.get("starred"),
        })

    return result


# ============================================================================
# CLI Commands
# ============================================================================

@click.group()
@click.version_option()
def cli():
    """Google Docs CLI for document management.

    Create, manage, share, and format Google Docs.
    Supports markdown conversion, comments, revisions, and templates.
    """
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


# ----------------------------------------------------------------------------
# Auth commands
# ----------------------------------------------------------------------------

@cli.group()
def auth():
    """Authentication commands."""
    pass


@auth.command("login")
def auth_login():
    """Log in with your Google account.

    Use ruffly-google-auth to manage shared Google accounts.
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

    Use ruffly-google-auth to manage shared Google accounts.
    """
    output({
        "message": "Use ruffly-google-auth to manage Google accounts (shared across all Google services)",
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
            "message": "No Google accounts configured. Run: ruffly-google-auth add"
        })
        return

    output({
        "logged_in": True,
        "count": len(accounts),
        "accounts": [a["email"] for a in accounts],
        "message": "Use -A/--account EMAIL with commands to specify which account to use",
    })


# ----------------------------------------------------------------------------
# Test command
# ----------------------------------------------------------------------------

@cli.command("test")
@account_option
def test(account_email: str):
    """Test API connection."""
    try:
        docs_service = get_docs_service(account_email)
        drive_service = get_drive_service(account_email)

        # List one document to verify access
        results = drive_service.files().list(
            pageSize=1,
            q=f"mimeType='{GOOGLE_DOC_MIME_TYPE}'",
            fields="files(id, name)"
        ).execute()

        output({
            "status": "connected",
            "docs_api": "ok",
            "drive_api": "ok",
            "documents_accessible": len(results.get("files", [])) > 0,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Documents commands
# ----------------------------------------------------------------------------

@cli.group()
def documents():
    """Manage documents."""
    pass


@documents.command("list")
@click.option("--limit", "-n", default=20, help="Maximum number of documents")
@click.option("--folder", "-f", "folder_id", help="Parent folder ID")
@click.option("--query", "-q", help="Additional query filter")
@account_option
def documents_list(limit: int, folder_id: Optional[str], query: Optional[str], account_email: str):
    """List recent documents.

    Examples:
        ruffly-google-docs documents list -A user@example.com
        ruffly-google-docs documents list --limit 50 -A user@example.com
        ruffly-google-docs documents list --folder FOLDER_ID -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        q_parts = [f"mimeType='{GOOGLE_DOC_MIME_TYPE}'", "trashed=false"]
        if folder_id:
            q_parts.append(f"'{folder_id}' in parents")
        if query:
            q_parts.append(query)

        results = drive_service.files().list(
            pageSize=limit,
            q=" and ".join(q_parts),
            orderBy="modifiedTime desc",
            fields="files(id, name, createdTime, modifiedTime, owners, shared, starred, webViewLink)"
        ).execute()

        docs = []
        for f in results.get("files", []):
            docs.append({
                "id": f.get("id"),
                "name": f.get("name"),
                "url": f.get("webViewLink") or get_document_url(f.get("id")),
                "created_time": f.get("createdTime"),
                "modified_time": f.get("modifiedTime"),
                "owners": [o.get("emailAddress") for o in f.get("owners", [])],
                "shared": f.get("shared"),
                "starred": f.get("starred"),
            })

        output({
            "documents": docs,
            "count": len(docs),
        })
    except Exception as e:
        handle_api_error(e)


@documents.command("get")
@click.argument("document_id")
@click.option("--content", is_flag=True, help="Include document content structure")
@account_option
def documents_get(document_id: str, content: bool, account_email: str):
    """Get document details.

    Examples:
        ruffly-google-docs documents get DOC_ID -A user@example.com
        ruffly-google-docs documents get DOC_ID --content -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)
        drive_service = get_drive_service(account_email)

        # Get document from Docs API
        doc = docs_service.documents().get(documentId=document_id).execute()

        # Get metadata from Drive API
        drive_info = drive_service.files().get(
            fileId=document_id,
            fields="id, name, createdTime, modifiedTime, owners, shared, starred, webViewLink"
        ).execute()

        result = format_document_info(doc, drive_info)

        if content:
            result["body"] = doc.get("body", {}).get("content", [])
            result["named_ranges"] = doc.get("namedRanges", {})

        output(result)
    except Exception as e:
        handle_api_error(e)


@documents.command("create")
@click.argument("title")
@click.option("--from-markdown", "-m", "markdown_file", type=click.Path(exists=True),
              help="Create from markdown file")
@click.option("--from-template", "-t", "template_id", help="Create from template document ID")
@click.option("--folder", "-f", "folder_id", help="Parent folder ID")
@click.option("--vars", "-v", "variables", help="JSON object of template variables to substitute")
@click.option("--vars-file", type=click.Path(exists=True), help="JSON file with template variables")
@click.option("--strict", is_flag=True, help="Fail if template has unsubstituted {{variables}}")
@account_option
def documents_create(title: str, markdown_file: Optional[str], template_id: Optional[str],
                     folder_id: Optional[str], variables: Optional[str],
                     vars_file: Optional[str], strict: bool, account_email: str):
    """Create a new document.

    Examples:
        ruffly-google-docs documents create "My Document" -A user@example.com
        ruffly-google-docs documents create "Report" --from-markdown report.md -A user@example.com
        ruffly-google-docs documents create "Contract" --from-template TEMPLATE_ID --vars '{"name":"John"}' -A user@example.com
        ruffly-google-docs documents create "Contract" --from-template TEMPLATE_ID --vars '{"name":"John"}' --strict -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)
        drive_service = get_drive_service(account_email)

        # Parse variables if provided
        var_dict = {}
        if vars_file:
            with open(vars_file) as f:
                var_dict = json.load(f)
        if variables:
            var_dict.update(json.loads(variables))

        if template_id:
            # Create from template by copying
            copy_metadata = {"name": title}
            if folder_id:
                copy_metadata["parents"] = [folder_id]

            copied = drive_service.files().copy(
                fileId=template_id,
                body=copy_metadata,
                fields="id, name, webViewLink"
            ).execute()

            document_id = copied.get("id")

            # Apply variable substitutions
            if var_dict:
                requests = []
                for var_name, var_value in var_dict.items():
                    requests.append({
                        "replaceAllText": {
                            "containsText": {
                                "text": f"{{{{{var_name}}}}}",
                                "matchCase": True,
                            },
                            "replaceText": str(var_value),
                        }
                    })

                if requests:
                    docs_service.documents().batchUpdate(
                        documentId=document_id,
                        body={"requests": requests}
                    ).execute()

            # Strict mode: check for any remaining {{variables}} in the document
            unsubstituted = []
            if strict:
                doc = docs_service.documents().get(documentId=document_id).execute()
                text_content = extract_text_from_document(doc)
                # Find all {{variable}} patterns
                remaining_vars = re.findall(r'\{\{([^}]+)\}\}', text_content)
                if remaining_vars:
                    unsubstituted = list(set(remaining_vars))
                    # Delete the created document since it's incomplete
                    drive_service.files().delete(fileId=document_id).execute()
                    error_exit(
                        f"Template has unsubstituted variables: {unsubstituted}. "
                        "Document was not created. Provide values for these variables or remove --strict."
                    )

            log_operation(
                service="google-docs",
                operation="create",
                resource_type="document",
                resource_id=document_id,
                details={"title": title, "from_template": template_id, "variables": list(var_dict.keys())},
            )

            output({
                "created": True,
                "id": document_id,
                "title": title,
                "url": get_document_url(document_id),
                "from_template": template_id,
                "variables_applied": list(var_dict.keys()),
            })

        elif markdown_file:
            # Create from markdown using markgdoc
            try:
                from markgdoc.markgdoc import process_markdown_content
            except ImportError:
                error_exit(
                    "markgdoc not installed. Install with:\n"
                    "  pip install markgdoc"
                )

            # Read markdown content
            md_content = Path(markdown_file).read_text()

            # Create empty document first (markgdoc's convert_to_google_docs
            # doesn't support passing a service object for doc creation)
            doc = docs_service.documents().create(body={"title": title}).execute()
            document_id = doc.get("documentId")

            # Use markgdoc to process the markdown content into the document
            process_markdown_content(docs_service, document_id, md_content, debug=False)

            # Move to folder if specified
            if folder_id:
                # Get current parents
                file_info = drive_service.files().get(
                    fileId=document_id,
                    fields="parents"
                ).execute()
                previous_parents = ",".join(file_info.get("parents", []))

                drive_service.files().update(
                    fileId=document_id,
                    addParents=folder_id,
                    removeParents=previous_parents,
                    fields="id, parents"
                ).execute()

            log_operation(
                service="google-docs",
                operation="create",
                resource_type="document",
                resource_id=document_id,
                details={"title": title, "from_markdown": markdown_file},
            )

            output({
                "created": True,
                "id": document_id,
                "title": title,
                "url": get_document_url(document_id),
                "from_markdown": markdown_file,
            })

        else:
            # Create blank document
            doc_body = {"title": title}
            doc = docs_service.documents().create(body=doc_body).execute()
            document_id = doc.get("documentId")

            # Move to folder if specified
            if folder_id:
                # Get current parents
                file_info = drive_service.files().get(
                    fileId=document_id,
                    fields="parents"
                ).execute()
                previous_parents = ",".join(file_info.get("parents", []))

                drive_service.files().update(
                    fileId=document_id,
                    addParents=folder_id,
                    removeParents=previous_parents,
                    fields="id, parents"
                ).execute()

            log_operation(
                service="google-docs",
                operation="create",
                resource_type="document",
                resource_id=document_id,
                details={"title": title},
            )

            output({
                "created": True,
                "id": document_id,
                "title": title,
                "url": get_document_url(document_id),
            })

    except Exception as e:
        handle_api_error(e)


@documents.command("update")
@click.argument("document_id")
@click.option("--title", "-t", help="New document title")
@account_option
def documents_update(document_id: str, title: Optional[str], account_email: str):
    """Update document properties.

    Examples:
        ruffly-google-docs documents update DOC_ID --title "New Title" -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        updates = {}
        if title:
            updates["name"] = title

        if not updates:
            error_exit("No updates specified. Use --title to update the document title.")

        result = drive_service.files().update(
            fileId=document_id,
            body=updates,
            fields="id, name, webViewLink"
        ).execute()

        log_operation(
            service="google-docs",
            operation="update",
            resource_type="document",
            resource_id=document_id,
            details=updates,
        )

        output({
            "updated": True,
            "id": result.get("id"),
            "title": result.get("name"),
            "url": result.get("webViewLink") or get_document_url(document_id),
        })
    except Exception as e:
        handle_api_error(e)


@documents.command("delete")
@click.argument("document_id")
@dry_run_option
@confirm_option
@force_option
@account_option
def documents_delete(document_id: str, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Delete a document.

    Examples:
        ruffly-google-docs documents delete DOC_ID --confirm -A user@example.com
        ruffly-google-docs documents delete DOC_ID --dry-run -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        # Get document info first
        doc_info = drive_service.files().get(
            fileId=document_id,
            fields="id, name"
        ).execute()

        items = [{"id": document_id, "name": doc_info.get("name"), "type": "document"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="document",
            tool="ruffly-google-docs",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        drive_service.files().delete(fileId=document_id).execute()

        log_operation(
            service="google-docs",
            operation="delete",
            resource_type="document",
            resource_id=document_id,
            details={"name": doc_info.get("name")},
        )

        output(format_destructive_result("delete", "document", items))
    except Exception as e:
        handle_api_error(e)


@documents.command("copy")
@click.argument("document_id")
@click.option("--title", "-t", help="Title for the copy")
@click.option("--folder", "-f", "folder_id", help="Destination folder ID")
@account_option
def documents_copy(document_id: str, title: Optional[str], folder_id: Optional[str], account_email: str):
    """Copy a document.

    Examples:
        ruffly-google-docs documents copy DOC_ID -A user@example.com
        ruffly-google-docs documents copy DOC_ID --title "Copy of Report" -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        # Get original document info
        original = drive_service.files().get(
            fileId=document_id,
            fields="id, name"
        ).execute()

        copy_body = {}
        if title:
            copy_body["name"] = title
        else:
            copy_body["name"] = f"Copy of {original.get('name')}"

        if folder_id:
            copy_body["parents"] = [folder_id]

        result = drive_service.files().copy(
            fileId=document_id,
            body=copy_body,
            fields="id, name, webViewLink"
        ).execute()

        log_operation(
            service="google-docs",
            operation="copy",
            resource_type="document",
            resource_id=result.get("id"),
            details={"source_id": document_id, "title": result.get("name")},
        )

        output({
            "copied": True,
            "id": result.get("id"),
            "title": result.get("name"),
            "url": result.get("webViewLink") or get_document_url(result.get("id")),
            "source_id": document_id,
        })
    except Exception as e:
        handle_api_error(e)


@documents.command("move")
@click.argument("document_id")
@click.argument("folder_id")
@account_option
def documents_move(document_id: str, folder_id: str, account_email: str):
    """Move document to another folder.

    Examples:
        ruffly-google-docs documents move DOC_ID FOLDER_ID -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        # Get current parents
        file_info = drive_service.files().get(
            fileId=document_id,
            fields="id, name, parents"
        ).execute()
        previous_parents = ",".join(file_info.get("parents", []))

        result = drive_service.files().update(
            fileId=document_id,
            addParents=folder_id,
            removeParents=previous_parents,
            fields="id, name, parents, webViewLink"
        ).execute()

        log_operation(
            service="google-docs",
            operation="move",
            resource_type="document",
            resource_id=document_id,
            details={"from_parents": previous_parents, "to_folder": folder_id},
        )

        output({
            "moved": True,
            "id": result.get("id"),
            "title": result.get("name"),
            "url": result.get("webViewLink") or get_document_url(document_id),
            "folder_id": folder_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Sharing commands (Drive API)
# ----------------------------------------------------------------------------

@cli.group()
def sharing():
    """Manage document sharing and permissions."""
    pass


@sharing.command("list")
@click.argument("document_id")
@account_option
def sharing_list(document_id: str, account_email: str):
    """List permissions for a document.

    Examples:
        ruffly-google-docs sharing list DOC_ID -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        permissions = drive_service.permissions().list(
            fileId=document_id,
            fields="permissions(id, type, role, emailAddress, displayName, domain)"
        ).execute()

        perms_data = [
            {
                "id": p.get("id"),
                "type": p.get("type"),
                "role": p.get("role"),
                "email": p.get("emailAddress"),
                "display_name": p.get("displayName"),
                "domain": p.get("domain"),
            }
            for p in permissions.get("permissions", [])
        ]

        output({
            "document_id": document_id,
            "permissions": perms_data,
            "count": len(perms_data),
        })
    except Exception as e:
        handle_api_error(e)


@sharing.command("add")
@click.argument("document_id")
@click.argument("email_or_domain", required=False)
@click.option("--role", "-r", default="reader",
              type=click.Choice(["reader", "commenter", "writer"]),
              help="Permission role")
@click.option("--anyone-with-link", is_flag=True, help="Make accessible to anyone with the link")
@click.option("--domain", "-d", "domain_name", help="Share with entire domain")
@click.option("--notify/--no-notify", default=True, help="Send notification email")
@click.option("--message", "-m", help="Notification message")
@account_option
def sharing_add(document_id: str, email_or_domain: Optional[str], role: str,
                anyone_with_link: bool, domain_name: Optional[str],
                notify: bool, message: Optional[str], account_email: str):
    """Share a document.

    Examples:
        ruffly-google-docs sharing add DOC_ID user@example.com -A me@example.com
        ruffly-google-docs sharing add DOC_ID user@example.com --role writer -A me@example.com
        ruffly-google-docs sharing add DOC_ID --anyone-with-link -A me@example.com
        ruffly-google-docs sharing add DOC_ID --domain example.com -A me@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        if anyone_with_link:
            permission = {
                "type": "anyone",
                "role": role,
            }
            notify = False  # Can't notify "anyone"
        elif domain_name:
            permission = {
                "type": "domain",
                "role": role,
                "domain": domain_name,
            }
            notify = False  # Can't notify a domain
        elif email_or_domain:
            permission = {
                "type": "user",
                "role": role,
                "emailAddress": email_or_domain,
            }
        else:
            error_exit("Specify an email, --anyone-with-link, or --domain")

        # Build API call parameters
        create_params = {
            "fileId": document_id,
            "body": permission,
            "fields": "id, type, role, emailAddress, domain"
        }
        # Only include notification params for user-type permissions
        if permission.get("type") == "user":
            create_params["sendNotificationEmail"] = notify
            if message:
                create_params["emailMessage"] = message

        result = drive_service.permissions().create(**create_params).execute()

        # Get the document's web link
        file_info = drive_service.files().get(
            fileId=document_id,
            fields="webViewLink"
        ).execute()

        log_operation(
            service="google-docs",
            operation="create",
            resource_type="permission",
            resource_id=result.get("id"),
            details={
                "document_id": document_id,
                "type": result.get("type"),
                "role": role,
                "email": result.get("emailAddress"),
                "domain": result.get("domain"),
            },
        )

        output({
            "shared": True,
            "document_id": document_id,
            "permission_id": result.get("id"),
            "type": result.get("type"),
            "role": role,
            "email": result.get("emailAddress"),
            "domain": result.get("domain"),
            "url": file_info.get("webViewLink") or get_document_url(document_id),
        })
    except Exception as e:
        handle_api_error(e)


@sharing.command("remove")
@click.argument("document_id")
@click.argument("permission_id")
@dry_run_option
@confirm_option
@force_option
@account_option
def sharing_remove(document_id: str, permission_id: str, dry_run: bool,
                   confirm: bool, force: bool, account_email: str):
    """Remove a permission from a document.

    Examples:
        ruffly-google-docs sharing remove DOC_ID PERM_ID --confirm -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        items = [{"id": permission_id, "document_id": document_id, "type": "permission"}]

        blocked = run_safety_checks(
            operation="remove",
            resource_type="permission",
            tool="ruffly-google-docs",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        drive_service.permissions().delete(
            fileId=document_id,
            permissionId=permission_id
        ).execute()

        log_operation(
            service="google-docs",
            operation="delete",
            resource_type="permission",
            resource_id=permission_id,
            details={"document_id": document_id},
        )

        output(format_destructive_result("remove", "permission", items))
    except Exception as e:
        handle_api_error(e)


@sharing.command("link")
@click.argument("document_id")
@click.option("--anyone-with-link", is_flag=True,
              help="Enable 'anyone with link' access (creates permission if needed)")
@click.option("--role", "-r", default="reader",
              type=click.Choice(["reader", "commenter", "writer"]),
              help="Role for anyone with link")
@account_option
def sharing_link(document_id: str, anyone_with_link: bool, role: str, account_email: str):
    """Get shareable link for a document.

    Note: --anyone-with-link creates a new permission if one doesn't exist.
    If "anyone with link" access already exists, this will create a duplicate
    permission (which is harmless but may appear in 'sharing list').

    Examples:
        ruffly-google-docs sharing link DOC_ID -A user@example.com
        ruffly-google-docs sharing link DOC_ID --anyone-with-link -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        if anyone_with_link:
            # Create "anyone with link" permission
            permission = {
                "type": "anyone",
                "role": role,
            }
            drive_service.permissions().create(
                fileId=document_id,
                body=permission
            ).execute()

            log_operation(
                service="google-docs",
                operation="create",
                resource_type="permission",
                resource_id=document_id,
                details={"type": "anyone", "role": role},
            )

        # Get the document's web link and sharing status
        file_info = drive_service.files().get(
            fileId=document_id,
            fields="webViewLink, shared"
        ).execute()

        # Check current access level
        permissions = drive_service.permissions().list(
            fileId=document_id,
            fields="permissions(type, role)"
        ).execute()

        access_level = "restricted"
        for p in permissions.get("permissions", []):
            if p.get("type") == "anyone":
                access_level = f"anyone_with_link ({p.get('role')})"
                break
            elif p.get("type") == "domain":
                access_level = f"domain ({p.get('role')})"

        output({
            "document_id": document_id,
            "url": file_info.get("webViewLink") or get_document_url(document_id),
            "access": access_level,
            "shared": file_info.get("shared"),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Comments commands (Drive API)
# ----------------------------------------------------------------------------

@cli.group()
def comments():
    """Manage document comments."""
    pass


@comments.command("list")
@click.argument("document_id")
@click.option("--include-deleted", is_flag=True, help="Include deleted comments")
@click.option("--include-resolved", is_flag=True, help="Include resolved comments")
@account_option
def comments_list(document_id: str, include_deleted: bool, include_resolved: bool, account_email: str):
    """List comments on a document with full context and replies.

    Each comment includes the quoted text (context) it's anchored to,
    which is essential for understanding review feedback.

    Examples:
        ruffly-google-docs comments list DOC_ID -A user@example.com
        ruffly-google-docs comments list DOC_ID --include-resolved -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        comments_result = drive_service.comments().list(
            fileId=document_id,
            includeDeleted=include_deleted,
            fields="comments(id, author, content, quotedFileContent, resolved, deleted, createdTime, modifiedTime, replies(id, author, content, createdTime, action))"
        ).execute()

        comments_data = []
        for c in comments_result.get("comments", []):
            if not include_resolved and c.get("resolved"):
                continue

            # Build full reply details
            replies_data = []
            for reply in c.get("replies", []):
                replies_data.append({
                    "id": reply.get("id"),
                    "author": reply.get("author", {}).get("displayName"),
                    "author_email": reply.get("author", {}).get("emailAddress"),
                    "content": reply.get("content"),
                    "created_time": reply.get("createdTime"),
                    "action": reply.get("action"),  # "resolve" or "reopen"
                })

            comment_info = {
                "id": c.get("id"),
                "author": c.get("author", {}).get("displayName"),
                "author_email": c.get("author", {}).get("emailAddress"),
                "content": c.get("content"),
                "quoted_text": c.get("quotedFileContent", {}).get("value"),
                "resolved": c.get("resolved"),
                "deleted": c.get("deleted"),
                "created_time": c.get("createdTime"),
                "modified_time": c.get("modifiedTime"),
                "replies": replies_data,
                "reply_count": len(replies_data),
            }
            comments_data.append(comment_info)

        output({
            "document_id": document_id,
            "comments": comments_data,
            "count": len(comments_data),
        })
    except Exception as e:
        handle_api_error(e)


@comments.command("add")
@click.argument("document_id")
@click.argument("content")
@click.option("--anchor", "-a", help="Text to anchor the comment to (for contextual comments)")
@account_option
def comments_add(document_id: str, content: str, anchor: Optional[str], account_email: str):
    """Add a comment to a document.

    Examples:
        ruffly-google-docs comments add DOC_ID "Great work!" -A user@example.com
        ruffly-google-docs comments add DOC_ID "Fix this" --anchor "the error" -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        comment_body = {"content": content}
        if anchor:
            comment_body["quotedFileContent"] = {"value": anchor}

        result = drive_service.comments().create(
            fileId=document_id,
            body=comment_body,
            fields="id, author, content, quotedFileContent, createdTime"
        ).execute()

        log_operation(
            service="google-docs",
            operation="create",
            resource_type="comment",
            resource_id=result.get("id"),
            details={"document_id": document_id, "anchor": anchor},
        )

        output({
            "created": True,
            "id": result.get("id"),
            "document_id": document_id,
            "content": result.get("content"),
            "anchor": result.get("quotedFileContent", {}).get("value"),
            "created_time": result.get("createdTime"),
        })
    except Exception as e:
        handle_api_error(e)


@comments.command("reply")
@click.argument("document_id")
@click.argument("comment_id")
@click.argument("content")
@account_option
def comments_reply(document_id: str, comment_id: str, content: str, account_email: str):
    """Reply to a comment.

    Examples:
        ruffly-google-docs comments reply DOC_ID COMMENT_ID "Thanks!" -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        result = drive_service.replies().create(
            fileId=document_id,
            commentId=comment_id,
            body={"content": content},
            fields="id, author, content, createdTime"
        ).execute()

        log_operation(
            service="google-docs",
            operation="create",
            resource_type="reply",
            resource_id=result.get("id"),
            details={"document_id": document_id, "comment_id": comment_id},
        )

        output({
            "created": True,
            "id": result.get("id"),
            "document_id": document_id,
            "comment_id": comment_id,
            "content": result.get("content"),
            "created_time": result.get("createdTime"),
        })
    except Exception as e:
        handle_api_error(e)


@comments.command("resolve")
@click.argument("document_id")
@click.argument("comment_id")
@account_option
def comments_resolve(document_id: str, comment_id: str, account_email: str):
    """Resolve a comment.

    Examples:
        ruffly-google-docs comments resolve DOC_ID COMMENT_ID -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        # Resolving is done by adding a reply that marks the comment as resolved
        # But the proper way is to update the comment directly (Drive API doesn't support this)
        # We'll add a reply with action="resolve"
        result = drive_service.replies().create(
            fileId=document_id,
            commentId=comment_id,
            body={"content": "Resolved", "action": "resolve"},
            fields="id, content, createdTime"
        ).execute()

        log_operation(
            service="google-docs",
            operation="resolve",
            resource_type="comment",
            resource_id=comment_id,
            details={"document_id": document_id},
        )

        output({
            "resolved": True,
            "document_id": document_id,
            "comment_id": comment_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Revisions commands (Drive API)
# ----------------------------------------------------------------------------

@cli.group()
def revisions():
    """Manage document revisions."""
    pass


@revisions.command("list")
@click.argument("document_id")
@click.option("--limit", "-n", default=20, help="Maximum number of revisions")
@account_option
def revisions_list(document_id: str, limit: int, account_email: str):
    """List document revisions.

    Examples:
        ruffly-google-docs revisions list DOC_ID -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        results = drive_service.revisions().list(
            fileId=document_id,
            pageSize=limit,
            fields="revisions(id, modifiedTime, lastModifyingUser, size)"
        ).execute()

        revisions_data = []
        for r in results.get("revisions", []):
            revisions_data.append({
                "id": r.get("id"),
                "modified_time": r.get("modifiedTime"),
                "modified_by": r.get("lastModifyingUser", {}).get("displayName"),
                "modified_by_email": r.get("lastModifyingUser", {}).get("emailAddress"),
                "size": r.get("size"),
            })

        output({
            "document_id": document_id,
            "revisions": revisions_data,
            "count": len(revisions_data),
        })
    except Exception as e:
        handle_api_error(e)


@revisions.command("get")
@click.argument("document_id")
@click.argument("revision_id")
@account_option
def revisions_get(document_id: str, revision_id: str, account_email: str):
    """Get revision details.

    Examples:
        ruffly-google-docs revisions get DOC_ID REV_ID -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        result = drive_service.revisions().get(
            fileId=document_id,
            revisionId=revision_id,
            fields="id, mimeType, modifiedTime, lastModifyingUser, size, exportLinks"
        ).execute()

        output({
            "id": result.get("id"),
            "document_id": document_id,
            "modified_time": result.get("modifiedTime"),
            "modified_by": result.get("lastModifyingUser", {}).get("displayName"),
            "modified_by_email": result.get("lastModifyingUser", {}).get("emailAddress"),
            "size": result.get("size"),
            "export_links": result.get("exportLinks", {}),
        })
    except Exception as e:
        handle_api_error(e)


@revisions.command("export")
@click.argument("document_id")
@click.argument("revision_id")
@click.option("--format", "-f", "export_format", default="txt",
              type=click.Choice(["pdf", "docx", "txt", "html"]),
              help="Export format")
@click.option("--output", "-o", "output_path", type=click.Path(), help="Output file path")
@account_option
def revisions_export(document_id: str, revision_id: str, export_format: str,
                     output_path: Optional[str], account_email: str):
    """Export a specific revision.

    Examples:
        ruffly-google-docs revisions export DOC_ID REV_ID -A user@example.com
        ruffly-google-docs revisions export DOC_ID REV_ID --format pdf --output report.pdf -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        mime_type = EXPORT_MIME_TYPES.get(export_format)
        if not mime_type:
            error_exit(f"Unsupported export format: {export_format}")

        # Export the revision
        request = drive_service.revisions().get_media(
            fileId=document_id,
            revisionId=revision_id
        )

        # For Google Docs, we need to use export instead
        # But revisions don't support export directly, so we export as-is
        # Actually, for text we can read the revision content

        # Get revision info first
        revision_info = drive_service.revisions().get(
            fileId=document_id,
            revisionId=revision_id,
            fields="exportLinks"
        ).execute()

        export_links = revision_info.get("exportLinks", {})

        if mime_type in export_links:
            # Download from export link
            import urllib.request
            creds = get_credentials(account_email, scopes=get_service_scopes("docs"))

            # Use requests with auth
            try:
                import requests as req_lib
                headers = {"Authorization": f"Bearer {creds.token}"}
                response = req_lib.get(export_links[mime_type], headers=headers)
                content = response.content
            except ImportError:
                error_exit("requests library required for export. Install with: pip install requests")
        else:
            # Fallback: export current document (not specific revision)
            request = drive_service.files().export_media(
                fileId=document_id,
                mimeType=mime_type
            )
            content = request.execute()

        if output_path:
            Path(output_path).write_bytes(content if isinstance(content, bytes) else content.encode())
            output({
                "exported": True,
                "document_id": document_id,
                "revision_id": revision_id,
                "format": export_format,
                "path": output_path,
                "size": len(content),
            })
        else:
            # Output to stdout for text formats
            if export_format in ["txt", "html"]:
                text_content = content.decode("utf-8") if isinstance(content, bytes) else content
                output({
                    "document_id": document_id,
                    "revision_id": revision_id,
                    "format": export_format,
                    "content": text_content,
                })
            else:
                error_exit(f"Binary format '{export_format}' requires --output path")

    except Exception as e:
        handle_api_error(e)


@revisions.command("diff")
@click.argument("document_id")
@click.argument("revision_id_1")
@click.argument("revision_id_2")
@account_option
def revisions_diff(document_id: str, revision_id_1: str, revision_id_2: str, account_email: str):
    """Compare two revisions.

    Examples:
        ruffly-google-docs revisions diff DOC_ID REV1 REV2 -A user@example.com
    """
    try:
        drive_service = get_drive_service(account_email)

        # Export both revisions as text
        def get_revision_text(rev_id: str) -> str:
            try:
                revision_info = drive_service.revisions().get(
                    fileId=document_id,
                    revisionId=rev_id,
                    fields="exportLinks"
                ).execute()

                export_links = revision_info.get("exportLinks", {})
                text_mime = "text/plain"

                if text_mime in export_links:
                    creds = get_credentials(account_email, scopes=get_service_scopes("docs"))
                    try:
                        import requests as req_lib
                        headers = {"Authorization": f"Bearer {creds.token}"}
                        response = req_lib.get(export_links[text_mime], headers=headers)
                        return response.text
                    except ImportError:
                        error_exit("requests library required for diff")
                else:
                    # Fallback to current document if revision export not available
                    request = drive_service.files().export_media(
                        fileId=document_id,
                        mimeType="text/plain"
                    )
                    return request.execute().decode("utf-8")
            except Exception:
                return f"[Unable to retrieve revision {rev_id}]"

        text1 = get_revision_text(revision_id_1)
        text2 = get_revision_text(revision_id_2)

        # Compute diff
        diff = list(difflib.unified_diff(
            text1.splitlines(keepends=True),
            text2.splitlines(keepends=True),
            fromfile=f"revision {revision_id_1}",
            tofile=f"revision {revision_id_2}",
            lineterm=""
        ))

        output({
            "document_id": document_id,
            "revision_1": revision_id_1,
            "revision_2": revision_id_2,
            "diff": "".join(diff),
            "lines_changed": len([l for l in diff if l.startswith("+") or l.startswith("-")]),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Suggested edits commands (read-only)
# ----------------------------------------------------------------------------

@cli.group("suggested-edits")
def suggested_edits():
    """View suggested edits (read-only)."""
    pass


@suggested_edits.command("list")
@click.argument("document_id")
@account_option
def suggested_edits_list(document_id: str, account_email: str):
    """List suggested edits in a document.

    Note: Google Docs API provides read-only access to suggestions.

    Examples:
        ruffly-google-docs suggested-edits list DOC_ID -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        doc = docs_service.documents().get(
            documentId=document_id,
            suggestionsViewMode="PREVIEW_SUGGESTIONS_ACCEPTED"
        ).execute()

        # Extract suggestions from document structure
        suggestions = []

        def find_suggestions(content: list) -> None:
            for element in content:
                if "paragraph" in element:
                    for elem in element["paragraph"].get("elements", []):
                        # Check for suggested insertions
                        if elem.get("textRun", {}).get("suggestedInsertionIds"):
                            suggestions.append({
                                "type": "insertion",
                                "ids": elem["textRun"]["suggestedInsertionIds"],
                                "content": elem["textRun"].get("content", ""),
                                "start_index": elem.get("startIndex"),
                                "end_index": elem.get("endIndex"),
                            })
                        # Check for suggested deletions
                        if elem.get("textRun", {}).get("suggestedDeletionIds"):
                            suggestions.append({
                                "type": "deletion",
                                "ids": elem["textRun"]["suggestedDeletionIds"],
                                "content": elem["textRun"].get("content", ""),
                                "start_index": elem.get("startIndex"),
                                "end_index": elem.get("endIndex"),
                            })
                elif "table" in element:
                    for row in element["table"].get("tableRows", []):
                        for cell in row.get("tableCells", []):
                            find_suggestions(cell.get("content", []))

        body_content = doc.get("body", {}).get("content", [])
        find_suggestions(body_content)

        output({
            "document_id": document_id,
            "suggestions": suggestions,
            "count": len(suggestions),
            "note": "Suggestions are read-only via the API. Accept/reject in Google Docs UI.",
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Content commands
# ----------------------------------------------------------------------------

@cli.group()
def content():
    """Read and modify document content."""
    pass


@content.command("get")
@click.argument("document_id")
@click.option("--format", "-f", "output_format", default="text",
              type=click.Choice(["json", "text", "markdown", "html"]),
              help="Output format")
@account_option
def content_get(document_id: str, output_format: str, account_email: str):
    """Get document content.

    Examples:
        ruffly-google-docs content get DOC_ID -A user@example.com
        ruffly-google-docs content get DOC_ID --format markdown -A user@example.com
        ruffly-google-docs content get DOC_ID --format html -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)
        drive_service = get_drive_service(account_email)

        doc = docs_service.documents().get(documentId=document_id).execute()

        if output_format == "json":
            output({
                "document_id": document_id,
                "title": doc.get("title"),
                "body": doc.get("body", {}).get("content", []),
            })
        elif output_format == "markdown":
            md_content = extract_markdown_from_document(doc)
            output({
                "document_id": document_id,
                "title": doc.get("title"),
                "content": md_content,
            })
        elif output_format == "html":
            # Export as HTML via Drive API
            html_content = drive_service.files().export(
                fileId=document_id,
                mimeType="text/html"
            ).execute()
            output({
                "document_id": document_id,
                "title": doc.get("title"),
                "content": html_content.decode("utf-8") if isinstance(html_content, bytes) else html_content,
            })
        else:  # text
            text_content = extract_text_from_document(doc)
            output({
                "document_id": document_id,
                "title": doc.get("title"),
                "content": text_content,
            })
    except Exception as e:
        handle_api_error(e)


@content.command("append")
@click.argument("document_id")
@click.argument("text")
@click.option("--newline/--no-newline", default=True, help="Add newline before text")
@account_option
def content_append(document_id: str, text: str, newline: bool, account_email: str):
    """Append text to end of document.

    Examples:
        ruffly-google-docs content append DOC_ID "New paragraph" -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        # Get document to find end index
        doc = docs_service.documents().get(documentId=document_id).execute()
        body_content = doc.get("body", {}).get("content", [])

        # Find the end index (last element's endIndex - 1 to stay inside document)
        end_index = 1
        if body_content:
            last_element = body_content[-1]
            end_index = last_element.get("endIndex", 1) - 1

        insert_text = f"\n{text}" if newline else text

        requests = [
            {
                "insertText": {
                    "location": {"index": end_index},
                    "text": insert_text,
                }
            }
        ]

        docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        log_operation(
            service="google-docs",
            operation="append",
            resource_type="content",
            resource_id=document_id,
            details={"text_length": len(text)},
        )

        output({
            "appended": True,
            "document_id": document_id,
            "text_length": len(text),
            "inserted_at": end_index,
        })
    except Exception as e:
        handle_api_error(e)


@content.command("replace")
@click.argument("document_id")
@click.argument("find_text")
@click.argument("replace_text")
@click.option("--match-case", is_flag=True, help="Case-sensitive matching")
@account_option
def content_replace(document_id: str, find_text: str, replace_text: str,
                    match_case: bool, account_email: str):
    """Find and replace text.

    Supports template variable syntax: {{VARIABLE}}

    Examples:
        ruffly-google-docs content replace DOC_ID "old" "new" -A user@example.com
        ruffly-google-docs content replace DOC_ID "{{NAME}}" "John" -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        requests = [
            {
                "replaceAllText": {
                    "containsText": {
                        "text": find_text,
                        "matchCase": match_case,
                    },
                    "replaceText": replace_text,
                }
            }
        ]

        result = docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        # Get replacement count from response
        replies = result.get("replies", [])
        occurrences = 0
        if replies and "replaceAllText" in replies[0]:
            occurrences = replies[0]["replaceAllText"].get("occurrencesChanged", 0)

        log_operation(
            service="google-docs",
            operation="replace",
            resource_type="content",
            resource_id=document_id,
            details={"find": find_text, "replace": replace_text, "occurrences": occurrences},
        )

        output({
            "replaced": True,
            "document_id": document_id,
            "find_text": find_text,
            "replace_text": replace_text,
            "occurrences_changed": occurrences,
        })
    except Exception as e:
        handle_api_error(e)


@content.command("set")
@click.argument("document_id")
@click.option("--from-markdown", "-m", "markdown_file", type=click.Path(exists=True),
              help="Replace content with markdown file")
@click.option("--from-text", "-t", "text_content", help="Replace content with plain text")
@account_option
def content_set(document_id: str, markdown_file: Optional[str], text_content: Optional[str],
                account_email: str):
    """Replace all document content while preserving doc ID, sharing, and comments.

    Clears existing content and inserts new content from markdown or text.
    This is useful for iterating on shared documents where the URL needs to
    stay stable and comments need to be preserved.

    Examples:
        ruffly-google-docs content set DOC_ID --from-markdown brief.md -A user@example.com
        ruffly-google-docs content set DOC_ID --from-text "New content here" -A user@example.com
    """
    if not markdown_file and not text_content:
        error_exit("Must specify either --from-markdown or --from-text")

    if markdown_file and text_content:
        error_exit("Cannot specify both --from-markdown and --from-text")

    try:
        docs_service = get_docs_service(account_email)

        # Get document to find content range
        doc = docs_service.documents().get(documentId=document_id).execute()
        body_content = doc.get("body", {}).get("content", [])
        doc_title = doc.get("title", "")

        # Find the end index of existing content
        end_index = 1
        if body_content:
            last_element = body_content[-1]
            end_index = last_element.get("endIndex", 1) - 1

        # Clear existing content if there is any (index 1 to end_index)
        if end_index > 1:
            clear_requests = [
                {
                    "deleteContentRange": {
                        "range": {
                            "startIndex": 1,
                            "endIndex": end_index,
                        }
                    }
                }
            ]
            docs_service.documents().batchUpdate(
                documentId=document_id,
                body={"requests": clear_requests}
            ).execute()

        # Insert new content
        if markdown_file:
            # Use markgdoc for markdown conversion
            try:
                from markgdoc.markgdoc import process_markdown_content
            except ImportError:
                error_exit(
                    "markgdoc not installed. Install with:\n"
                    "  pip install markgdoc"
                )

            md_content = Path(markdown_file).read_text()
            process_markdown_content(docs_service, document_id, md_content, debug=False)
            source_info = {"from_markdown": markdown_file}

        else:
            # Insert plain text
            insert_requests = [
                {
                    "insertText": {
                        "location": {"index": 1},
                        "text": text_content,
                    }
                }
            ]
            docs_service.documents().batchUpdate(
                documentId=document_id,
                body={"requests": insert_requests}
            ).execute()
            source_info = {"from_text": True, "text_length": len(text_content)}

        log_operation(
            service="google-docs",
            operation="set",
            resource_type="content",
            resource_id=document_id,
            details=source_info,
        )

        output({
            "updated": True,
            "document_id": document_id,
            "title": doc_title,
            "url": get_document_url(document_id),
            **source_info,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Format commands
# ----------------------------------------------------------------------------

@cli.group("format")
def format_group():
    """Text formatting operations."""
    pass


@format_group.command("text")
@click.argument("document_id")
@click.argument("start_index", type=int)
@click.argument("end_index", type=int)
@click.option("--bold", is_flag=True, help="Apply bold")
@click.option("--italic", is_flag=True, help="Apply italic")
@click.option("--underline", is_flag=True, help="Apply underline")
@click.option("--strikethrough", is_flag=True, help="Apply strikethrough")
@click.option("--color", help="Text color (hex like #FF0000)")
@click.option("--background-color", "bg_color", help="Background color (hex)")
@click.option("--font", help="Font family name")
@click.option("--size", type=float, help="Font size in points")
@account_option
def format_text(document_id: str, start_index: int, end_index: int,
                bold: bool, italic: bool, underline: bool, strikethrough: bool,
                color: Optional[str], bg_color: Optional[str],
                font: Optional[str], size: Optional[float], account_email: str):
    """Apply formatting to text range.

    Examples:
        ruffly-google-docs format text DOC_ID 10 50 --bold -A user@example.com
        ruffly-google-docs format text DOC_ID 10 50 --color "#FF0000" --size 14 -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        text_style = {}
        fields = []

        if bold:
            text_style["bold"] = True
            fields.append("bold")
        if italic:
            text_style["italic"] = True
            fields.append("italic")
        if underline:
            text_style["underline"] = True
            fields.append("underline")
        if strikethrough:
            text_style["strikethrough"] = True
            fields.append("strikethrough")
        if color:
            text_style["foregroundColor"] = {"color": {"rgbColor": hex_to_rgb_color(color)}}
            fields.append("foregroundColor")
        if bg_color:
            text_style["backgroundColor"] = {"color": {"rgbColor": hex_to_rgb_color(bg_color)}}
            fields.append("backgroundColor")
        if font:
            text_style["weightedFontFamily"] = {"fontFamily": font}
            fields.append("weightedFontFamily")
        if size:
            text_style["fontSize"] = {"magnitude": size, "unit": "PT"}
            fields.append("fontSize")

        if not fields:
            error_exit("No formatting options specified")

        requests = [
            {
                "updateTextStyle": {
                    "range": {
                        "startIndex": start_index,
                        "endIndex": end_index,
                    },
                    "textStyle": text_style,
                    "fields": ",".join(fields),
                }
            }
        ]

        docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        log_operation(
            service="google-docs",
            operation="format",
            resource_type="text",
            resource_id=document_id,
            details={"range": f"{start_index}:{end_index}", "fields": fields},
        )

        output({
            "formatted": True,
            "document_id": document_id,
            "range": {"start": start_index, "end": end_index},
            "applied": fields,
        })
    except Exception as e:
        handle_api_error(e)


@format_group.command("find")
@click.argument("document_id")
@click.argument("find_text")
@click.option("--bold", is_flag=True, help="Apply bold")
@click.option("--italic", is_flag=True, help="Apply italic")
@click.option("--underline", is_flag=True, help="Apply underline")
@click.option("--strikethrough", is_flag=True, help="Apply strikethrough")
@click.option("--color", help="Text color (hex like #FF0000)")
@click.option("--background-color", "bg_color", help="Background color (hex)")
@click.option("--font", help="Font family name")
@click.option("--size", type=float, help="Font size in points")
@click.option("--match-case", is_flag=True, help="Case-sensitive matching")
@account_option
def format_find(document_id: str, find_text: str,
                bold: bool, italic: bool, underline: bool, strikethrough: bool,
                color: Optional[str], bg_color: Optional[str],
                font: Optional[str], size: Optional[float],
                match_case: bool, account_email: str):
    """Find text and apply formatting.

    Examples:
        ruffly-google-docs format find DOC_ID "IMPORTANT" --bold --color "#FF0000" -A user@example.com
        ruffly-google-docs format find DOC_ID "TODO" --background-color "#FFFF00" -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        # Get document and find all occurrences
        doc = docs_service.documents().get(documentId=document_id).execute()
        ranges = find_text_ranges(doc, find_text, match_case)

        if not ranges:
            output({
                "formatted": False,
                "document_id": document_id,
                "find_text": find_text,
                "occurrences": 0,
                "message": "No occurrences found",
            })
            return

        # Build text style
        text_style = {}
        fields = []

        if bold:
            text_style["bold"] = True
            fields.append("bold")
        if italic:
            text_style["italic"] = True
            fields.append("italic")
        if underline:
            text_style["underline"] = True
            fields.append("underline")
        if strikethrough:
            text_style["strikethrough"] = True
            fields.append("strikethrough")
        if color:
            text_style["foregroundColor"] = {"color": {"rgbColor": hex_to_rgb_color(color)}}
            fields.append("foregroundColor")
        if bg_color:
            text_style["backgroundColor"] = {"color": {"rgbColor": hex_to_rgb_color(bg_color)}}
            fields.append("backgroundColor")
        if font:
            text_style["weightedFontFamily"] = {"fontFamily": font}
            fields.append("weightedFontFamily")
        if size:
            text_style["fontSize"] = {"magnitude": size, "unit": "PT"}
            fields.append("fontSize")

        if not fields:
            error_exit("No formatting options specified")

        # Create update requests for each occurrence (in reverse order to maintain indices)
        requests = []
        for start, end in reversed(ranges):
            requests.append({
                "updateTextStyle": {
                    "range": {
                        "startIndex": start,
                        "endIndex": end,
                    },
                    "textStyle": text_style,
                    "fields": ",".join(fields),
                }
            })

        docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        log_operation(
            service="google-docs",
            operation="format_find",
            resource_type="text",
            resource_id=document_id,
            details={"find": find_text, "occurrences": len(ranges), "fields": fields},
        )

        output({
            "formatted": True,
            "document_id": document_id,
            "find_text": find_text,
            "occurrences": len(ranges),
            "applied": fields,
        })
    except Exception as e:
        handle_api_error(e)


@format_group.command("style")
@click.argument("document_id")
@click.argument("start_index", type=int)
@click.argument("end_index", type=int)
@click.option("--style", "-s", required=True,
              type=click.Choice(PARAGRAPH_STYLES),
              help="Named paragraph style")
@account_option
def format_style(document_id: str, start_index: int, end_index: int,
                 style: str, account_email: str):
    """Apply named style to paragraph.

    Examples:
        ruffly-google-docs format style DOC_ID 1 50 --style HEADING_1 -A user@example.com
        ruffly-google-docs format style DOC_ID 1 20 --style TITLE -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        requests = [
            {
                "updateParagraphStyle": {
                    "range": {
                        "startIndex": start_index,
                        "endIndex": end_index,
                    },
                    "paragraphStyle": {
                        "namedStyleType": style,
                    },
                    "fields": "namedStyleType",
                }
            }
        ]

        docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        log_operation(
            service="google-docs",
            operation="format_style",
            resource_type="paragraph",
            resource_id=document_id,
            details={"range": f"{start_index}:{end_index}", "style": style},
        )

        output({
            "formatted": True,
            "document_id": document_id,
            "range": {"start": start_index, "end": end_index},
            "style": style,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Tables commands
# ----------------------------------------------------------------------------

@cli.group()
def tables():
    """Create and manage tables."""
    pass


@tables.command("list")
@click.argument("document_id")
@account_option
def tables_list(document_id: str, account_email: str):
    """List tables in document.

    Examples:
        ruffly-google-docs tables list DOC_ID -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        doc = docs_service.documents().get(documentId=document_id).execute()
        tables_data = get_tables_from_document(doc)

        output({
            "document_id": document_id,
            "tables": tables_data,
            "count": len(tables_data),
        })
    except Exception as e:
        handle_api_error(e)


@tables.command("insert")
@click.argument("document_id")
@click.option("--rows", "-r", default=3, type=int, help="Number of rows")
@click.option("--cols", "-c", default=3, type=int, help="Number of columns")
@click.option("--index", "-i", "insert_index", type=int, help="Insertion index (default: end)")
@click.option("--from-csv", "csv_file", type=click.Path(exists=True), help="Populate from CSV file")
@click.option("--from-json", "json_data", help="Populate from JSON array")
@account_option
def tables_insert(document_id: str, rows: int, cols: int, insert_index: Optional[int],
                  csv_file: Optional[str], json_data: Optional[str], account_email: str):
    """Insert a table.

    Examples:
        ruffly-google-docs tables insert DOC_ID --rows 4 --cols 3 -A user@example.com
        ruffly-google-docs tables insert DOC_ID --from-csv data.csv -A user@example.com
        ruffly-google-docs tables insert DOC_ID --from-json '[["A","B"],["1","2"]]' -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        # Parse data if provided
        table_data = None
        if csv_file:
            with open(csv_file, newline='') as f:
                reader = csv.reader(f)
                table_data = list(reader)
                rows = len(table_data)
                cols = len(table_data[0]) if table_data else cols
        elif json_data:
            table_data = json.loads(json_data)
            rows = len(table_data)
            cols = len(table_data[0]) if table_data else cols

        # Get document to find insertion index
        if insert_index is None:
            doc = docs_service.documents().get(documentId=document_id).execute()
            body_content = doc.get("body", {}).get("content", [])
            if body_content:
                last_element = body_content[-1]
                insert_index = last_element.get("endIndex", 1) - 1
            else:
                insert_index = 1

        # Insert table
        requests = [
            {
                "insertTable": {
                    "rows": rows,
                    "columns": cols,
                    "location": {"index": insert_index},
                }
            }
        ]

        result = docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        # If we have data, populate the cells
        if table_data:
            # Re-fetch document to get table structure
            doc = docs_service.documents().get(documentId=document_id).execute()
            tables_info = get_tables_from_document(doc)

            if tables_info:
                # Find the newly inserted table (should be the last one or at insert_index)
                new_table = tables_info[-1]

                # Get the actual table content to find cell indices
                body_content = doc.get("body", {}).get("content", [])
                table_element = None
                for element in body_content:
                    if "table" in element and element.get("startIndex") == new_table["start_index"]:
                        table_element = element["table"]
                        break

                if table_element:
                    populate_requests = []
                    table_rows = table_element.get("tableRows", [])

                    for row_idx, row in enumerate(table_rows):
                        if row_idx >= len(table_data):
                            break
                        cells = row.get("tableCells", [])
                        for col_idx, cell in enumerate(cells):
                            if col_idx >= len(table_data[row_idx]):
                                break
                            cell_content = cell.get("content", [])
                            if cell_content:
                                # Insert at start of cell content
                                cell_start = cell_content[0].get("startIndex", 0)
                                populate_requests.append({
                                    "insertText": {
                                        "location": {"index": cell_start},
                                        "text": str(table_data[row_idx][col_idx]),
                                    }
                                })

                    if populate_requests:
                        # Execute in reverse order to maintain indices
                        docs_service.documents().batchUpdate(
                            documentId=document_id,
                            body={"requests": list(reversed(populate_requests))}
                        ).execute()

        log_operation(
            service="google-docs",
            operation="insert",
            resource_type="table",
            resource_id=document_id,
            details={"rows": rows, "cols": cols, "index": insert_index},
        )

        output({
            "inserted": True,
            "document_id": document_id,
            "rows": rows,
            "columns": cols,
            "index": insert_index,
            "populated": table_data is not None,
        })
    except Exception as e:
        handle_api_error(e)


@tables.command("format")
@click.argument("document_id")
@click.argument("table_index", type=int)
@click.option("--header-row", is_flag=True, help="Format first row as header (bold, background)")
@click.option("--background-color", "bg_color", help="Cell background color (hex)")
@account_option
def tables_format(document_id: str, table_index: int, header_row: bool,
                  bg_color: Optional[str], account_email: str):
    """Format table cells.

    Examples:
        ruffly-google-docs tables format DOC_ID 0 --header-row -A user@example.com
        ruffly-google-docs tables format DOC_ID 0 --background-color "#E8E8E8" -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        # Get document and find the table
        doc = docs_service.documents().get(documentId=document_id).execute()
        tables_info = get_tables_from_document(doc)

        if table_index >= len(tables_info):
            error_exit(f"Table index {table_index} not found. Document has {len(tables_info)} tables.")

        table_info = tables_info[table_index]

        # Find the actual table element
        body_content = doc.get("body", {}).get("content", [])
        table_element = None
        for element in body_content:
            if "table" in element and element.get("startIndex") == table_info["start_index"]:
                table_element = element["table"]
                break

        if not table_element:
            error_exit(f"Could not find table at index {table_index}")

        requests = []

        if header_row:
            # Format first row as header
            first_row = table_element.get("tableRows", [])[0]
            for cell in first_row.get("tableCells", []):
                cell_content = cell.get("content", [])
                for content_elem in cell_content:
                    if "paragraph" in content_elem:
                        for elem in content_elem["paragraph"].get("elements", []):
                            start = elem.get("startIndex")
                            end = elem.get("endIndex")
                            if start is not None and end is not None:
                                requests.append({
                                    "updateTextStyle": {
                                        "range": {"startIndex": start, "endIndex": end},
                                        "textStyle": {"bold": True},
                                        "fields": "bold",
                                    }
                                })

                # Background color for header cells
                cell_start = cell.get("startIndex")
                cell_end = cell.get("endIndex")
                if cell_start and cell_end:
                    requests.append({
                        "updateTableCellStyle": {
                            "tableRange": {
                                "tableCellLocation": {
                                    "tableStartLocation": {"index": table_info["start_index"]},
                                    "rowIndex": 0,
                                    "columnIndex": first_row.get("tableCells", []).index(cell),
                                },
                                "rowSpan": 1,
                                "columnSpan": 1,
                            },
                            "tableCellStyle": {
                                "backgroundColor": {
                                    "color": {"rgbColor": hex_to_rgb_color("#E8E8E8")}
                                }
                            },
                            "fields": "backgroundColor",
                        }
                    })

        if bg_color and not header_row:
            # Apply background color to entire table
            for row_idx, row in enumerate(table_element.get("tableRows", [])):
                for col_idx, cell in enumerate(row.get("tableCells", [])):
                    requests.append({
                        "updateTableCellStyle": {
                            "tableRange": {
                                "tableCellLocation": {
                                    "tableStartLocation": {"index": table_info["start_index"]},
                                    "rowIndex": row_idx,
                                    "columnIndex": col_idx,
                                },
                                "rowSpan": 1,
                                "columnSpan": 1,
                            },
                            "tableCellStyle": {
                                "backgroundColor": {
                                    "color": {"rgbColor": hex_to_rgb_color(bg_color)}
                                }
                            },
                            "fields": "backgroundColor",
                        }
                    })

        if requests:
            docs_service.documents().batchUpdate(
                documentId=document_id,
                body={"requests": requests}
            ).execute()

        log_operation(
            service="google-docs",
            operation="format",
            resource_type="table",
            resource_id=document_id,
            details={"table_index": table_index, "header_row": header_row},
        )

        output({
            "formatted": True,
            "document_id": document_id,
            "table_index": table_index,
            "header_row": header_row,
            "background_color": bg_color,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Images commands
# ----------------------------------------------------------------------------

@cli.group()
def images():
    """Insert and manage images."""
    pass


@images.command("list")
@click.argument("document_id")
@account_option
def images_list(document_id: str, account_email: str):
    """List images in document.

    Examples:
        ruffly-google-docs images list DOC_ID -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        doc = docs_service.documents().get(documentId=document_id).execute()
        images_data = get_images_from_document(doc)

        output({
            "document_id": document_id,
            "images": images_data,
            "count": len(images_data),
        })
    except Exception as e:
        handle_api_error(e)


@images.command("insert")
@click.argument("document_id")
@click.argument("url")
@click.option("--index", "-i", "insert_index", type=int, help="Insertion index (default: end)")
@click.option("--width", "-w", type=int, help="Width in points")
@click.option("--height", "-h", "img_height", type=int, help="Height in points")
@account_option
def images_insert(document_id: str, url: str, insert_index: Optional[int],
                  width: Optional[int], img_height: Optional[int], account_email: str):
    """Insert image from URL.

    Examples:
        ruffly-google-docs images insert DOC_ID "https://example.com/image.png" -A user@example.com
        ruffly-google-docs images insert DOC_ID "https://..." --width 400 -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        # Get document to find insertion index
        if insert_index is None:
            doc = docs_service.documents().get(documentId=document_id).execute()
            body_content = doc.get("body", {}).get("content", [])
            if body_content:
                last_element = body_content[-1]
                insert_index = last_element.get("endIndex", 1) - 1
            else:
                insert_index = 1

        image_request = {
            "insertInlineImage": {
                "location": {"index": insert_index},
                "uri": url,
            }
        }

        # Add size if specified
        if width or img_height:
            object_size = {}
            if width:
                object_size["width"] = {"magnitude": width, "unit": "PT"}
            if img_height:
                object_size["height"] = {"magnitude": img_height, "unit": "PT"}
            image_request["insertInlineImage"]["objectSize"] = object_size

        requests = [image_request]

        docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        log_operation(
            service="google-docs",
            operation="insert",
            resource_type="image",
            resource_id=document_id,
            details={"url": url, "index": insert_index},
        )

        output({
            "inserted": True,
            "document_id": document_id,
            "url": url,
            "index": insert_index,
            "width": width,
            "height": img_height,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Find-replace command
# ----------------------------------------------------------------------------

@cli.command("find-replace")
@click.argument("document_id")
@click.argument("find_text")
@click.argument("replace_text")
@click.option("--match-case", is_flag=True, help="Case-sensitive matching")
@click.option("--template", is_flag=True, help="Treat find_text as template variable (wraps in {{}})")
@account_option
def find_replace(document_id: str, find_text: str, replace_text: str,
                 match_case: bool, template: bool, account_email: str):
    """Find and replace text in document.

    Supports template variable syntax: use --template to auto-wrap in {{}}

    Examples:
        ruffly-google-docs find-replace DOC_ID "old" "new" -A user@example.com
        ruffly-google-docs find-replace DOC_ID "NAME" "John" --template -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        if template:
            find_text = f"{{{{{find_text}}}}}"

        requests = [
            {
                "replaceAllText": {
                    "containsText": {
                        "text": find_text,
                        "matchCase": match_case,
                    },
                    "replaceText": replace_text,
                }
            }
        ]

        result = docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        replies = result.get("replies", [])
        occurrences = 0
        if replies and "replaceAllText" in replies[0]:
            occurrences = replies[0]["replaceAllText"].get("occurrencesChanged", 0)

        log_operation(
            service="google-docs",
            operation="find_replace",
            resource_type="content",
            resource_id=document_id,
            details={"find": find_text, "replace": replace_text, "occurrences": occurrences},
        )

        output({
            "replaced": True,
            "document_id": document_id,
            "find_text": find_text,
            "replace_text": replace_text,
            "occurrences_changed": occurrences,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Page setup command
# ----------------------------------------------------------------------------

@cli.group()
def page():
    """Page setup commands."""
    pass


@page.command("setup")
@click.argument("document_id")
@click.option("--orientation", type=click.Choice(["portrait", "landscape"]),
              help="Page orientation")
@click.option("--margin-top", type=float, help="Top margin in inches")
@click.option("--margin-bottom", type=float, help="Bottom margin in inches")
@click.option("--margin-left", type=float, help="Left margin in inches")
@click.option("--margin-right", type=float, help="Right margin in inches")
@click.option("--page-size", type=click.Choice(["letter", "a4", "legal"]),
              help="Page size")
@account_option
def page_setup(document_id: str, orientation: Optional[str],
               margin_top: Optional[float], margin_bottom: Optional[float],
               margin_left: Optional[float], margin_right: Optional[float],
               page_size: Optional[str], account_email: str):
    """Configure page setup.

    Examples:
        ruffly-google-docs page setup DOC_ID --orientation landscape -A user@example.com
        ruffly-google-docs page setup DOC_ID --margin-top 1 --margin-bottom 1 -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        document_style = {}
        fields = []

        # Page size definitions (in points, 72 points = 1 inch)
        page_sizes = {
            "letter": {"width": 612, "height": 792},  # 8.5 x 11 inches
            "a4": {"width": 595, "height": 842},      # 210 x 297 mm
            "legal": {"width": 612, "height": 1008},  # 8.5 x 14 inches
        }

        if page_size:
            size = page_sizes[page_size]
            document_style["pageSize"] = {
                "width": {"magnitude": size["width"], "unit": "PT"},
                "height": {"magnitude": size["height"], "unit": "PT"},
            }
            fields.append("pageSize")

        if orientation:
            # For landscape, we swap width/height
            if "pageSize" not in document_style:
                # Get current page size first
                doc = docs_service.documents().get(documentId=document_id).execute()
                current_style = doc.get("documentStyle", {})
                current_size = current_style.get("pageSize", page_sizes["letter"])
                w = current_size.get("width", {}).get("magnitude", 612)
                h = current_size.get("height", {}).get("magnitude", 792)
            else:
                w = document_style["pageSize"]["width"]["magnitude"]
                h = document_style["pageSize"]["height"]["magnitude"]

            if orientation == "landscape" and h > w:
                document_style["pageSize"] = {
                    "width": {"magnitude": h, "unit": "PT"},
                    "height": {"magnitude": w, "unit": "PT"},
                }
                fields.append("pageSize")
            elif orientation == "portrait" and w > h:
                document_style["pageSize"] = {
                    "width": {"magnitude": h, "unit": "PT"},
                    "height": {"magnitude": w, "unit": "PT"},
                }
                fields.append("pageSize")

        # Margins (convert inches to points)
        if margin_top is not None:
            document_style["marginTop"] = {"magnitude": margin_top * 72, "unit": "PT"}
            fields.append("marginTop")
        if margin_bottom is not None:
            document_style["marginBottom"] = {"magnitude": margin_bottom * 72, "unit": "PT"}
            fields.append("marginBottom")
        if margin_left is not None:
            document_style["marginLeft"] = {"magnitude": margin_left * 72, "unit": "PT"}
            fields.append("marginLeft")
        if margin_right is not None:
            document_style["marginRight"] = {"magnitude": margin_right * 72, "unit": "PT"}
            fields.append("marginRight")

        if not fields:
            error_exit("No page setup options specified")

        requests = [
            {
                "updateDocumentStyle": {
                    "documentStyle": document_style,
                    "fields": ",".join(fields),
                }
            }
        ]

        docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        log_operation(
            service="google-docs",
            operation="page_setup",
            resource_type="document",
            resource_id=document_id,
            details={"fields": fields},
        )

        output({
            "updated": True,
            "document_id": document_id,
            "applied": fields,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Table of contents command
# ----------------------------------------------------------------------------

@cli.group()
def toc():
    """Table of contents management."""
    pass


@toc.command("add")
@click.argument("document_id")
@click.option("--index", "-i", "insert_index", type=int, default=1,
              help="Insertion index (default: beginning)")
@account_option
def toc_add(document_id: str, insert_index: int, account_email: str):
    """Add table of contents.

    Examples:
        ruffly-google-docs toc add DOC_ID -A user@example.com
        ruffly-google-docs toc add DOC_ID --index 100 -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        requests = [
            {
                "insertTableOfContents": {
                    "location": {"index": insert_index},
                }
            }
        ]

        docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        log_operation(
            service="google-docs",
            operation="insert",
            resource_type="table_of_contents",
            resource_id=document_id,
            details={"index": insert_index},
        )

        output({
            "inserted": True,
            "document_id": document_id,
            "type": "table_of_contents",
            "index": insert_index,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Headers and footers commands
# ----------------------------------------------------------------------------

@cli.group("headers-footers")
def headers_footers():
    """Manage document headers and footers."""
    pass


@headers_footers.command("set-header")
@click.argument("document_id")
@click.argument("text")
@account_option
def set_header(document_id: str, text: str, account_email: str):
    """Set document header.

    Examples:
        ruffly-google-docs headers-footers set-header DOC_ID "CONFIDENTIAL" -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        # First, create header if it doesn't exist
        doc = docs_service.documents().get(documentId=document_id).execute()

        # Check for existing header
        headers = doc.get("headers", {})
        if not headers:
            # Create header
            requests = [
                {
                    "createHeader": {
                        "type": "DEFAULT",
                        "sectionBreakLocation": {"index": 0},
                    }
                }
            ]
            result = docs_service.documents().batchUpdate(
                documentId=document_id,
                body={"requests": requests}
            ).execute()

            # Re-fetch document to get header ID
            doc = docs_service.documents().get(documentId=document_id).execute()
            headers = doc.get("headers", {})

        # Get the header ID
        header_id = list(headers.keys())[0] if headers else None

        if header_id:
            header_content = headers[header_id].get("content", [])
            # Find insertion point in header
            if header_content:
                insert_index = header_content[0].get("startIndex", 0)
            else:
                insert_index = 0

            # Insert text into header
            requests = [
                {
                    "insertText": {
                        "location": {
                            "segmentId": header_id,
                            "index": insert_index,
                        },
                        "text": text,
                    }
                }
            ]

            docs_service.documents().batchUpdate(
                documentId=document_id,
                body={"requests": requests}
            ).execute()

        log_operation(
            service="google-docs",
            operation="set",
            resource_type="header",
            resource_id=document_id,
            details={"text": text},
        )

        output({
            "set": True,
            "document_id": document_id,
            "type": "header",
            "text": text,
        })
    except Exception as e:
        handle_api_error(e)


@headers_footers.command("set-footer")
@click.argument("document_id")
@click.argument("text")
@account_option
def set_footer(document_id: str, text: str, account_email: str):
    """Set document footer.

    Examples:
        ruffly-google-docs headers-footers set-footer DOC_ID "Page {{PAGE}}" -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        # First, create footer if it doesn't exist
        doc = docs_service.documents().get(documentId=document_id).execute()

        footers = doc.get("footers", {})
        if not footers:
            requests = [
                {
                    "createFooter": {
                        "type": "DEFAULT",
                        "sectionBreakLocation": {"index": 0},
                    }
                }
            ]
            result = docs_service.documents().batchUpdate(
                documentId=document_id,
                body={"requests": requests}
            ).execute()

            doc = docs_service.documents().get(documentId=document_id).execute()
            footers = doc.get("footers", {})

        footer_id = list(footers.keys())[0] if footers else None

        if footer_id:
            footer_content = footers[footer_id].get("content", [])
            if footer_content:
                insert_index = footer_content[0].get("startIndex", 0)
            else:
                insert_index = 0

            requests = [
                {
                    "insertText": {
                        "location": {
                            "segmentId": footer_id,
                            "index": insert_index,
                        },
                        "text": text,
                    }
                }
            ]

            docs_service.documents().batchUpdate(
                documentId=document_id,
                body={"requests": requests}
            ).execute()

        log_operation(
            service="google-docs",
            operation="set",
            resource_type="footer",
            resource_id=document_id,
            details={"text": text},
        )

        output({
            "set": True,
            "document_id": document_id,
            "type": "footer",
            "text": text,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Named ranges commands
# ----------------------------------------------------------------------------

@cli.group("named-ranges")
def named_ranges():
    """Manage named ranges (bookmarks)."""
    pass


@named_ranges.command("list")
@click.argument("document_id")
@account_option
def named_ranges_list(document_id: str, account_email: str):
    """List named ranges in document.

    Examples:
        ruffly-google-docs named-ranges list DOC_ID -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        doc = docs_service.documents().get(documentId=document_id).execute()
        named_ranges_data = doc.get("namedRanges", {})

        ranges = []
        for name, range_info in named_ranges_data.items():
            for nr in range_info.get("namedRanges", []):
                for r in nr.get("ranges", []):
                    ranges.append({
                        "name": name,
                        "id": nr.get("namedRangeId"),
                        "start_index": r.get("startIndex"),
                        "end_index": r.get("endIndex"),
                    })

        output({
            "document_id": document_id,
            "named_ranges": ranges,
            "count": len(ranges),
        })
    except Exception as e:
        handle_api_error(e)


@named_ranges.command("create")
@click.argument("document_id")
@click.argument("name")
@click.argument("start_index", type=int)
@click.argument("end_index", type=int)
@account_option
def named_ranges_create(document_id: str, name: str, start_index: int,
                        end_index: int, account_email: str):
    """Create a named range.

    Examples:
        ruffly-google-docs named-ranges create DOC_ID "intro" 1 100 -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        requests = [
            {
                "createNamedRange": {
                    "name": name,
                    "range": {
                        "startIndex": start_index,
                        "endIndex": end_index,
                    },
                }
            }
        ]

        result = docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        # Get the created named range ID from response
        replies = result.get("replies", [])
        named_range_id = None
        if replies and "createNamedRange" in replies[0]:
            named_range_id = replies[0]["createNamedRange"].get("namedRangeId")

        log_operation(
            service="google-docs",
            operation="create",
            resource_type="named_range",
            resource_id=named_range_id,
            details={"document_id": document_id, "name": name, "range": f"{start_index}:{end_index}"},
        )

        output({
            "created": True,
            "document_id": document_id,
            "name": name,
            "id": named_range_id,
            "start_index": start_index,
            "end_index": end_index,
        })
    except Exception as e:
        handle_api_error(e)


@named_ranges.command("delete")
@click.argument("document_id")
@click.argument("name")
@dry_run_option
@confirm_option
@force_option
@account_option
def named_ranges_delete(document_id: str, name: str, dry_run: bool,
                        confirm: bool, force: bool, account_email: str):
    """Delete a named range by name.

    Examples:
        ruffly-google-docs named-ranges delete DOC_ID "intro" --confirm -A user@example.com
    """
    try:
        docs_service = get_docs_service(account_email)

        items = [{"name": name, "document_id": document_id, "type": "named_range"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="named_range",
            tool="ruffly-google-docs",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        requests = [
            {
                "deleteNamedRange": {
                    "name": name,
                }
            }
        ]

        docs_service.documents().batchUpdate(
            documentId=document_id,
            body={"requests": requests}
        ).execute()

        log_operation(
            service="google-docs",
            operation="delete",
            resource_type="named_range",
            resource_id=name,
            details={"document_id": document_id},
        )

        output(format_destructive_result("delete", "named_range", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Audit commands
# ----------------------------------------------------------------------------

@cli.group()
def audit():
    """View audit logs."""
    pass


@audit.command("list")
@click.option("--days", "-d", default=7, help="Number of days to show")
@click.option("--operation", "-o", help="Filter by operation type")
def audit_list(days: int, operation: Optional[str]):
    """List audit log entries.

    Examples:
        ruffly-google-docs audit list
        ruffly-google-docs audit list --days 30 --operation delete
    """
    logs = get_audit_log(service="google-docs", days=days, operation=operation)
    output({
        "logs": logs,
        "count": len(logs),
        "days": days,
    })


@audit.command("stats")
def audit_stats():
    """Show audit statistics."""
    stats = get_audit_stats(service="google-docs")
    output(stats)


@audit.command("cleanup")
@click.option("--days", "-d", default=90, help="Keep logs newer than this many days")
@confirm_option
def audit_cleanup(days: int, confirm: bool):
    """Remove old audit logs.

    Examples:
        ruffly-google-docs audit cleanup --days 90 --confirm
    """
    if not confirm:
        output({
            "status": "blocked",
            "message": f"This will delete audit logs older than {days} days. Use --confirm to proceed.",
        })
        sys.exit(2)

    cleared = clear_audit_log(service="google-docs", older_than_days=days)
    output({
        "cleared": True,
        "entries_removed": cleared,
        "days_retained": days,
    })


if __name__ == "__main__":
    cli()
