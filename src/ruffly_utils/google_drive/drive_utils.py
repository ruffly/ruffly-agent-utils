#!/usr/bin/env python3
"""Google Drive CLI for file and folder management.

Provides commands to list, search, upload, download, and manage files and folders.
"""

import io
import json
import mimetypes
import os
import sys
from functools import wraps
from pathlib import Path
from typing import Any, Optional

import click

from ruffly_utils.safety import (
    dry_run_option,
    confirm_option,
    force_option,
    run_safety_checks,
    format_destructive_result,
)
from ruffly_utils.update_check import add_update_check_to_cli
from ruffly_utils.audit import log_operation, get_audit_log, clear_audit_log, get_audit_stats
from ruffly_utils.google_auth import get_credentials, list_accounts, has_account
from ruffly_utils.google_auth.scopes import get_service_scopes

# Per-account Google Drive API service cache
_drive_services: dict[str, Any] = {}

# MIME types
FOLDER_MIME_TYPE = "application/vnd.google-apps.folder"
GOOGLE_DOC_MIME_TYPE = "application/vnd.google-apps.document"
GOOGLE_SHEET_MIME_TYPE = "application/vnd.google-apps.spreadsheet"
GOOGLE_SLIDES_MIME_TYPE = "application/vnd.google-apps.presentation"

# Export MIME types for Google Docs
EXPORT_MIME_TYPES = {
    GOOGLE_DOC_MIME_TYPE: "application/pdf",
    GOOGLE_SHEET_MIME_TYPE: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    GOOGLE_SLIDES_MIME_TYPE: "application/pdf",
}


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

        creds = get_credentials(account_email, scopes=get_service_scopes("drive"))
        _drive_services[account_email] = build("drive", "v3", credentials=creds)

    return _drive_services[account_email]


def handle_api_error(error) -> None:
    """Handle Google API errors with user-friendly messages."""
    message = str(error)

    if "not found" in message.lower() or "404" in message:
        error_exit(f"File or folder not found: {message}")
    elif "PERMISSION_DENIED" in message or "403" in message:
        error_exit("Permission denied. Check your access to this file/folder.")
    elif "UNAUTHENTICATED" in message or "401" in message:
        error_exit("Authentication failed. Run: ruffly-google-drive auth login")
    else:
        error_exit(f"API error: {message}")


def format_file(file: dict) -> dict:
    """Format a file/folder for output."""
    return {
        "id": file.get("id"),
        "name": file.get("name"),
        "mime_type": file.get("mimeType"),
        "is_folder": file.get("mimeType") == FOLDER_MIME_TYPE,
        "size": file.get("size"),
        "created_time": file.get("createdTime"),
        "modified_time": file.get("modifiedTime"),
        "parents": file.get("parents"),
        "web_view_link": file.get("webViewLink"),
        "web_content_link": file.get("webContentLink"),
        "owners": [o.get("emailAddress") for o in file.get("owners", [])],
        "shared": file.get("shared"),
        "starred": file.get("starred"),
        "trashed": file.get("trashed"),
    }


def get_file_url(file_id: str) -> str:
    """Get the web URL for a file."""
    return f"https://drive.google.com/file/d/{file_id}/view"


def get_folder_url(folder_id: str) -> str:
    """Get the web URL for a folder."""
    return f"https://drive.google.com/drive/folders/{folder_id}"


# ============================================================================
# CLI Commands
# ============================================================================

@click.group()
@click.version_option()
def cli():
    """Google Drive CLI for file and folder management.

    List, search, upload, download, and manage files and folders.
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

    Use ruffly-google-auth to manage accounts across all Google services.
    """
    output({
        "message": "Use ruffly-google-auth to manage accounts. Run: ruffly-google-auth add",
        "command": "ruffly-google-auth add",
    })


@auth.command("logout")
def auth_logout():
    """Log out and remove stored credentials.

    Use ruffly-google-auth to manage accounts across all Google services.
    """
    output({
        "message": "Use ruffly-google-auth to manage accounts. Run: ruffly-google-auth remove EMAIL",
        "command": "ruffly-google-auth remove EMAIL",
    })


@auth.command("status")
def auth_status():
    """Check authentication status."""
    accounts = list_accounts()
    if not accounts:
        output({
            "logged_in": False,
            "message": "No accounts configured. Run: ruffly-google-auth add",
        })
        return

    output({
        "logged_in": True,
        "accounts": [a["email"] for a in accounts],
        "count": len(accounts),
        "message": "Use --account/-A flag with commands to specify which account to use.",
    })


# ----------------------------------------------------------------------------
# Files commands
# ----------------------------------------------------------------------------

@cli.group()
def files():
    """Manage files."""
    pass


@files.command("list")
@click.option("--folder", "-f", "folder_id", help="Parent folder ID (default: root)")
@click.option("--query", "-q", help="Search query")
@click.option("--limit", "-n", default=20, help="Maximum number of files")
@click.option("--trashed", is_flag=True, help="Show trashed files")
@click.option("--shared", is_flag=True, help="Show only shared files")
@click.option("--starred", is_flag=True, help="Show only starred files")
@click.option("--type", "-t", "file_type", help="Filter by type (folder, document, spreadsheet, etc.)")
@account_option
def files_list(
    folder_id: Optional[str],
    query: Optional[str],
    limit: int,
    trashed: bool,
    shared: bool,
    starred: bool,
    file_type: Optional[str],
    account_email: str,
):
    """List files and folders."""
    try:
        service = get_drive_service(account_email)

        q_parts = []

        if folder_id:
            q_parts.append(f"'{folder_id}' in parents")

        if query:
            q_parts.append(f"name contains '{query}'")

        if not trashed:
            q_parts.append("trashed = false")

        if shared:
            q_parts.append("sharedWithMe = true")

        if starred:
            q_parts.append("starred = true")

        if file_type:
            type_map = {
                "folder": FOLDER_MIME_TYPE,
                "document": GOOGLE_DOC_MIME_TYPE,
                "doc": GOOGLE_DOC_MIME_TYPE,
                "spreadsheet": GOOGLE_SHEET_MIME_TYPE,
                "sheet": GOOGLE_SHEET_MIME_TYPE,
                "presentation": GOOGLE_SLIDES_MIME_TYPE,
                "slides": GOOGLE_SLIDES_MIME_TYPE,
            }
            mime_type = type_map.get(file_type.lower(), file_type)
            q_parts.append(f"mimeType = '{mime_type}'")

        params: dict[str, Any] = {
            "pageSize": limit,
            "fields": "files(id, name, mimeType, size, createdTime, modifiedTime, parents, "
                      "webViewLink, webContentLink, owners, shared, starred, trashed)",
            "orderBy": "modifiedTime desc",
        }

        if q_parts:
            params["q"] = " and ".join(q_parts)

        results = service.files().list(**params).execute()

        files_data = [format_file(f) for f in results.get("files", [])]

        output({
            "files": files_data,
            "count": len(files_data),
        })
    except Exception as e:
        handle_api_error(e)


@files.command("get")
@click.argument("file_id")
@account_option
def files_get(file_id: str, account_email: str):
    """Get file or folder details."""
    try:
        service = get_drive_service(account_email)

        file = service.files().get(
            fileId=file_id,
            fields="id, name, mimeType, size, createdTime, modifiedTime, parents, "
                   "webViewLink, webContentLink, owners, shared, starred, trashed, description"
        ).execute()

        output(format_file(file))
    except Exception as e:
        handle_api_error(e)


