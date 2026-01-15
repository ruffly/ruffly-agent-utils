#!/usr/bin/env python3
"""Slack CLI for messaging and workspace management.

Provides commands to send messages, read channels, and manage Slack as the current user.
Uses user OAuth tokens (not bot tokens) to act as the authenticated user.
Supports multiple workspaces with automatic switching.
"""

import json
import subprocess
import sys
from datetime import datetime
from typing import Any, Optional

import click

from ruffly_utils.audit import log_operation, get_audit_log, clear_audit_log, get_audit_stats
from ruffly_utils.safety import (
    dry_run_option,
    confirm_option,
    force_option,
    run_safety_checks,
    format_destructive_result,
)
from ruffly_utils.update_check import add_update_check_to_cli
from ruffly_utils.cache import Cache

# Auth type for credential lookup (user credentials stored in keychain)
AUTH_TYPE = "user"

# Cache for Slack data
cache = Cache("slack")
FIVE_DAYS = 5 * 24 * 60 * 60
TTL_CHANNELS = FIVE_DAYS
TTL_USERS = FIVE_DAYS

# Lazy import for Slack client
_slack_client = None
_current_workspace_id = None
_cli_workspace_override: str | None = None

# Credential prefixes for multi-workspace support
CREDENTIAL_TOKEN_PREFIX = "SLACK_TOKEN_"
CREDENTIAL_WORKSPACE_PREFIX = "SLACK_WORKSPACE_"
CREDENTIAL_DEFAULT = "SLACK_DEFAULT_WORKSPACE"


def output(data: Any) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


import re


def markdown_to_mrkdwn(text: str) -> str:
    """Convert standard Markdown to Slack mrkdwn format.

    Handles:
    - Bold: **text** → *text*
    - Links: [text](url) → <url|text>
    - Strikethrough: ~~text~~ → ~text~
    - Headings: # text → *text*

    Preserves:
    - Italic: _text_ (same in both)
    - Inline code: `code` (same in both)
    - Code blocks: ```code``` (not converted)
    """
    # Extract code blocks to protect them from conversion
    code_blocks: list[str] = []

    def save_code_block(match: re.Match) -> str:
        code_blocks.append(match.group(0))
        return f"\x00CODEBLOCK{len(code_blocks) - 1}\x00"

    # Protect code blocks (``` ... ```)
    text = re.sub(r'```[\s\S]*?```', save_code_block, text)

    # Protect inline code (` ... `)
    inline_codes: list[str] = []

    def save_inline_code(match: re.Match) -> str:
        inline_codes.append(match.group(0))
        return f"\x00INLINECODE{len(inline_codes) - 1}\x00"

    text = re.sub(r'`[^`]+`', save_inline_code, text)

    # Convert bold: **text** → *text*
    text = re.sub(r'\*\*(.+?)\*\*', r'*\1*', text)

    # Convert links: [text](url) → <url|text>
    text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)', r'<\2|\1>', text)

    # Convert strikethrough: ~~text~~ → ~text~
    text = re.sub(r'~~(.+?)~~', r'~\1~', text)

    # Convert headings: # text → *text* (bold, Slack has no heading equivalent)
    text = re.sub(r'^#{1,6}\s+(.+)$', r'*\1*', text, flags=re.MULTILINE)

    # Restore inline code
    for i, code in enumerate(inline_codes):
        text = text.replace(f"\x00INLINECODE{i}\x00", code)

    # Restore code blocks
    for i, block in enumerate(code_blocks):
        text = text.replace(f"\x00CODEBLOCK{i}\x00", block)

    return text


