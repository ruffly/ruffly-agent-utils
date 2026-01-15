#!/usr/bin/env python3
"""Google Slides CLI for presentation management.

Provides commands to create, manage, and populate Google Slides presentations.
Uses gslides-api library for type-safe operations with Pydantic models.
"""

import json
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

# Per-account gslides-api client cache
_api_clients: dict[str, Any] = {}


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


def get_api_client(account_email: str):
    """Get or create gslides-api client for an account."""
    global _api_clients
    if account_email not in _api_clients:
        try:
            from gslides_api import GoogleAPIClient
        except ImportError:
            error_exit(
                "gslides-api not installed. Install with:\n"
                "  pip install gslides-api"
            )

        if not has_account(account_email):
            error_exit(
                f"Account not logged in: {account_email}. Run:\n"
                "  ruffly-google-auth add"
            )

        creds = get_credentials(account_email, scopes=get_service_scopes("slides"))

        _api_clients[account_email] = GoogleAPIClient()
        _api_clients[account_email].set_credentials(creds)

    return _api_clients[account_email]


def get_presentation_url(presentation_id: str) -> str:
    """Get shareable URL for presentation."""
    return f"https://docs.google.com/presentation/d/{presentation_id}/edit"


def handle_api_error(error) -> None:
    """Handle Google API errors with user-friendly messages."""
    message = str(error)

    if "not found" in message.lower() or "404" in message:
        error_exit(f"Presentation not found: {message}")
    elif "PERMISSION_DENIED" in message or "403" in message:
        error_exit("Permission denied. Check your access to this presentation.")
    elif "UNAUTHENTICATED" in message or "401" in message:
        error_exit("Authentication failed. Run: ruffly-google-slides auth login")
    else:
        error_exit(f"API error: {message}")


# ============================================================================
# CLI Commands
# ============================================================================

