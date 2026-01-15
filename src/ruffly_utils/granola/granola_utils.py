#!/usr/bin/env python3
"""Granola CLI for accessing meeting transcripts and notes.

Provides commands to list, search, and export Granola meeting notes.

Note: Granola does not provide an official public API. This CLI uses the
internal API that the Granola desktop app uses, based on credentials stored
locally by the app. You must have Granola installed and logged in for this
to work.
"""

import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import click

from ruffly_utils.cache import Cache
from ruffly_utils.update_check import add_update_check_to_cli

# Lazy import for optional dependencies
_requests_session = None

# Cache configuration
cache = Cache("granola")

# TTL constants (in seconds)
ONE_HOUR = 60 * 60
FIVE_MINUTES = 5 * 60

TTL_NOTES_LIST = FIVE_MINUTES  # Notes list changes frequently
TTL_NOTE_CONTENT = ONE_HOUR  # Individual note content is stable


def output(data: Any) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


def get_granola_credentials() -> dict[str, str]:
    """Get Granola credentials from the desktop app's local storage.

    The Granola desktop app stores credentials in:
    ~/Library/Application Support/Granola/supabase.json

    Returns:
        dict with 'access_token' key
    """
    # Default path for macOS
    supabase_path = Path.home() / "Library" / "Application Support" / "Granola" / "supabase.json"

    if not supabase_path.exists():
        error_exit(
            "Granola credentials not found.\n\n"
            "Make sure you have:\n"
            "  1. Granola desktop app installed\n"
            "  2. Logged in to your Granola account\n\n"
            f"Expected credentials at: {supabase_path}"
        )

    try:
        with open(supabase_path, "r") as f:
            supabase_data = json.load(f)
    except json.JSONDecodeError:
        error_exit(f"Invalid JSON in credentials file: {supabase_path}")

    # The access token is nested in workos_tokens which is a JSON string
    workos_tokens_str = supabase_data.get("workos_tokens")
    if not workos_tokens_str:
        error_exit(
            "No workos_tokens found in Granola credentials.\n"
            "Try logging out and back into Granola."
        )

    try:
        workos_tokens = json.loads(workos_tokens_str)
    except json.JSONDecodeError:
        error_exit("Invalid workos_tokens format in Granola credentials.")

    # Try both camelCase and snake_case (Granola uses snake_case now)
    access_token = workos_tokens.get("accessToken") or workos_tokens.get("access_token")
    if not access_token:
        error_exit(
            "No access token found in Granola credentials.\n"
            "Try logging out and back into Granola."
        )

    return {"access_token": access_token}


def get_session(creds: dict[str, str]):
    """Get or create requests session with auth."""
    global _requests_session
    if _requests_session is None:
        try:
            import requests
        except ImportError:
            error_exit(
                "requests not installed. Install with:\n"
                "  pip install requests"
            )

        _requests_session = requests.Session()
        _requests_session.headers.update({
            "Authorization": f"Bearer {creds['access_token']}",
            "Content-Type": "application/json",
            "User-Agent": "Granola/2.0",
            "X-Client-Version": "2.0.0",
        })

    return _requests_session