def get_credential(name: str) -> str | None:
    """Get a credential from ruffly-credentials."""
    try:
        result = subprocess.run(
            ["ruffly-credentials", "get", name],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            return data["value"]
    except (json.JSONDecodeError, KeyError, FileNotFoundError):
        pass
    return None


def set_credential(name: str, value: str) -> None:
    """Store a credential in ruffly-credentials."""
    try:
        subprocess.run(
            ["ruffly-credentials", "set", name, value],
            capture_output=True,
            text=True,
            check=True,
        )
    except subprocess.CalledProcessError as e:
        error_exit(f"Failed to store credential: {e.stderr}")


def delete_credential(name: str) -> None:
    """Delete a credential from ruffly-credentials."""
    try:
        subprocess.run(
            ["ruffly-credentials", "delete", name],
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError:
        pass


def list_credentials_by_prefix(prefix: str) -> list[str]:
    """List credential names matching a prefix."""
    # ruffly-credentials doesn't have a list command, so we track workspaces
    # by looking up the default and workspace info credentials
    workspaces = []
    # We'll discover workspaces from stored workspace info
    # This is a limitation - we rely on SLACK_WORKSPACE_* entries
    try:
        result = subprocess.run(
            ["ruffly-credentials", "which", f"{prefix}*"],
            capture_output=True,
            text=True,
        )
        # Parse output to find matching keys
        # For now, we'll use a different approach - store a list of workspace IDs
    except (subprocess.CalledProcessError, FileNotFoundError):
        pass
    return workspaces


def get_workspace_list() -> list[dict]:
    """Get list of all configured workspaces."""
    workspaces = []
    # Get the workspace registry (list of team IDs)
    registry = get_credential("SLACK_WORKSPACE_REGISTRY")
    if registry:
        try:
            team_ids = json.loads(registry)
            for team_id in team_ids:
                workspace_info = get_credential(f"{CREDENTIAL_WORKSPACE_PREFIX}{team_id}")
                if workspace_info:
                    try:
                        info = json.loads(workspace_info)
                        workspaces.append(info)
                    except json.JSONDecodeError:
                        pass
        except json.JSONDecodeError:
            pass
    return workspaces


def add_workspace_to_registry(team_id: str) -> None:
    """Add a workspace to the registry."""
    registry = get_credential("SLACK_WORKSPACE_REGISTRY")
    team_ids = []
    if registry:
        try:
            team_ids = json.loads(registry)
        except json.JSONDecodeError:
            pass
    if team_id not in team_ids:
        team_ids.append(team_id)
        set_credential("SLACK_WORKSPACE_REGISTRY", json.dumps(team_ids))


def remove_workspace_from_registry(team_id: str) -> None:
    """Remove a workspace from the registry."""
    registry = get_credential("SLACK_WORKSPACE_REGISTRY")
    if registry:
        try:
            team_ids = json.loads(registry)
            if team_id in team_ids:
                team_ids.remove(team_id)
                set_credential("SLACK_WORKSPACE_REGISTRY", json.dumps(team_ids))
        except json.JSONDecodeError:
            pass


def get_default_workspace() -> str | None:
    """Get the default workspace team ID."""
    return get_credential(CREDENTIAL_DEFAULT)


def set_default_workspace(team_id: str) -> None:
    """Set the default workspace."""
    set_credential(CREDENTIAL_DEFAULT, team_id)


def get_workspace_token(team_id: str) -> str | None:
    """Get token for a specific workspace."""
    return get_credential(f"{CREDENTIAL_TOKEN_PREFIX}{team_id}")


def get_workspace_info(team_id: str) -> dict | None:
    """Get workspace info for a specific workspace."""
    info = get_credential(f"{CREDENTIAL_WORKSPACE_PREFIX}{team_id}")
    if info:
        try:
            return json.loads(info)
        except json.JSONDecodeError:
            pass
    return None


def find_workspace_by_name_or_id(name_or_id: str) -> dict | None:
    """Find a workspace by name or team ID."""
    workspaces = get_workspace_list()
    name_lower = name_or_id.lower()
    for ws in workspaces:
        if ws.get("team_id") == name_or_id:
            return ws
        if ws.get("team", "").lower() == name_lower:
            return ws
    return None


def get_active_workspace_id(workspace_override: str | None = None) -> str | None:
    """Get the active workspace ID, considering override and default."""
    if workspace_override:
        ws = find_workspace_by_name_or_id(workspace_override)
        if ws:
            return ws.get("team_id")
        error_exit(f"Workspace '{workspace_override}' not found. Run: ruffly-slack auth list")
    return get_default_workspace()


def get_slack_client(workspace_override: str | None = None):
    """Get or create Slack WebClient for the active workspace."""
    global _slack_client, _current_workspace_id, _cli_workspace_override

    # Use explicit override, then CLI-level override
    effective_override = workspace_override or _cli_workspace_override
    team_id = get_active_workspace_id(effective_override)

    # If we already have a client for this workspace, reuse it
    if _slack_client is not None and _current_workspace_id == team_id:
        return _slack_client

    try:
        from slack_sdk import WebClient
    except ImportError:
        error_exit(
            "slack-sdk not installed. Install with:\n"
            "  pip install slack-sdk"
        )

    if not team_id:
        error_exit(
            "No Slack workspace configured. Set up with:\n"
            "  ruffly-slack auth add <user-oauth-token>\n\n"
            "Get a user token from: https://api.slack.com/apps\n"
            "Required scopes: channels:read, channels:history, chat:write,\n"
            "  users:read, reactions:read, reactions:write, search:read,\n"
            "  im:read, im:history, im:write, groups:read, groups:history"
        )

    token = get_workspace_token(team_id)
    if not token:
        error_exit(f"Token not found for workspace {team_id}. Run: ruffly-slack auth add <token>")

    _slack_client = WebClient(token=token)
    _current_workspace_id = team_id

    return _slack_client


def handle_api_error(error) -> None:
    """Handle Slack API errors with user-friendly messages."""
    message = str(error)

    if "channel_not_found" in message:
        error_exit("Channel not found. Check the channel ID or name.")
    elif "not_in_channel" in message:
        error_exit("You are not a member of this channel.")
    elif "invalid_auth" in message or "token_revoked" in message:
        error_exit(
            "Authentication failed. Token may be invalid or revoked.\n"
            "Run: ruffly-slack auth setup <token>  # Set up new token"
        )
    elif "missing_scope" in message:
        error_exit(f"Missing permission scope: {message}")
    elif "ratelimited" in message:
        error_exit("Rate limited. Please wait and try again.")
    else:
        error_exit(f"Slack API error: {message}")


def format_timestamp(ts: str) -> str:
    """Format Slack timestamp to ISO format."""
    try:
        dt = datetime.fromtimestamp(float(ts))
        return dt.isoformat()
    except (ValueError, TypeError):
        return ts


def format_message(message: dict, include_user_info: bool = False) -> dict:
    """Format a message for output."""
    result = {
        "ts": message.get("ts"),
        "timestamp": format_timestamp(message.get("ts", "")),
        "user": message.get("user"),
        "text": message.get("text"),
        "type": message.get("type"),
        "subtype": message.get("subtype"),
        "thread_ts": message.get("thread_ts"),
        "reply_count": message.get("reply_count"),
        "reactions": [
            {"name": r.get("name"), "count": r.get("count")}
            for r in message.get("reactions", [])
        ] if message.get("reactions") else None,
        "attachments": message.get("attachments"),
        "blocks": message.get("blocks"),
        "files": [
            {"id": f.get("id"), "name": f.get("name"), "url": f.get("url_private")}
            for f in message.get("files", [])
        ] if message.get("files") else None,
    }

    if include_user_info and message.get("user_profile"):
        result["user_name"] = message["user_profile"].get("display_name") or message["user_profile"].get("real_name")

    return result


def format_channel(channel: dict) -> dict:
    """Format a channel for output."""
    return {
        "id": channel.get("id"),
        "name": channel.get("name"),
        "is_channel": channel.get("is_channel"),
        "is_private": channel.get("is_private"),
        "is_member": channel.get("is_member"),
        "is_archived": channel.get("is_archived"),
        "topic": channel.get("topic", {}).get("value"),
        "purpose": channel.get("purpose", {}).get("value"),
        "num_members": channel.get("num_members"),
        "created": channel.get("created"),
    }


def fetch_all_channels(
    client,
    types: str = "public_channel",
    exclude_archived: bool = False,
    limit: int | None = None,
) -> list[dict]:
    """Fetch all channels with automatic pagination.

    Args:
        client: Slack WebClient instance
        types: Channel types to fetch (comma-separated)
        exclude_archived: Whether to exclude archived channels
        limit: Maximum number of channels to return (None = all)

    Returns:
        List of channel dictionaries
    """
    all_channels = []
    cursor = None
    page_size = 200  # Slack API max is 1000, but 200 is more reliable

    while True:
        params: dict[str, Any] = {
            "types": types,
            "limit": page_size,
            "exclude_archived": exclude_archived,
        }
        if cursor:
            params["cursor"] = cursor

        result = client.conversations_list(**params)
        channels = result.get("channels", [])
        all_channels.extend(channels)

        # Check if we've reached the user's limit
        if limit and len(all_channels) >= limit:
            all_channels = all_channels[:limit]
            break

        # Check for more pages
        cursor = result.get("response_metadata", {}).get("next_cursor")
        if not cursor:
            break

    return all_channels


def format_user(user: dict) -> dict:
    """Format a user for output."""
    profile = user.get("profile", {})
    return {
        "id": user.get("id"),
        "name": user.get("name"),
        "real_name": user.get("real_name") or profile.get("real_name"),
        "display_name": profile.get("display_name"),
        "email": profile.get("email"),
        "title": profile.get("title"),
        "status_text": profile.get("status_text"),
        "status_emoji": profile.get("status_emoji"),
        "is_admin": user.get("is_admin"),
        "is_bot": user.get("is_bot"),
        "timezone": user.get("tz"),
    }


def resolve_channel(channel_ref: str) -> str:
    """Resolve channel name to ID if needed.

    Paginates through all channels to find matches, ensuring channels
    are found even in large workspaces with 500+ channels.
    """
    if channel_ref.startswith("C") or channel_ref.startswith("G") or channel_ref.startswith("D"):
        return channel_ref

    # Try to find channel by name with full pagination
    client = get_slack_client()
    name = channel_ref.lstrip("#")

    try:
        # Fetch all channels with pagination
        channels = fetch_all_channels(
            client,
            types="public_channel,private_channel",
            exclude_archived=False,
            limit=None,  # No limit - fetch all
        )
        for channel in channels:
            if channel.get("name") == name:
                return channel.get("id")
    except Exception:
        pass

    return channel_ref


# ============================================================================
# CLI Commands
# ============================================================================

@click.group()
@click.version_option()
@click.option("--workspace", "-w", "workspace_name", help="Target workspace (name or ID)")
def cli(workspace_name: str | None):
    """Slack CLI for messaging and workspace management.

    Send messages, read channels, and manage Slack as the current user.
    Supports multiple workspaces - use -w to target a specific workspace.
    """
    global _cli_workspace_override
    _cli_workspace_override = workspace_name


# Add update check after commands complete
add_update_check_to_cli(cli)


# ----------------------------------------------------------------------------
# Auth commands
# ----------------------------------------------------------------------------

@cli.group()
def auth():
    """Authentication and workspace management commands."""
    pass


@auth.command("add")
@click.argument("token")
def auth_add(token: str):
    """Add a Slack workspace using a user OAuth token.

    Automatically detects workspace info from the token.
    The first workspace added becomes the default.

    Get a user token from https://api.slack.com/apps:
    1. Create an app or use existing
    2. Go to OAuth & Permissions
    3. Add User Token Scopes (not Bot Token Scopes):
       channels:read, channels:history, chat:write, users:read,
       reactions:read, reactions:write, search:read, im:read,
       im:history, im:write, groups:read, groups:history
    4. Install to workspace
    5. Copy the User OAuth Token (starts with xoxp-)
    """
    if not token.startswith("xoxp-"):
        error_exit(
            "Invalid token format. User OAuth tokens start with 'xoxp-'\n"
            "Bot tokens (xoxb-) won't work for acting as a user."
        )

    # Validate token and get workspace info from Slack
    try:
        from slack_sdk import WebClient
        temp_client = WebClient(token=token)
        result = temp_client.auth_test()
    except ImportError:
        error_exit("slack-sdk not installed. Install with: pip install slack-sdk")
    except Exception as e:
        error_exit(f"Token validation failed: {e}")

    team_id = result.get("team_id")
    team_name = result.get("team")
    user_name = result.get("user")
    user_id = result.get("user_id")

    if not team_id:
        error_exit("Could not determine workspace from token")

    # Store workspace info
    workspace_info = {
        "team_id": team_id,
        "team": team_name,
        "user": user_name,
        "user_id": user_id,
        "url": result.get("url"),
    }
    set_credential(f"{CREDENTIAL_WORKSPACE_PREFIX}{team_id}", json.dumps(workspace_info))

    # Store token
    set_credential(f"{CREDENTIAL_TOKEN_PREFIX}{team_id}", token)

    # Add to registry
    add_workspace_to_registry(team_id)

    # Set as default if this is the first workspace
    if not get_default_workspace():
        set_default_workspace(team_id)
        workspace_info["is_default"] = True

    output({
        "added": True,
        "workspace": workspace_info,
        "message": f"Workspace '{team_name}' added successfully",
    })


@auth.command("list")
def auth_list():
    """List all configured Slack workspaces."""
    workspaces = get_workspace_list()
    default_id = get_default_workspace()

    workspaces_output = []
    for ws in workspaces:
        ws_info = {
            "team_id": ws.get("team_id"),
            "team": ws.get("team"),
            "user": ws.get("user"),
            "user_id": ws.get("user_id"),
            "url": ws.get("url"),
            "is_default": ws.get("team_id") == default_id,
        }
        workspaces_output.append(ws_info)

    output({
        "workspaces": workspaces_output,
        "count": len(workspaces_output),
        "default": default_id,
    })


@auth.command("use")
@click.argument("workspace")
def auth_use(workspace: str):
    """Set the default workspace.

    WORKSPACE can be the workspace name or team ID.
    """
    ws = find_workspace_by_name_or_id(workspace)
    if not ws:
        error_exit(f"Workspace '{workspace}' not found. Run: ruffly-slack auth list")

    team_id = ws.get("team_id")
    set_default_workspace(team_id)

    output({
        "switched": True,
        "workspace": ws,
        "message": f"Default workspace set to '{ws.get('team')}'",
    })


@auth.command("remove")
@click.argument("workspace")
@confirm_option
@force_option
def auth_remove(workspace: str, confirm: bool, force: bool):
    """Remove a workspace and its credentials.

    WORKSPACE can be the workspace name or team ID.
    """
    ws = find_workspace_by_name_or_id(workspace)
    if not ws:
        error_exit(f"Workspace '{workspace}' not found. Run: ruffly-slack auth list")

    team_id = ws.get("team_id")
    team_name = ws.get("team", team_id)

    items = [{"id": team_id, "name": team_name, "type": "workspace"}]

    blocked = run_safety_checks(
        operation="remove",
        resource_type="workspace",
        tool="ruffly-slack",
        affected_items=items,
        dry_run=False,
        confirm=confirm,
        force=force,
    )
    if blocked:
        output(blocked)
        sys.exit(2 if blocked.get("status") else 0)

    # Remove credentials
    delete_credential(f"{CREDENTIAL_TOKEN_PREFIX}{team_id}")
    delete_credential(f"{CREDENTIAL_WORKSPACE_PREFIX}{team_id}")
    remove_workspace_from_registry(team_id)

    # Update default if needed
    if get_default_workspace() == team_id:
        workspaces = get_workspace_list()
        if workspaces:
            set_default_workspace(workspaces[0].get("team_id"))
        else:
            delete_credential(CREDENTIAL_DEFAULT)

    output(format_destructive_result("remove", "workspace", items))


@auth.command("status")
def auth_status():
    """Check authentication status for current workspace."""
    team_id = get_active_workspace_id(_cli_workspace_override)

    if not team_id:
        output({
            "configured": False,
            "message": "No workspace configured. Run: ruffly-slack auth add <token>",
        })
        return

    ws_info = get_workspace_info(team_id)
    token = get_workspace_token(team_id)

    if not token:
        output({
            "configured": True,
            "ready": False,
            "workspace": ws_info,
            "error": "Token not found",
        })
        return

    # Test the token
    try:
        from slack_sdk import WebClient
        client = WebClient(token=token)
        result = client.auth_test()

        output({
            "configured": True,
            "ready": True,
            "workspace": {
                "team_id": result.get("team_id"),
                "team": result.get("team"),
                "user": result.get("user"),
                "user_id": result.get("user_id"),
                "url": result.get("url"),
            },
            "is_default": team_id == get_default_workspace(),
        })
    except Exception as e:
        output({
            "configured": True,
            "ready": False,
            "workspace": ws_info,
            "error": str(e),
        })


# ----------------------------------------------------------------------------
# Channels commands
# ----------------------------------------------------------------------------

@cli.group()
def channels():
    """Manage channels."""
    pass


@channels.command("list")
@click.option("--type", "-t", "channel_type", default="public",
              type=click.Choice(["public", "private", "im", "mpim", "all"]),
              help="Channel type")
@click.option("--limit", "-n", default=100, help="Maximum number of channels (ignored if --all)")
@click.option("--all", "-a", "fetch_all", is_flag=True, help="Fetch ALL channels with pagination")
@click.option("--exclude-archived", is_flag=True, help="Exclude archived channels")
@click.option("--no-cache", is_flag=True, help="Bypass cache")
def channels_list(channel_type: str, limit: int, fetch_all: bool, exclude_archived: bool, no_cache: bool):
    """List channels.

    By default returns up to 100 channels. Use --all to fetch all channels
    with automatic pagination (may take longer for large workspaces).
    """
    # Determine effective limit
    effective_limit = None if fetch_all else limit

    # Build cache key from params
    cache_key = f"channels_list_{channel_type}_{effective_limit}_{exclude_archived}"

    # Check cache first
    if not no_cache:
        cached = cache.get(cache_key)
        if cached is not None:
            output(cached)
            return

    try:
        client = get_slack_client()

        type_map = {
            "public": "public_channel",
            "private": "private_channel",
            "im": "im",
            "mpim": "mpim",
            "all": "public_channel,private_channel,mpim,im",
        }

        # Use paginated fetch to get all requested channels
        channels = fetch_all_channels(
            client,
            types=type_map.get(channel_type, "public_channel"),
            exclude_archived=exclude_archived,
            limit=effective_limit,
        )

        channels_data = [format_channel(c) for c in channels]

        result_data = {
            "channels": channels_data,
            "count": len(channels_data),
            "paginated": True,
        }

        # Cache results
        cache.set(cache_key, result_data, TTL_CHANNELS)

        output(result_data)
    except Exception as e:
        handle_api_error(e)


@channels.command("info")
@click.argument("channel")
def channels_info(channel: str):
    """Get channel information."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        result = client.conversations_info(channel=channel_id)

        output(format_channel(result.get("channel", {})))
    except Exception as e:
        handle_api_error(e)


@channels.command("history")
@click.argument("channel")
@click.option("--limit", "-n", default=20, help="Maximum number of messages")
@click.option("--oldest", help="Start of time range (timestamp)")
@click.option("--latest", help="End of time range (timestamp)")
def channels_history(channel: str, limit: int, oldest: Optional[str], latest: Optional[str]):
    """Get channel message history."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        params: dict[str, Any] = {
            "channel": channel_id,
            "limit": limit,
        }

        if oldest:
            params["oldest"] = oldest
        if latest:
            params["latest"] = latest

        result = client.conversations_history(**params)

        messages_data = [format_message(m) for m in result.get("messages", [])]

        output({
            "channel": channel_id,
            "messages": messages_data,
            "count": len(messages_data),
            "has_more": result.get("has_more", False),
        })
    except Exception as e:
        handle_api_error(e)


@channels.command("join")
@click.argument("channel")
def channels_join(channel: str):
    """Join a channel."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        result = client.conversations_join(channel=channel_id)

        output({
            "joined": True,
            "channel": format_channel(result.get("channel", {})),
        })
    except Exception as e:
        handle_api_error(e)


@channels.command("leave")
@click.argument("channel")
def channels_leave(channel: str):
    """Leave a channel."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        client.conversations_leave(channel=channel_id)

        output({
            "left": True,
            "channel": channel_id,
        })
    except Exception as e:
        handle_api_error(e)


@channels.command("members")
@click.argument("channel")
@click.option("--limit", "-n", default=100, help="Maximum number of members")
def channels_members(channel: str, limit: int):
    """List channel members."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        result = client.conversations_members(channel=channel_id, limit=limit)
        member_ids = result.get("members", [])

        # Get user info for each member
        members_data = []
        for user_id in member_ids[:limit]:
            try:
                user_result = client.users_info(user=user_id)
                members_data.append(format_user(user_result.get("user", {})))
            except Exception:
                members_data.append({"id": user_id})

        output({
            "channel": channel_id,
            "members": members_data,
            "count": len(members_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Messages commands
# ----------------------------------------------------------------------------

@cli.group()
def messages():
    """Send and manage messages."""
    pass


@messages.command("send")
@click.argument("channel")
@click.argument("text")
@click.option("--thread", "-t", "thread_ts", help="Thread timestamp to reply to")
@click.option("--unfurl-links/--no-unfurl-links", default=True, help="Unfurl links")
@click.option("--unfurl-media/--no-unfurl-media", default=True, help="Unfurl media")
def messages_send(channel: str, text: str, thread_ts: Optional[str], unfurl_links: bool, unfurl_media: bool):
    """Send a message to a channel or user.

    Automatically converts Markdown to Slack mrkdwn format.
    """
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        # Convert Markdown to Slack mrkdwn
        mrkdwn_text = markdown_to_mrkdwn(text)

        params: dict[str, Any] = {
            "channel": channel_id,
            "text": mrkdwn_text,
            "unfurl_links": unfurl_links,
            "unfurl_media": unfurl_media,
        }

        if thread_ts:
            params["thread_ts"] = thread_ts

        result = client.chat_postMessage(**params)

        log_operation(
            service="slack",
            operation="create",
            resource_type="message",
            resource_id=result.get("ts"),
            details={"channel": channel_id},
        )

        output({
            "sent": True,
            "channel": result.get("channel"),
            "ts": result.get("ts"),
            "timestamp": format_timestamp(result.get("ts", "")),
            "text": text,
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("update")
@click.argument("channel")
@click.argument("ts")
@click.argument("text")
def messages_update(channel: str, ts: str, text: str):
    """Update a message.

    Automatically converts Markdown to Slack mrkdwn format.
    """
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        # Convert Markdown to Slack mrkdwn
        mrkdwn_text = markdown_to_mrkdwn(text)

        result = client.chat_update(
            channel=channel_id,
            ts=ts,
            text=mrkdwn_text
        )

        log_operation(
            service="slack",
            operation="update",
            resource_type="message",
            resource_id=ts,
            details={"channel": channel_id},
        )

        output({
            "updated": True,
            "channel": result.get("channel"),
            "ts": result.get("ts"),
            "text": text,
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("delete")
@click.argument("channel")
@click.argument("ts")
@dry_run_option
@confirm_option
@force_option
def messages_delete(channel: str, ts: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a message."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        items = [{"id": ts, "channel": channel_id, "type": "message"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="message",
            tool="ruffly-slack",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client.chat_delete(
            channel=channel_id,
            ts=ts
        )

        log_operation(
            service="slack",
            operation="delete",
            resource_type="message",
            resource_id=ts,
            details={"channel": channel_id},
        )

        output(format_destructive_result("delete", "message", items))
    except Exception as e:
        handle_api_error(e)


@messages.command("thread")
@click.argument("channel")
@click.argument("thread_ts")
@click.option("--limit", "-n", default=20, help="Maximum number of replies")
def messages_thread(channel: str, thread_ts: str, limit: int):
    """Get thread replies."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        result = client.conversations_replies(
            channel=channel_id,
            ts=thread_ts,
            limit=limit
        )

        messages_data = [format_message(m) for m in result.get("messages", [])]

        output({
            "channel": channel_id,
            "thread_ts": thread_ts,
            "messages": messages_data,
            "count": len(messages_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Reactions commands
# ----------------------------------------------------------------------------

@cli.group()
def reactions():
    """Manage reactions."""
    pass


@reactions.command("add")
@click.argument("channel")
@click.argument("ts")
@click.argument("emoji")
def reactions_add(channel: str, ts: str, emoji: str):
    """Add a reaction to a message."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        # Remove colons if present
        emoji_name = emoji.strip(":")

        client.reactions_add(
            channel=channel_id,
            timestamp=ts,
            name=emoji_name
        )

        log_operation(
            service="slack",
            operation="create",
            resource_type="reaction",
            resource_id=f"{ts}/{emoji_name}",
            details={"channel": channel_id, "emoji": emoji_name},
        )

        output({
            "added": True,
            "channel": channel_id,
            "ts": ts,
            "emoji": emoji_name,
        })
    except Exception as e:
        handle_api_error(e)


@reactions.command("remove")
@click.argument("channel")
@click.argument("ts")
@click.argument("emoji")
@dry_run_option
@confirm_option
@force_option
def reactions_remove(channel: str, ts: str, emoji: str, dry_run: bool, confirm: bool, force: bool):
    """Remove a reaction from a message."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        emoji_name = emoji.strip(":")

        items = [{"id": f"{ts}/{emoji_name}", "channel": channel_id, "emoji": emoji_name, "type": "reaction"}]

        blocked = run_safety_checks(
            operation="remove",
            resource_type="reaction",
            tool="ruffly-slack",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client.reactions_remove(
            channel=channel_id,
            timestamp=ts,
            name=emoji_name
        )

        log_operation(
            service="slack",
            operation="delete",
            resource_type="reaction",
            resource_id=f"{ts}/{emoji_name}",
            details={"channel": channel_id, "emoji": emoji_name},
        )

        output(format_destructive_result("remove", "reaction", items))
    except Exception as e:
        handle_api_error(e)


@reactions.command("list")
@click.argument("channel")
@click.argument("ts")
def reactions_list(channel: str, ts: str):
    """List reactions on a message."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        result = client.reactions_get(
            channel=channel_id,
            timestamp=ts
        )

        message = result.get("message", {})
        reactions_data = [
            {"name": r.get("name"), "count": r.get("count"), "users": r.get("users")}
            for r in message.get("reactions", [])
        ]

        output({
            "channel": channel_id,
            "ts": ts,
            "reactions": reactions_data,
            "count": len(reactions_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Users commands
# ----------------------------------------------------------------------------

@cli.group()
def users():
    """Manage users."""
    pass


@users.command("list")
@click.option("--limit", "-n", default=100, help="Maximum number of users")
@click.option("--no-cache", is_flag=True, help="Bypass cache")
def users_list(limit: int, no_cache: bool):
    """List workspace users."""
    # Build cache key from params
    cache_key = f"users_list_{limit}"

    # Check cache first
    if not no_cache:
        cached = cache.get(cache_key)
        if cached is not None:
            output(cached)
            return

    try:
        client = get_slack_client()

        result = client.users_list(limit=limit)

        users_data = [
            format_user(u) for u in result.get("members", [])
            if not u.get("deleted") and not u.get("is_bot")
        ]

        result_data = {
            "users": users_data,
            "count": len(users_data),
        }

        # Cache results
        cache.set(cache_key, result_data, TTL_USERS)

        output(result_data)
    except Exception as e:
        handle_api_error(e)


@users.command("info")
@click.argument("user_id")
def users_info(user_id: str):
    """Get user information."""
    try:
        client = get_slack_client()

        result = client.users_info(user=user_id)

        output(format_user(result.get("user", {})))
    except Exception as e:
        handle_api_error(e)


@users.command("lookup")
@click.argument("email")
def users_lookup(email: str):
    """Look up user by email."""
    try:
        client = get_slack_client()

        result = client.users_lookupByEmail(email=email)

        output(format_user(result.get("user", {})))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Status commands
# ----------------------------------------------------------------------------

@cli.group()
def status():
    """Manage your status."""
    pass


@status.command("get")
def status_get():
    """Get your current status."""
    try:
        client = get_slack_client()

        # Get current user
        auth = client.auth_test()
        user_id = auth.get("user_id")

        result = client.users_info(user=user_id)
        profile = result.get("user", {}).get("profile", {})

        output({
            "status_text": profile.get("status_text"),
            "status_emoji": profile.get("status_emoji"),
            "status_expiration": profile.get("status_expiration"),
        })
    except Exception as e:
        handle_api_error(e)


@status.command("set")
@click.argument("text")
@click.option("--emoji", "-e", help="Status emoji (e.g., :coffee:)")
@click.option("--expiration", "-x", type=int, help="Expiration time (Unix timestamp)")
def status_set(text: str, emoji: Optional[str], expiration: Optional[int]):
    """Set your status."""
    try:
        client = get_slack_client()

        profile: dict[str, Any] = {
            "status_text": text,
        }

        if emoji:
            profile["status_emoji"] = emoji

        if expiration:
            profile["status_expiration"] = expiration

        client.users_profile_set(profile=profile)

        log_operation(
            service="slack",
            operation="update",
            resource_type="status",
            details={"status_text": text, "status_emoji": emoji},
        )

        output({
            "set": True,
            "status_text": text,
            "status_emoji": emoji,
        })
    except Exception as e:
        handle_api_error(e)


@status.command("clear")
@dry_run_option
@confirm_option
@force_option
def status_clear(dry_run: bool, confirm: bool, force: bool):
    """Clear your status."""
    try:
        items = [{"id": "current-user-status", "type": "status"}]

        blocked = run_safety_checks(
            operation="clear",
            resource_type="status",
            tool="ruffly-slack",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_slack_client()

        client.users_profile_set(profile={
            "status_text": "",
            "status_emoji": "",
        })

        log_operation(
            service="slack",
            operation="delete",
            resource_type="status",
        )

        output(format_destructive_result("clear", "status", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Search command
# ----------------------------------------------------------------------------

@cli.command("search")
@click.argument("query")
@click.option("--type", "-t", "search_type", default="messages",
              type=click.Choice(["messages", "files"]),
              help="Search type")
@click.option("--limit", "-n", default=20, help="Maximum number of results")
@click.option("--sort", "-s", default="timestamp",
              type=click.Choice(["timestamp", "score"]),
              help="Sort order")
def search(query: str, search_type: str, limit: int, sort: str):
    """Search messages or files."""
    try:
        client = get_slack_client()

        if search_type == "messages":
            result = client.search_messages(
                query=query,
                count=limit,
                sort=sort
            )

            matches = result.get("messages", {}).get("matches", [])
            results_data = [
                {
                    "channel": m.get("channel", {}).get("name"),
                    "channel_id": m.get("channel", {}).get("id"),
                    "user": m.get("user"),
                    "username": m.get("username"),
                    "text": m.get("text"),
                    "ts": m.get("ts"),
                    "timestamp": format_timestamp(m.get("ts", "")),
                    "permalink": m.get("permalink"),
                }
                for m in matches
            ]
        else:
            result = client.search_files(
                query=query,
                count=limit,
                sort=sort
            )

            matches = result.get("files", {}).get("matches", [])
            results_data = [
                {
                    "id": f.get("id"),
                    "name": f.get("name"),
                    "title": f.get("title"),
                    "filetype": f.get("filetype"),
                    "user": f.get("user"),
                    "created": f.get("created"),
                    "url": f.get("url_private"),
                    "permalink": f.get("permalink"),
                }
                for f in matches
            ]

        output({
            "query": query,
            "type": search_type,
            "results": results_data,
            "count": len(results_data),
            "total": result.get(search_type, {}).get("total", 0),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# DM commands
# ----------------------------------------------------------------------------

@cli.group()
def dm():
    """Direct messages."""
    pass


@dm.command("open")
@click.argument("user_id")
def dm_open(user_id: str):
    """Open a DM conversation with a user."""
    try:
        client = get_slack_client()

        result = client.conversations_open(users=[user_id])

        channel = result.get("channel", {})
        output({
            "opened": True,
            "channel_id": channel.get("id"),
            "user": user_id,
        })
    except Exception as e:
        handle_api_error(e)


@dm.command("send")
@click.argument("user_id")
@click.argument("text")
def dm_send(user_id: str, text: str):
    """Send a direct message to a user.

    Automatically converts Markdown to Slack mrkdwn format.
    """
    try:
        client = get_slack_client()

        # Convert Markdown to Slack mrkdwn
        mrkdwn_text = markdown_to_mrkdwn(text)

        # Open DM channel
        dm_result = client.conversations_open(users=[user_id])
        channel_id = dm_result.get("channel", {}).get("id")

        # Send message
        result = client.chat_postMessage(
            channel=channel_id,
            text=mrkdwn_text
        )

        log_operation(
            service="slack",
            operation="create",
            resource_type="dm",
            resource_id=result.get("ts"),
            details={"channel": channel_id, "user": user_id},
        )

        output({
            "sent": True,
            "channel": result.get("channel"),
            "ts": result.get("ts"),
            "user": user_id,
            "text": text,
        })
    except Exception as e:
        handle_api_error(e)


@dm.command("history")
@click.argument("user_id")
@click.option("--limit", "-n", default=20, help="Maximum number of messages")
def dm_history(user_id: str, limit: int):
    """Get DM history with a user."""
    try:
        client = get_slack_client()

        # Open DM channel
        dm_result = client.conversations_open(users=[user_id])
        channel_id = dm_result.get("channel", {}).get("id")

        # Get history
        result = client.conversations_history(
            channel=channel_id,
            limit=limit
        )

        messages_data = [format_message(m) for m in result.get("messages", [])]

        output({
            "user": user_id,
            "channel": channel_id,
            "messages": messages_data,
            "count": len(messages_data),
        })
    except Exception as e:
        handle_api_error(e)


@dm.command("recent")
@click.option("--since", "-s", required=True,
              help="Show DMs since this time (e.g., '2 hours ago', 'yesterday', '2025-01-14 09:00')")
@click.option("--limit", "-n", default=50, help="Max messages per conversation")
def dm_recent(since: str, limit: int):
    """List all DMs since a specific time.

    Shows all direct message conversations with activity since the specified time,
    grouped by conversation with user names.

    Examples:
        ruffly-slack dm recent --since "2 hours ago"
        ruffly-slack dm recent --since yesterday
        ruffly-slack dm recent --since "2025-01-14 09:00"
        ruffly-slack dm recent -s "monday 9am" -n 100
    """
    try:
        from dateparser import parse as parse_date
    except ImportError:
        error_exit("dateparser not installed. Run: pip install dateparser")

    # Parse the since time
    parsed_time = parse_date(since)
    if not parsed_time:
        error_exit(f"Could not parse time: {since}")

    since_ts = str(parsed_time.timestamp())

    try:
        client = get_slack_client()

        # Get all IM channels (DMs)
        im_channels = fetch_all_channels(
            client,
            types="im",
            exclude_archived=True,
            limit=None,
        )

        # Build a user cache for looking up names
        user_cache: dict[str, str] = {}

        def get_user_name(user_id: str) -> str:
            if user_id not in user_cache:
                try:
                    user_info = client.users_info(user=user_id)
                    user = user_info.get("user", {})
                    user_cache[user_id] = (
                        user.get("profile", {}).get("display_name") or
                        user.get("profile", {}).get("real_name") or
                        user.get("name") or
                        user_id
                    )
                except Exception:
                    user_cache[user_id] = user_id
            return user_cache[user_id]

        # Collect DMs with activity since the specified time
        conversations = []
        total_messages = 0

        for im in im_channels:
            channel_id = im.get("id")
            other_user_id = im.get("user")

            try:
                # Get messages since the specified time
                result = client.conversations_history(
                    channel=channel_id,
                    oldest=since_ts,
                    limit=limit,
                )

                messages = result.get("messages", [])
                if not messages:
                    continue

                # Get the other user's name
                user_name = get_user_name(other_user_id) if other_user_id else "Unknown"

                # Format messages with sender names
                formatted_messages = []
                for msg in messages:
                    sender_id = msg.get("user")
                    formatted_msg = format_message(msg)
                    formatted_msg["sender_name"] = get_user_name(sender_id) if sender_id else "Unknown"
                    formatted_messages.append(formatted_msg)

                conversations.append({
                    "channel_id": channel_id,
                    "user_id": other_user_id,
                    "user_name": user_name,
                    "message_count": len(messages),
                    "messages": formatted_messages,
                })
                total_messages += len(messages)

            except Exception:
                # Skip channels that error
                continue

        # Sort by most recent activity (first message in each conversation)
        conversations.sort(
            key=lambda c: c["messages"][0]["ts"] if c["messages"] else "0",
            reverse=True
        )

        output({
            "since": since,
            "since_parsed": parsed_time.isoformat(),
            "conversations": conversations,
            "conversation_count": len(conversations),
            "total_messages": total_messages,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Reminders commands
# ----------------------------------------------------------------------------

@cli.group()
def reminders():
    """Manage reminders."""
    pass


@reminders.command("list")
def reminders_list():
    """List your reminders."""
    try:
        client = get_slack_client()

        result = client.reminders_list()

        reminders_data = [
            {
                "id": r.get("id"),
                "text": r.get("text"),
                "user": r.get("user"),
                "time": r.get("time"),
                "complete_ts": r.get("complete_ts"),
            }
            for r in result.get("reminders", [])
        ]

        output({
            "reminders": reminders_data,
            "count": len(reminders_data),
        })
    except Exception as e:
        handle_api_error(e)


@reminders.command("add")
@click.argument("text")
@click.argument("time")
@click.option("--user", "-u", help="User to remind (default: yourself)")
def reminders_add(text: str, time: str, user: Optional[str]):
    """Create a reminder.

    TIME can be: Unix timestamp, natural language ("in 20 minutes"),
    or specific time ("tomorrow at 9am").
    """
    try:
        client = get_slack_client()

        params: dict[str, Any] = {
            "text": text,
            "time": time,
        }

        if user:
            params["user"] = user

        result = client.reminders_add(**params)

        reminder = result.get("reminder", {})

        log_operation(
            service="slack",
            operation="create",
            resource_type="reminder",
            resource_id=reminder.get("id"),
            details={"text": text, "time": time},
        )

        output({
            "created": True,
            "reminder_id": reminder.get("id"),
            "text": reminder.get("text"),
            "time": reminder.get("time"),
        })
    except Exception as e:
        handle_api_error(e)


@reminders.command("delete")
@click.argument("reminder_id")
@dry_run_option
@confirm_option
@force_option
def reminders_delete(reminder_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a reminder."""
    try:
        items = [{"id": reminder_id, "type": "reminder"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="reminder",
            tool="ruffly-slack",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_slack_client()

        client.reminders_delete(reminder=reminder_id)

        log_operation(
            service="slack",
            operation="delete",
            resource_type="reminder",
            resource_id=reminder_id,
        )

        output(format_destructive_result("delete", "reminder", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Files commands
# ----------------------------------------------------------------------------

@cli.group()
def files():
    """Upload and manage files."""
    pass


@files.command("upload")
@click.argument("file_path", type=click.Path(exists=True))
@click.option("--channels", "-c", multiple=True, help="Channel(s) to share the file with")
@click.option("--title", "-t", help="Title of the file")
@click.option("--comment", "-m", help="Initial comment about the file")
@click.option("--thread", "thread_ts", help="Thread timestamp to share in")
def files_upload(file_path: str, channels: tuple, title: Optional[str], comment: Optional[str], thread_ts: Optional[str]):
    """Upload a file to Slack."""
    try:
        client = get_slack_client()

        params: dict[str, Any] = {
            "file": file_path,
        }

        if channels:
            channel_ids = [resolve_channel(c) for c in channels]
            params["channels"] = ",".join(channel_ids)

        if title:
            params["title"] = title

        if comment:
            params["initial_comment"] = comment

        if thread_ts:
            params["thread_ts"] = thread_ts

        result = client.files_upload_v2(**params)

        file_info = result.get("file", {})

        log_operation(
            service="slack",
            operation="create",
            resource_type="file",
            resource_id=file_info.get("id"),
            details={"name": file_info.get("name"), "channels": list(channels) if channels else None},
        )

        output({
            "uploaded": True,
            "id": file_info.get("id"),
            "name": file_info.get("name"),
            "title": file_info.get("title"),
            "mimetype": file_info.get("mimetype"),
            "size": file_info.get("size"),
            "url": file_info.get("url_private"),
            "permalink": file_info.get("permalink"),
        })
    except Exception as e:
        handle_api_error(e)


@files.command("list")
@click.option("--channel", "-c", help="Filter by channel")
@click.option("--user", "-u", help="Filter by user")
@click.option("--type", "-t", "file_type", help="Filter by type (images, docs, etc.)")
@click.option("--limit", "-n", default=20, help="Maximum number of files")
def files_list(channel: Optional[str], user: Optional[str], file_type: Optional[str], limit: int):
    """List files."""
    try:
        client = get_slack_client()

        params: dict[str, Any] = {
            "count": limit,
        }

        if channel:
            params["channel"] = resolve_channel(channel)

        if user:
            params["user"] = user

        if file_type:
            params["types"] = file_type

        result = client.files_list(**params)

        files_data = [
            {
                "id": f.get("id"),
                "name": f.get("name"),
                "title": f.get("title"),
                "mimetype": f.get("mimetype"),
                "filetype": f.get("filetype"),
                "size": f.get("size"),
                "user": f.get("user"),
                "created": f.get("created"),
                "url": f.get("url_private"),
                "permalink": f.get("permalink"),
            }
            for f in result.get("files", [])
        ]

        output({
            "files": files_data,
            "count": len(files_data),
        })
    except Exception as e:
        handle_api_error(e)


@files.command("info")
@click.argument("file_id")
def files_info(file_id: str):
    """Get file information."""
    try:
        client = get_slack_client()

        result = client.files_info(file=file_id)

        f = result.get("file", {})
        output({
            "id": f.get("id"),
            "name": f.get("name"),
            "title": f.get("title"),
            "mimetype": f.get("mimetype"),
            "filetype": f.get("filetype"),
            "size": f.get("size"),
            "user": f.get("user"),
            "created": f.get("created"),
            "url": f.get("url_private"),
            "permalink": f.get("permalink"),
            "channels": f.get("channels"),
            "shares": f.get("shares"),
        })
    except Exception as e:
        handle_api_error(e)


@files.command("delete")
@click.argument("file_id")
@dry_run_option
@confirm_option
@force_option
def files_delete(file_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a file."""
    try:
        items = [{"id": file_id, "type": "file"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="file",
            tool="ruffly-slack",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client = get_slack_client()

        client.files_delete(file=file_id)

        log_operation(
            service="slack",
            operation="delete",
            resource_type="file",
            resource_id=file_id,
        )

        output(format_destructive_result("delete", "file", items))
    except Exception as e:
        handle_api_error(e)


@files.command("share")
@click.argument("file_id")
@click.argument("channel")
def files_share(file_id: str, channel: str):
    """Share a file to a channel."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        # Use chat.postMessage with file reference
        result = client.files_sharedPublicURL(file=file_id)

        # Actually share by posting to channel
        client.chat_postMessage(
            channel=channel_id,
            text=f"<{result.get('file', {}).get('permalink', '')}|{result.get('file', {}).get('name', 'File')}>",
        )

        log_operation(
            service="slack",
            operation="update",
            resource_type="file",
            resource_id=file_id,
            details={"shared_to": channel_id},
        )

        output({
            "shared": True,
            "file_id": file_id,
            "channel": channel_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Channel Management commands (create, archive, rename, topic, purpose)
# ----------------------------------------------------------------------------

@channels.command("create")
@click.argument("name")
@click.option("--private", "-p", is_flag=True, help="Create as private channel")
def channels_create(name: str, private: bool):
    """Create a new channel."""
    try:
        client = get_slack_client()

        result = client.conversations_create(
            name=name,
            is_private=private
        )

        channel_data = result.get("channel", {})

        log_operation(
            service="slack",
            operation="create",
            resource_type="channel",
            resource_id=channel_data.get("id"),
            details={"name": name, "is_private": private},
        )

        output({
            "created": True,
            "channel": format_channel(channel_data),
        })
    except Exception as e:
        handle_api_error(e)


@channels.command("archive")
@click.argument("channel")
@dry_run_option
@confirm_option
@force_option
def channels_archive(channel: str, dry_run: bool, confirm: bool, force: bool):
    """Archive a channel."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        items = [{"id": channel_id, "type": "channel"}]

        blocked = run_safety_checks(
            operation="archive",
            resource_type="channel",
            tool="ruffly-slack",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client.conversations_archive(channel=channel_id)

        log_operation(
            service="slack",
            operation="update",
            resource_type="channel",
            resource_id=channel_id,
            details={"archived": True},
        )

        output(format_destructive_result("archive", "channel", items))
    except Exception as e:
        handle_api_error(e)


@channels.command("unarchive")
@click.argument("channel")
def channels_unarchive(channel: str):
    """Unarchive a channel."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        client.conversations_unarchive(channel=channel_id)

        log_operation(
            service="slack",
            operation="update",
            resource_type="channel",
            resource_id=channel_id,
            details={"archived": False},
        )

        output({
            "unarchived": True,
            "channel": channel_id,
        })
    except Exception as e:
        handle_api_error(e)


@channels.command("rename")
@click.argument("channel")
@click.argument("new_name")
def channels_rename(channel: str, new_name: str):
    """Rename a channel."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        result = client.conversations_rename(
            channel=channel_id,
            name=new_name
        )

        log_operation(
            service="slack",
            operation="update",
            resource_type="channel",
            resource_id=channel_id,
            details={"new_name": new_name},
        )

        output({
            "renamed": True,
            "channel": format_channel(result.get("channel", {})),
        })
    except Exception as e:
        handle_api_error(e)


@channels.command("set-topic")
@click.argument("channel")
@click.argument("topic")
def channels_set_topic(channel: str, topic: str):
    """Set channel topic."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        result = client.conversations_setTopic(
            channel=channel_id,
            topic=topic
        )

        log_operation(
            service="slack",
            operation="update",
            resource_type="channel",
            resource_id=channel_id,
            details={"topic": topic},
        )

        output({
            "set": True,
            "channel": channel_id,
            "topic": result.get("topic"),
        })
    except Exception as e:
        handle_api_error(e)


@channels.command("set-purpose")
@click.argument("channel")
@click.argument("purpose")
def channels_set_purpose(channel: str, purpose: str):
    """Set channel purpose."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        result = client.conversations_setPurpose(
            channel=channel_id,
            purpose=purpose
        )

        log_operation(
            service="slack",
            operation="update",
            resource_type="channel",
            resource_id=channel_id,
            details={"purpose": purpose},
        )

        output({
            "set": True,
            "channel": channel_id,
            "purpose": result.get("purpose"),
        })
    except Exception as e:
        handle_api_error(e)


@channels.command("invite")
@click.argument("channel")
@click.argument("user_id")
def channels_invite(channel: str, user_id: str):
    """Invite a user to a channel."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        result = client.conversations_invite(
            channel=channel_id,
            users=user_id
        )

        log_operation(
            service="slack",
            operation="create",
            resource_type="channel_member",
            resource_id=f"{channel_id}/{user_id}",
            details={"channel": channel_id, "user": user_id},
        )

        output({
            "invited": True,
            "channel": format_channel(result.get("channel", {})),
            "user": user_id,
        })
    except Exception as e:
        handle_api_error(e)


@channels.command("kick")
@click.argument("channel")
@click.argument("user_id")
def channels_kick(channel: str, user_id: str):
    """Remove a user from a channel."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        client.conversations_kick(
            channel=channel_id,
            user=user_id
        )

        log_operation(
            service="slack",
            operation="delete",
            resource_type="channel_member",
            resource_id=f"{channel_id}/{user_id}",
            details={"channel": channel_id, "user": user_id},
        )

        output({
            "kicked": True,
            "channel": channel_id,
            "user": user_id,
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Scheduled Messages commands
# ----------------------------------------------------------------------------

@cli.group()
def scheduled():
    """Scheduled messages."""
    pass


@scheduled.command("list")
@click.option("--channel", "-c", help="Filter by channel")
@click.option("--limit", "-n", default=100, help="Maximum number of messages")
def scheduled_list(channel: Optional[str], limit: int):
    """List scheduled messages."""
    try:
        client = get_slack_client()

        params: dict[str, Any] = {
            "limit": limit,
        }

        if channel:
            params["channel"] = resolve_channel(channel)

        result = client.chat_scheduledMessages_list(**params)

        messages_data = [
            {
                "id": m.get("id"),
                "channel_id": m.get("channel_id"),
                "post_at": m.get("post_at"),
                "post_at_date": format_timestamp(str(m.get("post_at", ""))),
                "text": m.get("text"),
            }
            for m in result.get("scheduled_messages", [])
        ]

        output({
            "scheduled_messages": messages_data,
            "count": len(messages_data),
        })
    except Exception as e:
        handle_api_error(e)


@scheduled.command("send")
@click.argument("channel")
@click.argument("text")
@click.argument("post_at", type=int)
@click.option("--thread", "-t", "thread_ts", help="Thread timestamp to reply to")
def scheduled_send(channel: str, text: str, post_at: int, thread_ts: Optional[str]):
    """Schedule a message for later.

    POST_AT is a Unix timestamp for when to post.
    Automatically converts Markdown to Slack mrkdwn format.
    """
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        # Convert Markdown to Slack mrkdwn
        mrkdwn_text = markdown_to_mrkdwn(text)

        params: dict[str, Any] = {
            "channel": channel_id,
            "text": mrkdwn_text,
            "post_at": post_at,
        }

        if thread_ts:
            params["thread_ts"] = thread_ts

        result = client.chat_scheduleMessage(**params)

        log_operation(
            service="slack",
            operation="create",
            resource_type="scheduled_message",
            resource_id=result.get("scheduled_message_id"),
            details={"channel": channel_id, "post_at": post_at},
        )

        output({
            "scheduled": True,
            "scheduled_message_id": result.get("scheduled_message_id"),
            "channel": result.get("channel"),
            "post_at": result.get("post_at"),
            "post_at_date": format_timestamp(str(result.get("post_at", ""))),
            "text": text,
        })
    except Exception as e:
        handle_api_error(e)


@scheduled.command("delete")
@click.argument("channel")
@click.argument("scheduled_message_id")
@dry_run_option
@confirm_option
@force_option
def scheduled_delete(channel: str, scheduled_message_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a scheduled message."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        items = [{"id": scheduled_message_id, "channel": channel_id, "type": "scheduled_message"}]

        blocked = run_safety_checks(
            operation="delete",
            resource_type="scheduled_message",
            tool="ruffly-slack",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client.chat_deleteScheduledMessage(
            channel=channel_id,
            scheduled_message_id=scheduled_message_id
        )

        log_operation(
            service="slack",
            operation="delete",
            resource_type="scheduled_message",
            resource_id=scheduled_message_id,
            details={"channel": channel_id},
        )

        output(format_destructive_result("delete", "scheduled_message", items))
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Rich Message Blocks commands
# ----------------------------------------------------------------------------

@messages.command("send-blocks")
@click.argument("channel")
@click.option("--blocks", "-b", required=True, help="Block Kit blocks as JSON string")
@click.option("--text", "-t", help="Fallback text for notifications")
@click.option("--thread", "thread_ts", help="Thread timestamp to reply to")
def messages_send_blocks(channel: str, blocks: str, text: Optional[str], thread_ts: Optional[str]):
    """Send a message with Block Kit formatting.

    BLOCKS should be a JSON array of Block Kit blocks.

    Example:
        ruffly-slack messages send-blocks general -b '[{"type":"section","text":{"type":"mrkdwn","text":"Hello *world*!"}}]'
    """
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        # Parse blocks JSON
        try:
            blocks_data = json.loads(blocks)
        except json.JSONDecodeError as e:
            error_exit(f"Invalid JSON in blocks: {e}")

        params: dict[str, Any] = {
            "channel": channel_id,
            "blocks": blocks_data,
        }

        if text:
            params["text"] = text
        else:
            # Provide fallback text
            params["text"] = "Message with blocks"

        if thread_ts:
            params["thread_ts"] = thread_ts

        result = client.chat_postMessage(**params)

        log_operation(
            service="slack",
            operation="create",
            resource_type="message",
            resource_id=result.get("ts"),
            details={"channel": channel_id, "has_blocks": True},
        )

        output({
            "sent": True,
            "channel": result.get("channel"),
            "ts": result.get("ts"),
            "timestamp": format_timestamp(result.get("ts", "")),
        })
    except Exception as e:
        handle_api_error(e)


@messages.command("update-blocks")
@click.argument("channel")
@click.argument("ts")
@click.option("--blocks", "-b", required=True, help="Block Kit blocks as JSON string")
@click.option("--text", "-t", help="Fallback text for notifications")
def messages_update_blocks(channel: str, ts: str, blocks: str, text: Optional[str]):
    """Update a message with Block Kit formatting."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        # Parse blocks JSON
        try:
            blocks_data = json.loads(blocks)
        except json.JSONDecodeError as e:
            error_exit(f"Invalid JSON in blocks: {e}")

        params: dict[str, Any] = {
            "channel": channel_id,
            "ts": ts,
            "blocks": blocks_data,
        }

        if text:
            params["text"] = text
        else:
            params["text"] = "Message with blocks"

        result = client.chat_update(**params)

        log_operation(
            service="slack",
            operation="update",
            resource_type="message",
            resource_id=ts,
            details={"channel": channel_id, "has_blocks": True},
        )

        output({
            "updated": True,
            "channel": result.get("channel"),
            "ts": result.get("ts"),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Pins commands
# ----------------------------------------------------------------------------

@cli.group()
def pins():
    """Manage pinned items."""
    pass


@pins.command("add")
@click.argument("channel")
@click.argument("ts")
def pins_add(channel: str, ts: str):
    """Pin a message to a channel."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        client.pins_add(
            channel=channel_id,
            timestamp=ts
        )

        log_operation(
            service="slack",
            operation="create",
            resource_type="pin",
            resource_id=f"{channel_id}/{ts}",
            details={"channel": channel_id, "ts": ts},
        )

        output({
            "pinned": True,
            "channel": channel_id,
            "ts": ts,
        })
    except Exception as e:
        handle_api_error(e)


@pins.command("remove")
@click.argument("channel")
@click.argument("ts")
@dry_run_option
@confirm_option
@force_option
def pins_remove(channel: str, ts: str, dry_run: bool, confirm: bool, force: bool):
    """Unpin a message from a channel."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        items = [{"id": ts, "channel": channel_id, "type": "pin"}]

        blocked = run_safety_checks(
            operation="remove",
            resource_type="pin",
            tool="ruffly-slack",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client.pins_remove(
            channel=channel_id,
            timestamp=ts
        )

        log_operation(
            service="slack",
            operation="delete",
            resource_type="pin",
            resource_id=f"{channel_id}/{ts}",
            details={"channel": channel_id, "ts": ts},
        )

        output(format_destructive_result("remove", "pin", items))
    except Exception as e:
        handle_api_error(e)


@pins.command("list")
@click.argument("channel")
def pins_list(channel: str):
    """List pinned items in a channel."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        result = client.pins_list(channel=channel_id)

        pins_data = []
        for item in result.get("items", []):
            pin_info = {
                "type": item.get("type"),
                "created": item.get("created"),
                "created_by": item.get("created_by"),
            }

            if item.get("type") == "message":
                message = item.get("message", {})
                pin_info.update({
                    "ts": message.get("ts"),
                    "text": message.get("text"),
                    "user": message.get("user"),
                    "permalink": message.get("permalink"),
                })

            pins_data.append(pin_info)

        output({
            "channel": channel_id,
            "pins": pins_data,
            "count": len(pins_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Starred Items commands
# ----------------------------------------------------------------------------

@cli.group()
def stars():
    """Manage starred items."""
    pass


@stars.command("add")
@click.option("--channel", "-c", help="Channel containing the item")
@click.option("--ts", "-t", "timestamp", help="Message timestamp to star")
@click.option("--file", "-f", "file_id", help="File ID to star")
def stars_add(channel: Optional[str], timestamp: Optional[str], file_id: Optional[str]):
    """Star an item (message or file)."""
    try:
        client = get_slack_client()

        params: dict[str, Any] = {}

        if channel and timestamp:
            params["channel"] = resolve_channel(channel)
            params["timestamp"] = timestamp
        elif file_id:
            params["file"] = file_id
        else:
            error_exit("Must specify either --channel and --ts, or --file")

        client.stars_add(**params)

        log_operation(
            service="slack",
            operation="create",
            resource_type="star",
            resource_id=file_id if file_id else f"{params.get('channel')}/{timestamp}",
            details=params,
        )

        output({
            "starred": True,
            **params,
        })
    except Exception as e:
        handle_api_error(e)


@stars.command("remove")
@click.option("--channel", "-c", help="Channel containing the item")
@click.option("--ts", "-t", "timestamp", help="Message timestamp to unstar")
@click.option("--file", "-f", "file_id", help="File ID to unstar")
@dry_run_option
@confirm_option
@force_option
def stars_remove(channel: Optional[str], timestamp: Optional[str], file_id: Optional[str], dry_run: bool, confirm: bool, force: bool):
    """Remove star from an item."""
    try:
        client = get_slack_client()

        params: dict[str, Any] = {}

        if channel and timestamp:
            params["channel"] = resolve_channel(channel)
            params["timestamp"] = timestamp
        elif file_id:
            params["file"] = file_id
        else:
            error_exit("Must specify either --channel and --ts, or --file")

        item_id = file_id if file_id else f"{params.get('channel')}/{timestamp}"
        items = [{"id": item_id, "type": "star", **params}]

        blocked = run_safety_checks(
            operation="remove",
            resource_type="star",
            tool="ruffly-slack",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        client.stars_remove(**params)

        log_operation(
            service="slack",
            operation="delete",
            resource_type="star",
            resource_id=item_id,
            details=params,
        )

        output(format_destructive_result("remove", "star", items))
    except Exception as e:
        handle_api_error(e)


@stars.command("list")
@click.option("--limit", "-n", default=100, help="Maximum number of items")
def stars_list(limit: int):
    """List starred items."""
    try:
        client = get_slack_client()

        result = client.stars_list(limit=limit)

        stars_data = []
        for item in result.get("items", []):
            star_info = {
                "type": item.get("type"),
            }

            if item.get("type") == "message":
                message = item.get("message", {})
                star_info.update({
                    "channel": item.get("channel"),
                    "ts": message.get("ts"),
                    "text": message.get("text"),
                    "user": message.get("user"),
                    "permalink": message.get("permalink"),
                })
            elif item.get("type") == "file":
                f = item.get("file", {})
                star_info.update({
                    "file_id": f.get("id"),
                    "name": f.get("name"),
                    "title": f.get("title"),
                    "permalink": f.get("permalink"),
                })
            elif item.get("type") == "channel":
                star_info.update({
                    "channel": item.get("channel"),
                })

            stars_data.append(star_info)

        output({
            "stars": stars_data,
            "count": len(stars_data),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Mark Read command
# ----------------------------------------------------------------------------

@channels.command("mark")
@click.argument("channel")
@click.argument("ts")
def channels_mark(channel: str, ts: str):
    """Mark a channel as read up to a specific message.

    TS is the timestamp of the last message to mark as read.
    """
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        client.conversations_mark(
            channel=channel_id,
            ts=ts
        )

        output({
            "marked": True,
            "channel": channel_id,
            "ts": ts,
        })
    except Exception as e:
        handle_api_error(e)


@channels.command("unread")
@click.option("--type", "-t", "channel_type", default="public",
              type=click.Choice(["public", "private", "im", "mpim", "all"]),
              help="Channel type to check (default: public)")
@click.option("--include-muted", is_flag=True, help="Include muted channels")
def channels_unread(channel_type: str, include_muted: bool):
    """List channels with unread messages.

    Shows all channels you're a member of that have unread messages,
    sorted by most recent activity.

    Note: Requires appropriate scopes for each channel type:
    - public: channels:read
    - private: groups:read
    - im/mpim: im:read, mpim:read

    Examples:
        ruffly-slack channels unread
        ruffly-slack channels unread --type private
        ruffly-slack channels unread --type all
        ruffly-slack channels unread --include-muted
    """
    try:
        client = get_slack_client()

        type_map = {
            "public": "public_channel",
            "private": "private_channel",
            "im": "im",
            "mpim": "mpim",
            "all": "public_channel,private_channel,mpim,im",
        }

        # Get all channels the user is a member of
        channels = fetch_all_channels(
            client,
            types=type_map.get(channel_type, "public_channel"),
            exclude_archived=True,
            limit=None,
        )

        # Filter to channels user is a member of
        member_channels = [c for c in channels if c.get("is_member")]

        # Check each channel for unreads by comparing last_read with latest message
        unread_channels = []
        for channel in member_channels:
            try:
                # Get channel info for last_read timestamp
                info = client.conversations_info(channel=channel["id"])
                channel_info = info.get("channel", {})
                last_read = channel_info.get("last_read", "0")

                # Skip muted channels unless requested
                is_muted = channel_info.get("is_muted", False)
                if is_muted and not include_muted:
                    continue

                # Get latest message to compare with last_read
                history = client.conversations_history(
                    channel=channel["id"],
                    limit=1,
                )
                messages = history.get("messages", [])

                if not messages:
                    continue

                latest_ts = messages[0].get("ts", "0")

                # Compare timestamps - if latest > last_read, there are unreads
                if float(latest_ts) > float(last_read):
                    # Count messages since last_read (up to 100)
                    unread_history = client.conversations_history(
                        channel=channel["id"],
                        oldest=last_read,
                        limit=100,
                    )
                    unread_count = len(unread_history.get("messages", []))

                    # Get display name for DMs
                    name = channel.get("name")
                    if not name and channel.get("is_im"):
                        user_id = channel.get("user")
                        if user_id:
                            try:
                                user_info = client.users_info(user=user_id)
                                user = user_info.get("user", {})
                                name = (
                                    user.get("profile", {}).get("display_name") or
                                    user.get("profile", {}).get("real_name") or
                                    user.get("name")
                                )
                            except Exception:
                                name = user_id

                    unread_channels.append({
                        "id": channel.get("id"),
                        "name": name or channel.get("id"),
                        "is_private": channel.get("is_private"),
                        "is_im": channel.get("is_im"),
                        "is_mpim": channel.get("is_mpim"),
                        "is_muted": is_muted,
                        "unread_count": unread_count,
                        "latest_ts": latest_ts,
                        "latest_time": format_timestamp(latest_ts),
                    })
            except Exception:
                # Skip channels that error (permissions, etc.)
                continue

        # Sort by latest message time descending (most recent first)
        unread_channels.sort(key=lambda x: float(x.get("latest_ts", "0")), reverse=True)

        output({
            "channels": unread_channels,
            "count": len(unread_channels),
            "total_unread": sum(c["unread_count"] for c in unread_channels),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Pagination commands
# ----------------------------------------------------------------------------

@cli.group()
def page():
    """Manual pagination for large result sets."""
    pass


@page.command("channels")
@click.option("--type", "-t", "channel_type", default="public",
              type=click.Choice(["public", "private", "im", "mpim", "all"]),
              help="Channel type")
@click.option("--limit", "-n", default=100, help="Maximum per page")
@click.option("--cursor", "-c", help="Pagination cursor from previous request")
def page_channels(channel_type: str, limit: int, cursor: Optional[str]):
    """Paginate through channels."""
    try:
        client = get_slack_client()

        type_map = {
            "public": "public_channel",
            "private": "private_channel",
            "im": "im",
            "mpim": "mpim",
            "all": "public_channel,private_channel,mpim,im",
        }

        params: dict[str, Any] = {
            "types": type_map.get(channel_type, "public_channel"),
            "limit": limit,
        }

        if cursor:
            params["cursor"] = cursor

        result = client.conversations_list(**params)

        channels_data = [format_channel(c) for c in result.get("channels", [])]
        next_cursor = result.get("response_metadata", {}).get("next_cursor")

        output({
            "channels": channels_data,
            "count": len(channels_data),
            "has_more": bool(next_cursor),
            "next_cursor": next_cursor if next_cursor else None,
        })
    except Exception as e:
        handle_api_error(e)


@page.command("users")
@click.option("--limit", "-n", default=100, help="Maximum per page")
@click.option("--cursor", "-c", help="Pagination cursor from previous request")
def page_users(limit: int, cursor: Optional[str]):
    """Paginate through users."""
    try:
        client = get_slack_client()

        params: dict[str, Any] = {
            "limit": limit,
        }

        if cursor:
            params["cursor"] = cursor

        result = client.users_list(**params)

        users_data = [
            format_user(u) for u in result.get("members", [])
            if not u.get("deleted") and not u.get("is_bot")
        ]
        next_cursor = result.get("response_metadata", {}).get("next_cursor")

        output({
            "users": users_data,
            "count": len(users_data),
            "has_more": bool(next_cursor),
            "next_cursor": next_cursor if next_cursor else None,
        })
    except Exception as e:
        handle_api_error(e)


@page.command("messages")
@click.argument("channel")
@click.option("--limit", "-n", default=100, help="Maximum per page")
@click.option("--cursor", "-c", help="Pagination cursor from previous request")
def page_messages(channel: str, limit: int, cursor: Optional[str]):
    """Paginate through channel messages."""
    try:
        client = get_slack_client()
        channel_id = resolve_channel(channel)

        params: dict[str, Any] = {
            "channel": channel_id,
            "limit": limit,
        }

        if cursor:
            params["cursor"] = cursor

        result = client.conversations_history(**params)

        messages_data = [format_message(m) for m in result.get("messages", [])]
        next_cursor = result.get("response_metadata", {}).get("next_cursor")

        output({
            "channel": channel_id,
            "messages": messages_data,
            "count": len(messages_data),
            "has_more": bool(next_cursor),
            "next_cursor": next_cursor if next_cursor else None,
        })
    except Exception as e:
        handle_api_error(e)


@page.command("files")
@click.option("--channel", "-c", help="Filter by channel")
@click.option("--user", "-u", help="Filter by user")
@click.option("--limit", "-n", default=100, help="Maximum per page")
@click.option("--page", "-p", "page_num", default=1, type=int, help="Page number")
def page_files(channel: Optional[str], user: Optional[str], limit: int, page_num: int):
    """Paginate through files."""
    try:
        client = get_slack_client()

        params: dict[str, Any] = {
            "count": limit,
            "page": page_num,
        }

        if channel:
            params["channel"] = resolve_channel(channel)

        if user:
            params["user"] = user

        result = client.files_list(**params)

        files_data = [
            {
                "id": f.get("id"),
                "name": f.get("name"),
                "title": f.get("title"),
                "mimetype": f.get("mimetype"),
                "size": f.get("size"),
                "user": f.get("user"),
                "created": f.get("created"),
                "url": f.get("url_private"),
                "permalink": f.get("permalink"),
            }
            for f in result.get("files", [])
        ]

        paging = result.get("paging", {})
        output({
            "files": files_data,
            "count": len(files_data),
            "page": paging.get("page", 1),
            "pages": paging.get("pages", 1),
            "total": paging.get("total", len(files_data)),
            "has_more": paging.get("page", 1) < paging.get("pages", 1),
        })
    except Exception as e:
        handle_api_error(e)


# ----------------------------------------------------------------------------
# Cache commands
# ----------------------------------------------------------------------------

@cli.group()
def cache_cmd():
    """Manage local cache."""
    pass


@cache_cmd.command("status")
def cache_status():
    """Show cache status."""
    output(cache.stats())


@cache_cmd.command("clear")
def cache_clear():
    """Clear all cached data."""
    count = cache.clear()
    output({"cleared": count, "service": "slack"})


@cache_cmd.command("cleanup")
def cache_cleanup():
    """Remove expired entries."""
    count = cache.cleanup()
    output({"removed": count, "service": "slack"})


# Register cache group with proper name
cli.add_command(cache_cmd, name="cache")


# ----------------------------------------------------------------------------
# Test command
# ----------------------------------------------------------------------------

@cli.command("test")
def test():
    """Test API connection."""
    try:
        client = get_slack_client()

        result = client.auth_test()

        output({
            "status": "connected",
            "user": result.get("user"),
            "user_id": result.get("user_id"),
            "team": result.get("team"),
            "team_id": result.get("team_id"),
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
        service="slack",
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
    slack_stats = stats.get("services", {}).get("slack", {})
    output({
        "service": "slack",
        "entries": slack_stats.get("entries", 0),
        "size_bytes": slack_stats.get("size_bytes", 0),
        "oldest": slack_stats.get("oldest"),
        "newest": slack_stats.get("newest"),
    })


@audit.command("cleanup")
@click.option("--days", "-d", default=30, help="Keep logs newer than this many days")
def audit_cleanup(days: int):
    """Remove old audit log files."""
    removed = clear_audit_log(service="slack", days_to_keep=days)
    output({"removed_files": removed, "kept_days": days})


if __name__ == "__main__":
    cli()