@files.command("download")
@click.argument("file_id")
@click.option("--output", "-o", "output_path", help="Output file path")
@click.option("--format", "-f", "export_format", help="Export format for Google Docs (pdf, docx, xlsx, etc.)")
@account_option
def files_download(file_id: str, output_path: Optional[str], export_format: Optional[str], account_email: str):
    """Download a file."""
    try:
        from googleapiclient.http import MediaIoBaseDownload
    except ImportError:
        error_exit("google-api-python-client not installed")

    try:
        service = get_drive_service(account_email)

        # Get file metadata
        file = service.files().get(fileId=file_id, fields="name, mimeType").execute()
        file_name = file.get("name")
        mime_type = file.get("mimeType")

        # Determine output path
        if not output_path:
            output_path = file_name

        # Check if it's a Google Docs file that needs export
        if mime_type in EXPORT_MIME_TYPES:
            export_mime = export_format or EXPORT_MIME_TYPES[mime_type]

            # Add extension if needed
            ext_map = {
                "application/pdf": ".pdf",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
                "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
                "text/plain": ".txt",
                "text/csv": ".csv",
            }

            if not any(output_path.endswith(ext) for ext in ext_map.values()):
                output_path += ext_map.get(export_mime, "")

            request = service.files().export_media(fileId=file_id, mimeType=export_mime)
        else:
            request = service.files().get_media(fileId=file_id)

        # Download
        fh = io.BytesIO()
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()

        # Write to file
        with open(output_path, "wb") as f:
            f.write(fh.getvalue())

        output({
            "downloaded": True,
            "file_id": file_id,
            "output_path": output_path,
            "size": len(fh.getvalue()),
        })
    except Exception as e:
        handle_api_error(e)


@files.command("upload")
@click.argument("local_path")
@click.option("--name", "-n", help="Name in Drive (default: local filename)")
@click.option("--folder", "-f", "folder_id", help="Parent folder ID")
@click.option("--description", "-d", help="File description")
@account_option
def files_upload(local_path: str, name: Optional[str], folder_id: Optional[str], description: Optional[str], account_email: str):
    """Upload a file to Drive."""
    try:
        from googleapiclient.http import MediaFileUpload
    except ImportError:
        error_exit("google-api-python-client not installed")

    try:
        service = get_drive_service(account_email)

        path = Path(local_path)
        if not path.exists():
            error_exit(f"File not found: {local_path}")

        file_name = name or path.name
        mime_type, _ = mimetypes.guess_type(local_path)

        file_metadata: dict[str, Any] = {"name": file_name}

        if folder_id:
            file_metadata["parents"] = [folder_id]

        if description:
            file_metadata["description"] = description

        media = MediaFileUpload(local_path, mimetype=mime_type, resumable=True)

        file = service.files().create(
            body=file_metadata,
            media_body=media,
            fields="id, name, webViewLink"
        ).execute()

        log_operation(
            service="google-drive",
            operation="create",
            resource_type="file",
            resource_id=file.get("id"),
            details={"name": file.get("name"), "folder": folder_id},
        )

        output({
            "uploaded": True,
            "file_id": file.get("id"),
            "name": file.get("name"),
            "url": file.get("webViewLink"),
        })
    except Exception as e:
        handle_api_error(e)


@files.command("move")
@click.argument("file_id")
@click.argument("folder_id")
@account_option
def files_move(file_id: str, folder_id: str, account_email: str):
    """Move a file to another folder."""
    try:
        service = get_drive_service(account_email)

        # Get current parents
        file = service.files().get(fileId=file_id, fields="parents").execute()
        previous_parents = ",".join(file.get("parents", []))

        # Move file
        file = service.files().update(
            fileId=file_id,
            addParents=folder_id,
            removeParents=previous_parents,
            fields="id, name, parents"
        ).execute()

        log_operation(
            service="google-drive",
            operation="update",
            resource_type="file",
            resource_id=file_id,
            details={"action": "move", "new_parent": folder_id},
        )

        output({
            "moved": True,
            "file_id": file_id,
            "new_parent": folder_id,
        })
    except Exception as e:
        handle_api_error(e)


@files.command("copy")
@click.argument("file_id")
@click.option("--name", "-n", help="Name for the copy")
@click.option("--folder", "-f", "folder_id", help="Destination folder ID")
@account_option
def files_copy(file_id: str, name: Optional[str], folder_id: Optional[str], account_email: str):
    """Copy a file."""
    try:
        service = get_drive_service(account_email)

        body: dict[str, Any] = {}
        if name:
            body["name"] = name
        if folder_id:
            body["parents"] = [folder_id]

        file = service.files().copy(
            fileId=file_id,
            body=body,
            fields="id, name, webViewLink"
        ).execute()

        log_operation(
            service="google-drive",
            operation="create",
            resource_type="file",
            resource_id=file.get("id"),
            details={"action": "copy", "source_id": file_id},
        )

        output({
            "copied": True,
            "source_id": file_id,
            "file_id": file.get("id"),
            "name": file.get("name"),
            "url": file.get("webViewLink"),
        })
    except Exception as e:
        handle_api_error(e)


@files.command("rename")
@click.argument("file_id")
@click.argument("new_name")
@account_option
def files_rename(file_id: str, new_name: str, account_email: str):
    """Rename a file or folder."""
    try:
        service = get_drive_service(account_email)

        file = service.files().update(
            fileId=file_id,
            body={"name": new_name},
            fields="id, name"
        ).execute()

        log_operation(
            service="google-drive",
            operation="update",
            resource_type="file",
            resource_id=file_id,
            details={"action": "rename", "name": new_name},
        )

        output({
            "renamed": True,
            "file_id": file_id,
            "name": file.get("name"),
        })
    except Exception as e:
        handle_api_error(e)


