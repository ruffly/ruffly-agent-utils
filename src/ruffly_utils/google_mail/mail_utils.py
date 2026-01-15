#!/usr/bin/env python3
"""Google Mail (Gmail) CLI for email management.

Provides commands to send, read, search, and manage emails.
"""

import base64
import json
import mimetypes
import os
import sys
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email import encoders
from functools import wraps
from pathlib import Path
from typing import Any, Optional

import click

from ruffly_utils.google_auth import get_credentials, list_accounts, has_account
from ruffly_utils.google_auth.scopes import get_service_scopes
from ruffly_utils.safety import (
    dry_run_option,
    confirm_option,
    force_option,
    max_batch_option,
    run_safety_checks,
    format_destructive_result,
)
from ruffly_utils.update_check import add_update_check_to_cli
from ruffly_utils.audit import log_operation, get_audit_log, clear_audit_log, get_audit_stats

# Per-account Gmail service cache
_gmail_services: dict[str, Any] = {}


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


def get_gmail_service(account_email: str):
    """Get or create Gmail API service for an account."""
    global _gmail_services
    if account_email not in _gmail_services:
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

        creds = get_credentials(account_email, scopes=get_service_scopes("mail"))
        _gmail_services[account_email] = build("gmail", "v1", credentials=creds)

    return _gmail_services[account_email]


def handle_api_error(error) -> None:
    """Handle Google API errors with user-friendly messages."""
    message = str(error)

    if "not found" in message.lower() or "404" in message:
        error_exit(f"Message or thread not found: {message}")
    elif "PERMISSION_DENIED" in message or "403" in message:
        error_exit("Permission denied. Check your Gmail permissions.")
    elif "UNAUTHENTICATED" in message or "401" in message:
        error_exit("Authentication failed. Run: ruffly-google-mail auth login")
    else:
        error_exit(f"API error: {message}")


def decode_body(payload: dict) -> str:
    """Decode email body from payload."""
    body = ""

    if "body" in payload and payload["body"].get("data"):
        body = base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8")
    elif "parts" in payload:
        for part in payload["parts"]:
            mime_type = part.get("mimeType", "")
            if mime_type == "text/plain" and part.get("body", {}).get("data"):
                body = base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8")
                break
            elif mime_type == "text/html" and part.get("body", {}).get("data") and not body:
                body = base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8")
            elif "parts" in part:
                # Handle nested multipart
                body = decode_body(part)
                if body:
                    break

    return body


def get_header(headers: list, name: str) -> str:
    """Get header value by name."""
    for header in headers:
        if header.get("name", "").lower() == name.lower():
            return header.get("value", "")
    return ""


def format_message(message: dict, include_body: bool = False) -> dict:
    """Format a message for output."""
    payload = message.get("payload", {})
    headers = payload.get("headers", [])

    result = {
        "id": message.get("id"),
        "thread_id": message.get("threadId"),
        "snippet": message.get("snippet"),
        "from": get_header(headers, "From"),
        "to": get_header(headers, "To"),
        "cc": get_header(headers, "Cc") or None,
        "subject": get_header(headers, "Subject"),
        "date": get_header(headers, "Date"),
        "labels": message.get("labelIds", []),
        "size_estimate": message.get("sizeEstimate"),
    }

    if include_body:
        result["body"] = decode_body(payload)

    return result


def format_thread(thread: dict, include_messages: bool = False) -> dict:
    """Format a thread for output."""
    result = {
        "id": thread.get("id"),
        "snippet": thread.get("snippet"),
        "history_id": thread.get("historyId"),
    }

    if include_messages and "messages" in thread:
        result["messages"] = [
            format_message(msg, include_body=False)
            for msg in thread["messages"]
        ]
        result["message_count"] = len(thread["messages"])

    return result


def format_label(label: dict) -> dict:
    """Format a label for output."""
    return {
        "id": label.get("id"),
        "name": label.get("name"),
        "type": label.get("type"),
        "message_list_visibility": label.get("messageListVisibility"),
        "label_list_visibility": label.get("labelListVisibility"),
        "messages_total": label.get("messagesTotal"),
        "messages_unread": label.get("messagesUnread"),
        "threads_total": label.get("threadsTotal"),
        "threads_unread": label.get("threadsUnread"),
    }


def create_message(
    to: str,
    subject: str,
    body: str,
    cc: str = None,
    bcc: str = None,
    html: bool = False,
    attachments: list = None,
    reply_to: str = None,
) -> dict:
    """Create an email message with optional attachments."""
    # Use multipart/mixed if we have attachments
    if attachments:
        message = MIMEMultipart("mixed")
        # Create the body part
        if html:
            body_part = MIMEMultipart("alternative")
            body_part.attach(MIMEText(body, "plain"))
            body_part.attach(MIMEText(body, "html"))
        else:
            body_part = MIMEText(body, "plain")
        message.attach(body_part)

        # Add attachments
        for file_path in attachments:
            path = Path(file_path)
            if not path.exists():
                raise FileNotFoundError(f"Attachment not found: {file_path}")

            content_type, encoding = mimetypes.guess_type(str(path))
            if content_type is None:
                content_type = "application/octet-stream"

            main_type, sub_type = content_type.split("/", 1)
            with open(path, "rb") as f:
                attachment = MIMEBase(main_type, sub_type)
                attachment.set_payload(f.read())
                encoders.encode_base64(attachment)
                attachment.add_header(
                    "Content-Disposition",
                    "attachment",
                    filename=path.name
                )
                message.attach(attachment)
    elif html:
        message = MIMEMultipart("alternative")
        message.attach(MIMEText(body, "plain"))
        message.attach(MIMEText(body, "html"))
    else:
        message = MIMEText(body)

    message["to"] = to
    message["subject"] = subject

    if cc:
        message["cc"] = cc
    if bcc:
        message["bcc"] = bcc
    if reply_to:
        message["Reply-To"] = reply_to

    raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")
    return {"raw": raw}


# ============================================================================
# CLI Commands
# ============================================================================