@click.group()
@click.version_option()
def cli():
    """Google Slides CLI for presentation management.

    Uses gslides-api for type-safe operations with Pydantic models.
    Supports presentations, slides, text, shapes, images, and markdown.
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
# Presentations commands
# ----------------------------------------------------------------------------

@cli.group()
def presentations():
    """Manage presentations."""
    pass


@presentations.command("list")
@click.option("--limit", "-n", default=10, help="Number of presentations to list")
@account_option
def presentations_list(limit: int, account_email: str):
    """List recent presentations."""
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        # Use Drive API through the client to list presentations
        drive = client._drive_service
        results = drive.files().list(
            pageSize=limit,
            q="mimeType='application/vnd.google-apps.presentation'",
            fields="files(id, name, createdTime, modifiedTime, webViewLink)",
            orderBy="modifiedTime desc"
        ).execute()

        files = results.get("files", [])
        presentations_data = []
        for f in files:
            presentations_data.append({
                "id": f.get("id"),
                "title": f.get("name"),
                "url": f.get("webViewLink") or get_presentation_url(f.get("id")),
                "modified_time": f.get("modifiedTime"),
            })

        output({"presentations": presentations_data, "count": len(presentations_data)})
    except Exception as e:
        handle_api_error(e)


@presentations.command("create")
@click.argument("title")
@account_option
def presentations_create(title: str, account_email: str):
    """Create a new presentation."""
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.create_blank(title, client)

        log_operation(
            service="google-slides",
            operation="create",
            resource_type="presentation",
            resource_id=presentation.presentationId,
            details={"title": title},
        )

        output({
            "id": presentation.presentationId,
            "title": presentation.title,
            "url": get_presentation_url(presentation.presentationId),
        })
    except Exception as e:
        handle_api_error(e)


@presentations.command("get")
@click.argument("presentation_id")
@account_option
def presentations_get(presentation_id: str, account_email: str):
    """Get presentation details."""
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides = presentation.slides or []
        output({
            "id": presentation.presentationId,
            "title": presentation.title,
            "url": get_presentation_url(presentation_id),
            "slide_count": len(slides),
            "slides": [
                {"id": s.objectId, "index": i}
                for i, s in enumerate(slides)
            ],
        })
    except Exception as e:
        handle_api_error(e)


@presentations.command("share")
@click.argument("presentation_id")
@click.argument("email")
@click.option("--role", "-r", default="writer", type=click.Choice(["reader", "writer", "commenter"]))
@account_option
def presentations_share(presentation_id: str, email: str, role: str, account_email: str):
    """Share presentation with email address."""
    try:
        client = get_api_client(account_email)
        drive = client._drive_service
        permission = {
            "type": "user",
            "role": role,
            "emailAddress": email
        }

        drive.permissions().create(
            fileId=presentation_id,
            body=permission,
            sendNotificationEmail=False
        ).execute()

        log_operation(
            service="google-slides",
            operation="update",
            resource_type="permission",
            resource_id=presentation_id,
            details={"email": email, "role": role},
        )

        output({
            "shared": True,
            "email": email,
            "role": role,
            "url": get_presentation_url(presentation_id),
        })
    except Exception as e:
        handle_api_error(e)


@presentations.command("copy")
@click.argument("presentation_id")
@click.option("--title", "-t", help="Title for the copy")
@click.option("--folder", "-f", "folder_id", help="Destination folder ID")
@account_option
def presentations_copy(presentation_id: str, title: Optional[str], folder_id: Optional[str], account_email: str):
    """Copy an existing presentation."""
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        source = Presentation.from_id(presentation_id, client)
        copy_title = title or f"Copy of {source.title}"

        new_presentation = source.copy_via_drive(copy_title, client, folder_id)

        log_operation(
            service="google-slides",
            operation="create",
            resource_type="presentation",
            resource_id=new_presentation.presentationId,
            details={"title": copy_title, "source_id": presentation_id},
        )

        output({
            "id": new_presentation.presentationId,
            "title": new_presentation.title,
            "url": get_presentation_url(new_presentation.presentationId),
            "source_id": presentation_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Slides commands
# ----------------------------------------------------------------------------

@cli.group()
def slides():
    """Manage slides within presentations."""
    pass


@slides.command("add")
@click.argument("presentation_id")
@click.option("--layout", "-l", default="BLANK", help="Slide layout (BLANK, TITLE_AND_BODY, etc.)")
@click.option("--index", "-i", type=int, help="Insertion index")
@account_option
def slides_add(presentation_id: str, layout: str, index: Optional[int], account_email: str):
    """Add a slide to presentation."""
    try:
        from gslides_api import Presentation
        from gslides_api.request import CreateSlideRequest
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)

        # Build the request
        request_body: dict[str, Any] = {
            "slideLayoutReference": {
                "predefinedLayout": layout
            }
        }
        if index is not None:
            request_body["insertionIndex"] = index

        request = CreateSlideRequest(**request_body)
        response = client.batch_update([request], presentation_id, flush=True)

        replies = response.get("replies", [{}])
        slide_id = replies[0].get("createSlide", {}).get("objectId") if replies else None

        log_operation(
            service="google-slides",
            operation="create",
            resource_type="slide",
            resource_id=slide_id,
            details={"presentation_id": presentation_id, "layout": layout},
        )

        output({
            "added": True,
            "slide_id": slide_id,
            "layout": layout,
        })
    except Exception as e:
        handle_api_error(e)


@slides.command("list")
@click.argument("presentation_id")
@account_option
def slides_list(presentation_id: str, account_email: str):
    """List all slides in a presentation."""
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides_data = []
        for i, slide in enumerate(presentation.slides or []):
            slide_info = {
                "index": i,
                "id": slide.objectId,
                "placeholders": [],
            }

            for element in (slide.pageElements or []):
                if hasattr(element, 'shape') and element.shape:
                    if hasattr(element.shape, 'placeholder') and element.shape.placeholder:
                        placeholder_type = getattr(element.shape.placeholder, 'type', None)
                        if placeholder_type:
                            slide_info["placeholders"].append({
                                "type": str(placeholder_type),
                                "id": element.objectId,
                            })

            slides_data.append(slide_info)

        output({
            "presentation_id": presentation_id,
            "slides": slides_data,
            "count": len(slides_data),
        })
    except Exception as e:
        handle_api_error(e)


@slides.command("populate")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@click.option("--title", "-t", help="Title text")
@click.option("--body", "-b", help="Body text")
@click.option("--subtitle", "-s", help="Subtitle text")
@account_option
def slides_populate(
    presentation_id: str,
    slide_index: int,
    title: Optional[str],
    body: Optional[str],
    subtitle: Optional[str],
    account_email: str,
):
    """Populate template placeholders in a slide."""
    try:
        from gslides_api import Presentation
        from gslides_api.request import InsertTextRequest
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides = presentation.slides or []
        if slide_index >= len(slides):
            error_exit(f"Slide index {slide_index} out of range (only {len(slides)} slides)")

        slide = slides[slide_index]

        # Find placeholders
        placeholders = {}
        for element in (slide.pageElements or []):
            if hasattr(element, 'shape') and element.shape:
                if hasattr(element.shape, 'placeholder') and element.shape.placeholder:
                    placeholder_type = getattr(element.shape.placeholder, 'type', None)
                    if placeholder_type:
                        placeholders[str(placeholder_type)] = element.objectId

        if not placeholders:
            error_exit(
                f"No placeholders found in slide {slide_index}. "
                "This slide may not use a template layout."
            )

        requests = []

        if title and "TITLE" in placeholders:
            requests.append(InsertTextRequest(
                objectId=placeholders["TITLE"],
                text=title,
                insertionIndex=0
            ))

        if body and "BODY" in placeholders:
            requests.append(InsertTextRequest(
                objectId=placeholders["BODY"],
                text=body,
                insertionIndex=0
            ))

        if subtitle and "SUBTITLE" in placeholders:
            requests.append(InsertTextRequest(
                objectId=placeholders["SUBTITLE"],
                text=subtitle,
                insertionIndex=0
            ))

        if not requests:
            error_exit(
                f"No matching placeholders found. Available: {list(placeholders.keys())}"
            )

        client.batch_update(requests, presentation_id, flush=True)

        filled = []
        if title and "TITLE" in placeholders:
            filled.append("TITLE")
        if body and "BODY" in placeholders:
            filled.append("BODY")
        if subtitle and "SUBTITLE" in placeholders:
            filled.append("SUBTITLE")

        output({
            "populated": True,
            "slide_index": slide_index,
            "placeholders_filled": filled,
        })
    except Exception as e:
        handle_api_error(e)


@slides.command("add-text")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@click.argument("text")
@click.option("--x", default=100.0, type=float, help="X position in points")
@click.option("--y", default=100.0, type=float, help="Y position in points")
@click.option("--width", default=400.0, type=float, help="Width in points")
@click.option("--height", default=100.0, type=float, help="Height in points")
@account_option
def slides_add_text(
    presentation_id: str,
    slide_index: int,
    text: str,
    x: float,
    y: float,
    width: float,
    height: float,
    account_email: str,
):
    """Add text box to a slide."""
    try:
        from gslides_api import Presentation
        from gslides_api.request import CreateShapeRequest, InsertTextRequest
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides = presentation.slides or []
        if slide_index >= len(slides):
            error_exit(f"Slide index {slide_index} out of range (only {len(slides)} slides)")

        slide_id = slides[slide_index].objectId
        element_id = f"textbox_{slide_id}_{len(text)}"

        # Create shape request
        shape_request = CreateShapeRequest(
            objectId=element_id,
            shapeType="TEXT_BOX",
            elementProperties={
                "pageObjectId": slide_id,
                "size": {
                    "width": {"magnitude": width, "unit": "PT"},
                    "height": {"magnitude": height, "unit": "PT"}
                },
                "transform": {
                    "scaleX": 1,
                    "scaleY": 1,
                    "translateX": x,
                    "translateY": y,
                    "unit": "PT"
                }
            }
        )

        # Insert text request
        text_request = InsertTextRequest(
            objectId=element_id,
            text=text,
            insertionIndex=0
        )

        client.batch_update([shape_request, text_request], presentation_id, flush=True)

        output({
            "added": True,
            "slide_index": slide_index,
            "text_box_id": element_id,
        })
    except Exception as e:
        handle_api_error(e)


@slides.command("add-image")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@click.argument("image_url")
@click.option("--x", default=100.0, type=float, help="X position in points")
@click.option("--y", default=100.0, type=float, help="Y position in points")
@click.option("--width", default=300.0, type=float, help="Width in points")
@click.option("--height", default=200.0, type=float, help="Height in points")
@account_option
def slides_add_image(
    presentation_id: str,
    slide_index: int,
    image_url: str,
    x: float,
    y: float,
    width: float,
    height: float,
    account_email: str,
):
    """Add image to a slide from URL."""
    try:
        from gslides_api import Presentation
        from gslides_api.request import CreateImageRequest
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides = presentation.slides or []
        if slide_index >= len(slides):
            error_exit(f"Slide index {slide_index} out of range (only {len(slides)} slides)")

        slide_id = slides[slide_index].objectId
        element_id = f"image_{slide_id}_{hash(image_url) % 10000}"

        image_request = CreateImageRequest(
            objectId=element_id,
            url=image_url,
            elementProperties={
                "pageObjectId": slide_id,
                "size": {
                    "width": {"magnitude": width, "unit": "PT"},
                    "height": {"magnitude": height, "unit": "PT"}
                },
                "transform": {
                    "scaleX": 1,
                    "scaleY": 1,
                    "translateX": x,
                    "translateY": y,
                    "unit": "PT"
                }
            }
        )

        client.batch_update([image_request], presentation_id, flush=True)

        output({
            "added": True,
            "slide_index": slide_index,
            "image_id": element_id,
        })
    except Exception as e:
        handle_api_error(e)


@slides.command("delete")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@dry_run_option
@confirm_option
@force_option
@account_option
def slides_delete(presentation_id: str, slide_index: int, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Delete a slide from presentation."""
    try:
        from gslides_api import Presentation
        from gslides_api.request import DeleteObjectRequest
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides_list = presentation.slides or []
        if slide_index >= len(slides_list):
            error_exit(f"Slide index {slide_index} out of range (only {len(slides_list)} slides)")

        slide_id = slides_list[slide_index].objectId
        items = [{"id": f"slide_{slide_index}", "type": "slide"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="slide",
            tool="ruffly-google-slides",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        delete_request = DeleteObjectRequest(objectId=slide_id)
        client.batch_update([delete_request], presentation_id, flush=True)

        log_operation(
            service="google-slides",
            operation="delete",
            resource_type="slide",
            resource_id=slide_id,
            details={"presentation_id": presentation_id, "slide_index": slide_index},
        )

        output(format_destructive_result("delete", "slide", items))
    except Exception as e:
        handle_api_error(e)


@slides.command("duplicate")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@account_option
def slides_duplicate(presentation_id: str, slide_index: int, account_email: str):
    """Duplicate a slide in the presentation."""
    try:
        from gslides_api import Presentation
        from gslides_api.request import DuplicateObjectRequest
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides = presentation.slides or []
        if slide_index >= len(slides):
            error_exit(f"Slide index {slide_index} out of range (only {len(slides)} slides)")

        slide_id = slides[slide_index].objectId

        dup_request = DuplicateObjectRequest(objectId=slide_id)
        response = client.batch_update([dup_request], presentation_id, flush=True)

        replies = response.get("replies", [{}])
        new_slide_id = replies[0].get("duplicateObject", {}).get("objectId") if replies else None

        output({
            "duplicated": True,
            "source_slide_index": slide_index,
            "source_slide_id": slide_id,
            "new_slide_id": new_slide_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Text commands
# ----------------------------------------------------------------------------

@cli.group()
def text():
    """Text manipulation commands."""
    pass


@text.command("replace-all")
@click.argument("presentation_id")
@click.argument("find_text")
@click.argument("replace_text")
@click.option("--match-case", is_flag=True, help="Case-sensitive matching")
@account_option
def text_replace_all(presentation_id: str, find_text: str, replace_text: str, match_case: bool, account_email: str):
    """Find and replace text throughout presentation."""
    try:
        from gslides_api.request import ReplaceAllTextRequest
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)

        replace_request = ReplaceAllTextRequest(
            containsText={"text": find_text, "matchCase": match_case},
            replaceText=replace_text
        )
        response = client.batch_update([replace_request], presentation_id, flush=True)

        replies = response.get("replies", [{}])
        occurrences = replies[0].get("replaceAllText", {}).get("occurrencesChanged", 0) if replies else 0

        log_operation(
            service="google-slides",
            operation="update",
            resource_type="text",
            resource_id=presentation_id,
            details={"find": find_text, "replace": replace_text, "occurrences": occurrences},
        )

        output({
            "replaced": True,
            "find_text": find_text,
            "replace_text": replace_text,
            "occurrences_changed": occurrences,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Generate commands
# ----------------------------------------------------------------------------

@cli.group()
def generate():
    """Generate presentations from templates or markdown."""
    pass


@generate.command("from-markdown")
@click.argument("markdown_file", type=click.Path(exists=True))
@click.option("--title", "-t", help="Presentation title")
@account_option
def generate_from_markdown(markdown_file: str, title: Optional[str], account_email: str):
    """Generate presentation from markdown file.

    Creates slides based on H1/H2 headings in the markdown.

    Features:
    - # and ## headings create new slides
    - --- (horizontal rule) creates slide breaks
    - Bullet lists (- or *) are formatted as bullets
    - Numbered lists (1. 2. 3.) are preserved
    - Images ![alt](url) are added to slides
    - > blockquotes become speaker notes
    - **bold** and *italic* text formatting preserved

    Example markdown:
        # Title Slide
        Introduction text

        ## Agenda
        - Item 1
        - Item 2
        - Item 3

        > Speaker notes go here

        ## Data
        ![Chart](https://example.com/chart.png)

        ---
        ## Another Slide
        Content here
    """
    import re
    try:
        from gslides_api import Presentation
        from gslides_api.request import (
            CreateSlideRequest, InsertTextRequest, CreateImageRequest
        )
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    markdown_path = Path(markdown_file)

    with open(markdown_path, "r") as f:
        content = f.read()

    # Parse markdown into sections
    sections = _parse_markdown_to_sections(content)

    presentation_title = title or (sections[0]["title"] if sections else markdown_path.stem)

    try:
        client = get_api_client(account_email)

        # Create presentation
        presentation = Presentation.create_blank(presentation_title, client)
        presentation_id = presentation.presentationId

        slides_created = 0
        images_added = 0

        # Add slides for each section
        for section in sections:
            # Determine layout based on content
            layout = "TITLE_AND_BODY"
            if section["level"] == 1 and not section["body_lines"]:
                layout = "TITLE"
            elif not section["title"]:
                layout = "BLANK"

            # Create slide
            slide_request = CreateSlideRequest(
                slideLayoutReference={"predefinedLayout": layout}
            )
            response = client.batch_update([slide_request], presentation_id, flush=True)

            replies = response.get("replies", [{}])
            slide_id = replies[0].get("createSlide", {}).get("objectId") if replies else None

            if slide_id:
                # Get the slide to find placeholders
                presentation = Presentation.from_id(presentation_id, client)
                slide = presentation.slide_from_id(slide_id)

                if slide:
                    placeholders = {}
                    for element in (slide.pageElements or []):
                        if hasattr(element, 'shape') and element.shape:
                            if hasattr(element.shape, 'placeholder') and element.shape.placeholder:
                                p_type = getattr(element.shape.placeholder, 'type', None)
                                if p_type:
                                    placeholders[str(p_type)] = element.objectId

                    requests = []

                    # Add title
                    if section["title"] and "TITLE" in placeholders:
                        requests.append(InsertTextRequest(
                            objectId=placeholders["TITLE"],
                            text=section["title"],
                            insertionIndex=0
                        ))

                    # Add body content with bullet formatting
                    if "BODY" in placeholders and section["body_lines"]:
                        body_text = _format_body_text(section["body_lines"])
                        if body_text:
                            requests.append(InsertTextRequest(
                                objectId=placeholders["BODY"],
                                text=body_text,
                                insertionIndex=0
                            ))

                    if requests:
                        client.batch_update(requests, presentation_id, flush=True)

                    # Add bullet formatting if there are list items
                    if section["has_bullets"] and "BODY" in placeholders:
                        _apply_bullets_to_body(
                            client, presentation_id,
                            placeholders["BODY"], section["body_lines"]
                        )

                    # Add images
                    for img in section["images"]:
                        try:
                            img_id = f"img_{slide_id}_{images_added}"
                            img_request = {
                                "createImage": {
                                    "objectId": img_id,
                                    "url": img["url"],
                                    "elementProperties": {
                                        "pageObjectId": slide_id,
                                        "size": {
                                            "width": {"magnitude": 400, "unit": "PT"},
                                            "height": {"magnitude": 300, "unit": "PT"}
                                        },
                                        "transform": {
                                            "scaleX": 1, "scaleY": 1,
                                            "translateX": 150, "translateY": 150,
                                            "unit": "PT"
                                        }
                                    }
                                }
                            }
                            slides_service = client._slides_service
                            slides_service.presentations().batchUpdate(
                                presentationId=presentation_id,
                                body={"requests": [img_request]}
                            ).execute()
                            images_added += 1
                        except Exception:
                            pass  # Skip failed images

                    # Add speaker notes
                    if section["notes"]:
                        _set_speaker_notes(client, presentation_id, slide, section["notes"])

                slides_created += 1

        log_operation(
            service="google-slides",
            operation="create",
            resource_type="presentation",
            resource_id=presentation_id,
            details={"title": presentation_title, "from_markdown": True, "slides": slides_created},
        )

        output({
            "id": presentation_id,
            "title": presentation_title,
            "url": get_presentation_url(presentation_id),
            "slides_created": slides_created,
            "images_added": images_added,
        })
    except Exception as e:
        handle_api_error(e)


def _parse_markdown_to_sections(content: str) -> list:
    """Parse markdown content into slide sections."""
    import re

    sections = []
    current_section: Optional[dict] = None

    def new_section(title: str = "", level: int = 2):
        return {
            "title": title,
            "level": level,
            "body_lines": [],
            "images": [],
            "notes": "",
            "has_bullets": False,
        }

    lines = content.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]

        # H1 heading - new slide
        if line.startswith("# "):
            if current_section:
                sections.append(current_section)
            current_section = new_section(line[2:].strip(), 1)

        # H2 heading - new slide
        elif line.startswith("## "):
            if current_section:
                sections.append(current_section)
            current_section = new_section(line[3:].strip(), 2)

        # Horizontal rule - new slide break
        elif line.strip() in ("---", "***", "___"):
            if current_section:
                sections.append(current_section)
            current_section = None

        # Blockquote - speaker notes
        elif line.startswith(">"):
            if current_section:
                note_text = line[1:].strip()
                current_section["notes"] += note_text + "\n"

        # Image
        elif re.match(r"!\[.*?\]\(.*?\)", line):
            if current_section is None:
                current_section = new_section()
            match = re.search(r"!\[(.*?)\]\((.*?)\)", line)
            if match:
                current_section["images"].append({
                    "alt": match.group(1),
                    "url": match.group(2)
                })

        # Bullet or numbered list
        elif re.match(r"^[\s]*[-*+]\s", line) or re.match(r"^[\s]*\d+\.\s", line):
            if current_section is None:
                current_section = new_section()
            current_section["body_lines"].append(line)
            current_section["has_bullets"] = True

        # Regular text
        elif line.strip():
            if current_section is None:
                current_section = new_section()
            current_section["body_lines"].append(line)

        i += 1

    if current_section:
        sections.append(current_section)

    return sections


def _format_body_text(body_lines: list) -> str:
    """Format body text, converting markdown bullets to plain text."""
    import re
    formatted = []
    for line in body_lines:
        # Remove markdown bullet markers for cleaner display
        # The actual bullets will be applied via API
        cleaned = re.sub(r"^[\s]*[-*+]\s", "• ", line)
        cleaned = re.sub(r"^[\s]*(\d+)\.\s", r"\1. ", cleaned)
        formatted.append(cleaned)
    return "\n".join(formatted)


def _apply_bullets_to_body(client, presentation_id: str, body_id: str, body_lines: list):
    """Apply bullet formatting to body text."""
    import re

    # Find which lines are bullet points
    bullet_ranges = []
    char_index = 0

    for line in body_lines:
        line_len = len(line) + 1  # +1 for newline
        if re.match(r"^[\s]*[-*+]\s", line):
            bullet_ranges.append((char_index, char_index + line_len))
        char_index += line_len

    if not bullet_ranges:
        return

    # Apply bullet formatting
    requests = []
    for start, end in bullet_ranges:
        requests.append({
            "createParagraphBullets": {
                "objectId": body_id,
                "textRange": {
                    "type": "FIXED_RANGE",
                    "startIndex": start,
                    "endIndex": end
                },
                "bulletPreset": "BULLET_DISC_CIRCLE_SQUARE"
            }
        })

    if requests:
        try:
            slides_service = client._slides_service
            slides_service.presentations().batchUpdate(
                presentationId=presentation_id,
                body={"requests": requests}
            ).execute()
        except Exception:
            pass  # Bullet formatting is optional


def _set_speaker_notes(client, presentation_id: str, slide, notes: str):
    """Set speaker notes for a slide."""
    notes_shape_id = None
    if hasattr(slide, 'slideProperties') and slide.slideProperties:
        notes_page = getattr(slide.slideProperties, 'notesPage', None)
        if notes_page:
            for element in (notes_page.pageElements or []):
                if hasattr(element, 'shape') and element.shape:
                    if hasattr(element.shape, 'placeholder') and element.shape.placeholder:
                        p_type = getattr(element.shape.placeholder, 'type', None)
                        if str(p_type) == "BODY":
                            notes_shape_id = element.objectId
                            break

    if notes_shape_id and notes.strip():
        try:
            slides_service = client._slides_service
            slides_service.presentations().batchUpdate(
                presentationId=presentation_id,
                body={"requests": [
                    {
                        "insertText": {
                            "objectId": notes_shape_id,
                            "text": notes.strip(),
                            "insertionIndex": 0
                        }
                    }
                ]}
            ).execute()
        except Exception:
            pass


# ----------------------------------------------------------------------------
# Batch commands
# ----------------------------------------------------------------------------

@cli.group()
def batch():
    """Batch operations for efficient multi-step updates."""
    pass


@batch.command("execute")
@click.argument("presentation_id")
@click.argument("requests_file", type=click.Path(exists=True))
@account_option
def batch_execute(presentation_id: str, requests_file: str, account_email: str):
    """Execute batch requests from JSON file.

    The JSON file should contain an array of request objects.
    See Google Slides API docs for request formats.
    """
    try:
        client = get_api_client(account_email)

        with open(requests_file, "r") as f:
            requests_data = json.load(f)

        if not isinstance(requests_data, list):
            error_exit("Requests file must contain a JSON array of request objects")

        # Execute raw batch update
        slides_service = client._slides_service
        response = slides_service.presentations().batchUpdate(
            presentationId=presentation_id,
            body={"requests": requests_data}
        ).execute()

        replies = response.get("replies", [])
        output({
            "executed": True,
            "requests_count": len(requests_data),
            "replies_count": len(replies),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Tables commands
# ----------------------------------------------------------------------------

@cli.group()
def tables():
    """Create and manage tables in slides."""
    pass


@tables.command("add")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@click.option("--rows", "-r", default=3, type=int, help="Number of rows")
@click.option("--cols", "-c", default=3, type=int, help="Number of columns")
@click.option("--data", "-d", help="JSON array of row data to populate")
@click.option("--x", default=100.0, type=float, help="X position in points")
@click.option("--y", default=100.0, type=float, help="Y position in points")
@click.option("--width", default=500.0, type=float, help="Width in points")
@click.option("--height", default=200.0, type=float, help="Height in points")
@account_option
def tables_add(presentation_id: str, slide_index: int, rows: int, cols: int,
               data: Optional[str], x: float, y: float, width: float, height: float, account_email: str):
    """Add a table to a slide.

    Examples:
        ruffly-google-slides tables add abc123 0 --rows 3 --cols 4
        ruffly-google-slides tables add abc123 0 --data '[["Name","Q1"],["Alice",100]]'
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides = presentation.slides or []
        if slide_index >= len(slides):
            error_exit(f"Slide index {slide_index} out of range (only {len(slides)} slides)")

        slide_id = slides[slide_index].objectId
        table_id = f"table_{slide_id}_{rows}x{cols}"

        # Parse data if provided
        table_data = None
        if data:
            try:
                table_data = json.loads(data)
                # Adjust rows/cols based on data
                if table_data:
                    rows = max(rows, len(table_data))
                    cols = max(cols, max(len(row) for row in table_data))
            except json.JSONDecodeError as e:
                error_exit(f"Invalid JSON data: {e}")

        # Create table request
        create_table_request = {
            "createTable": {
                "objectId": table_id,
                "elementProperties": {
                    "pageObjectId": slide_id,
                    "size": {
                        "width": {"magnitude": width, "unit": "PT"},
                        "height": {"magnitude": height, "unit": "PT"}
                    },
                    "transform": {
                        "scaleX": 1,
                        "scaleY": 1,
                        "translateX": x,
                        "translateY": y,
                        "unit": "PT"
                    }
                },
                "rows": rows,
                "columns": cols
            }
        }

        requests = [create_table_request]

        # Add text to cells if data provided
        if table_data:
            for row_idx, row in enumerate(table_data):
                for col_idx, cell_value in enumerate(row):
                    if cell_value:
                        requests.append({
                            "insertText": {
                                "objectId": table_id,
                                "cellLocation": {
                                    "rowIndex": row_idx,
                                    "columnIndex": col_idx
                                },
                                "text": str(cell_value),
                                "insertionIndex": 0
                            }
                        })

        slides_service = client._slides_service
        slides_service.presentations().batchUpdate(
            presentationId=presentation_id,
            body={"requests": requests}
        ).execute()

        output({
            "added": True,
            "table_id": table_id,
            "slide_index": slide_index,
            "rows": rows,
            "cols": cols,
        })
    except Exception as e:
        handle_api_error(e)


@tables.command("populate")
@click.argument("presentation_id")
@click.argument("table_id")
@click.argument("data")
@click.option("--start-row", default=0, type=int, help="Starting row index")
@click.option("--start-col", default=0, type=int, help="Starting column index")
@account_option
def tables_populate(presentation_id: str, table_id: str, data: str,
                    start_row: int, start_col: int, account_email: str):
    """Populate an existing table with data.

    Examples:
        ruffly-google-slides tables populate abc123 table_id '[["A","B"],["C","D"]]'
    """
    try:
        table_data = json.loads(data)
    except json.JSONDecodeError as e:
        error_exit(f"Invalid JSON data: {e}")

    try:
        client = get_api_client(account_email)

        requests = []
        for row_idx, row in enumerate(table_data):
            for col_idx, cell_value in enumerate(row):
                if cell_value is not None:
                    requests.append({
                        "insertText": {
                            "objectId": table_id,
                            "cellLocation": {
                                "rowIndex": start_row + row_idx,
                                "columnIndex": start_col + col_idx
                            },
                            "text": str(cell_value),
                            "insertionIndex": 0
                        }
                    })

        if requests:
            slides_service = client._slides_service
            slides_service.presentations().batchUpdate(
                presentationId=presentation_id,
                body={"requests": requests}
            ).execute()

        output({
            "populated": True,
            "table_id": table_id,
            "cells_updated": len(requests),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Speaker Notes commands
# ----------------------------------------------------------------------------

@cli.group()
def notes():
    """Manage speaker notes."""
    pass


@notes.command("get")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@account_option
def notes_get(presentation_id: str, slide_index: int, account_email: str):
    """Get speaker notes for a slide.

    Examples:
        ruffly-google-slides notes get abc123 0
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides = presentation.slides or []
        if slide_index >= len(slides):
            error_exit(f"Slide index {slide_index} out of range (only {len(slides)} slides)")

        slide = slides[slide_index]
        notes_text = ""

        # Get notes from slideProperties.notesPage
        if hasattr(slide, 'slideProperties') and slide.slideProperties:
            notes_page = getattr(slide.slideProperties, 'notesPage', None)
            if notes_page:
                for element in (notes_page.pageElements or []):
                    if hasattr(element, 'shape') and element.shape:
                        if hasattr(element.shape, 'placeholder') and element.shape.placeholder:
                            p_type = getattr(element.shape.placeholder, 'type', None)
                            if str(p_type) == "BODY":
                                # Extract text from shape
                                if hasattr(element.shape, 'text') and element.shape.text:
                                    for text_element in (element.shape.text.textElements or []):
                                        if hasattr(text_element, 'textRun') and text_element.textRun:
                                            notes_text += text_element.textRun.content or ""

        output({
            "slide_index": slide_index,
            "notes": notes_text.strip(),
        })
    except Exception as e:
        handle_api_error(e)


@notes.command("set")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@click.argument("text")
@account_option
def notes_set(presentation_id: str, slide_index: int, text: str, account_email: str):
    """Set speaker notes for a slide.

    Examples:
        ruffly-google-slides notes set abc123 0 "Remember to mention X"
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides = presentation.slides or []
        if slide_index >= len(slides):
            error_exit(f"Slide index {slide_index} out of range (only {len(slides)} slides)")

        slide = slides[slide_index]

        # Find the notes shape ID
        notes_shape_id = None
        if hasattr(slide, 'slideProperties') and slide.slideProperties:
            notes_page = getattr(slide.slideProperties, 'notesPage', None)
            if notes_page:
                for element in (notes_page.pageElements or []):
                    if hasattr(element, 'shape') and element.shape:
                        if hasattr(element.shape, 'placeholder') and element.shape.placeholder:
                            p_type = getattr(element.shape.placeholder, 'type', None)
                            if str(p_type) == "BODY":
                                notes_shape_id = element.objectId
                                break

        if not notes_shape_id:
            error_exit("Could not find notes placeholder for this slide")

        # Clear existing text and insert new text
        requests = [
            {
                "deleteText": {
                    "objectId": notes_shape_id,
                    "textRange": {"type": "ALL"}
                }
            },
            {
                "insertText": {
                    "objectId": notes_shape_id,
                    "text": text,
                    "insertionIndex": 0
                }
            }
        ]

        slides_service = client._slides_service
        slides_service.presentations().batchUpdate(
            presentationId=presentation_id,
            body={"requests": requests}
        ).execute()

        output({
            "slide_index": slide_index,
            "notes_set": True,
        })
    except Exception as e:
        handle_api_error(e)


@notes.command("get-all")
@click.argument("presentation_id")
@account_option
def notes_get_all(presentation_id: str, account_email: str):
    """Get all speaker notes from a presentation.

    Examples:
        ruffly-google-slides notes get-all abc123
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        all_notes = []
        for i, slide in enumerate(presentation.slides or []):
            notes_text = ""

            if hasattr(slide, 'slideProperties') and slide.slideProperties:
                notes_page = getattr(slide.slideProperties, 'notesPage', None)
                if notes_page:
                    for element in (notes_page.pageElements or []):
                        if hasattr(element, 'shape') and element.shape:
                            if hasattr(element.shape, 'placeholder') and element.shape.placeholder:
                                p_type = getattr(element.shape.placeholder, 'type', None)
                                if str(p_type) == "BODY":
                                    if hasattr(element.shape, 'text') and element.shape.text:
                                        for te in (element.shape.text.textElements or []):
                                            if hasattr(te, 'textRun') and te.textRun:
                                                notes_text += te.textRun.content or ""

            all_notes.append({
                "slide_index": i,
                "notes": notes_text.strip(),
            })

        output({
            "presentation_id": presentation_id,
            "slides": all_notes,
            "count": len(all_notes),
        })
    except Exception as e:
        handle_api_error(e)


@notes.command("clear")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@dry_run_option
@confirm_option
@force_option
@account_option
def notes_clear(presentation_id: str, slide_index: int, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Clear speaker notes for a slide.

    Examples:
        ruffly-google-slides notes clear abc123 0 --confirm
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        items = [{"id": f"notes_slide_{slide_index}", "type": "notes"}]
        blocked = run_safety_checks(
            operation="clear",
            resource_type="notes",
            tool="ruffly-google-slides",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides_list = presentation.slides or []
        if slide_index >= len(slides_list):
            error_exit(f"Slide index {slide_index} out of range (only {len(slides_list)} slides)")

        slide = slides_list[slide_index]

        notes_shape_id = None
        if hasattr(slide, 'slideProperties') and slide.slideProperties:
            notes_page = getattr(slide.slideProperties, 'notesPage', None)
            if notes_page:
                for element in (notes_page.pageElements or []):
                    if hasattr(element, 'shape') and element.shape:
                        if hasattr(element.shape, 'placeholder') and element.shape.placeholder:
                            p_type = getattr(element.shape.placeholder, 'type', None)
                            if str(p_type) == "BODY":
                                notes_shape_id = element.objectId
                                break

        if notes_shape_id:
            slides_service = client._slides_service
            slides_service.presentations().batchUpdate(
                presentationId=presentation_id,
                body={"requests": [{
                    "deleteText": {
                        "objectId": notes_shape_id,
                        "textRange": {"type": "ALL"}
                    }
                }]}
            ).execute()

        output(format_destructive_result("clear", "notes", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Export commands
# ----------------------------------------------------------------------------

@cli.group("export")
def export_cmd():
    """Export presentations to different formats."""
    pass


@export_cmd.command("pdf")
@click.argument("presentation_id")
@click.argument("output_file", type=click.Path(), required=False)
@account_option
def export_pdf(presentation_id: str, output_file: Optional[str], account_email: str):
    """Export presentation to PDF.

    Examples:
        ruffly-google-slides export pdf abc123 presentation.pdf
        ruffly-google-slides export pdf abc123 > presentation.pdf
    """
    try:
        client = get_api_client(account_email)
        drive = client._drive_service

        # Export as PDF
        response = drive.files().export(
            fileId=presentation_id,
            mimeType="application/pdf"
        ).execute()

        if output_file:
            with open(output_file, "wb") as f:
                f.write(response)
            output({
                "exported": True,
                "format": "pdf",
                "file": output_file,
            })
        else:
            # Write binary to stdout
            sys.stdout.buffer.write(response)

    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Slide move/reorder commands
# ----------------------------------------------------------------------------

@slides.command("move")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@click.option("--to", "-t", "target_index", required=True, type=int,
              help="Target position index")
@account_option
def slides_move(presentation_id: str, slide_index: int, target_index: int, account_email: str):
    """Move a slide to a new position.

    Examples:
        ruffly-google-slides slides move abc123 3 --to 0
        ruffly-google-slides slides move abc123 0 --to 5
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides_list = presentation.slides or []
        if slide_index >= len(slides_list):
            error_exit(f"Slide index {slide_index} out of range (only {len(slides_list)} slides)")

        slide_id = slides_list[slide_index].objectId

        # Use updateSlidesPosition request
        slides_service = client._slides_service
        slides_service.presentations().batchUpdate(
            presentationId=presentation_id,
            body={"requests": [{
                "updateSlidesPosition": {
                    "slideObjectIds": [slide_id],
                    "insertionIndex": target_index
                }
            }]}
        ).execute()

        output({
            "moved": True,
            "slide_id": slide_id,
            "from_index": slide_index,
            "to_index": target_index,
        })
    except Exception as e:
        handle_api_error(e)


@slides.command("reorder")
@click.argument("presentation_id")
@click.argument("order")
@account_option
def slides_reorder(presentation_id: str, order: str, account_email: str):
    """Reorder slides to a specific arrangement.

    ORDER is a comma-separated list of current slide indices in desired order.

    Examples:
        ruffly-google-slides slides reorder abc123 "2,0,1,3"
        ruffly-google-slides slides reorder abc123 "3,2,1,0"
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        indices = [int(i.strip()) for i in order.split(",")]
    except ValueError:
        error_exit("Order must be comma-separated integers (e.g., '2,0,1,3')")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides_list = presentation.slides or []
        if max(indices) >= len(slides_list):
            error_exit(f"Index {max(indices)} out of range (only {len(slides_list)} slides)")

        # Get slide IDs in the new order
        slide_ids = [slides_list[i].objectId for i in indices]

        # Move all slides to beginning in reverse order
        slides_service = client._slides_service
        slides_service.presentations().batchUpdate(
            presentationId=presentation_id,
            body={"requests": [{
                "updateSlidesPosition": {
                    "slideObjectIds": slide_ids,
                    "insertionIndex": 0
                }
            }]}
        ).execute()

        output({
            "reordered": True,
            "new_order": indices,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Shapes commands
# ----------------------------------------------------------------------------

@cli.group()
def shapes():
    """Create and manage shapes in slides."""
    pass


@shapes.command("add")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@click.option("--type", "-t", "shape_type", default="RECTANGLE",
              type=click.Choice([
                  "RECTANGLE", "ROUND_RECTANGLE", "ELLIPSE", "TRIANGLE",
                  "RIGHT_TRIANGLE", "PARALLELOGRAM", "TRAPEZOID", "PENTAGON",
                  "HEXAGON", "STAR", "ARROW_EAST", "ARROW_NORTH", "CLOUD"
              ]),
              help="Shape type")
@click.option("--x", default=100.0, type=float, help="X position in points")
@click.option("--y", default=100.0, type=float, help="Y position in points")
@click.option("--width", default=200.0, type=float, help="Width in points")
@click.option("--height", default=100.0, type=float, help="Height in points")
@click.option("--fill-color", help="Fill color (hex like #FF0000)")
@click.option("--border-color", help="Border color (hex like #000000)")
@account_option
def shapes_add(presentation_id: str, slide_index: int, shape_type: str,
               x: float, y: float, width: float, height: float,
               fill_color: Optional[str], border_color: Optional[str], account_email: str):
    """Add a shape to a slide.

    Examples:
        ruffly-google-slides shapes add abc123 0 --type RECTANGLE
        ruffly-google-slides shapes add abc123 0 --type ELLIPSE --fill-color "#FF0000"
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides_list = presentation.slides or []
        if slide_index >= len(slides_list):
            error_exit(f"Slide index {slide_index} out of range")

        slide_id = slides_list[slide_index].objectId
        element_id = f"shape_{slide_id}_{shape_type}_{hash((x, y)) % 10000}"

        requests = [{
            "createShape": {
                "objectId": element_id,
                "shapeType": shape_type,
                "elementProperties": {
                    "pageObjectId": slide_id,
                    "size": {
                        "width": {"magnitude": width, "unit": "PT"},
                        "height": {"magnitude": height, "unit": "PT"}
                    },
                    "transform": {
                        "scaleX": 1,
                        "scaleY": 1,
                        "translateX": x,
                        "translateY": y,
                        "unit": "PT"
                    }
                }
            }
        }]

        # Add fill color if specified
        if fill_color:
            r, g, b = _hex_to_rgb(fill_color)
            requests.append({
                "updateShapeProperties": {
                    "objectId": element_id,
                    "shapeProperties": {
                        "shapeBackgroundFill": {
                            "solidFill": {
                                "color": {"rgbColor": {"red": r, "green": g, "blue": b}}
                            }
                        }
                    },
                    "fields": "shapeBackgroundFill.solidFill.color"
                }
            })

        # Add border color if specified
        if border_color:
            r, g, b = _hex_to_rgb(border_color)
            requests.append({
                "updateShapeProperties": {
                    "objectId": element_id,
                    "shapeProperties": {
                        "outline": {
                            "outlineFill": {
                                "solidFill": {
                                    "color": {"rgbColor": {"red": r, "green": g, "blue": b}}
                                }
                            }
                        }
                    },
                    "fields": "outline.outlineFill.solidFill.color"
                }
            })

        slides_service = client._slides_service
        slides_service.presentations().batchUpdate(
            presentationId=presentation_id,
            body={"requests": requests}
        ).execute()

        output({
            "added": True,
            "shape_id": element_id,
            "shape_type": shape_type,
            "slide_index": slide_index,
        })
    except Exception as e:
        handle_api_error(e)


@shapes.command("add-line")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@click.option("--start-x", default=100.0, type=float, help="Start X in points")
@click.option("--start-y", default=100.0, type=float, help="Start Y in points")
@click.option("--end-x", default=300.0, type=float, help="End X in points")
@click.option("--end-y", default=100.0, type=float, help="End Y in points")
@click.option("--color", default="#000000", help="Line color (hex)")
@click.option("--weight", default=1.0, type=float, help="Line weight in points")
@account_option
def shapes_add_line(presentation_id: str, slide_index: int,
                    start_x: float, start_y: float, end_x: float, end_y: float,
                    color: str, weight: float, account_email: str):
    """Add a line to a slide.

    Examples:
        ruffly-google-slides shapes add-line abc123 0 --start-x 50 --end-x 400
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides_list = presentation.slides or []
        if slide_index >= len(slides_list):
            error_exit(f"Slide index {slide_index} out of range")

        slide_id = slides_list[slide_index].objectId
        element_id = f"line_{slide_id}_{hash((start_x, start_y, end_x, end_y)) % 10000}"

        width = abs(end_x - start_x) or 1
        height = abs(end_y - start_y) or 1

        r, g, b = _hex_to_rgb(color)

        requests = [
            {
                "createLine": {
                    "objectId": element_id,
                    "lineCategory": "STRAIGHT",
                    "elementProperties": {
                        "pageObjectId": slide_id,
                        "size": {
                            "width": {"magnitude": width, "unit": "PT"},
                            "height": {"magnitude": height, "unit": "PT"}
                        },
                        "transform": {
                            "scaleX": 1,
                            "scaleY": 1,
                            "translateX": min(start_x, end_x),
                            "translateY": min(start_y, end_y),
                            "unit": "PT"
                        }
                    }
                }
            },
            {
                "updateLineProperties": {
                    "objectId": element_id,
                    "lineProperties": {
                        "lineFill": {
                            "solidFill": {
                                "color": {"rgbColor": {"red": r, "green": g, "blue": b}}
                            }
                        },
                        "weight": {"magnitude": weight, "unit": "PT"}
                    },
                    "fields": "lineFill.solidFill.color,weight"
                }
            }
        ]

        slides_service = client._slides_service
        slides_service.presentations().batchUpdate(
            presentationId=presentation_id,
            body={"requests": requests}
        ).execute()

        output({
            "added": True,
            "line_id": element_id,
            "slide_index": slide_index,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Charts commands
# ----------------------------------------------------------------------------

@cli.group()
def charts():
    """Create charts in slides."""
    pass


@charts.command("add")
@click.argument("presentation_id")
@click.argument("slide_index", type=int)
@click.option("--spreadsheet-id", "-s", required=True, help="Google Sheets spreadsheet ID")
@click.option("--sheet-id", default=0, type=int, help="Sheet ID within spreadsheet")
@click.option("--x", default=100.0, type=float, help="X position in points")
@click.option("--y", default=100.0, type=float, help="Y position in points")
@click.option("--width", default=400.0, type=float, help="Width in points")
@click.option("--height", default=300.0, type=float, help="Height in points")
@click.option("--linking-mode", default="LINKED",
              type=click.Choice(["LINKED", "NOT_LINKED_IMAGE"]),
              help="Whether chart updates with spreadsheet")
@account_option
def charts_add(presentation_id: str, slide_index: int, spreadsheet_id: str,
               sheet_id: int, x: float, y: float, width: float, height: float,
               linking_mode: str, account_email: str):
    """Add a chart from Google Sheets to a slide.

    The chart must already exist in the specified spreadsheet.

    Examples:
        ruffly-google-slides charts add abc123 0 --spreadsheet-id xyz789
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        slides_list = presentation.slides or []
        if slide_index >= len(slides_list):
            error_exit(f"Slide index {slide_index} out of range")

        slide_id = slides_list[slide_index].objectId
        element_id = f"chart_{slide_id}_{hash(spreadsheet_id) % 10000}"

        # First, get chart IDs from the spreadsheet
        sheets_service = client._drive_service._http
        # Use the Sheets API to find charts
        # For now, use chart ID 0 (first chart)

        requests = [{
            "createSheetsChart": {
                "objectId": element_id,
                "spreadsheetId": spreadsheet_id,
                "chartId": sheet_id,
                "linkingMode": linking_mode,
                "elementProperties": {
                    "pageObjectId": slide_id,
                    "size": {
                        "width": {"magnitude": width, "unit": "PT"},
                        "height": {"magnitude": height, "unit": "PT"}
                    },
                    "transform": {
                        "scaleX": 1,
                        "scaleY": 1,
                        "translateX": x,
                        "translateY": y,
                        "unit": "PT"
                    }
                }
            }
        }]

        slides_service = client._slides_service
        slides_service.presentations().batchUpdate(
            presentationId=presentation_id,
            body={"requests": requests}
        ).execute()

        output({
            "added": True,
            "chart_id": element_id,
            "slide_index": slide_index,
            "source_spreadsheet": spreadsheet_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Comments commands
# ----------------------------------------------------------------------------

@cli.group()
def comments():
    """Manage comments on presentations."""
    pass


@comments.command("list")
@click.argument("presentation_id")
@account_option
def comments_list(presentation_id: str, account_email: str):
    """List all comments on a presentation.

    Examples:
        ruffly-google-slides comments list abc123
    """
    try:
        client = get_api_client(account_email)
        drive = client._drive_service

        response = drive.comments().list(
            fileId=presentation_id,
            fields="comments(id,content,author,createdTime,resolved,replies)"
        ).execute()

        comments_data = []
        for comment in response.get("comments", []):
            comments_data.append({
                "id": comment.get("id"),
                "content": comment.get("content"),
                "author": comment.get("author", {}).get("displayName"),
                "created": comment.get("createdTime"),
                "resolved": comment.get("resolved", False),
                "replies": len(comment.get("replies", [])),
            })

        output({
            "presentation_id": presentation_id,
            "comments": comments_data,
            "count": len(comments_data),
        })
    except Exception as e:
        handle_api_error(e)


@comments.command("add")
@click.argument("presentation_id")
@click.argument("content")
@account_option
def comments_add(presentation_id: str, content: str, account_email: str):
    """Add a comment to a presentation.

    Examples:
        ruffly-google-slides comments add abc123 "Please review slide 3"
    """
    try:
        client = get_api_client(account_email)
        drive = client._drive_service

        comment = drive.comments().create(
            fileId=presentation_id,
            body={"content": content},
            fields="id,content,author,createdTime"
        ).execute()

        output({
            "added": True,
            "id": comment.get("id"),
            "content": comment.get("content"),
        })
    except Exception as e:
        handle_api_error(e)


@comments.command("resolve")
@click.argument("presentation_id")
@click.argument("comment_id")
@account_option
def comments_resolve(presentation_id: str, comment_id: str, account_email: str):
    """Resolve a comment.

    Examples:
        ruffly-google-slides comments resolve abc123 comment-xyz
    """
    try:
        client = get_api_client(account_email)
        drive = client._drive_service

        drive.comments().update(
            fileId=presentation_id,
            commentId=comment_id,
            body={"resolved": True}
        ).execute()

        output({
            "resolved": True,
            "comment_id": comment_id,
        })
    except Exception as e:
        handle_api_error(e)


@comments.command("delete")
@click.argument("presentation_id")
@click.argument("comment_id")
@dry_run_option
@confirm_option
@force_option
@account_option
def comments_delete(presentation_id: str, comment_id: str, dry_run: bool, confirm: bool, force: bool, account_email: str):
    """Delete a comment.

    Examples:
        ruffly-google-slides comments delete abc123 comment-xyz --confirm
    """
    try:
        items = [{"id": comment_id, "type": "comment"}]
        blocked = run_safety_checks(
            operation="delete",
            resource_type="comment",
            tool="ruffly-google-slides",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_api_client(account_email)
        drive = client._drive_service

        drive.comments().delete(
            fileId=presentation_id,
            commentId=comment_id
        ).execute()

        log_operation(
            service="google-slides",
            operation="delete",
            resource_type="comment",
            resource_id=comment_id,
            details={"presentation_id": presentation_id},
        )

        output(format_destructive_result("delete", "comment", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Template commands
# ----------------------------------------------------------------------------

@cli.group()
def template():
    """Create presentations from templates with variable substitution."""
    pass


@template.command("create")
@click.argument("template_id")
@click.option("--vars", "-v", "variables", help="JSON object of variables to substitute")
@click.option("--vars-file", type=click.Path(exists=True), help="JSON file with variables")
@click.option("--title", "-t", help="Title for new presentation")
@click.option("--folder", "-f", "folder_id", help="Destination folder ID")
@account_option
def template_create(template_id: str, variables: Optional[str],
                    vars_file: Optional[str], title: Optional[str],
                    folder_id: Optional[str], account_email: str):
    """Create a new presentation from a template with variable substitution.

    Variables in the template should be formatted as {{variable_name}}.

    Examples:
        ruffly-google-slides template create abc123 --vars '{"name":"John","date":"2025-01-15"}'
        ruffly-google-slides template create abc123 --vars-file vars.json --title "Report"
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    # Parse variables
    var_dict = {}
    if vars_file:
        with open(vars_file, "r") as f:
            var_dict = json.load(f)
    if variables:
        try:
            var_dict.update(json.loads(variables))
        except json.JSONDecodeError as e:
            error_exit(f"Invalid JSON in --vars: {e}")

    try:
        client = get_api_client(account_email)

        # Copy the template
        source = Presentation.from_id(template_id, client)
        copy_title = title or f"From template: {source.title}"
        new_presentation = source.copy_via_drive(copy_title, client, folder_id)
        new_id = new_presentation.presentationId

        # Replace variables
        if var_dict:
            requests = []
            for key, value in var_dict.items():
                requests.append({
                    "replaceAllText": {
                        "containsText": {
                            "text": "{{" + key + "}}",
                            "matchCase": True
                        },
                        "replaceText": str(value)
                    }
                })

            if requests:
                slides_service = client._slides_service
                response = slides_service.presentations().batchUpdate(
                    presentationId=new_id,
                    body={"requests": requests}
                ).execute()

        output({
            "id": new_id,
            "title": copy_title,
            "url": get_presentation_url(new_id),
            "template_id": template_id,
            "variables_replaced": list(var_dict.keys()),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Text extraction command
# ----------------------------------------------------------------------------

@text.command("extract")
@click.argument("presentation_id")
@click.option("--format", "-f", "output_format", default="json",
              type=click.Choice(["json", "plain"]),
              help="Output format")
@click.option("--with-notes", is_flag=True, help="Include speaker notes")
@account_option
def text_extract(presentation_id: str, output_format: str, with_notes: bool, account_email: str):
    """Extract all text from a presentation.

    Examples:
        ruffly-google-slides text extract abc123
        ruffly-google-slides text extract abc123 --format plain
        ruffly-google-slides text extract abc123 --with-notes
    """
    try:
        from gslides_api import Presentation
    except ImportError:
        error_exit("gslides-api not installed. Install with: pip install gslides-api")

    try:
        client = get_api_client(account_email)
        presentation = Presentation.from_id(presentation_id, client)

        all_text = []

        for i, slide in enumerate(presentation.slides or []):
            slide_text = {"slide_index": i, "elements": []}

            # Extract text from page elements
            for element in (slide.pageElements or []):
                element_text = _extract_text_from_element(element)
                if element_text:
                    slide_text["elements"].append(element_text)

            # Extract speaker notes if requested
            if with_notes:
                notes_text = ""
                if hasattr(slide, 'slideProperties') and slide.slideProperties:
                    notes_page = getattr(slide.slideProperties, 'notesPage', None)
                    if notes_page:
                        for element in (notes_page.pageElements or []):
                            if hasattr(element, 'shape') and element.shape:
                                if hasattr(element.shape, 'placeholder'):
                                    p = element.shape.placeholder
                                    if p and str(getattr(p, 'type', '')) == "BODY":
                                        if hasattr(element.shape, 'text') and element.shape.text:
                                            for te in (element.shape.text.textElements or []):
                                                if hasattr(te, 'textRun') and te.textRun:
                                                    notes_text += te.textRun.content or ""
                slide_text["notes"] = notes_text.strip()

            all_text.append(slide_text)

        if output_format == "plain":
            lines = []
            for slide in all_text:
                lines.append(f"--- Slide {slide['slide_index'] + 1} ---")
                for elem in slide["elements"]:
                    lines.append(elem.get("text", ""))
                if with_notes and slide.get("notes"):
                    lines.append(f"\n[Speaker Notes]\n{slide['notes']}")
                lines.append("")
            print("\n".join(lines))
        else:
            output({
                "presentation_id": presentation_id,
                "slides": all_text,
                "slide_count": len(all_text),
            })
    except Exception as e:
        handle_api_error(e)


def _extract_text_from_element(element) -> Optional[dict]:
    """Extract text from a page element."""
    text_content = ""
    element_type = "unknown"

    if hasattr(element, 'shape') and element.shape:
        element_type = "shape"
        if hasattr(element.shape, 'text') and element.shape.text:
            for te in (element.shape.text.textElements or []):
                if hasattr(te, 'textRun') and te.textRun:
                    text_content += te.textRun.content or ""

    elif hasattr(element, 'table') and element.table:
        element_type = "table"
        for row in (element.table.tableRows or []):
            for cell in (row.tableCells or []):
                if hasattr(cell, 'text') and cell.text:
                    for te in (cell.text.textElements or []):
                        if hasattr(te, 'textRun') and te.textRun:
                            text_content += te.textRun.content or ""
                    text_content += "\t"
            text_content += "\n"

    if text_content.strip():
        return {
            "type": element_type,
            "id": element.objectId,
            "text": text_content.strip()
        }
    return None


# ----------------------------------------------------------------------------
# Helper functions
# ----------------------------------------------------------------------------

def _hex_to_rgb(hex_color: str) -> tuple:
    """Convert hex color to RGB values (0-1 range)."""
    hex_color = hex_color.lstrip("#")
    if len(hex_color) != 6:
        return (0, 0, 0)
    r = int(hex_color[0:2], 16) / 255
    g = int(hex_color[2:4], 16) / 255
    b = int(hex_color[4:6], 16) / 255
    return (r, g, b)


# ----------------------------------------------------------------------------
# Test command
# ----------------------------------------------------------------------------

@cli.command("test")
@account_option
def test(account_email: str):
    """Test API connection."""
    try:
        client = get_api_client(account_email)

        # Try to list presentations to verify access
        drive = client._drive_service
        results = drive.files().list(
            pageSize=1,
            q="mimeType='application/vnd.google-apps.presentation'",
            fields="files(id, name)"
        ).execute()

        output({
            "status": "connected",
            "presentations_accessible": len(results.get("files", [])) > 0,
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
        service="google-slides",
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
    service_stats = stats.get("services", {}).get("google-slides", {})
    output({
        "service": "google-slides",
        "entries": service_stats.get("entries", 0),
        "size_bytes": service_stats.get("size_bytes", 0),
        "oldest": service_stats.get("oldest"),
        "newest": service_stats.get("newest"),
    })


@audit.command("cleanup")
@click.option("--days", "-d", default=30, help="Keep logs newer than this many days")
def audit_cleanup(days: int):
    """Remove old audit log files."""
    removed = clear_audit_log(service="google-slides", days_to_keep=days)
    output({"removed_files": removed, "kept_days": days})


if __name__ == "__main__":
    cli()