@files.command("trash")
@click.argument("file_id")
@dry_run_option
@confirm_option
@force_option
@account_option
def files_trash(file_id: str, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Move a file to trash."""
    try:
        items = [{"id": file_id, "type": "file"}]

        blocked = run_safety_checks(
            operation="trash",
            resource_type="file",
            tool="ruffly-google-drive",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_drive_service(account_email)

        service.files().update(
            fileId=file_id,
            body={"trashed": True}
        ).execute()

        log_operation(
            service="google-drive",
            operation="delete",
            resource_type="file",
            resource_id=file_id,
            details={"action": "trash"},
        )

        output(format_destructive_result("trash", "file", items))
    except Exception as e:
        handle_api_error(e)


@files.command("untrash")
@click.argument("file_id")
@account_option
def files_untrash(file_id: str, account_email: str):
    """Restore a file from trash."""
    try:
        service = get_drive_service(account_email)

        service.files().update(
            fileId=file_id,
            body={"trashed": False}
        ).execute()

        log_operation(
            service="google-drive",
            operation="update",
            resource_type="file",
            resource_id=file_id,
            details={"action": "untrash"},
        )

        output({
            "untrashed": True,
            "file_id": file_id,
        })
    except Exception as e:
        handle_api_error(e)


@files.command("delete")
@click.argument("file_id")
@dry_run_option
@confirm_option
@force_option
@account_option
def files_delete(file_id: str, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Permanently delete a file."""
    try:
        items = [{"id": file_id, "type": "file"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="file",
            tool="ruffly-google-drive",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_drive_service(account_email)

        service.files().delete(fileId=file_id).execute()

        log_operation(
            service="google-drive",
            operation="delete",
            resource_type="file",
            resource_id=file_id,
        )

        output(format_destructive_result("delete", "file", items))
    except Exception as e:
        handle_api_error(e)


@files.command("star")
@click.argument("file_id")
@account_option
def files_star(file_id: str, account_email: str):
    """Star a file."""
    try:
        service = get_drive_service(account_email)

        service.files().update(
            fileId=file_id,
            body={"starred": True}
        ).execute()

        log_operation(
            service="google-drive",
            operation="update",
            resource_type="file",
            resource_id=file_id,
            details={"action": "star"},
        )

        output({
            "starred": True,
            "file_id": file_id,
        })
    except Exception as e:
        handle_api_error(e)


@files.command("unstar")
@click.argument("file_id")
@account_option
def files_unstar(file_id: str, account_email: str):
    """Remove star from a file."""
    try:
        service = get_drive_service(account_email)

        service.files().update(
            fileId=file_id,
            body={"starred": False}
        ).execute()

        log_operation(
            service="google-drive",
            operation="update",
            resource_type="file",
            resource_id=file_id,
            details={"action": "unstar"},
        )

        output({
            "unstarred": True,
            "file_id": file_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Folders commands
# ----------------------------------------------------------------------------

@cli.group()
def folders():
    """Manage folders."""
    pass


@folders.command("create")
@click.argument("name")
@click.option("--parent", "-p", "parent_id", help="Parent folder ID")
@account_option
def folders_create(name: str, parent_id: Optional[str], account_email: str):
    """Create a new folder."""
    try:
        service = get_drive_service(account_email)

        file_metadata: dict[str, Any] = {
            "name": name,
            "mimeType": FOLDER_MIME_TYPE,
        }

        if parent_id:
            file_metadata["parents"] = [parent_id]

        folder = service.files().create(
            body=file_metadata,
            fields="id, name, webViewLink"
        ).execute()

        log_operation(
            service="google-drive",
            operation="create",
            resource_type="folder",
            resource_id=folder.get("id"),
            details={"name": name, "parent": parent_id},
        )

        output({
            "created": True,
            "folder_id": folder.get("id"),
            "name": folder.get("name"),
            "url": folder.get("webViewLink"),
        })
    except Exception as e:
        handle_api_error(e)


@folders.command("list")
@click.option("--parent", "-p", "parent_id", help="Parent folder ID")
@click.option("--limit", "-n", default=20, help="Maximum number of folders")
@account_option
def folders_list(parent_id: Optional[str], limit: int, account_email: str):
    """List folders."""
    try:
        service = get_drive_service(account_email)

        q_parts = [f"mimeType = '{FOLDER_MIME_TYPE}'", "trashed = false"]

        if parent_id:
            q_parts.append(f"'{parent_id}' in parents")

        results = service.files().list(
            q=" and ".join(q_parts),
            pageSize=limit,
            fields="files(id, name, createdTime, modifiedTime, parents, webViewLink, owners, shared)",
            orderBy="name"
        ).execute()

        folders_data = [format_file(f) for f in results.get("files", [])]

        output({
            "folders": folders_data,
            "count": len(folders_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Sharing commands
# ----------------------------------------------------------------------------

@cli.group()
def sharing():
    """Manage file sharing."""
    pass


@sharing.command("list")
@click.argument("file_id")
@account_option
def sharing_list(file_id: str, account_email: str):
    """List permissions for a file."""
    try:
        service = get_drive_service(account_email)

        permissions = service.permissions().list(
            fileId=file_id,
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
            "file_id": file_id,
            "permissions": perms_data,
            "count": len(perms_data),
        })
    except Exception as e:
        handle_api_error(e)


@sharing.command("add")
@click.argument("file_id")
@click.argument("email")
@click.option("--role", "-r", default="reader",
              type=click.Choice(["reader", "commenter", "writer", "organizer"]),
              help="Permission role")
@click.option("--notify/--no-notify", default=True, help="Send notification email")
@click.option("--message", "-m", help="Notification message")
@account_option
def sharing_add(file_id: str, email: str, role: str, notify: bool, message: Optional[str], account_email: str):
    """Share a file with someone."""
    try:
        service = get_drive_service(account_email)

        permission = {
            "type": "user",
            "role": role,
            "emailAddress": email,
        }

        result = service.permissions().create(
            fileId=file_id,
            body=permission,
            sendNotificationEmail=notify,
            emailMessage=message,
            fields="id, type, role, emailAddress"
        ).execute()

        log_operation(
            service="google-drive",
            operation="create",
            resource_type="permission",
            resource_id=result.get("id"),
            details={"file_id": file_id, "email": email, "role": role},
        )

        output({
            "shared": True,
            "file_id": file_id,
            "email": email,
            "role": role,
            "permission_id": result.get("id"),
        })
    except Exception as e:
        handle_api_error(e)


@sharing.command("remove")
@click.argument("file_id")
@click.argument("permission_id")
@dry_run_option
@confirm_option
@force_option
@account_option
def sharing_remove(file_id: str, permission_id: str, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Remove a permission from a file."""
    try:
        items = [{"id": permission_id, "file_id": file_id, "type": "permission"}]

        blocked = run_safety_checks(
            operation="remove",
            resource_type="permission",
            tool="ruffly-google-drive",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_drive_service(account_email)

        service.permissions().delete(
            fileId=file_id,
            permissionId=permission_id
        ).execute()

        log_operation(
            service="google-drive",
            operation="delete",
            resource_type="permission",
            resource_id=permission_id,
            details={"file_id": file_id},
        )

        output(format_destructive_result("remove", "permission", items))
    except Exception as e:
        handle_api_error(e)


@sharing.command("link")
@click.argument("file_id")
@click.option("--role", "-r", default="reader",
              type=click.Choice(["reader", "commenter", "writer"]),
              help="Permission role for anyone with link")
@account_option
def sharing_link(file_id: str, role: str, account_email: str):
    """Create a shareable link (anyone with link can access)."""
    try:
        service = get_drive_service(account_email)

        permission = {
            "type": "anyone",
            "role": role,
        }

        service.permissions().create(
            fileId=file_id,
            body=permission
        ).execute()

        log_operation(
            service="google-drive",
            operation="create",
            resource_type="permission",
            details={"file_id": file_id, "type": "anyone", "role": role},
        )

        # Get the file's web link
        file = service.files().get(fileId=file_id, fields="webViewLink").execute()

        output({
            "shared": True,
            "file_id": file_id,
            "role": role,
            "url": file.get("webViewLink"),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Comments commands
# ----------------------------------------------------------------------------

@cli.group()
def comments():
    """Manage file comments."""
    pass


@comments.command("list")
@click.argument("file_id")
@click.option("--limit", "-n", default=20, help="Maximum number of comments")
@click.option("--include-deleted", is_flag=True, help="Include deleted comments")
@account_option
def comments_list(file_id: str, limit: int, include_deleted: bool, account_email: str):
    """List comments on a file."""
    try:
        service = get_drive_service(account_email)

        params = {
            "fileId": file_id,
            "pageSize": limit,
            "fields": "comments(id, content, author, createdTime, modifiedTime, resolved, deleted, replies)",
            "includeDeleted": include_deleted,
        }

        results = service.comments().list(**params).execute()

        comments_data = [
            {
                "id": c.get("id"),
                "content": c.get("content"),
                "author": c.get("author", {}).get("displayName"),
                "author_email": c.get("author", {}).get("emailAddress"),
                "created_time": c.get("createdTime"),
                "modified_time": c.get("modifiedTime"),
                "resolved": c.get("resolved"),
                "deleted": c.get("deleted"),
                "reply_count": len(c.get("replies", [])),
                "replies": [
                    {
                        "id": r.get("id"),
                        "content": r.get("content"),
                        "author": r.get("author", {}).get("displayName"),
                        "created_time": r.get("createdTime"),
                    }
                    for r in c.get("replies", [])
                ],
            }
            for c in results.get("comments", [])
        ]

        output({
            "file_id": file_id,
            "comments": comments_data,
            "count": len(comments_data),
        })
    except Exception as e:
        handle_api_error(e)


@comments.command("get")
@click.argument("file_id")
@click.argument("comment_id")
@account_option
def comments_get(file_id: str, comment_id: str, account_email: str):
    """Get a specific comment."""
    try:
        service = get_drive_service(account_email)

        comment = service.comments().get(
            fileId=file_id,
            commentId=comment_id,
            fields="id, content, author, createdTime, modifiedTime, resolved, deleted, replies"
        ).execute()

        output({
            "id": comment.get("id"),
            "content": comment.get("content"),
            "author": comment.get("author", {}).get("displayName"),
            "author_email": comment.get("author", {}).get("emailAddress"),
            "created_time": comment.get("createdTime"),
            "modified_time": comment.get("modifiedTime"),
            "resolved": comment.get("resolved"),
            "deleted": comment.get("deleted"),
            "replies": [
                {
                    "id": r.get("id"),
                    "content": r.get("content"),
                    "author": r.get("author", {}).get("displayName"),
                    "created_time": r.get("createdTime"),
                }
                for r in comment.get("replies", [])
            ],
        })
    except Exception as e:
        handle_api_error(e)


@comments.command("add")
@click.argument("file_id")
@click.argument("content")
@account_option
def comments_add(file_id: str, content: str, account_email: str):
    """Add a comment to a file."""
    try:
        service = get_drive_service(account_email)

        comment = service.comments().create(
            fileId=file_id,
            body={"content": content},
            fields="id, content, author, createdTime"
        ).execute()

        log_operation(
            service="google-drive",
            operation="create",
            resource_type="comment",
            resource_id=comment.get("id"),
            details={"file_id": file_id},
        )

        output({
            "added": True,
            "file_id": file_id,
            "comment_id": comment.get("id"),
            "content": comment.get("content"),
            "author": comment.get("author", {}).get("displayName"),
            "created_time": comment.get("createdTime"),
        })
    except Exception as e:
        handle_api_error(e)


@comments.command("update")
@click.argument("file_id")
@click.argument("comment_id")
@click.argument("content")
@account_option
def comments_update(file_id: str, comment_id: str, content: str, account_email: str):
    """Update a comment."""
    try:
        service = get_drive_service(account_email)

        comment = service.comments().update(
            fileId=file_id,
            commentId=comment_id,
            body={"content": content},
            fields="id, content, modifiedTime"
        ).execute()

        output({
            "updated": True,
            "file_id": file_id,
            "comment_id": comment.get("id"),
            "content": comment.get("content"),
            "modified_time": comment.get("modifiedTime"),
        })
    except Exception as e:
        handle_api_error(e)


@comments.command("delete")
@click.argument("file_id")
@click.argument("comment_id")
@dry_run_option
@confirm_option
@force_option
@account_option
def comments_delete(file_id: str, comment_id: str, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Delete a comment."""
    try:
        items = [{"id": comment_id, "file_id": file_id, "type": "comment"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="comment",
            tool="ruffly-google-drive",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_drive_service(account_email)

        service.comments().delete(
            fileId=file_id,
            commentId=comment_id
        ).execute()

        log_operation(
            service="google-drive",
            operation="delete",
            resource_type="comment",
            resource_id=comment_id,
            details={"file_id": file_id},
        )

        output(format_destructive_result("delete", "comment", items))
    except Exception as e:
        handle_api_error(e)


@comments.command("resolve")
@click.argument("file_id")
@click.argument("comment_id")
@account_option
def comments_resolve(file_id: str, comment_id: str, account_email: str):
    """Mark a comment as resolved."""
    try:
        service = get_drive_service(account_email)

        # Get the comment first to get its content (required for update)
        comment = service.comments().get(
            fileId=file_id,
            commentId=comment_id,
            fields="content"
        ).execute()

        # Update with resolved=true
        service.comments().update(
            fileId=file_id,
            commentId=comment_id,
            body={"content": comment.get("content"), "resolved": True},
            fields="id, resolved"
        ).execute()

        output({
            "resolved": True,
            "file_id": file_id,
            "comment_id": comment_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Replies commands (nested under comments)
# ----------------------------------------------------------------------------

@cli.group()
def replies():
    """Manage comment replies."""
    pass


@replies.command("list")
@click.argument("file_id")
@click.argument("comment_id")
@click.option("--limit", "-n", default=20, help="Maximum number of replies")
@account_option
def replies_list(file_id: str, comment_id: str, limit: int, account_email: str):
    """List replies on a comment."""
    try:
        service = get_drive_service(account_email)

        results = service.replies().list(
            fileId=file_id,
            commentId=comment_id,
            pageSize=limit,
            fields="replies(id, content, author, createdTime, modifiedTime, deleted)"
        ).execute()

        replies_data = [
            {
                "id": r.get("id"),
                "content": r.get("content"),
                "author": r.get("author", {}).get("displayName"),
                "author_email": r.get("author", {}).get("emailAddress"),
                "created_time": r.get("createdTime"),
                "modified_time": r.get("modifiedTime"),
                "deleted": r.get("deleted"),
            }
            for r in results.get("replies", [])
        ]

        output({
            "file_id": file_id,
            "comment_id": comment_id,
            "replies": replies_data,
            "count": len(replies_data),
        })
    except Exception as e:
        handle_api_error(e)


@replies.command("add")
@click.argument("file_id")
@click.argument("comment_id")
@click.argument("content")
@account_option
def replies_add(file_id: str, comment_id: str, content: str, account_email: str):
    """Add a reply to a comment."""
    try:
        service = get_drive_service(account_email)

        reply = service.replies().create(
            fileId=file_id,
            commentId=comment_id,
            body={"content": content},
            fields="id, content, author, createdTime"
        ).execute()

        output({
            "added": True,
            "file_id": file_id,
            "comment_id": comment_id,
            "reply_id": reply.get("id"),
            "content": reply.get("content"),
            "author": reply.get("author", {}).get("displayName"),
            "created_time": reply.get("createdTime"),
        })
    except Exception as e:
        handle_api_error(e)


@replies.command("update")
@click.argument("file_id")
@click.argument("comment_id")
@click.argument("reply_id")
@click.argument("content")
@account_option
def replies_update(file_id: str, comment_id: str, reply_id: str, content: str, account_email: str):
    """Update a reply."""
    try:
        service = get_drive_service(account_email)

        reply = service.replies().update(
            fileId=file_id,
            commentId=comment_id,
            replyId=reply_id,
            body={"content": content},
            fields="id, content, modifiedTime"
        ).execute()

        output({
            "updated": True,
            "file_id": file_id,
            "comment_id": comment_id,
            "reply_id": reply.get("id"),
            "content": reply.get("content"),
            "modified_time": reply.get("modifiedTime"),
        })
    except Exception as e:
        handle_api_error(e)


@replies.command("delete")
@click.argument("file_id")
@click.argument("comment_id")
@click.argument("reply_id")
@dry_run_option
@confirm_option
@force_option
@account_option
def replies_delete(file_id: str, comment_id: str, reply_id: str, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Delete a reply."""
    try:
        items = [{"id": reply_id, "file_id": file_id, "comment_id": comment_id, "type": "reply"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="reply",
            tool="ruffly-google-drive",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_drive_service(account_email)

        service.replies().delete(
            fileId=file_id,
            commentId=comment_id,
            replyId=reply_id
        ).execute()

        output(format_destructive_result("delete", "reply", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Revisions commands
# ----------------------------------------------------------------------------

@cli.group()
def revisions():
    """Manage file revisions (version history)."""
    pass


@revisions.command("list")
@click.argument("file_id")
@click.option("--limit", "-n", default=20, help="Maximum number of revisions")
@account_option
def revisions_list(file_id: str, limit: int, account_email: str):
    """List revisions of a file."""
    try:
        service = get_drive_service(account_email)

        results = service.revisions().list(
            fileId=file_id,
            pageSize=limit,
            fields="revisions(id, mimeType, modifiedTime, keepForever, published, size, lastModifyingUser)"
        ).execute()

        revisions_data = [
            {
                "id": r.get("id"),
                "mime_type": r.get("mimeType"),
                "modified_time": r.get("modifiedTime"),
                "keep_forever": r.get("keepForever"),
                "published": r.get("published"),
                "size": r.get("size"),
                "modified_by": r.get("lastModifyingUser", {}).get("displayName"),
                "modified_by_email": r.get("lastModifyingUser", {}).get("emailAddress"),
            }
            for r in results.get("revisions", [])
        ]

        output({
            "file_id": file_id,
            "revisions": revisions_data,
            "count": len(revisions_data),
        })
    except Exception as e:
        handle_api_error(e)


@revisions.command("get")
@click.argument("file_id")
@click.argument("revision_id")
@account_option
def revisions_get(file_id: str, revision_id: str, account_email: str):
    """Get a specific revision."""
    try:
        service = get_drive_service(account_email)

        revision = service.revisions().get(
            fileId=file_id,
            revisionId=revision_id,
            fields="id, mimeType, modifiedTime, keepForever, published, size, lastModifyingUser, originalFilename"
        ).execute()

        output({
            "id": revision.get("id"),
            "mime_type": revision.get("mimeType"),
            "modified_time": revision.get("modifiedTime"),
            "keep_forever": revision.get("keepForever"),
            "published": revision.get("published"),
            "size": revision.get("size"),
            "original_filename": revision.get("originalFilename"),
            "modified_by": revision.get("lastModifyingUser", {}).get("displayName"),
            "modified_by_email": revision.get("lastModifyingUser", {}).get("emailAddress"),
        })
    except Exception as e:
        handle_api_error(e)


@revisions.command("download")
@click.argument("file_id")
@click.argument("revision_id")
@click.option("--output", "-o", "output_path", help="Output file path")
@account_option
def revisions_download(file_id: str, revision_id: str, output_path: Optional[str], account_email: str):
    """Download a specific revision of a file."""
    try:
        from googleapiclient.http import MediaIoBaseDownload
    except ImportError:
        error_exit("google-api-python-client not installed")

    try:
        service = get_drive_service(account_email)

        # Get revision metadata
        revision = service.revisions().get(
            fileId=file_id,
            revisionId=revision_id,
            fields="mimeType, originalFilename"
        ).execute()

        # Get file name if not specified
        if not output_path:
            file = service.files().get(fileId=file_id, fields="name").execute()
            output_path = f"rev_{revision_id}_{file.get('name')}"

        # Download the revision
        request = service.revisions().get_media(
            fileId=file_id,
            revisionId=revision_id
        )

        fh = io.BytesIO()
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()

        # Write to file
        with open(output_path, "wb") as f:
            f.write(fh.getvalue())

        output({
            "downloaded": True,
            "file_id": file_id,
            "revision_id": revision_id,
            "output_path": output_path,
            "size": len(fh.getvalue()),
        })
    except Exception as e:
        handle_api_error(e)


@revisions.command("keep")
@click.argument("file_id")
@click.argument("revision_id")
@click.option("--forever/--no-forever", default=True, help="Keep revision forever")
@account_option
def revisions_keep(file_id: str, revision_id: str, forever: bool, account_email: str):
    """Mark a revision to keep forever (or not)."""
    try:
        service = get_drive_service(account_email)

        service.revisions().update(
            fileId=file_id,
            revisionId=revision_id,
            body={"keepForever": forever}
        ).execute()

        output({
            "updated": True,
            "file_id": file_id,
            "revision_id": revision_id,
            "keep_forever": forever,
        })
    except Exception as e:
        handle_api_error(e)


@revisions.command("delete")
@click.argument("file_id")
@click.argument("revision_id")
@dry_run_option
@confirm_option
@force_option
@account_option
def revisions_delete(file_id: str, revision_id: str, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Delete a revision.

    Note: You can only delete revisions for files with binary content (not Google Docs).
    The head revision cannot be deleted.
    """
    try:
        items = [{"id": revision_id, "file_id": file_id, "type": "revision"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="revision",
            tool="ruffly-google-drive",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_drive_service(account_email)

        service.revisions().delete(
            fileId=file_id,
            revisionId=revision_id
        ).execute()

        output(format_destructive_result("delete", "revision", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Shared drives commands
# ----------------------------------------------------------------------------

@cli.group()
def drives():
    """Manage shared drives (team drives)."""
    pass


@drives.command("list")
@click.option("--limit", "-n", default=20, help="Maximum number of drives")
@click.option("--query", "-q", help="Search query for drive name")
@account_option
def drives_list(limit: int, query: Optional[str], account_email: str):
    """List shared drives."""
    try:
        service = get_drive_service(account_email)

        params = {
            "pageSize": limit,
            "fields": "drives(id, name, createdTime, hidden, restrictions)",
        }

        if query:
            params["q"] = f"name contains '{query}'"

        results = service.drives().list(**params).execute()

        drives_data = [
            {
                "id": d.get("id"),
                "name": d.get("name"),
                "created_time": d.get("createdTime"),
                "hidden": d.get("hidden"),
                "restrictions": d.get("restrictions"),
            }
            for d in results.get("drives", [])
        ]

        output({
            "drives": drives_data,
            "count": len(drives_data),
        })
    except Exception as e:
        handle_api_error(e)


@drives.command("get")
@click.argument("drive_id")
@account_option
def drives_get(drive_id: str, account_email: str):
    """Get shared drive details."""
    try:
        service = get_drive_service(account_email)

        drive = service.drives().get(
            driveId=drive_id,
            fields="id, name, createdTime, hidden, restrictions, capabilities"
        ).execute()

        output({
            "id": drive.get("id"),
            "name": drive.get("name"),
            "created_time": drive.get("createdTime"),
            "hidden": drive.get("hidden"),
            "restrictions": drive.get("restrictions"),
            "capabilities": drive.get("capabilities"),
        })
    except Exception as e:
        handle_api_error(e)


@drives.command("create")
@click.argument("name")
@account_option
def drives_create(name: str, account_email: str):
    """Create a new shared drive."""
    try:
        import uuid
        service = get_drive_service(account_email)

        # A unique requestId is required for creating shared drives
        request_id = str(uuid.uuid4())

        drive = service.drives().create(
            requestId=request_id,
            body={"name": name},
            fields="id, name, createdTime"
        ).execute()

        log_operation(
            service="google-drive",
            operation="create",
            resource_type="shared_drive",
            resource_id=drive.get("id"),
            details={"name": name},
        )

        output({
            "created": True,
            "drive_id": drive.get("id"),
            "name": drive.get("name"),
            "created_time": drive.get("createdTime"),
        })
    except Exception as e:
        handle_api_error(e)


@drives.command("rename")
@click.argument("drive_id")
@click.argument("new_name")
@account_option
def drives_rename(drive_id: str, new_name: str, account_email: str):
    """Rename a shared drive."""
    try:
        service = get_drive_service(account_email)

        drive = service.drives().update(
            driveId=drive_id,
            body={"name": new_name},
            fields="id, name"
        ).execute()

        output({
            "renamed": True,
            "drive_id": drive.get("id"),
            "name": drive.get("name"),
        })
    except Exception as e:
        handle_api_error(e)


@drives.command("hide")
@click.argument("drive_id")
@account_option
def drives_hide(drive_id: str, account_email: str):
    """Hide a shared drive."""
    try:
        service = get_drive_service(account_email)

        service.drives().hide(driveId=drive_id).execute()

        output({
            "hidden": True,
            "drive_id": drive_id,
        })
    except Exception as e:
        handle_api_error(e)


@drives.command("unhide")
@click.argument("drive_id")
@account_option
def drives_unhide(drive_id: str, account_email: str):
    """Unhide a shared drive."""
    try:
        service = get_drive_service(account_email)

        service.drives().unhide(driveId=drive_id).execute()

        output({
            "unhidden": True,
            "drive_id": drive_id,
        })
    except Exception as e:
        handle_api_error(e)


@drives.command("delete")
@click.argument("drive_id")
@dry_run_option
@confirm_option
@force_option
@account_option
def drives_delete(drive_id: str, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Delete a shared drive.

    Note: The shared drive must be empty.
    """
    try:
        items = [{"id": drive_id, "type": "shared_drive"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="shared_drive",
            tool="ruffly-google-drive",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_drive_service(account_email)

        service.drives().delete(driveId=drive_id).execute()

        log_operation(
            service="google-drive",
            operation="delete",
            resource_type="shared_drive",
            resource_id=drive_id,
        )

        output(format_destructive_result("delete", "shared_drive", items))
    except Exception as e:
        handle_api_error(e)


@drives.command("files")
@click.argument("drive_id")
@click.option("--limit", "-n", default=20, help="Maximum number of files")
@click.option("--query", "-q", help="Search query")
@account_option
def drives_files(drive_id: str, limit: int, query: Optional[str], account_email: str):
    """List files in a shared drive."""
    try:
        service = get_drive_service(account_email)

        q_parts = [f"'{drive_id}' in parents", "trashed = false"]
        if query:
            q_parts.append(f"name contains '{query}'")

        results = service.files().list(
            q=" and ".join(q_parts),
            pageSize=limit,
            fields="files(id, name, mimeType, size, createdTime, modifiedTime, webViewLink)",
            corpora="drive",
            driveId=drive_id,
            includeItemsFromAllDrives=True,
            supportsAllDrives=True,
            orderBy="modifiedTime desc"
        ).execute()

        files_data = [format_file(f) for f in results.get("files", [])]

        output({
            "drive_id": drive_id,
            "files": files_data,
            "count": len(files_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Drive members (permissions on shared drives)
# ----------------------------------------------------------------------------

@cli.group()
def members():
    """Manage shared drive members."""
    pass


@members.command("list")
@click.argument("drive_id")
@click.option("--limit", "-n", default=50, help="Maximum number of members")
@account_option
def members_list(drive_id: str, limit: int, account_email: str):
    """List members of a shared drive."""
    try:
        service = get_drive_service(account_email)

        results = service.permissions().list(
            fileId=drive_id,
            supportsAllDrives=True,
            pageSize=limit,
            fields="permissions(id, type, role, emailAddress, displayName, domain)"
        ).execute()

        members_data = [
            {
                "id": p.get("id"),
                "type": p.get("type"),
                "role": p.get("role"),
                "email": p.get("emailAddress"),
                "display_name": p.get("displayName"),
                "domain": p.get("domain"),
            }
            for p in results.get("permissions", [])
        ]

        output({
            "drive_id": drive_id,
            "members": members_data,
            "count": len(members_data),
        })
    except Exception as e:
        handle_api_error(e)


@members.command("add")
@click.argument("drive_id")
@click.argument("email")
@click.option("--role", "-r", default="reader",
              type=click.Choice(["reader", "commenter", "writer", "fileOrganizer", "organizer"]),
              help="Permission role")
@click.option("--notify/--no-notify", default=True, help="Send notification email")
@click.option("--message", "-m", help="Notification message")
@account_option
def members_add(drive_id: str, email: str, role: str, notify: bool, message: Optional[str], account_email: str):
    """Add a member to a shared drive."""
    try:
        service = get_drive_service(account_email)

        permission = {
            "type": "user",
            "role": role,
            "emailAddress": email,
        }

        result = service.permissions().create(
            fileId=drive_id,
            body=permission,
            supportsAllDrives=True,
            sendNotificationEmail=notify,
            emailMessage=message,
            fields="id, type, role, emailAddress"
        ).execute()

        output({
            "added": True,
            "drive_id": drive_id,
            "email": email,
            "role": role,
            "permission_id": result.get("id"),
        })
    except Exception as e:
        handle_api_error(e)


@members.command("update")
@click.argument("drive_id")
@click.argument("permission_id")
@click.option("--role", "-r", required=True,
              type=click.Choice(["reader", "commenter", "writer", "fileOrganizer", "organizer"]),
              help="New permission role")
@account_option
def members_update(drive_id: str, permission_id: str, role: str, account_email: str):
    """Update a member's role in a shared drive."""
    try:
        service = get_drive_service(account_email)

        result = service.permissions().update(
            fileId=drive_id,
            permissionId=permission_id,
            body={"role": role},
            supportsAllDrives=True,
            fields="id, type, role, emailAddress"
        ).execute()

        output({
            "updated": True,
            "drive_id": drive_id,
            "permission_id": result.get("id"),
            "role": result.get("role"),
            "email": result.get("emailAddress"),
        })
    except Exception as e:
        handle_api_error(e)


@members.command("remove")
@click.argument("drive_id")
@click.argument("permission_id")
@dry_run_option
@confirm_option
@force_option
@account_option
def members_remove(drive_id: str, permission_id: str, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Remove a member from a shared drive."""
    try:
        items = [{"id": permission_id, "drive_id": drive_id, "type": "member"}]

        blocked = run_safety_checks(
            operation="remove",
            resource_type="member",
            tool="ruffly-google-drive",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_drive_service(account_email)

        service.permissions().delete(
            fileId=drive_id,
            permissionId=permission_id,
            supportsAllDrives=True
        ).execute()

        output(format_destructive_result("remove", "member", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Changes/Activity commands
# ----------------------------------------------------------------------------

@cli.group()
def changes():
    """Track file changes and activity."""
    pass


@changes.command("start-token")
@account_option
def changes_start_token(account_email: str):
    """Get a start page token for tracking changes.

    Use this token with 'changes list' to get changes since now.
    """
    try:
        service = get_drive_service(account_email)

        response = service.changes().getStartPageToken().execute()

        output({
            "start_page_token": response.get("startPageToken"),
        })
    except Exception as e:
        handle_api_error(e)


@changes.command("list")
@click.argument("page_token")
@click.option("--limit", "-n", default=100, help="Maximum number of changes")
@click.option("--include-removed", is_flag=True, help="Include removed files")
@click.option("--include-shared", is_flag=True, help="Include shared drive items")
@account_option
def changes_list(page_token: str, limit: int, include_removed: bool, include_shared: bool, account_email: str):
    """List changes since a page token.

    First run 'changes start-token' to get an initial token.
    The response includes a new token for subsequent calls.
    """
    try:
        service = get_drive_service(account_email)

        params = {
            "pageToken": page_token,
            "pageSize": limit,
            "fields": "nextPageToken, newStartPageToken, changes(changeType, time, removed, fileId, file(id, name, mimeType, modifiedTime, trashed))",
            "includeRemoved": include_removed,
            "includeItemsFromAllDrives": include_shared,
            "supportsAllDrives": include_shared,
        }

        results = service.changes().list(**params).execute()

        changes_data = []
        for c in results.get("changes", []):
            change = {
                "change_type": c.get("changeType"),
                "time": c.get("time"),
                "removed": c.get("removed"),
                "file_id": c.get("fileId"),
            }
            if c.get("file"):
                f = c["file"]
                change["file"] = {
                    "id": f.get("id"),
                    "name": f.get("name"),
                    "mime_type": f.get("mimeType"),
                    "modified_time": f.get("modifiedTime"),
                    "trashed": f.get("trashed"),
                }
            changes_data.append(change)

        output({
            "changes": changes_data,
            "count": len(changes_data),
            "next_page_token": results.get("nextPageToken"),
            "new_start_page_token": results.get("newStartPageToken"),
        })
    except Exception as e:
        handle_api_error(e)


@changes.command("watch")
@click.argument("page_token")
@click.argument("webhook_url")
@click.option("--channel-id", help="Custom channel ID (default: auto-generated)")
@click.option("--expiration", "-e", help="Expiration time in milliseconds from now")
@account_option
def changes_watch(page_token: str, webhook_url: str, channel_id: Optional[str], expiration: Optional[str], account_email: str):
    """Watch for changes via webhook notifications.

    Set up push notifications to receive change events.
    """
    try:
        import uuid
        service = get_drive_service(account_email)

        if not channel_id:
            channel_id = str(uuid.uuid4())

        body = {
            "id": channel_id,
            "type": "web_hook",
            "address": webhook_url,
        }

        if expiration:
            body["expiration"] = expiration

        result = service.changes().watch(
            pageToken=page_token,
            body=body
        ).execute()

        output({
            "watching": True,
            "channel_id": result.get("id"),
            "resource_id": result.get("resourceId"),
            "resource_uri": result.get("resourceUri"),
            "expiration": result.get("expiration"),
        })
    except Exception as e:
        handle_api_error(e)


@changes.command("stop")
@click.argument("channel_id")
@click.argument("resource_id")
@account_option
def changes_stop(channel_id: str, resource_id: str, account_email: str):
    """Stop watching for changes."""
    try:
        service = get_drive_service(account_email)

        service.channels().stop(
            body={
                "id": channel_id,
                "resourceId": resource_id,
            }
        ).execute()

        output({
            "stopped": True,
            "channel_id": channel_id,
            "resource_id": resource_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Activity command (shortcut for recent changes)
# ----------------------------------------------------------------------------

@cli.command("activity")
@click.option("--limit", "-n", default=20, help="Maximum number of items")
@click.option("--file", "-f", "file_id", help="Filter by specific file ID")
@account_option
def activity(limit: int, file_id: Optional[str], account_email: str):
    """Show recent activity in your Drive.

    This is a convenience command that shows recently modified files.
    For change tracking with tokens, use the 'changes' commands.
    """
    try:
        service = get_drive_service(account_email)

        q_parts = ["trashed = false"]
        if file_id:
            q_parts.append(f"'{file_id}' in parents or id = '{file_id}'")

        results = service.files().list(
            q=" and ".join(q_parts),
            pageSize=limit,
            fields="files(id, name, mimeType, modifiedTime, lastModifyingUser, viewedByMeTime)",
            orderBy="modifiedTime desc"
        ).execute()

        activity_data = [
            {
                "id": f.get("id"),
                "name": f.get("name"),
                "mime_type": f.get("mimeType"),
                "modified_time": f.get("modifiedTime"),
                "modified_by": f.get("lastModifyingUser", {}).get("displayName"),
                "modified_by_email": f.get("lastModifyingUser", {}).get("emailAddress"),
                "viewed_by_me_time": f.get("viewedByMeTime"),
            }
            for f in results.get("files", [])
        ]

        output({
            "activity": activity_data,
            "count": len(activity_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# File properties commands
# ----------------------------------------------------------------------------

@cli.group()
def properties():
    """Manage custom file properties (metadata)."""
    pass


@properties.command("list")
@click.argument("file_id")
@account_option
def properties_list(file_id: str, account_email: str):
    """List all properties on a file."""
    try:
        service = get_drive_service(account_email)

        file = service.files().get(
            fileId=file_id,
            fields="id, name, properties, appProperties"
        ).execute()

        output({
            "file_id": file.get("id"),
            "name": file.get("name"),
            "properties": file.get("properties", {}),
            "app_properties": file.get("appProperties", {}),
        })
    except Exception as e:
        handle_api_error(e)


@properties.command("get")
@click.argument("file_id")
@click.argument("key")
@click.option("--app", is_flag=True, help="Get from appProperties instead of properties")
@account_option
def properties_get(file_id: str, key: str, app: bool, account_email: str):
    """Get a specific property value."""
    try:
        service = get_drive_service(account_email)

        field = "appProperties" if app else "properties"
        file = service.files().get(
            fileId=file_id,
            fields=f"id, {field}"
        ).execute()

        props = file.get(field, {})
        value = props.get(key)

        output({
            "file_id": file_id,
            "key": key,
            "value": value,
            "type": "app_property" if app else "property",
            "exists": key in props,
        })
    except Exception as e:
        handle_api_error(e)


@properties.command("set")
@click.argument("file_id")
@click.argument("key")
@click.argument("value")
@click.option("--app", is_flag=True, help="Set as appProperty instead of property")
@account_option
def properties_set(file_id: str, key: str, value: str, app: bool, account_email: str):
    """Set a property on a file.

    Properties are public and visible to all apps.
    App properties (--app) are private to your app.
    """
    try:
        service = get_drive_service(account_email)

        field = "appProperties" if app else "properties"
        body = {field: {key: value}}

        service.files().update(
            fileId=file_id,
            body=body,
            fields="id"
        ).execute()

        output({
            "set": True,
            "file_id": file_id,
            "key": key,
            "value": value,
            "type": "app_property" if app else "property",
        })
    except Exception as e:
        handle_api_error(e)


@properties.command("delete")
@click.argument("file_id")
@click.argument("key")
@click.option("--app", is_flag=True, help="Delete from appProperties instead of properties")
@dry_run_option
@confirm_option
@force_option
@account_option
def properties_delete(file_id: str, key: str, app: bool, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Delete a property from a file."""
    try:
        prop_type = "app_property" if app else "property"
        items = [{"id": f"{file_id}/{key}", "file_id": file_id, "key": key, "type": prop_type}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type=prop_type,
            tool="ruffly-google-drive",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_drive_service(account_email)

        # Setting value to None removes the property
        field = "appProperties" if app else "properties"
        body = {field: {key: None}}

        service.files().update(
            fileId=file_id,
            body=body,
            fields="id"
        ).execute()

        output(format_destructive_result("delete", prop_type, items))
    except Exception as e:
        handle_api_error(e)


@properties.command("set-multiple")
@click.argument("file_id")
@click.option("--property", "-p", "props", multiple=True, help="Property in key=value format")
@click.option("--app", is_flag=True, help="Set as appProperties instead of properties")
@account_option
def properties_set_multiple(file_id: str, props: tuple, app: bool, account_email: str):
    """Set multiple properties at once.

    Example: ruffly-google-drive properties set-multiple FILE_ID -p key1=value1 -p key2=value2
    """
    try:
        service = get_drive_service(account_email)

        if not props:
            error_exit("No properties specified. Use -p key=value")

        properties_dict = {}
        for prop in props:
            if "=" not in prop:
                error_exit(f"Invalid property format: {prop}. Use key=value")
            k, v = prop.split("=", 1)
            properties_dict[k] = v

        field = "appProperties" if app else "properties"
        body = {field: properties_dict}

        service.files().update(
            fileId=file_id,
            body=body,
            fields="id"
        ).execute()

        output({
            "set": True,
            "file_id": file_id,
            "properties": properties_dict,
            "type": "app_properties" if app else "properties",
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Search command
# ----------------------------------------------------------------------------

@cli.command("search")
@click.argument("query")
@click.option("--limit", "-n", default=20, help="Maximum number of results")
@click.option("--type", "-t", "file_type", help="Filter by type")
@account_option
def search(query: str, limit: int, file_type: Optional[str], account_email: str):
    """Search for files and folders.

    Uses Drive's full-text search. Searches file names and contents.
    """
    try:
        service = get_drive_service(account_email)

        q_parts = [f"fullText contains '{query}'", "trashed = false"]

        if file_type:
            type_map = {
                "folder": FOLDER_MIME_TYPE,
                "document": GOOGLE_DOC_MIME_TYPE,
                "doc": GOOGLE_DOC_MIME_TYPE,
                "spreadsheet": GOOGLE_SHEET_MIME_TYPE,
                "sheet": GOOGLE_SHEET_MIME_TYPE,
                "presentation": GOOGLE_SLIDES_MIME_TYPE,
                "slides": GOOGLE_SLIDES_MIME_TYPE,
            }
            mime_type = type_map.get(file_type.lower(), file_type)
            q_parts.append(f"mimeType = '{mime_type}'")

        results = service.files().list(
            q=" and ".join(q_parts),
            pageSize=limit,
            fields="files(id, name, mimeType, size, modifiedTime, webViewLink, owners)",
            orderBy="modifiedTime desc"
        ).execute()

        files_data = [format_file(f) for f in results.get("files", [])]

        output({
            "query": query,
            "results": files_data,
            "count": len(files_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Storage info command
# ----------------------------------------------------------------------------

@cli.command("storage")
@account_option
def storage(account_email: str):
    """Show storage usage information."""
    try:
        service = get_drive_service(account_email)

        about = service.about().get(
            fields="storageQuota, user"
        ).execute()

        quota = about.get("storageQuota", {})
        user = about.get("user", {})

        def format_bytes(b):
            if b is None:
                return None
            b = int(b)
            for unit in ["B", "KB", "MB", "GB", "TB"]:
                if b < 1024:
                    return f"{b:.2f} {unit}"
                b /= 1024
            return f"{b:.2f} PB"

        output({
            "user": user.get("emailAddress"),
            "usage": format_bytes(quota.get("usage")),
            "usage_in_drive": format_bytes(quota.get("usageInDrive")),
            "usage_in_trash": format_bytes(quota.get("usageInDriveTrash")),
            "limit": format_bytes(quota.get("limit")),
            "usage_bytes": quota.get("usage"),
            "limit_bytes": quota.get("limit"),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Recent files shortcut
# ----------------------------------------------------------------------------

@cli.command("recent")
@click.option("--limit", "-n", default=10, help="Maximum number of files")
@account_option
def recent(limit: int, account_email: str):
    """Show recently modified files."""
    try:
        service = get_drive_service(account_email)

        results = service.files().list(
            q="trashed = false",
            pageSize=limit,
            fields="files(id, name, mimeType, modifiedTime, webViewLink)",
            orderBy="modifiedTime desc"
        ).execute()

        files_data = [format_file(f) for f in results.get("files", [])]

        output({
            "files": files_data,
            "count": len(files_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Bulk operations
# ----------------------------------------------------------------------------

@cli.group()
def trash():
    """Trash management operations."""
    pass


@trash.command("list")
@click.option("--limit", "-n", default=50, help="Maximum number of trashed items")
@account_option
def trash_list(limit: int, account_email: str):
    """List files in trash."""
    try:
        service = get_drive_service(account_email)

        results = service.files().list(
            q="trashed = true",
            pageSize=limit,
            fields="files(id, name, mimeType, trashedTime, size, webViewLink)",
            orderBy="trashedTime desc"
        ).execute()

        files_data = [format_file(f) for f in results.get("files", [])]

        output({
            "trashed_files": files_data,
            "count": len(files_data),
        })
    except Exception as e:
        handle_api_error(e)


@trash.command("empty")
@dry_run_option
@confirm_option
@force_option
@account_option
def trash_empty(dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Permanently delete all files in trash.

    WARNING: This action cannot be undone.
    """
    try:
        service = get_drive_service(account_email)

        # Get count of trashed files to build items list
        results = service.files().list(
            q="trashed = true",
            pageSize=1000,
            fields="files(id,name)"
        ).execute()
        files = results.get("files", [])

        if not files:
            output({"emptied": False, "reason": "Trash is already empty"})
            return

        items = [{"id": f["id"], "name": f.get("name", "unknown"), "type": "file"} for f in files]

        blocked = run_safety_checks(
            operation="empty_trash",
            resource_type="files",
            tool="ruffly-google-drive",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service.files().emptyTrash().execute()

        log_operation(
            service="google-drive",
            operation="delete",
            resource_type="files",
            details={"action": "empty_trash", "count": len(items)},
        )

        output(format_destructive_result("empty_trash", "files", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Export commands
# ----------------------------------------------------------------------------

@cli.group()
def export():
    """Export Google Docs/Sheets/Slides to various formats."""
    pass


# Extended export MIME types
EXPORT_FORMATS = {
    # Google Docs
    GOOGLE_DOC_MIME_TYPE: {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "odt": "application/vnd.oasis.opendocument.text",
        "rtf": "application/rtf",
        "txt": "text/plain",
        "html": "text/html",
        "epub": "application/epub+zip",
    },
    # Google Sheets
    GOOGLE_SHEET_MIME_TYPE: {
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "ods": "application/x-vnd.oasis.opendocument.spreadsheet",
        "pdf": "application/pdf",
        "csv": "text/csv",
        "tsv": "text/tab-separated-values",
        "html": "text/html",
    },
    # Google Slides
    GOOGLE_SLIDES_MIME_TYPE: {
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "odp": "application/vnd.oasis.opendocument.presentation",
        "pdf": "application/pdf",
        "txt": "text/plain",
    },
}


@export.command("formats")
@click.argument("file_id")
@account_option
def export_formats(file_id: str, account_email: str):
    """List available export formats for a file."""
    try:
        service = get_drive_service(account_email)

        file = service.files().get(fileId=file_id, fields="id, name, mimeType").execute()
        mime_type = file.get("mimeType")

        formats = EXPORT_FORMATS.get(mime_type, {})

        if not formats:
            output({
                "file_id": file_id,
                "name": file.get("name"),
                "mime_type": mime_type,
                "is_google_file": False,
                "formats": [],
                "message": "This is not a Google Docs/Sheets/Slides file. Use 'files download' instead.",
            })
        else:
            output({
                "file_id": file_id,
                "name": file.get("name"),
                "mime_type": mime_type,
                "is_google_file": True,
                "formats": list(formats.keys()),
            })
    except Exception as e:
        handle_api_error(e)


@export.command("file")
@click.argument("file_id")
@click.argument("format_name")
@click.option("--output", "-o", "output_path", help="Output file path")
@account_option
def export_file(file_id: str, format_name: str, output_path: Optional[str], account_email: str):
    """Export a Google Docs/Sheets/Slides file to a specific format.

    Example: ruffly-google-drive export file FILE_ID pdf -o output.pdf
    """
    try:
        from googleapiclient.http import MediaIoBaseDownload
    except ImportError:
        error_exit("google-api-python-client not installed")

    try:
        service = get_drive_service(account_email)

        # Get file metadata
        file = service.files().get(fileId=file_id, fields="id, name, mimeType").execute()
        mime_type = file.get("mimeType")
        file_name = file.get("name")

        formats = EXPORT_FORMATS.get(mime_type)
        if not formats:
            error_exit(f"File is not a Google Docs/Sheets/Slides file. MIME type: {mime_type}")

        export_mime = formats.get(format_name.lower())
        if not export_mime:
            error_exit(f"Invalid format '{format_name}'. Available formats: {', '.join(formats.keys())}")

        # Determine output path
        if not output_path:
            output_path = f"{file_name}.{format_name}"

        # Export
        request = service.files().export_media(fileId=file_id, mimeType=export_mime)

        fh = io.BytesIO()
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            _, done = downloader.next_chunk()

        # Write to file
        with open(output_path, "wb") as f:
            f.write(fh.getvalue())

        output({
            "exported": True,
            "file_id": file_id,
            "format": format_name,
            "output_path": output_path,
            "size": len(fh.getvalue()),
        })
    except Exception as e:
        handle_api_error(e)


@export.command("batch")
@click.argument("folder_id")
@click.argument("format_name")
@click.option("--output-dir", "-o", default=".", help="Output directory")
@click.option("--type", "-t", "file_type",
              type=click.Choice(["doc", "sheet", "slides", "all"]),
              default="all", help="Type of files to export")
@click.option("--limit", "-n", default=50, help="Maximum number of files")
@account_option
def export_batch(folder_id: str, format_name: str, output_dir: str, file_type: str, limit: int, account_email: str):
    """Export multiple files from a folder.

    Example: ruffly-google-drive export batch FOLDER_ID pdf -o ./exports
    """
    try:
        from googleapiclient.http import MediaIoBaseDownload
    except ImportError:
        error_exit("google-api-python-client not installed")

    try:
        service = get_drive_service(account_email)

        # Build query based on file type
        type_map = {
            "doc": [GOOGLE_DOC_MIME_TYPE],
            "sheet": [GOOGLE_SHEET_MIME_TYPE],
            "slides": [GOOGLE_SLIDES_MIME_TYPE],
            "all": [GOOGLE_DOC_MIME_TYPE, GOOGLE_SHEET_MIME_TYPE, GOOGLE_SLIDES_MIME_TYPE],
        }
        mime_types = type_map.get(file_type, [])

        q_parts = [f"'{folder_id}' in parents", "trashed = false"]
        if mime_types:
            mime_query = " or ".join([f"mimeType = '{m}'" for m in mime_types])
            q_parts.append(f"({mime_query})")

        results = service.files().list(
            q=" and ".join(q_parts),
            pageSize=limit,
            fields="files(id, name, mimeType)"
        ).execute()

        files = results.get("files", [])
        if not files:
            output({"exported": False, "reason": "No matching files found", "count": 0})
            return

        # Create output directory
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        exported = []
        errors = []

        for file in files:
            file_id = file.get("id")
            file_name = file.get("name")
            mime_type = file.get("mimeType")

            formats = EXPORT_FORMATS.get(mime_type, {})
            export_mime = formats.get(format_name.lower())

            if not export_mime:
                errors.append({
                    "file_id": file_id,
                    "name": file_name,
                    "error": f"Format '{format_name}' not available for this file type"
                })
                continue

            try:
                output_path = os.path.join(output_dir, f"{file_name}.{format_name}")
                request = service.files().export_media(fileId=file_id, mimeType=export_mime)

                fh = io.BytesIO()
                downloader = MediaIoBaseDownload(fh, request)
                done = False
                while not done:
                    _, done = downloader.next_chunk()

                with open(output_path, "wb") as f:
                    f.write(fh.getvalue())

                exported.append({
                    "file_id": file_id,
                    "name": file_name,
                    "output_path": output_path,
                    "size": len(fh.getvalue()),
                })
            except Exception as e:
                errors.append({
                    "file_id": file_id,
                    "name": file_name,
                    "error": str(e)
                })

        output({
            "exported": len(exported) > 0,
            "count": len(exported),
            "files": exported,
            "errors": errors if errors else None,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Test command
# ----------------------------------------------------------------------------

@cli.command("test")
@account_option
def test(account_email: str):
    """Test API connection."""
    try:
        service = get_drive_service(account_email)

        about = service.about().get(fields="user, storageQuota").execute()
        user = about.get("user", {})

        output({
            "status": "connected",
            "email": user.get("emailAddress"),
            "display_name": user.get("displayName"),
        })
    except Exception as e:
        error_exit(f"Connection test failed: {e}")


# ----------------------------------------------------------------------------
# Audit commands
# ----------------------------------------------------------------------------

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
        service="google-drive",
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
    output(stats)


@audit.command("cleanup")
@click.option("--days", "-d", default=30, help="Keep logs newer than this many days")
def audit_cleanup(days: int):
    """Remove old audit log files."""
    removed = clear_audit_log("google-drive", days_to_keep=days)
    output({"removed_files": removed, "days_kept": days})


if __name__ == "__main__":
    cli()