class GranolaClient:
    """Client for interacting with the Granola API."""

    BASE_URL = "https://api.granola.ai"

    def __init__(self, creds: dict[str, str]):
        self.session = get_session(creds)
        self.creds = creds

    def _request(
        self,
        method: str,
        endpoint: str,
        data: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, Any]] = None,
        max_retries: int = 3,
    ) -> Any:
        """Make a request to the Granola API with retry logic.

        Args:
            method: HTTP method (GET, POST, etc.)
            endpoint: API endpoint path
            data: Request body data
            params: Query parameters
            max_retries: Maximum retries for rate-limited/transient errors

        Returns:
            API response as dictionary
        """
        url = f"{self.BASE_URL}{endpoint}"

        for attempt in range(max_retries + 1):
            response = self.session.request(method, url, json=data, params=params)

            # Handle rate limiting (429) with retry
            if response.status_code == 429:
                if attempt < max_retries:
                    retry_after = response.headers.get("Retry-After")
                    if retry_after:
                        try:
                            wait_time = int(retry_after)
                        except ValueError:
                            wait_time = 2 ** attempt
                    else:
                        wait_time = 2 ** attempt  # Exponential backoff: 1, 2, 4 seconds
                    time.sleep(wait_time)
                    continue
                else:
                    error_exit(
                        f"Rate limited by Granola API after {max_retries} retries. "
                        "Please slow down requests."
                    )

            # Handle transient server errors (5xx) with retry
            if response.status_code >= 500:
                if attempt < max_retries:
                    wait_time = 2 ** attempt
                    time.sleep(wait_time)
                    continue
                else:
                    error_exit(
                        f"Granola API server error ({response.status_code}) "
                        f"after {max_retries} retries."
                    )

            # Handle specific HTTP error codes (non-retryable)
            if response.status_code == 401:
                error_exit(
                    "Authentication failed. Your Granola session may have expired.\n"
                    "Try logging out and back into the Granola app."
                )
            elif response.status_code == 403:
                error_exit("Permission denied.")
            elif response.status_code == 404:
                error_exit(f"Resource not found: {endpoint}")

            try:
                response.raise_for_status()
            except Exception as e:
                try:
                    err_body = response.json()
                    detail = err_body.get("message", str(e))
                    error_exit(f"Granola API error: {detail}")
                except Exception:
                    error_exit(f"Granola API error: {response.status_code} {str(e)}")

            # Handle empty responses
            if response.status_code == 204 or not response.content:
                return {}

            return response.json()

        # Should not reach here
        return {}

    def get_documents(
        self,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Get list of meeting notes/documents."""
        data = {
            "limit": limit,
            "offset": offset,
            "include_last_viewed_panel": True,
        }
        result = self._request("POST", "/v2/get-documents", data=data)
        return result.get("docs", [])

    def get_document(self, doc_id: str) -> dict[str, Any]:
        """Get a specific document by ID."""
        # Get all documents and find the one we want
        # (API doesn't seem to have a direct get-by-id endpoint)
        docs = self.get_documents(limit=500)
        for doc in docs:
            if doc.get("id") == doc_id:
                return doc
        error_exit(f"Document not found: {doc_id}")
        return {}

    def search_documents(self, query: str, limit: int = 50) -> list[dict[str, Any]]:
        """Search documents by title or content.

        Note: Search is performed client-side. For large collections (500+ notes),
        this may be slow as all documents are fetched first.
        """
        docs = self.get_documents(limit=500)
        query_lower = query.lower()

        matching = []
        for doc in docs:
            title = doc.get("title", "").lower()
            # Also search in transcript content if available
            content = prosemirror_to_text(doc.get("last_viewed_panel", {})).lower()

            if query_lower in title or query_lower in content:
                matching.append(doc)
                if len(matching) >= limit:
                    break

        return matching

    def get_transcript(self, doc_id: str) -> dict[str, Any]:
        """Get the raw transcript for a document with speaker/timing info.

        Returns utterances with speaker identification and timestamps.
        """
        data = {"document_id": doc_id}
        return self._request("POST", "/v1/get-document-transcript", data=data)


def prosemirror_to_text(panel_data: dict) -> str:
    """Convert ProseMirror JSON format to plain text."""
    if not panel_data:
        return ""

    content = panel_data.get("content", [])
    return _extract_text_from_nodes(content)


def _extract_text_from_nodes(nodes: list) -> str:
    """Recursively extract text from ProseMirror nodes."""
    lines = []

    for node in nodes:
        node_type = node.get("type", "")

        if node_type == "text":
            lines.append(node.get("text", ""))
        elif node_type == "paragraph":
            para_text = _extract_text_from_nodes(node.get("content", []))
            if para_text:
                lines.append(para_text)
            lines.append("")
        elif node_type in ("heading", "heading_1", "heading_2", "heading_3"):
            heading_text = _extract_text_from_nodes(node.get("content", []))
            attrs = node.get("attrs", {})
            level = attrs.get("level", 1)
            if heading_text:
                lines.append(f"{'#' * level} {heading_text}")
            lines.append("")
        elif node_type == "bulletList":
            items = node.get("content", [])
            for item in items:
                item_text = _extract_text_from_nodes(item.get("content", []))
                lines.append(f"- {item_text}")
            lines.append("")
        elif node_type == "orderedList":
            items = node.get("content", [])
            for i, item in enumerate(items, 1):
                item_text = _extract_text_from_nodes(item.get("content", []))
                lines.append(f"{i}. {item_text}")
            lines.append("")
        elif node_type == "listItem":
            item_text = _extract_text_from_nodes(node.get("content", []))
            lines.append(item_text)
        elif node_type == "blockquote":
            quote_text = _extract_text_from_nodes(node.get("content", []))
            for line in quote_text.split("\n"):
                if line.strip():
                    lines.append(f"> {line}")
            lines.append("")
        elif node_type == "codeBlock":
            code_text = _extract_text_from_nodes(node.get("content", []))
            attrs = node.get("attrs", {})
            language = attrs.get("language", "")
            lines.append(f"```{language}")
            lines.append(code_text)
            lines.append("```")
            lines.append("")
        elif node_type == "horizontalRule":
            lines.append("---")
            lines.append("")
        elif "content" in node:
            # Recursively process any other nodes with content
            nested_text = _extract_text_from_nodes(node.get("content", []))
            if nested_text:
                lines.append(nested_text)

    return "\n".join(lines).strip()


def prosemirror_to_markdown(panel_data: dict) -> str:
    """Convert ProseMirror JSON format to markdown with formatting."""
    if not panel_data:
        return ""

    content = panel_data.get("content", [])
    return _convert_nodes_to_markdown(content)


def _convert_nodes_to_markdown(nodes: list) -> str:
    """Recursively convert ProseMirror nodes to markdown."""
    lines = []

    for node in nodes:
        node_type = node.get("type", "")

        if node_type == "text":
            text = node.get("text", "")
            marks = node.get("marks", [])

            # Apply formatting marks
            for mark in marks:
                mark_type = mark.get("type", "")
                if mark_type == "bold":
                    text = f"**{text}**"
                elif mark_type == "italic":
                    text = f"*{text}*"
                elif mark_type == "code":
                    text = f"`{text}`"
                elif mark_type == "strike":
                    text = f"~~{text}~~"
                elif mark_type == "link":
                    href = mark.get("attrs", {}).get("href", "")
                    text = f"[{text}]({href})"

            lines.append(text)

        elif node_type == "paragraph":
            para_md = _convert_nodes_to_markdown(node.get("content", []))
            if para_md:
                lines.append(para_md)
            lines.append("")

        elif node_type in ("heading", "heading_1", "heading_2", "heading_3"):
            heading_md = _convert_nodes_to_markdown(node.get("content", []))
            attrs = node.get("attrs", {})
            level = attrs.get("level", 1)
            if heading_md:
                lines.append(f"{'#' * level} {heading_md}")
            lines.append("")

        elif node_type == "bulletList":
            items = node.get("content", [])
            for item in items:
                item_md = _convert_nodes_to_markdown(item.get("content", []))
                # Handle multi-line items
                item_lines = item_md.split("\n")
                lines.append(f"- {item_lines[0]}")
                for sub_line in item_lines[1:]:
                    if sub_line.strip():
                        lines.append(f"  {sub_line}")
            lines.append("")

        elif node_type == "orderedList":
            items = node.get("content", [])
            for i, item in enumerate(items, 1):
                item_md = _convert_nodes_to_markdown(item.get("content", []))
                item_lines = item_md.split("\n")
                lines.append(f"{i}. {item_lines[0]}")
                for sub_line in item_lines[1:]:
                    if sub_line.strip():
                        lines.append(f"   {sub_line}")
            lines.append("")

        elif node_type == "listItem":
            item_md = _convert_nodes_to_markdown(node.get("content", []))
            lines.append(item_md)

        elif node_type == "blockquote":
            quote_md = _convert_nodes_to_markdown(node.get("content", []))
            for line in quote_md.split("\n"):
                lines.append(f"> {line}" if line.strip() else ">")
            lines.append("")

        elif node_type == "codeBlock":
            code_text = _convert_nodes_to_markdown(node.get("content", []))
            attrs = node.get("attrs", {})
            language = attrs.get("language", "")
            lines.append(f"```{language}")
            lines.append(code_text)
            lines.append("```")
            lines.append("")

        elif node_type == "horizontalRule":
            lines.append("---")
            lines.append("")

        elif node_type == "taskList":
            items = node.get("content", [])
            for item in items:
                attrs = item.get("attrs", {})
                checked = attrs.get("checked", False)
                checkbox = "[x]" if checked else "[ ]"
                item_md = _convert_nodes_to_markdown(item.get("content", []))
                lines.append(f"- {checkbox} {item_md}")
            lines.append("")

        elif "content" in node:
            nested_md = _convert_nodes_to_markdown(node.get("content", []))
            if nested_md:
                lines.append(nested_md)

    return "\n".join(lines).strip()


def format_document_summary(doc: dict) -> dict:
    """Format a document for list output."""
    return {
        "id": doc.get("id"),
        "title": doc.get("title", "(Untitled)"),
        "created_at": doc.get("created_at"),
        "updated_at": doc.get("updated_at"),
    }


def get_client() -> GranolaClient:
    """Get a configured Granola client."""
    creds = get_granola_credentials()
    return GranolaClient(creds)


# --- CLI ---

@click.group()
def cli():
    """Granola CLI for accessing meeting transcripts and notes.

    Access your Granola meeting notes from the command line.
    Requires the Granola desktop app to be installed and logged in.
    """
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


# --- Auth commands ---

@cli.group()
def auth():
    """Authentication commands."""
    pass


@auth.command("status")
def auth_status():
    """Check authentication status."""
    try:
        creds = get_granola_credentials()
        # Test the credentials by making a simple API call
        client = GranolaClient(creds)
        docs = client.get_documents(limit=1)
        output({
            "authenticated": True,
            "credentials_location": str(
                Path.home() / "Library" / "Application Support" / "Granola" / "supabase.json"
            ),
            "status": "valid",
        })
    except SystemExit:
        raise
    except Exception as e:
        output({
            "authenticated": False,
            "error": str(e),
        })


@cli.command()
def test():
    """Test API connection."""
    try:
        client = get_client()
        docs = client.get_documents(limit=1)
        output({
            "connected": True,
            "message": "API connection successful",
            "notes_accessible": len(docs) > 0,
        })
    except SystemExit:
        raise
    except Exception as e:
        error_exit(f"Connection test failed: {str(e)}")


# --- Notes commands ---

@cli.group()
def notes():
    """Manage meeting notes."""
    pass


@notes.command("list")
@click.option("--limit", "-l", default=25, help="Maximum number of notes to return")
@click.option("--offset", "-o", default=0, help="Offset for pagination")
@click.option("--no-cache", is_flag=True, help="Bypass cache and fetch fresh data")
def notes_list(limit: int, offset: int, no_cache: bool):
    """List recent meeting notes."""
    cache_key = f"notes_list_{limit}_{offset}"

    if not no_cache:
        cached = cache.get(cache_key)
        if cached:
            output(cached)
            return

    try:
        client = get_client()
        docs = client.get_documents(limit=limit, offset=offset)

        result = []
        for doc in docs:
            result.append(format_document_summary(doc))

        result_data = {"notes": result, "count": len(result)}
        cache.set(cache_key, result_data, TTL_NOTES_LIST)
        output(result_data)
    except SystemExit:
        raise
    except Exception as e:
        error_exit(str(e))


@notes.command("get")
@click.argument("note_id")
@click.option("--format", "-f", "output_format",
              type=click.Choice(["json", "text", "markdown"]),
              default="json",
              help="Output format for the note content")
@click.option("--no-cache", is_flag=True, help="Bypass cache")
def notes_get(note_id: str, output_format: str, no_cache: bool):
    """Get a specific note by ID."""
    cache_key = f"note_{note_id}"

    if not no_cache:
        cached = cache.get(cache_key)
        if cached:
            doc = cached
        else:
            doc = None
    else:
        doc = None

    try:
        if doc is None:
            client = get_client()
            doc = client.get_document(note_id)
            cache.set(cache_key, doc, TTL_NOTE_CONTENT)

        panel_data = doc.get("last_viewed_panel", {})

        if output_format == "text":
            content = prosemirror_to_text(panel_data)
            output({
                "id": doc.get("id"),
                "title": doc.get("title", "(Untitled)"),
                "content": content,
                "created_at": doc.get("created_at"),
                "updated_at": doc.get("updated_at"),
            })
        elif output_format == "markdown":
            content = prosemirror_to_markdown(panel_data)
            output({
                "id": doc.get("id"),
                "title": doc.get("title", "(Untitled)"),
                "markdown": content,
                "created_at": doc.get("created_at"),
                "updated_at": doc.get("updated_at"),
            })
        else:
            output({
                "id": doc.get("id"),
                "title": doc.get("title", "(Untitled)"),
                "created_at": doc.get("created_at"),
                "updated_at": doc.get("updated_at"),
                "raw_content": panel_data,
            })
    except SystemExit:
        raise
    except Exception as e:
        error_exit(str(e))


@notes.command("search")
@click.argument("query")
@click.option("--limit", "-l", default=25, help="Maximum number of results")
def notes_search(query: str, limit: int):
    """Search notes by title or content."""
    try:
        client = get_client()
        docs = client.search_documents(query, limit=limit)

        result = []
        for doc in docs:
            result.append(format_document_summary(doc))

        output({
            "query": query,
            "results": result,
            "count": len(result),
        })
    except SystemExit:
        raise
    except Exception as e:
        error_exit(str(e))


@notes.command("transcript")
@click.argument("note_id")
@click.option("--format", "-f", "output_format",
              type=click.Choice(["json", "text"]),
              default="json",
              help="Output format for transcript")
def notes_transcript(note_id: str, output_format: str):
    """Get the raw meeting transcript with speaker and timing info."""
    try:
        client = get_client()
        transcript = client.get_transcript(note_id)

        if output_format == "text":
            # Format as readable text with speakers
            lines = []
            utterances = transcript.get("utterances", [])
            for utt in utterances:
                speaker = utt.get("speaker", "Unknown")
                text = utt.get("text", "")
                timestamp = utt.get("start_time", "")
                if timestamp:
                    lines.append(f"[{timestamp}] {speaker}: {text}")
                else:
                    lines.append(f"{speaker}: {text}")
            output({
                "note_id": note_id,
                "transcript": "\n".join(lines),
                "utterance_count": len(utterances),
            })
        else:
            output({
                "note_id": note_id,
                "transcript": transcript,
            })
    except SystemExit:
        raise
    except Exception as e:
        error_exit(str(e))


@notes.command("recent")
@click.option("--days", "-d", default=7, help="Number of days to look back")
@click.option("--limit", "-l", default=50, help="Maximum number of results")
def notes_recent(days: int, limit: int):
    """List notes from the last N days."""
    try:
        client = get_client()
        docs = client.get_documents(limit=limit)

        from datetime import timedelta
        cutoff = datetime.utcnow() - timedelta(days=days)

        result = []
        for doc in docs:
            created_str = doc.get("created_at", "")
            if created_str:
                try:
                    # Parse ISO format datetime
                    created = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
                    if created.replace(tzinfo=None) >= cutoff:
                        result.append(format_document_summary(doc))
                except ValueError:
                    # If we can't parse the date, include it anyway
                    result.append(format_document_summary(doc))

        output({
            "days": days,
            "notes": result,
            "count": len(result),
        })
    except SystemExit:
        raise
    except Exception as e:
        error_exit(str(e))


# --- Export commands ---

@cli.group()
def export():
    """Export notes to files."""
    pass


@export.command("markdown")
@click.argument("note_id")
@click.argument("output_path", required=False)
@click.option("--include-metadata", is_flag=True, help="Include YAML frontmatter with metadata")
def export_markdown(note_id: str, output_path: Optional[str], include_metadata: bool):
    """Export a note to markdown format."""
    try:
        client = get_client()
        doc = client.get_document(note_id)

        panel_data = doc.get("last_viewed_panel", {})
        title = doc.get("title", "(Untitled)")
        content = prosemirror_to_markdown(panel_data)

        md_lines = []

        if include_metadata:
            md_lines.append("---")
            md_lines.append(f"title: \"{title}\"")
            md_lines.append(f"id: {doc.get('id')}")
            md_lines.append(f"created_at: {doc.get('created_at')}")
            md_lines.append(f"updated_at: {doc.get('updated_at')}")
            md_lines.append("source: granola")
            md_lines.append("---")
            md_lines.append("")

        md_lines.append(f"# {title}")
        md_lines.append("")
        md_lines.append(content)

        markdown = "\n".join(md_lines)

        if output_path:
            with open(output_path, "w") as f:
                f.write(markdown)
            output({
                "exported": True,
                "note_id": note_id,
                "output_path": output_path,
                "title": title,
            })
        else:
            output({
                "note_id": note_id,
                "title": title,
                "markdown": markdown,
            })
    except SystemExit:
        raise
    except Exception as e:
        error_exit(str(e))


@export.command("text")
@click.argument("note_id")
@click.argument("output_path", required=False)
def export_text(note_id: str, output_path: Optional[str]):
    """Export a note to plain text format."""
    try:
        client = get_client()
        doc = client.get_document(note_id)

        panel_data = doc.get("last_viewed_panel", {})
        title = doc.get("title", "(Untitled)")
        content = prosemirror_to_text(panel_data)

        text_content = f"{title}\n{'=' * len(title)}\n\n{content}"

        if output_path:
            with open(output_path, "w") as f:
                f.write(text_content)
            output({
                "exported": True,
                "note_id": note_id,
                "output_path": output_path,
                "title": title,
            })
        else:
            output({
                "note_id": note_id,
                "title": title,
                "text": text_content,
            })
    except SystemExit:
        raise
    except Exception as e:
        error_exit(str(e))


# --- Today command (convenience) ---

@cli.command("today")
def today():
    """Show today's meeting notes."""
    try:
        client = get_client()
        docs = client.get_documents(limit=50)

        from datetime import timedelta
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)

        result = []
        for doc in docs:
            created_str = doc.get("created_at", "")
            if created_str:
                try:
                    created = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
                    if created.replace(tzinfo=None) >= today_start:
                        result.append(format_document_summary(doc))
                except ValueError:
                    pass

        output({
            "date": today_start.strftime("%Y-%m-%d"),
            "notes": result,
            "count": len(result),
        })
    except SystemExit:
        raise
    except Exception as e:
        error_exit(str(e))


# --- Cache commands ---

@cli.group("cache")
def cache_group():
    """Manage local cache for faster lookups."""
    pass


@cache_group.command("status")
def cache_status():
    """Show cache statistics."""
    stats = cache.stats()
    output(stats)


@cache_group.command("clear")
def cache_clear():
    """Clear cached data."""
    count = cache.clear()
    output({
        "cleared": True,
        "entries_removed": count,
    })


if __name__ == "__main__":
    cli()