@click.group()
@click.version_option()
def cli():
    """Google Mail (Gmail) CLI for email management.

    Send, read, search, and manage emails.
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

    Use ruffly-google-auth to manage accounts (shared across all Google services).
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

    Use ruffly-google-auth to manage accounts (shared across all Google services).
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
            "message": "No accounts configured. Run: ruffly-google-auth add"
        })
        return

    output({
        "logged_in": True,
        "accounts": [a.get("email") for a in accounts],
        "count": len(accounts),
        "hint": "Use --account/-A flag with commands to specify which account"
    })


# ----------------------------------------------------------------------------
# Messages commands
# ----------------------------------------------------------------------------

@cli.group()
def messages():
    """Manage email messages."""
    pass


@messages.command("list")
@account_option
@click.option("--query", "-q", help="Search query (Gmail search syntax)")
@click.option("--label", "-l", "labels", multiple=True, help="Filter by label(s)")
@click.option("--limit", "-n", default=10, help="Maximum number of messages")
@click.option("--unread", is_flag=True, help="Show only unread messages")
@click.option("--starred", is_flag=True, help="Show only starred messages")
@click.option("--page-token", help="Page token for pagination")
def messages_list(
    account_email: str,
    query: Optional[str],
    labels: tuple,
    limit: int,
    unread: bool,
    starred: bool,
    page_token: Optional[str],
):
    """List email messages with pagination support."""
    try:
        service = get_gmail_service(account_email)

        # Build query
        q_parts = []
        if query:
            q_parts.append(query)
        if unread:
            q_parts.append("is:unread")
        if starred:
            q_parts.append("is:starred")

        params: dict[str, Any] = {
            "userId": "me",
            "maxResults": limit,
        }

        if q_parts:
            params["q"] = " ".join(q_parts)

        if labels:
            params["labelIds"] = list(labels)

        if page_token:
            params["pageToken"] = page_token

        results = service.users().messages().list(**params).execute()

        messages_data = []
        for msg_info in results.get("messages", []):
            # Get full message details
            msg = service.users().messages().get(
                userId="me",
                id=msg_info["id"],
                format="metadata",
                metadataHeaders=["From", "To", "Cc", "Subject", "Date"]
            ).execute()
            messages_data.append(format_message(msg))

        output({
            "messages": messages_data,
            "count": len(messages_data),
            "result_size_estimate": results.get("resultSizeEstimate", 0),
            "next_page_token": results.get("nextPageToken"),
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("get")
@account_option
@click.argument("message_id")
@click.option("--format", "-f", "fmt", default="full",
              type=click.Choice(["full", "metadata", "minimal"]),
              help="Response format")
def messages_get(account_email: str, message_id: str, fmt: str):
    """Get message details."""
    try:
        service = get_gmail_service(account_email)

        message = service.users().messages().get(
            userId="me",
            id=message_id,
            format=fmt
        ).execute()

        output(format_message(message, include_body=(fmt == "full")))
    except Exception as e:
        handle_api_error(e)


@messages.command("send")
@account_option
@click.argument("to")
@click.argument("subject")
@click.argument("body")
@click.option("--cc", help="CC recipients (comma-separated)")
@click.option("--bcc", help="BCC recipients (comma-separated)")
@click.option("--html", is_flag=True, help="Send body as HTML")
@click.option("--attach", "-a", "attachments", multiple=True, help="File path to attach (can use multiple times)")
@click.option("--reply-to", help="Reply-To address")
def messages_send(
    account_email: str,
    to: str,
    subject: str,
    body: str,
    cc: Optional[str],
    bcc: Optional[str],
    html: bool,
    attachments: tuple,
    reply_to: Optional[str],
):
    """Send an email message with optional attachments.

    TO is the recipient email address.
    SUBJECT is the email subject.
    BODY is the email body text.

    Examples:
        ruffly-google-mail messages send "to@example.com" "Subject" "Body"
        ruffly-google-mail messages send "to@example.com" "Subject" "Body" -a file.pdf -a image.png
    """
    try:
        service = get_gmail_service(account_email)

        message = create_message(
            to, subject, body,
            cc=cc,
            bcc=bcc,
            html=html,
            attachments=list(attachments) if attachments else None,
            reply_to=reply_to,
        )

        sent = service.users().messages().send(
            userId="me",
            body=message
        ).execute()

        log_operation(
            service="google-mail",
            operation="create",
            resource_type="message",
            resource_id=sent.get("id"),
            details={"to": to, "subject": subject},
        )

        output({
            "sent": True,
            "message_id": sent.get("id"),
            "thread_id": sent.get("threadId"),
            "to": to,
            "subject": subject,
            "attachments": list(attachments) if attachments else [],
        })
    except FileNotFoundError as e:
        error_exit(str(e))
    except Exception as e:
        handle_api_error(e)


@messages.command("reply")
@account_option
@click.argument("message_id")
@click.argument("body")
@click.option("--html", is_flag=True, help="Send body as HTML")
def messages_reply(account_email: str, message_id: str, body: str, html: bool):
    """Reply to an email message."""
    try:
        service = get_gmail_service(account_email)

        # Get original message
        original = service.users().messages().get(
            userId="me",
            id=message_id,
            format="metadata",
            metadataHeaders=["From", "To", "Subject", "Message-ID"]
        ).execute()

        headers = original.get("payload", {}).get("headers", [])
        original_from = get_header(headers, "From")
        original_subject = get_header(headers, "Subject")
        original_message_id = get_header(headers, "Message-ID")

        # Create reply
        reply_subject = original_subject
        if not reply_subject.lower().startswith("re:"):
            reply_subject = f"Re: {original_subject}"

        message = MIMEText(body, "html" if html else "plain")
        message["to"] = original_from
        message["subject"] = reply_subject
        message["In-Reply-To"] = original_message_id
        message["References"] = original_message_id

        raw = base64.urlsafe_b64encode(message.as_bytes()).decode("utf-8")

        sent = service.users().messages().send(
            userId="me",
            body={
                "raw": raw,
                "threadId": original.get("threadId"),
            }
        ).execute()

        log_operation(
            service="google-mail",
            operation="create",
            resource_type="message",
            resource_id=sent.get("id"),
            details={"type": "reply", "to": original_from},
        )

        output({
            "sent": True,
            "message_id": sent.get("id"),
            "thread_id": sent.get("threadId"),
            "to": original_from,
            "subject": reply_subject,
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("trash")
@account_option
@click.argument("message_id")
@dry_run_option
@confirm_option
@force_option
def messages_trash(account_email: str, message_id: str, dry_run: bool, confirm: bool, force: bool):
    """Move a message to trash."""
    try:
        items = [{"id": message_id, "type": "message"}]

        blocked = run_safety_checks(
            operation="trash",
            resource_type="message",
            tool="ruffly-google-mail",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_gmail_service(account_email)

        service.users().messages().trash(
            userId="me",
            id=message_id
        ).execute()

        log_operation(
            service="google-mail",
            operation="delete",
            resource_type="message",
            resource_id=message_id,
            details={"action": "trash"},
        )

        output(format_destructive_result("trash", "message", items))
    except Exception as e:
        handle_api_error(e)


@messages.command("untrash")
@account_option
@click.argument("message_id")
def messages_untrash(account_email: str, message_id: str):
    """Remove a message from trash."""
    try:
        service = get_gmail_service(account_email)

        service.users().messages().untrash(
            userId="me",
            id=message_id
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="message",
            resource_id=message_id,
            details={"action": "untrash"},
        )

        output({
            "untrashed": True,
            "message_id": message_id,
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("delete")
@account_option
@click.argument("message_id")
@dry_run_option
@confirm_option
@force_option
def messages_delete(account_email: str, message_id: str, dry_run: bool, confirm: bool, force: bool):
    """Permanently delete a message."""
    try:
        items = [{"id": message_id, "type": "message"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="message",
            tool="ruffly-google-mail",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_gmail_service(account_email)

        service.users().messages().delete(
            userId="me",
            id=message_id
        ).execute()

        log_operation(
            service="google-mail",
            operation="delete",
            resource_type="message",
            resource_id=message_id,
        )

        output(format_destructive_result("delete", "message", items))
    except Exception as e:
        handle_api_error(e)


@messages.command("modify")
@account_option
@click.argument("message_id")
@click.option("--add-label", "-a", "add_labels", multiple=True, help="Label(s) to add")
@click.option("--remove-label", "-r", "remove_labels", multiple=True, help="Label(s) to remove")
def messages_modify(account_email: str, message_id: str, add_labels: tuple, remove_labels: tuple):
    """Modify message labels."""
    try:
        service = get_gmail_service(account_email)

        body: dict[str, Any] = {}
        if add_labels:
            body["addLabelIds"] = list(add_labels)
        if remove_labels:
            body["removeLabelIds"] = list(remove_labels)

        if not body:
            error_exit("Must specify at least one label to add or remove")

        message = service.users().messages().modify(
            userId="me",
            id=message_id,
            body=body
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="message",
            resource_id=message_id,
            details={"add_labels": list(add_labels), "remove_labels": list(remove_labels)},
        )

        output({
            "modified": True,
            "message_id": message_id,
            "labels": message.get("labelIds", []),
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("mark-read")
@account_option
@click.argument("message_id")
def messages_mark_read(account_email: str, message_id: str):
    """Mark a message as read."""
    try:
        service = get_gmail_service(account_email)

        message = service.users().messages().modify(
            userId="me",
            id=message_id,
            body={"removeLabelIds": ["UNREAD"]}
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="message",
            resource_id=message_id,
            details={"action": "mark_read"},
        )

        output({
            "marked_read": True,
            "message_id": message_id,
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("mark-unread")
@account_option
@click.argument("message_id")
def messages_mark_unread(account_email: str, message_id: str):
    """Mark a message as unread."""
    try:
        service = get_gmail_service(account_email)

        message = service.users().messages().modify(
            userId="me",
            id=message_id,
            body={"addLabelIds": ["UNREAD"]}
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="message",
            resource_id=message_id,
            details={"action": "mark_unread"},
        )

        output({
            "marked_unread": True,
            "message_id": message_id,
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("star")
@account_option
@click.argument("message_id")
def messages_star(account_email: str, message_id: str):
    """Star a message."""
    try:
        service = get_gmail_service(account_email)

        message = service.users().messages().modify(
            userId="me",
            id=message_id,
            body={"addLabelIds": ["STARRED"]}
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="message",
            resource_id=message_id,
            details={"action": "star"},
        )

        output({
            "starred": True,
            "message_id": message_id,
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("unstar")
@account_option
@click.argument("message_id")
def messages_unstar(account_email: str, message_id: str):
    """Remove star from a message."""
    try:
        service = get_gmail_service(account_email)

        message = service.users().messages().modify(
            userId="me",
            id=message_id,
            body={"removeLabelIds": ["STARRED"]}
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="message",
            resource_id=message_id,
            details={"action": "unstar"},
        )

        output({
            "unstarred": True,
            "message_id": message_id,
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("archive")
@account_option
@click.argument("message_id")
@dry_run_option
@confirm_option
@force_option
def messages_archive(account_email: str, message_id: str, dry_run: bool, confirm: bool, force: bool):
    """Archive a message (remove from INBOX)."""
    try:
        items = [{"id": message_id, "type": "message"}]

        blocked = run_safety_checks(
            operation="archive",
            resource_type="message",
            tool="ruffly-google-mail",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_gmail_service(account_email)

        message = service.users().messages().modify(
            userId="me",
            id=message_id,
            body={"removeLabelIds": ["INBOX"]}
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="message",
            resource_id=message_id,
            details={"action": "archive"},
        )

        output(format_destructive_result("archive", "message", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Threads commands
# ----------------------------------------------------------------------------

@cli.group()
def threads():
    """Manage email threads."""
    pass


@threads.command("list")
@account_option
@click.option("--query", "-q", help="Search query (Gmail search syntax)")
@click.option("--label", "-l", "labels", multiple=True, help="Filter by label(s)")
@click.option("--limit", "-n", default=10, help="Maximum number of threads")
def threads_list(account_email: str, query: Optional[str], labels: tuple, limit: int):
    """List email threads."""
    try:
        service = get_gmail_service(account_email)

        params: dict[str, Any] = {
            "userId": "me",
            "maxResults": limit,
        }

        if query:
            params["q"] = query

        if labels:
            params["labelIds"] = list(labels)

        results = service.users().threads().list(**params).execute()

        threads_data = []
        for thread_info in results.get("threads", []):
            # Get thread with snippet
            thread = service.users().threads().get(
                userId="me",
                id=thread_info["id"],
                format="minimal"
            ).execute()
            threads_data.append(format_thread(thread))

        output({
            "threads": threads_data,
            "count": len(threads_data),
        })
    except Exception as e:
        handle_api_error(e)


@threads.command("get")
@account_option
@click.argument("thread_id")
@click.option("--format", "-f", "fmt", default="full",
              type=click.Choice(["full", "metadata", "minimal"]),
              help="Response format")
def threads_get(account_email: str, thread_id: str, fmt: str):
    """Get thread details with all messages."""
    try:
        service = get_gmail_service(account_email)

        thread = service.users().threads().get(
            userId="me",
            id=thread_id,
            format=fmt
        ).execute()

        output(format_thread(thread, include_messages=True))
    except Exception as e:
        handle_api_error(e)


@threads.command("trash")
@account_option
@click.argument("thread_id")
@dry_run_option
@confirm_option
@force_option
def threads_trash(account_email: str, thread_id: str, dry_run: bool, confirm: bool, force: bool):
    """Move a thread to trash."""
    try:
        items = [{"id": thread_id, "type": "thread"}]

        blocked = run_safety_checks(
            operation="trash",
            resource_type="thread",
            tool="ruffly-google-mail",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_gmail_service(account_email)

        service.users().threads().trash(
            userId="me",
            id=thread_id
        ).execute()

        log_operation(
            service="google-mail",
            operation="delete",
            resource_type="thread",
            resource_id=thread_id,
            details={"action": "trash"},
        )

        output(format_destructive_result("trash", "thread", items))
    except Exception as e:
        handle_api_error(e)


@threads.command("untrash")
@account_option
@click.argument("thread_id")
def threads_untrash(account_email: str, thread_id: str):
    """Remove a thread from trash."""
    try:
        service = get_gmail_service(account_email)

        service.users().threads().untrash(
            userId="me",
            id=thread_id
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="thread",
            resource_id=thread_id,
            details={"action": "untrash"},
        )

        output({
            "untrashed": True,
            "thread_id": thread_id,
        })
    except Exception as e:
        handle_api_error(e)


@threads.command("delete")
@account_option
@click.argument("thread_id")
@dry_run_option
@confirm_option
@force_option
def threads_delete(account_email: str, thread_id: str, dry_run: bool, confirm: bool, force: bool):
    """Permanently delete a thread."""
    try:
        items = [{"id": thread_id, "type": "thread"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="thread",
            tool="ruffly-google-mail",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_gmail_service(account_email)

        service.users().threads().delete(
            userId="me",
            id=thread_id
        ).execute()

        log_operation(
            service="google-mail",
            operation="delete",
            resource_type="thread",
            resource_id=thread_id,
        )

        output(format_destructive_result("delete", "thread", items))
    except Exception as e:
        handle_api_error(e)


@threads.command("modify")
@account_option
@click.argument("thread_id")
@click.option("--add-label", "-a", "add_labels", multiple=True, help="Label(s) to add")
@click.option("--remove-label", "-r", "remove_labels", multiple=True, help="Label(s) to remove")
def threads_modify(account_email: str, thread_id: str, add_labels: tuple, remove_labels: tuple):
    """Modify thread labels (applies to all messages)."""
    try:
        service = get_gmail_service(account_email)

        body: dict[str, Any] = {}
        if add_labels:
            body["addLabelIds"] = list(add_labels)
        if remove_labels:
            body["removeLabelIds"] = list(remove_labels)

        if not body:
            error_exit("Must specify at least one label to add or remove")

        thread = service.users().threads().modify(
            userId="me",
            id=thread_id,
            body=body
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="thread",
            resource_id=thread_id,
            details={"add_labels": list(add_labels), "remove_labels": list(remove_labels)},
        )

        output({
            "modified": True,
            "thread_id": thread_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Labels commands
# ----------------------------------------------------------------------------

@cli.group()
def labels():
    """Manage Gmail labels."""
    pass


@labels.command("list")
@account_option
def labels_list(account_email: str):
    """List all labels."""
    try:
        service = get_gmail_service(account_email)

        results = service.users().labels().list(userId="me").execute()

        labels_data = [
            format_label(label)
            for label in results.get("labels", [])
        ]

        output({
            "labels": labels_data,
            "count": len(labels_data),
        })
    except Exception as e:
        handle_api_error(e)


@labels.command("get")
@account_option
@click.argument("label_id")
def labels_get(account_email: str, label_id: str):
    """Get label details."""
    try:
        service = get_gmail_service(account_email)

        label = service.users().labels().get(
            userId="me",
            id=label_id
        ).execute()

        output(format_label(label))
    except Exception as e:
        handle_api_error(e)


@labels.command("create")
@account_option
@click.argument("name")
@click.option("--list-visibility", type=click.Choice(["labelShow", "labelHide", "labelShowIfUnread"]),
              default="labelShow", help="Visibility in label list")
@click.option("--message-visibility", type=click.Choice(["show", "hide"]),
              default="show", help="Visibility in message list")
def labels_create(account_email: str, name: str, list_visibility: str, message_visibility: str):
    """Create a new label."""
    try:
        service = get_gmail_service(account_email)

        label = service.users().labels().create(
            userId="me",
            body={
                "name": name,
                "labelListVisibility": list_visibility,
                "messageListVisibility": message_visibility,
            }
        ).execute()

        log_operation(
            service="google-mail",
            operation="create",
            resource_type="label",
            resource_id=label.get("id"),
            details={"name": name},
        )

        output({
            "created": True,
            "label": format_label(label),
        })
    except Exception as e:
        handle_api_error(e)


@labels.command("delete")
@account_option
@click.argument("label_id")
@dry_run_option
@confirm_option
@force_option
def labels_delete(account_email: str, label_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a label."""
    try:
        items = [{"id": label_id, "type": "label"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="label",
            tool="ruffly-google-mail",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_gmail_service(account_email)

        service.users().labels().delete(
            userId="me",
            id=label_id
        ).execute()

        log_operation(
            service="google-mail",
            operation="delete",
            resource_type="label",
            resource_id=label_id,
        )

        output(format_destructive_result("delete", "label", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Drafts commands
# ----------------------------------------------------------------------------

@cli.group()
def drafts():
    """Manage email drafts."""
    pass


@drafts.command("list")
@account_option
@click.option("--limit", "-n", default=10, help="Maximum number of drafts")
def drafts_list(account_email: str, limit: int):
    """List email drafts."""
    try:
        service = get_gmail_service(account_email)

        results = service.users().drafts().list(
            userId="me",
            maxResults=limit
        ).execute()

        drafts_data = []
        for draft_info in results.get("drafts", []):
            # Get draft details
            draft = service.users().drafts().get(
                userId="me",
                id=draft_info["id"],
                format="metadata"
            ).execute()

            drafts_data.append({
                "id": draft.get("id"),
                "message": format_message(draft.get("message", {})),
            })

        output({
            "drafts": drafts_data,
            "count": len(drafts_data),
        })
    except Exception as e:
        handle_api_error(e)


@drafts.command("create")
@account_option
@click.argument("to")
@click.argument("subject")
@click.argument("body")
@click.option("--cc", help="CC recipients (comma-separated)")
@click.option("--html", is_flag=True, help="Body is HTML")
def drafts_create(account_email: str, to: str, subject: str, body: str, cc: Optional[str], html: bool):
    """Create a new draft."""
    try:
        service = get_gmail_service(account_email)

        message = create_message(to, subject, body, cc=cc, html=html)

        draft = service.users().drafts().create(
            userId="me",
            body={"message": message}
        ).execute()

        log_operation(
            service="google-mail",
            operation="create",
            resource_type="draft",
            resource_id=draft.get("id"),
            details={"to": to, "subject": subject},
        )

        output({
            "created": True,
            "draft_id": draft.get("id"),
            "to": to,
            "subject": subject,
        })
    except Exception as e:
        handle_api_error(e)


@drafts.command("send")
@account_option
@click.argument("draft_id")
def drafts_send(account_email: str, draft_id: str):
    """Send a draft."""
    try:
        service = get_gmail_service(account_email)

        sent = service.users().drafts().send(
            userId="me",
            body={"id": draft_id}
        ).execute()

        log_operation(
            service="google-mail",
            operation="create",
            resource_type="message",
            resource_id=sent.get("id"),
            details={"type": "draft_send", "draft_id": draft_id},
        )

        output({
            "sent": True,
            "message_id": sent.get("id"),
            "thread_id": sent.get("threadId"),
        })
    except Exception as e:
        handle_api_error(e)


@drafts.command("delete")
@account_option
@click.argument("draft_id")
@dry_run_option
@confirm_option
@force_option
def drafts_delete(account_email: str, draft_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a draft."""
    try:
        items = [{"id": draft_id, "type": "draft"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="draft",
            tool="ruffly-google-mail",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_gmail_service(account_email)

        service.users().drafts().delete(
            userId="me",
            id=draft_id
        ).execute()

        log_operation(
            service="google-mail",
            operation="delete",
            resource_type="draft",
            resource_id=draft_id,
        )

        output(format_destructive_result("delete", "draft", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Search shortcut
# ----------------------------------------------------------------------------

@cli.command("search")
@account_option
@click.argument("query")
@click.option("--limit", "-n", default=10, help="Maximum number of results")
@click.option("--type", "-t", "search_type", default="messages",
              type=click.Choice(["messages", "threads"]),
              help="Search for messages or threads")
def search(account_email: str, query: str, limit: int, search_type: str):
    """Search emails using Gmail search syntax.

    Examples:
      from:john@example.com
      subject:meeting
      is:unread
      has:attachment
      after:2025/01/01 before:2025/01/31
      label:work
    """
    try:
        service = get_gmail_service(account_email)

        if search_type == "threads":
            results = service.users().threads().list(
                userId="me",
                q=query,
                maxResults=limit
            ).execute()

            threads_data = []
            for thread_info in results.get("threads", []):
                thread = service.users().threads().get(
                    userId="me",
                    id=thread_info["id"],
                    format="minimal"
                ).execute()
                threads_data.append(format_thread(thread))

            output({
                "query": query,
                "type": "threads",
                "results": threads_data,
                "count": len(threads_data),
            })
        else:
            results = service.users().messages().list(
                userId="me",
                q=query,
                maxResults=limit
            ).execute()

            messages_data = []
            for msg_info in results.get("messages", []):
                msg = service.users().messages().get(
                    userId="me",
                    id=msg_info["id"],
                    format="metadata",
                    metadataHeaders=["From", "To", "Cc", "Subject", "Date"]
                ).execute()
                messages_data.append(format_message(msg))

            output({
                "query": query,
                "type": "messages",
                "results": messages_data,
                "count": len(messages_data),
            })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Inbox/Unread shortcuts
# ----------------------------------------------------------------------------

@cli.command("inbox")
@account_option
@click.option("--limit", "-n", default=10, help="Maximum number of messages")
def inbox(account_email: str, limit: int):
    """Show inbox messages."""
    try:
        service = get_gmail_service(account_email)

        results = service.users().messages().list(
            userId="me",
            labelIds=["INBOX"],
            maxResults=limit
        ).execute()

        messages_data = []
        for msg_info in results.get("messages", []):
            msg = service.users().messages().get(
                userId="me",
                id=msg_info["id"],
                format="metadata",
                metadataHeaders=["From", "To", "Subject", "Date"]
            ).execute()
            messages_data.append(format_message(msg))

        output({
            "label": "INBOX",
            "messages": messages_data,
            "count": len(messages_data),
        })
    except Exception as e:
        handle_api_error(e)


@cli.command("unread")
@account_option
@click.option("--limit", "-n", default=10, help="Maximum number of messages")
def unread(account_email: str, limit: int):
    """Show unread messages."""
    try:
        service = get_gmail_service(account_email)

        results = service.users().messages().list(
            userId="me",
            q="is:unread",
            maxResults=limit
        ).execute()

        messages_data = []
        for msg_info in results.get("messages", []):
            msg = service.users().messages().get(
                userId="me",
                id=msg_info["id"],
                format="metadata",
                metadataHeaders=["From", "To", "Subject", "Date"]
            ).execute()
            messages_data.append(format_message(msg))

        output({
            "filter": "unread",
            "messages": messages_data,
            "count": len(messages_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Attachments commands
# ----------------------------------------------------------------------------

@cli.group()
def attachments():
    """Manage email attachments."""
    pass


@attachments.command("list")
@account_option
@click.argument("message_id")
def attachments_list(account_email: str, message_id: str):
    """List attachments in a message."""
    try:
        service = get_gmail_service(account_email)

        message = service.users().messages().get(
            userId="me",
            id=message_id,
            format="full"
        ).execute()

        attachments_data = []
        payload = message.get("payload", {})

        def extract_attachments(parts, prefix=""):
            """Recursively extract attachments from message parts."""
            for part in parts:
                filename = part.get("filename")
                if filename:
                    attachments_data.append({
                        "attachment_id": part.get("body", {}).get("attachmentId"),
                        "filename": filename,
                        "mime_type": part.get("mimeType"),
                        "size": part.get("body", {}).get("size"),
                    })
                if "parts" in part:
                    extract_attachments(part["parts"], prefix + "  ")

        if "parts" in payload:
            extract_attachments(payload["parts"])

        output({
            "message_id": message_id,
            "attachments": attachments_data,
            "count": len(attachments_data),
        })
    except Exception as e:
        handle_api_error(e)


@attachments.command("download")
@account_option
@click.argument("message_id")
@click.argument("attachment_id")
@click.option("--output", "-o", "output_path", help="Output file path")
def attachments_download(account_email: str, message_id: str, attachment_id: str, output_path: Optional[str]):
    """Download an attachment from a message."""
    try:
        service = get_gmail_service(account_email)

        # Get attachment
        attachment = service.users().messages().attachments().get(
            userId="me",
            messageId=message_id,
            id=attachment_id
        ).execute()

        data = attachment.get("data")
        if not data:
            error_exit("No attachment data found")

        # Decode base64
        file_data = base64.urlsafe_b64decode(data)

        # Determine output path
        if not output_path:
            # Try to get filename from message
            message = service.users().messages().get(
                userId="me",
                id=message_id,
                format="full"
            ).execute()

            def find_filename(parts):
                for part in parts:
                    if part.get("body", {}).get("attachmentId") == attachment_id:
                        return part.get("filename", f"attachment_{attachment_id}")
                    if "parts" in part:
                        result = find_filename(part["parts"])
                        if result:
                            return result
                return None

            payload = message.get("payload", {})
            output_path = find_filename(payload.get("parts", [])) or f"attachment_{attachment_id}"

        # Write to file
        with open(output_path, "wb") as f:
            f.write(file_data)

        output({
            "downloaded": True,
            "message_id": message_id,
            "attachment_id": attachment_id,
            "output_path": output_path,
            "size": len(file_data),
        })
    except Exception as e:
        handle_api_error(e)


@attachments.command("download-all")
@account_option
@click.argument("message_id")
@click.option("--output-dir", "-o", default=".", help="Output directory")
def attachments_download_all(account_email: str, message_id: str, output_dir: str):
    """Download all attachments from a message."""
    try:
        service = get_gmail_service(account_email)

        message = service.users().messages().get(
            userId="me",
            id=message_id,
            format="full"
        ).execute()

        # Create output directory
        Path(output_dir).mkdir(parents=True, exist_ok=True)

        downloaded = []
        payload = message.get("payload", {})

        def download_from_parts(parts):
            for part in parts:
                attachment_id = part.get("body", {}).get("attachmentId")
                filename = part.get("filename")
                if attachment_id and filename:
                    attachment = service.users().messages().attachments().get(
                        userId="me",
                        messageId=message_id,
                        id=attachment_id
                    ).execute()

                    file_data = base64.urlsafe_b64decode(attachment.get("data", ""))
                    file_path = os.path.join(output_dir, filename)

                    with open(file_path, "wb") as f:
                        f.write(file_data)

                    downloaded.append({
                        "filename": filename,
                        "path": file_path,
                        "size": len(file_data),
                    })
                if "parts" in part:
                    download_from_parts(part["parts"])

        if "parts" in payload:
            download_from_parts(payload["parts"])

        output({
            "message_id": message_id,
            "downloaded": downloaded,
            "count": len(downloaded),
            "output_dir": output_dir,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Forward command (under messages)
# ----------------------------------------------------------------------------

@messages.command("forward")
@account_option
@click.argument("message_id")
@click.argument("to")
@click.option("--comment", "-c", help="Comment to add before forwarded content")
def messages_forward(account_email: str, message_id: str, to: str, comment: Optional[str]):
    """Forward a message to another recipient."""
    try:
        service = get_gmail_service(account_email)

        # Get original message
        original = service.users().messages().get(
            userId="me",
            id=message_id,
            format="full"
        ).execute()

        payload = original.get("payload", {})
        headers = payload.get("headers", [])

        original_from = get_header(headers, "From")
        original_to = get_header(headers, "To")
        original_subject = get_header(headers, "Subject")
        original_date = get_header(headers, "Date")
        original_body = decode_body(payload)

        # Build forward body
        forward_header = f"\n\n---------- Forwarded message ----------\nFrom: {original_from}\nDate: {original_date}\nSubject: {original_subject}\nTo: {original_to}\n\n"

        body = ""
        if comment:
            body = comment
        body += forward_header + original_body

        # Forward subject
        forward_subject = original_subject
        if not forward_subject.lower().startswith("fwd:"):
            forward_subject = f"Fwd: {original_subject}"

        message = create_message(to, forward_subject, body)

        sent = service.users().messages().send(
            userId="me",
            body=message
        ).execute()

        log_operation(
            service="google-mail",
            operation="create",
            resource_type="message",
            resource_id=sent.get("id"),
            details={"type": "forward", "to": to, "original_message": message_id},
        )

        output({
            "forwarded": True,
            "message_id": sent.get("id"),
            "thread_id": sent.get("threadId"),
            "to": to,
            "subject": forward_subject,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Spam/Inbox management commands
# ----------------------------------------------------------------------------

@messages.command("spam")
@account_option
@click.argument("message_id")
def messages_spam(account_email: str, message_id: str):
    """Mark a message as spam."""
    try:
        service = get_gmail_service(account_email)

        service.users().messages().modify(
            userId="me",
            id=message_id,
            body={"addLabelIds": ["SPAM"], "removeLabelIds": ["INBOX"]}
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="message",
            resource_id=message_id,
            details={"action": "mark_spam"},
        )

        output({
            "marked_spam": True,
            "message_id": message_id,
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("not-spam")
@account_option
@click.argument("message_id")
def messages_not_spam(account_email: str, message_id: str):
    """Remove a message from spam."""
    try:
        service = get_gmail_service(account_email)

        service.users().messages().modify(
            userId="me",
            id=message_id,
            body={"removeLabelIds": ["SPAM"], "addLabelIds": ["INBOX"]}
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="message",
            resource_id=message_id,
            details={"action": "remove_spam"},
        )

        output({
            "removed_from_spam": True,
            "message_id": message_id,
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("move-to-inbox")
@account_option
@click.argument("message_id")
def messages_move_to_inbox(account_email: str, message_id: str):
    """Move a message back to inbox."""
    try:
        service = get_gmail_service(account_email)

        service.users().messages().modify(
            userId="me",
            id=message_id,
            body={"addLabelIds": ["INBOX"]}
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="message",
            resource_id=message_id,
            details={"action": "move_to_inbox"},
        )

        output({
            "moved_to_inbox": True,
            "message_id": message_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Batch operations
# ----------------------------------------------------------------------------

@cli.group()
def batch():
    """Batch operations on multiple messages."""
    pass


@batch.command("trash")
@account_option
@click.option("--query", "-q", required=True, help="Search query to select messages")
@click.option("--limit", "-n", default=50, help="Maximum number of messages to trash")
@dry_run_option
@confirm_option
@force_option
@max_batch_option
def batch_trash(account_email: str, query: str, limit: int, dry_run: bool, confirm: bool, force: bool, max_batch: int):
    """Move multiple messages matching a query to trash."""
    try:
        service = get_gmail_service(account_email)

        # Find messages
        results = service.users().messages().list(
            userId="me",
            q=query,
            maxResults=limit
        ).execute()

        messages = results.get("messages", [])
        if not messages:
            output({"trashed": False, "reason": "No messages matched the query", "count": 0})
            return

        items = [{"id": m["id"], "type": "message"} for m in messages]

        blocked = run_safety_checks(
            operation="trash",
            resource_type="messages",
            tool="ruffly-google-mail",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
            max_batch=max_batch,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        # Batch modify
        service.users().messages().batchModify(
            userId="me",
            body={
                "ids": [m["id"] for m in messages],
                "addLabelIds": ["TRASH"],
                "removeLabelIds": ["INBOX"]
            }
        ).execute()

        log_operation(
            service="google-mail",
            operation="delete",
            resource_type="messages",
            details={"action": "batch_trash", "count": len(messages), "query": query},
        )

        output(format_destructive_result("trash", "messages", items, details={"query": query}))
    except Exception as e:
        handle_api_error(e)


@batch.command("delete")
@account_option
@click.option("--query", "-q", required=True, help="Search query to select messages")
@click.option("--limit", "-n", default=50, help="Maximum number of messages to delete")
@dry_run_option
@confirm_option
@force_option
@max_batch_option
def batch_delete(account_email: str, query: str, limit: int, dry_run: bool, confirm: bool, force: bool, max_batch: int):
    """Permanently delete multiple messages matching a query."""
    try:
        service = get_gmail_service(account_email)

        # Find messages
        results = service.users().messages().list(
            userId="me",
            q=query,
            maxResults=limit
        ).execute()

        messages = results.get("messages", [])
        if not messages:
            output({"deleted": False, "reason": "No messages matched the query", "count": 0})
            return

        items = [{"id": m["id"], "type": "message"} for m in messages]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="messages",
            tool="ruffly-google-mail",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
            max_batch=max_batch,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        # Batch delete
        service.users().messages().batchDelete(
            userId="me",
            body={"ids": [m["id"] for m in messages]}
        ).execute()

        log_operation(
            service="google-mail",
            operation="delete",
            resource_type="messages",
            details={"action": "batch_delete", "count": len(messages), "query": query},
        )

        output(format_destructive_result("delete", "messages", items, details={"query": query}))
    except Exception as e:
        handle_api_error(e)


@batch.command("modify")
@account_option
@click.option("--query", "-q", required=True, help="Search query to select messages")
@click.option("--add-label", "-a", "add_labels", multiple=True, help="Label(s) to add")
@click.option("--remove-label", "-r", "remove_labels", multiple=True, help="Label(s) to remove")
@click.option("--limit", "-n", default=50, help="Maximum number of messages to modify")
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def batch_modify(account_email: str, query: str, add_labels: tuple, remove_labels: tuple, limit: int, force: bool):
    """Modify labels on multiple messages matching a query."""
    try:
        service = get_gmail_service(account_email)

        if not add_labels and not remove_labels:
            error_exit("Must specify at least one label to add or remove")

        # Find messages
        results = service.users().messages().list(
            userId="me",
            q=query,
            maxResults=limit
        ).execute()

        messages = results.get("messages", [])
        if not messages:
            output({"modified": False, "reason": "No messages matched the query", "count": 0})
            return

        if not force:
            click.echo(f"About to modify {len(messages)} message(s) matching: {query}")
            if not click.confirm("Are you sure?"):
                output({"modified": False, "reason": "cancelled", "count": 0})
                return

        body: dict[str, Any] = {"ids": [m["id"] for m in messages]}
        if add_labels:
            body["addLabelIds"] = list(add_labels)
        if remove_labels:
            body["removeLabelIds"] = list(remove_labels)

        service.users().messages().batchModify(
            userId="me",
            body=body
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="messages",
            details={"action": "batch_modify", "count": len(messages), "query": query},
        )

        output({
            "modified": True,
            "count": len(messages),
            "query": query,
            "added_labels": list(add_labels),
            "removed_labels": list(remove_labels),
        })
    except Exception as e:
        handle_api_error(e)


@batch.command("mark-read")
@account_option
@click.option("--query", "-q", required=True, help="Search query to select messages")
@click.option("--limit", "-n", default=50, help="Maximum number of messages")
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def batch_mark_read(account_email: str, query: str, limit: int, force: bool):
    """Mark multiple messages as read."""
    try:
        service = get_gmail_service(account_email)

        results = service.users().messages().list(
            userId="me",
            q=query,
            maxResults=limit
        ).execute()

        messages = results.get("messages", [])
        if not messages:
            output({"marked_read": False, "reason": "No messages matched", "count": 0})
            return

        if not force:
            click.echo(f"About to mark {len(messages)} message(s) as read")
            if not click.confirm("Are you sure?"):
                output({"marked_read": False, "reason": "cancelled", "count": 0})
                return

        service.users().messages().batchModify(
            userId="me",
            body={
                "ids": [m["id"] for m in messages],
                "removeLabelIds": ["UNREAD"]
            }
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="messages",
            details={"action": "batch_mark_read", "count": len(messages), "query": query},
        )

        output({
            "marked_read": True,
            "count": len(messages),
            "query": query,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Draft updates
# ----------------------------------------------------------------------------

@drafts.command("get")
@account_option
@click.argument("draft_id")
def drafts_get(account_email: str, draft_id: str):
    """Get draft details."""
    try:
        service = get_gmail_service(account_email)

        draft = service.users().drafts().get(
            userId="me",
            id=draft_id,
            format="full"
        ).execute()

        output({
            "id": draft.get("id"),
            "message": format_message(draft.get("message", {}), include_body=True),
        })
    except Exception as e:
        handle_api_error(e)


@drafts.command("update")
@account_option
@click.argument("draft_id")
@click.option("--to", "to_addr", help="New recipient")
@click.option("--subject", help="New subject")
@click.option("--body", help="New body")
@click.option("--cc", help="CC recipients")
@click.option("--html", is_flag=True, help="Body is HTML")
def drafts_update(
    account_email: str,
    draft_id: str,
    to_addr: Optional[str],
    subject: Optional[str],
    body: Optional[str],
    cc: Optional[str],
    html: bool,
):
    """Update an existing draft."""
    try:
        service = get_gmail_service(account_email)

        # Get current draft
        current = service.users().drafts().get(
            userId="me",
            id=draft_id,
            format="full"
        ).execute()

        current_msg = current.get("message", {})
        current_payload = current_msg.get("payload", {})
        current_headers = current_payload.get("headers", [])

        # Use existing values if not provided
        final_to = to_addr or get_header(current_headers, "To")
        final_subject = subject or get_header(current_headers, "Subject")
        final_body = body or decode_body(current_payload)
        final_cc = cc or get_header(current_headers, "Cc")

        if not final_to or not final_subject:
            error_exit("Draft must have a recipient and subject")

        message = create_message(
            final_to, final_subject, final_body,
            cc=final_cc if final_cc else None,
            html=html
        )

        updated = service.users().drafts().update(
            userId="me",
            id=draft_id,
            body={"message": message}
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="draft",
            resource_id=draft_id,
            details={"to": final_to, "subject": final_subject},
        )

        output({
            "updated": True,
            "draft_id": updated.get("id"),
            "to": final_to,
            "subject": final_subject,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Label management updates
# ----------------------------------------------------------------------------

@labels.command("update")
@account_option
@click.argument("label_id")
@click.option("--name", help="New label name")
@click.option("--list-visibility", type=click.Choice(["labelShow", "labelHide", "labelShowIfUnread"]),
              help="Visibility in label list")
@click.option("--message-visibility", type=click.Choice(["show", "hide"]),
              help="Visibility in message list")
@click.option("--bg-color", help="Background color (hex, e.g., #ff0000)")
@click.option("--text-color", help="Text color (hex, e.g., #ffffff)")
def labels_update(
    account_email: str,
    label_id: str,
    name: Optional[str],
    list_visibility: Optional[str],
    message_visibility: Optional[str],
    bg_color: Optional[str],
    text_color: Optional[str],
):
    """Update a label's properties."""
    try:
        service = get_gmail_service(account_email)

        body: dict[str, Any] = {}
        if name:
            body["name"] = name
        if list_visibility:
            body["labelListVisibility"] = list_visibility
        if message_visibility:
            body["messageListVisibility"] = message_visibility
        if bg_color or text_color:
            body["color"] = {}
            if bg_color:
                body["color"]["backgroundColor"] = bg_color
            if text_color:
                body["color"]["textColor"] = text_color

        if not body:
            error_exit("Must specify at least one property to update")

        label = service.users().labels().update(
            userId="me",
            id=label_id,
            body=body
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="label",
            resource_id=label_id,
            details={"name": name} if name else {},
        )

        output({
            "updated": True,
            "label": format_label(label),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Settings commands
# ----------------------------------------------------------------------------

@cli.group()
def settings():
    """Manage Gmail settings."""
    pass


@settings.command("vacation")
@account_option
@click.option("--enable/--disable", default=None, help="Enable or disable vacation responder")
@click.option("--subject", help="Vacation response subject")
@click.option("--body", help="Vacation response body")
@click.option("--html", is_flag=True, help="Body is HTML")
@click.option("--start-time", type=int, help="Start time (Unix timestamp)")
@click.option("--end-time", type=int, help="End time (Unix timestamp)")
@click.option("--contacts-only", is_flag=True, help="Only respond to contacts")
@click.option("--domain-only", is_flag=True, help="Only respond to same domain")
def settings_vacation(
    account_email: str,
    enable: Optional[bool],
    subject: Optional[str],
    body: Optional[str],
    html: bool,
    start_time: Optional[int],
    end_time: Optional[int],
    contacts_only: bool,
    domain_only: bool,
):
    """Configure vacation auto-responder."""
    try:
        service = get_gmail_service(account_email)

        if enable is None:
            # Get current status
            vacation = service.users().settings().getVacation(userId="me").execute()
            output({
                "enabled": vacation.get("enableAutoReply"),
                "subject": vacation.get("responseSubject"),
                "body": vacation.get("responseBodyPlainText") or vacation.get("responseBodyHtml"),
                "start_time": vacation.get("startTime"),
                "end_time": vacation.get("endTime"),
                "contacts_only": vacation.get("restrictToContacts"),
                "domain_only": vacation.get("restrictToDomain"),
            })
            return

        settings_body: dict[str, Any] = {
            "enableAutoReply": enable,
        }

        if enable:
            if subject:
                settings_body["responseSubject"] = subject
            if body:
                if html:
                    settings_body["responseBodyHtml"] = body
                else:
                    settings_body["responseBodyPlainText"] = body
            if start_time:
                settings_body["startTime"] = start_time
            if end_time:
                settings_body["endTime"] = end_time
            settings_body["restrictToContacts"] = contacts_only
            settings_body["restrictToDomain"] = domain_only

        result = service.users().settings().updateVacation(
            userId="me",
            body=settings_body
        ).execute()

        log_operation(
            service="google-mail",
            operation="update",
            resource_type="settings",
            details={"setting": "vacation", "enabled": enable},
        )

        output({
            "updated": True,
            "enabled": result.get("enableAutoReply"),
            "subject": result.get("responseSubject"),
        })
    except Exception as e:
        handle_api_error(e)


@settings.command("signature")
@account_option
@click.option("--address", help="Send-as email address (default: primary)")
@click.option("--signature", "sig", help="HTML signature content (empty string to clear)")
def settings_signature(account_email: str, address: Optional[str], sig: Optional[str]):
    """Get or set email signature."""
    try:
        service = get_gmail_service(account_email)

        # List send-as addresses to find the right one
        send_as_list = service.users().settings().sendAs().list(userId="me").execute()
        send_as_addresses = send_as_list.get("sendAs", [])

        if not address:
            # Find primary
            for sa in send_as_addresses:
                if sa.get("isPrimary"):
                    address = sa.get("sendAsEmail")
                    break

        if not address:
            error_exit("Could not find send-as address")

        if sig is None:
            # Get current signature
            send_as = service.users().settings().sendAs().get(
                userId="me",
                sendAsEmail=address
            ).execute()

            output({
                "address": address,
                "signature": send_as.get("signature", ""),
                "display_name": send_as.get("displayName"),
                "is_primary": send_as.get("isPrimary"),
            })
        else:
            # Update signature
            result = service.users().settings().sendAs().update(
                userId="me",
                sendAsEmail=address,
                body={"signature": sig}
            ).execute()

            log_operation(
                service="google-mail",
                operation="update",
                resource_type="settings",
                details={"setting": "signature", "address": address},
            )

            output({
                "updated": True,
                "address": address,
                "signature": result.get("signature", ""),
            })
    except Exception as e:
        handle_api_error(e)


@settings.command("forwarding")
@account_option
@click.option("--list", "list_forwarding", is_flag=True, help="List forwarding addresses")
@click.option("--add", "add_address", help="Add forwarding address")
@click.option("--enable", "enable_address", help="Enable forwarding to address")
@click.option("--disable", is_flag=True, help="Disable auto-forwarding")
@click.option("--disposition", type=click.Choice(["leaveInInbox", "archive", "trash", "markRead"]),
              default="leaveInInbox", help="What to do with forwarded messages")
def settings_forwarding(
    account_email: str,
    list_forwarding: bool,
    add_address: Optional[str],
    enable_address: Optional[str],
    disable: bool,
    disposition: str,
):
    """Manage email forwarding settings."""
    try:
        service = get_gmail_service(account_email)

        if list_forwarding:
            addresses = service.users().settings().forwardingAddresses().list(userId="me").execute()
            output({
                "forwarding_addresses": [
                    {
                        "address": a.get("forwardingEmail"),
                        "verification_status": a.get("verificationStatus"),
                    }
                    for a in addresses.get("forwardingAddresses", [])
                ],
            })
            return

        if add_address:
            result = service.users().settings().forwardingAddresses().create(
                userId="me",
                body={"forwardingEmail": add_address}
            ).execute()

            log_operation(
                service="google-mail",
                operation="create",
                resource_type="forwarding",
                details={"address": add_address},
            )

            output({
                "added": True,
                "address": result.get("forwardingEmail"),
                "verification_status": result.get("verificationStatus"),
            })
            return

        if enable_address:
            result = service.users().settings().updateAutoForwarding(
                userId="me",
                body={
                    "enabled": True,
                    "emailAddress": enable_address,
                    "disposition": disposition,
                }
            ).execute()

            log_operation(
                service="google-mail",
                operation="update",
                resource_type="forwarding",
                details={"action": "enable", "address": enable_address},
            )

            output({
                "enabled": True,
                "address": result.get("emailAddress"),
                "disposition": result.get("disposition"),
            })
            return

        if disable:
            result = service.users().settings().updateAutoForwarding(
                userId="me",
                body={"enabled": False}
            ).execute()

            log_operation(
                service="google-mail",
                operation="update",
                resource_type="forwarding",
                details={"action": "disable"},
            )

            output({
                "disabled": True,
            })
            return

        # Get current auto-forwarding settings
        auto_fwd = service.users().settings().getAutoForwarding(userId="me").execute()
        output({
            "enabled": auto_fwd.get("enabled"),
            "address": auto_fwd.get("emailAddress"),
            "disposition": auto_fwd.get("disposition"),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Profile command
# ----------------------------------------------------------------------------

@cli.command("profile")
@account_option
def profile(account_email: str):
    """Get current user profile information."""
    try:
        service = get_gmail_service(account_email)

        prof = service.users().getProfile(userId="me").execute()

        # Get send-as addresses for display name
        send_as_list = service.users().settings().sendAs().list(userId="me").execute()
        primary_send_as = None
        for sa in send_as_list.get("sendAs", []):
            if sa.get("isPrimary"):
                primary_send_as = sa
                break

        output({
            "email": prof.get("emailAddress"),
            "messages_total": prof.get("messagesTotal"),
            "threads_total": prof.get("threadsTotal"),
            "history_id": prof.get("historyId"),
            "display_name": primary_send_as.get("displayName") if primary_send_as else None,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# History/Changes tracking
# ----------------------------------------------------------------------------

@cli.group()
def history():
    """Track mailbox changes and history."""
    pass


@history.command("list")
@account_option
@click.argument("start_history_id", type=int)
@click.option("--label", "-l", "label_id", help="Filter by label ID")
@click.option("--limit", "-n", default=100, help="Maximum number of history records")
@click.option("--history-types", "-t", multiple=True,
              type=click.Choice(["messageAdded", "messageDeleted", "labelAdded", "labelRemoved"]),
              help="Filter by history type")
def history_list(
    account_email: str,
    start_history_id: int,
    label_id: Optional[str],
    limit: int,
    history_types: tuple,
):
    """List history of changes since a history ID.

    Use the history_id from profile or a previous history call.
    """
    try:
        service = get_gmail_service(account_email)

        params: dict[str, Any] = {
            "userId": "me",
            "startHistoryId": start_history_id,
            "maxResults": limit,
        }

        if label_id:
            params["labelId"] = label_id

        if history_types:
            params["historyTypes"] = list(history_types)

        results = service.users().history().list(**params).execute()

        history_data = []
        for h in results.get("history", []):
            record = {
                "id": h.get("id"),
            }
            if "messagesAdded" in h:
                record["messages_added"] = [
                    {"id": m.get("message", {}).get("id")}
                    for m in h["messagesAdded"]
                ]
            if "messagesDeleted" in h:
                record["messages_deleted"] = [
                    {"id": m.get("message", {}).get("id")}
                    for m in h["messagesDeleted"]
                ]
            if "labelsAdded" in h:
                record["labels_added"] = [
                    {"message_id": l.get("message", {}).get("id"), "labels": l.get("labelIds")}
                    for l in h["labelsAdded"]
                ]
            if "labelsRemoved" in h:
                record["labels_removed"] = [
                    {"message_id": l.get("message", {}).get("id"), "labels": l.get("labelIds")}
                    for l in h["labelsRemoved"]
                ]
            history_data.append(record)

        output({
            "history": history_data,
            "count": len(history_data),
            "history_id": results.get("historyId"),
            "next_page_token": results.get("nextPageToken"),
        })
    except Exception as e:
        handle_api_error(e)


@history.command("start-id")
@account_option
def history_start_id(account_email: str):
    """Get current history ID (for tracking future changes)."""
    try:
        service = get_gmail_service(account_email)

        prof = service.users().getProfile(userId="me").execute()

        output({
            "history_id": prof.get("historyId"),
            "email": prof.get("emailAddress"),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Filters commands
# ----------------------------------------------------------------------------

@cli.group()
def filters():
    """Manage Gmail filters (auto-processing rules)."""
    pass


@filters.command("list")
@account_option
def filters_list(account_email: str):
    """List all filters."""
    try:
        service = get_gmail_service(account_email)

        results = service.users().settings().filters().list(userId="me").execute()

        filters_data = []
        for f in results.get("filter", []):
            criteria = f.get("criteria", {})
            action = f.get("action", {})

            filters_data.append({
                "id": f.get("id"),
                "criteria": {
                    "from": criteria.get("from"),
                    "to": criteria.get("to"),
                    "subject": criteria.get("subject"),
                    "query": criteria.get("query"),
                    "has_attachment": criteria.get("hasAttachment"),
                    "exclude_chats": criteria.get("excludeChats"),
                    "size": criteria.get("size"),
                    "size_comparison": criteria.get("sizeComparison"),
                },
                "action": {
                    "add_label_ids": action.get("addLabelIds"),
                    "remove_label_ids": action.get("removeLabelIds"),
                    "forward": action.get("forward"),
                },
            })

        output({
            "filters": filters_data,
            "count": len(filters_data),
        })
    except Exception as e:
        handle_api_error(e)


@filters.command("get")
@account_option
@click.argument("filter_id")
def filters_get(account_email: str, filter_id: str):
    """Get filter details."""
    try:
        service = get_gmail_service(account_email)

        f = service.users().settings().filters().get(
            userId="me",
            id=filter_id
        ).execute()

        criteria = f.get("criteria", {})
        action = f.get("action", {})

        output({
            "id": f.get("id"),
            "criteria": {
                "from": criteria.get("from"),
                "to": criteria.get("to"),
                "subject": criteria.get("subject"),
                "query": criteria.get("query"),
                "has_attachment": criteria.get("hasAttachment"),
            },
            "action": {
                "add_label_ids": action.get("addLabelIds"),
                "remove_label_ids": action.get("removeLabelIds"),
                "forward": action.get("forward"),
            },
        })
    except Exception as e:
        handle_api_error(e)


@filters.command("create")
@account_option
@click.option("--from", "from_addr", help="Filter messages from this address")
@click.option("--to", "to_addr", help="Filter messages to this address")
@click.option("--subject", help="Filter by subject containing")
@click.option("--query", "-q", help="Gmail search query")
@click.option("--has-attachment", is_flag=True, help="Filter messages with attachments")
@click.option("--add-label", "-a", "add_labels", multiple=True, help="Label(s) to add")
@click.option("--remove-label", "-r", "remove_labels", multiple=True, help="Label(s) to remove")
@click.option("--archive", is_flag=True, help="Skip inbox (archive)")
@click.option("--mark-read", is_flag=True, help="Mark as read")
@click.option("--star", is_flag=True, help="Star the message")
@click.option("--trash", is_flag=True, help="Delete (move to trash)")
@click.option("--forward", "forward_to", help="Forward to email address")
def filters_create(
    account_email: str,
    from_addr: Optional[str],
    to_addr: Optional[str],
    subject: Optional[str],
    query: Optional[str],
    has_attachment: bool,
    add_labels: tuple,
    remove_labels: tuple,
    archive: bool,
    mark_read: bool,
    star: bool,
    trash: bool,
    forward_to: Optional[str],
):
    """Create a new filter.

    Must specify at least one criteria (--from, --to, --subject, --query).
    Must specify at least one action (--add-label, --remove-label, --archive, etc.).
    """
    try:
        service = get_gmail_service(account_email)

        # Build criteria
        criteria: dict[str, Any] = {}
        if from_addr:
            criteria["from"] = from_addr
        if to_addr:
            criteria["to"] = to_addr
        if subject:
            criteria["subject"] = subject
        if query:
            criteria["query"] = query
        if has_attachment:
            criteria["hasAttachment"] = True

        if not criteria:
            error_exit("Must specify at least one criteria (--from, --to, --subject, --query)")

        # Build action
        action: dict[str, Any] = {}
        add_label_ids = list(add_labels) if add_labels else []
        remove_label_ids = list(remove_labels) if remove_labels else []

        if archive:
            remove_label_ids.append("INBOX")
        if mark_read:
            remove_label_ids.append("UNREAD")
        if star:
            add_label_ids.append("STARRED")
        if trash:
            add_label_ids.append("TRASH")

        if add_label_ids:
            action["addLabelIds"] = add_label_ids
        if remove_label_ids:
            action["removeLabelIds"] = remove_label_ids
        if forward_to:
            action["forward"] = forward_to

        if not action:
            error_exit("Must specify at least one action")

        result = service.users().settings().filters().create(
            userId="me",
            body={"criteria": criteria, "action": action}
        ).execute()

        log_operation(
            service="google-mail",
            operation="create",
            resource_type="filter",
            resource_id=result.get("id"),
            details={"criteria": criteria},
        )

        output({
            "created": True,
            "filter_id": result.get("id"),
            "criteria": criteria,
            "action": action,
        })
    except Exception as e:
        handle_api_error(e)


@filters.command("delete")
@account_option
@click.argument("filter_id")
@dry_run_option
@confirm_option
@force_option
def filters_delete(account_email: str, filter_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a filter."""
    try:
        items = [{"id": filter_id, "type": "filter"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="filter",
            tool="ruffly-google-mail",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        service = get_gmail_service(account_email)

        service.users().settings().filters().delete(
            userId="me",
            id=filter_id
        ).execute()

        log_operation(
            service="google-mail",
            operation="delete",
            resource_type="filter",
            resource_id=filter_id,
        )

        output(format_destructive_result("delete", "filter", items))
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
        service = get_gmail_service(account_email)

        profile = service.users().getProfile(userId="me").execute()

        output({
            "status": "connected",
            "email": profile.get("emailAddress"),
            "messages_total": profile.get("messagesTotal"),
            "threads_total": profile.get("threadsTotal"),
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
        service="google-mail",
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
    removed = clear_audit_log("google-mail", days_to_keep=days)
    output({"removed_files": removed, "days_kept": days})


if __name__ == "__main__":
    cli()
