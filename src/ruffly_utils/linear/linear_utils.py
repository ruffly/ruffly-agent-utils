#!/usr/bin/env python3
"""Linear CLI wrapper for project management operations.

Provides a simplified interface to Linear GraphQL API.
"""

import json
import re
import subprocess
import sys
from typing import Any, Optional

import click

from ruffly_utils.cache import Cache
from ruffly_utils.audit import log_operation
from ruffly_utils.safety import (
    dry_run_option,
    confirm_option,
    force_option,
    run_safety_checks,
    format_destructive_result,
)
from ruffly_utils.update_check import add_update_check_to_cli

# Auth type for credential lookup (team credentials shared via 1Password)
AUTH_TYPE = "team"

# Lazy import gql to allow CLI to work even if not installed
_linear_client = None

# Cache configuration
cache = Cache("linear")

# TTL constants (in seconds) - Linear data is fairly stable
FIVE_DAYS = 5 * 24 * 60 * 60  # 432000 seconds

TTL_TEAMS = FIVE_DAYS  # Teams rarely change
TTL_USERS = FIVE_DAYS  # Users rarely change
TTL_STATES = FIVE_DAYS  # Workflow states are very stable
TTL_LABELS = FIVE_DAYS  # Labels rarely change
TTL_TEAM_KEY_MAP = FIVE_DAYS  # Team key->id mapping is stable


class LinearAPIError(Exception):
    """Exception raised for Linear API errors."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        errors: Optional[list[dict[str, Any]]] = None,
    ):
        self.message = message
        self.status_code = status_code
        self.errors = errors
        super().__init__(self.message)


def get_api_token() -> str:
    """Get Linear API token using ruffly-credentials."""
    try:
        result = subprocess.run(
            ["ruffly-credentials", "get", "LINEAR_API_KEY"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            return data["value"]
    except (json.JSONDecodeError, KeyError, FileNotFoundError):
        pass

    # Fallback to environment variable
    import os
    token = os.environ.get("LINEAR_API_KEY") or os.environ.get("LINEAR_API_TOKEN")
    if token:
        return token

    error_exit(
        "No Linear API token found. Set up with:\n"
        "  ruffly-credentials set LINEAR_API_KEY <your-token>\n\n"
        "Get your token from Linear:\n"
        "  Settings > API > Personal API keys"
    )
    return ""  # Never reached


def get_client():
    """Get or create Linear GraphQL client."""
    global _linear_client
    if _linear_client is None:
        try:
            from gql import Client
            from gql.transport.requests import RequestsHTTPTransport
        except ImportError:
            error_exit(
                "gql not installed. Install with:\n"
                "  pip install 'gql[requests]'"
            )

        token = get_api_token()
        transport = RequestsHTTPTransport(
            url="https://api.linear.app/graphql",
            headers={"Authorization": token},
            timeout=30,
            retries=3,
        )
        _linear_client = Client(
            transport=transport,
            fetch_schema_from_transport=False,
            execute_timeout=30,
        )
    return _linear_client


def query(query_str: str, variables: Optional[dict] = None) -> dict:
    """Execute a GraphQL query."""
    try:
        from gql import gql as parse_gql
        from gql.transport.exceptions import TransportQueryError, TransportServerError
    except ImportError:
        error_exit("gql not installed. Install with: pip install 'gql[requests]'")

    client = get_client()
    try:
        query_doc = parse_gql(query_str)
        result = client.execute(query_doc, variable_values=variables or {})
        return result
    except TransportQueryError as e:
        error_messages = []
        if e.errors:
            error_messages = [err.get("message", str(err)) for err in e.errors]
        raise LinearAPIError(
            f"GraphQL error: {'; '.join(error_messages) if error_messages else str(e)}",
            errors=e.errors,
        )
    except TransportServerError as e:
        raise LinearAPIError(
            f"HTTP {e.status_code}: {str(e)}",
            status_code=e.status_code,
        )
    except Exception as e:
        raise LinearAPIError(f"Request failed: {str(e)}")


def mutation(mutation_str: str, variables: dict) -> dict:
    """Execute a GraphQL mutation."""
    return query(mutation_str, variables)


def output(data) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


def handle_api_error(error) -> None:
    """Handle Linear API errors with user-friendly messages."""
    if isinstance(error, LinearAPIError):
        if error.status_code == 401:
            error_exit(
                "Authentication failed. Check your API token.\n"
                "Try: ruffly-credentials refresh LINEAR_API_KEY  # Check for updates\n"
                "Or:  ruffly-credentials set LINEAR_API_KEY <your-token>"
            )
        elif error.status_code == 403:
            error_exit("Permission denied. Your API token may lack required scopes.")
        elif error.status_code == 429:
            error_exit("Rate limit exceeded. Please wait before retrying.")
        else:
            error_exit(f"Linear API error: {error.message}")
    else:
        error_exit(f"Error: {str(error)}")


def flatten_nodes(data: dict, key: str) -> list:
    """Extract nodes from a GraphQL response."""
    container = data.get(key, {})
    if isinstance(container, dict):
        return container.get("nodes", [])
    return []


# UUID pattern for Linear IDs
_UUID_PATTERN = re.compile(
    r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$',
    re.IGNORECASE
)


def is_uuid(value: str) -> bool:
    """Check if a string is a valid UUID."""
    return bool(_UUID_PATTERN.match(value))


def build_team_filter(team: str, field_prefix: str = "team") -> str:
    """Build a GraphQL filter for team by ID or key.

    Args:
        team: Team UUID or team key (e.g., "ENG")
        field_prefix: The field name prefix (default: "team")

    Returns:
        GraphQL filter string like 'team: { id: { eq: "uuid" } }'
    """
    if is_uuid(team):
        return f'{field_prefix}: {{ id: {{ eq: "{team}" }} }}'
    return f'{field_prefix}: {{ key: {{ eq: "{team}" }} }}'


def resolve_team_id(team: str) -> str:
    """Resolve a team key to its UUID, or return if already a UUID.

    Uses cache to avoid repeated API calls for the same team key.

    Args:
        team: Team UUID or team key

    Returns:
        Team UUID

    Raises:
        SystemExit: If team not found
    """
    if is_uuid(team):
        return team

    # Check cache first
    cache_key = f"team_key_{team}"
    cached_id = cache.get(cache_key)
    if cached_id:
        return cached_id

    # Look up team by key
    team_result = query("""
        query($key: String!) {
            teams(filter: { key: { eq: $key } }) {
                nodes { id }
            }
        }
    """, {"key": team})
    teams = flatten_nodes(team_result, "teams")
    if not teams:
        error_exit(f"Team '{team}' not found")

    team_id = teams[0]["id"]
    cache.set(cache_key, team_id, TTL_TEAM_KEY_MAP)
    return team_id


# --- CLI ---

@click.group()
def cli():
    """Linear CLI for project management operations."""
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


# --- Auth commands ---

@cli.command()
def whoami():
    """Check authentication status and get current user info."""
    try:
        result = query("""
            query {
                viewer {
                    id
                    name
                    email
                    admin
                    createdAt
                }
            }
        """)
        output({
            "authenticated": True,
            "user": result.get("viewer"),
        })
    except Exception as e:
        handle_api_error(e)


@cli.command()
def test():
    """Test API connection."""
    try:
        result = query("""
            query {
                viewer {
                    id
                }
            }
        """)
        if result.get("viewer", {}).get("id"):
            output({"connected": True, "message": "API connection successful"})
        else:
            error_exit("Connection test failed")
    except Exception as e:
        handle_api_error(e)


# --- Teams commands ---

@cli.group()
def teams():
    """Manage Linear teams."""
    pass


@teams.command("list")
@click.option("--limit", "-l", default=50, help="Maximum number of teams")
@click.option("--no-cache", is_flag=True, help="Bypass cache and fetch fresh data")
def teams_list(limit: int, no_cache: bool):
    """List all teams."""
    try:
        cache_key = f"teams_list_{limit}"

        # Check cache first (unless bypassed)
        if not no_cache:
            cached = cache.get(cache_key)
            if cached:
                output(cached)
                return

        result = query("""
            query($first: Int!) {
                teams(first: $first) {
                    nodes {
                        id
                        name
                        key
                        description
                        private
                        timezone
                        createdAt
                    }
                }
            }
        """, {"first": limit})
        teams_data = flatten_nodes(result, "teams")

        # Cache the result
        cache.set(cache_key, teams_data, TTL_TEAMS)

        output(teams_data)
    except Exception as e:
        handle_api_error(e)


@teams.command("get")
@click.argument("team_id")
def teams_get(team_id: str):
    """Get a team by ID or key."""
    try:
        result = query("""
            query($id: String!) {
                team(id: $id) {
                    id
                    name
                    key
                    description
                    private
                    timezone
                    createdAt
                    members {
                        nodes {
                            id
                            name
                            email
                        }
                    }
                    states {
                        nodes {
                            id
                            name
                            type
                            color
                            position
                        }
                    }
                }
            }
        """, {"id": team_id})
        team = result.get("team")
        if not team:
            error_exit(f"Team '{team_id}' not found")
        output(team)
    except Exception as e:
        handle_api_error(e)


# --- Projects commands ---

@cli.group()
def projects():
    """Manage Linear projects."""
    pass


@projects.command("list")
@click.option("--team", help="Filter by team ID or key")
@click.option("--state", help="Filter by state (planned, started, paused, completed, canceled)")
@click.option("--limit", "-l", default=50, help="Maximum number of projects")
def projects_list(team: Optional[str], state: Optional[str], limit: int):
    """List projects with optional filters."""
    try:
        filters = []
        if team:
            filters.append(f'accessibleTeams: {{ key: {{ eq: "{team}" }} }}')
        if state:
            filters.append(f'state: {{ eq: "{state}" }}')

        filter_str = ", ".join(filters) if filters else ""
        filter_clause = f", filter: {{{filter_str}}}" if filter_str else ""

        result = query(f"""
            query($first: Int!) {{
                projects(first: $first{filter_clause}) {{
                    nodes {{
                        id
                        name
                        description
                        state
                        progress
                        targetDate
                        startDate
                        createdAt
                        updatedAt
                        lead {{
                            id
                            name
                        }}
                        teams {{
                            nodes {{
                                id
                                name
                                key
                            }}
                        }}
                    }}
                }}
            }}
        """, {"first": limit})
        output(flatten_nodes(result, "projects"))
    except Exception as e:
        handle_api_error(e)


@projects.command("get")
@click.argument("project_id")
def projects_get(project_id: str):
    """Get a project by ID."""
    try:
        result = query("""
            query($id: String!) {
                project(id: $id) {
                    id
                    name
                    description
                    state
                    progress
                    targetDate
                    startDate
                    createdAt
                    updatedAt
                    lead {
                        id
                        name
                        email
                    }
                    members {
                        nodes {
                            id
                            name
                        }
                    }
                    teams {
                        nodes {
                            id
                            name
                            key
                        }
                    }
                    issues {
                        nodes {
                            id
                            identifier
                            title
                            state {
                                name
                            }
                        }
                    }
                    milestones {
                        nodes {
                            id
                            name
                            targetDate
                        }
                    }
                }
            }
        """, {"id": project_id})
        project = result.get("project")
        if not project:
            error_exit(f"Project '{project_id}' not found")
        output(project)
    except Exception as e:
        handle_api_error(e)


# --- Issues commands ---

@cli.group()
def issues():
    """Manage Linear issues."""
    pass


@issues.command("list")
@click.option("--team", help="Filter by team ID or key")
@click.option("--assignee", help="Filter by assignee ID")
@click.option("--state", help="Filter by state ID")
@click.option("--project", help="Filter by project ID")
@click.option("--milestone", help="Filter by milestone ID")
@click.option("--priority", type=int, help="Filter by priority (0=none, 1=urgent, 2=high, 3=normal, 4=low)")
@click.option("--limit", "-l", default=50, help="Maximum number of issues")
def issues_list(
    team: Optional[str],
    assignee: Optional[str],
    state: Optional[str],
    project: Optional[str],
    milestone: Optional[str],
    priority: Optional[int],
    limit: int,
):
    """List issues with optional filters."""
    try:
        filters = []
        if team:
            filters.append(build_team_filter(team))
        if assignee:
            filters.append(f'assignee: {{ id: {{ eq: "{assignee}" }} }}')
        if state:
            filters.append(f'state: {{ id: {{ eq: "{state}" }} }}')
        if project:
            filters.append(f'project: {{ id: {{ eq: "{project}" }} }}')
        if milestone:
            filters.append(f'projectMilestone: {{ id: {{ eq: "{milestone}" }} }}')
        if priority is not None:
            filters.append(f'priority: {{ eq: {priority} }}')

        filter_str = ", ".join(filters) if filters else ""
        filter_clause = f", filter: {{{filter_str}}}" if filter_str else ""

        result = query(f"""
            query($first: Int!) {{
                issues(first: $first{filter_clause}) {{
                    nodes {{
                        id
                        identifier
                        title
                        description
                        priority
                        priorityLabel
                        state {{
                            id
                            name
                            type
                        }}
                        assignee {{
                            id
                            name
                            email
                        }}
                        team {{
                            id
                            name
                            key
                        }}
                        labels {{
                            nodes {{
                                id
                                name
                                color
                            }}
                        }}
                        project {{
                            id
                            name
                        }}
                        projectMilestone {{
                            id
                            name
                        }}
                        createdAt
                        updatedAt
                        dueDate
                        estimate
                        url
                    }}
                }}
            }}
        """, {"first": min(limit, 50)})
        output(flatten_nodes(result, "issues"))
    except Exception as e:
        handle_api_error(e)


@issues.command("get")
@click.argument("issue_id")
def issues_get(issue_id: str):
    """Get an issue by ID or identifier (e.g., TEAM-123)."""
    try:
        result = query("""
            query($id: String!) {
                issue(id: $id) {
                    id
                    identifier
                    title
                    description
                    priority
                    priorityLabel
                    state {
                        id
                        name
                        type
                        color
                    }
                    assignee {
                        id
                        name
                        email
                    }
                    team {
                        id
                        name
                        key
                    }
                    labels {
                        nodes {
                            id
                            name
                            color
                        }
                    }
                    project {
                        id
                        name
                        state
                    }
                    projectMilestone {
                        id
                        name
                        targetDate
                    }
                    parent {
                        id
                        identifier
                        title
                    }
                    children {
                        nodes {
                            id
                            identifier
                            title
                        }
                    }
                    attachments {
                        nodes {
                            id
                            title
                            url
                        }
                    }
                    comments {
                        nodes {
                            id
                            body
                            createdAt
                            user {
                                name
                            }
                        }
                    }
                    createdAt
                    updatedAt
                    startedAt
                    completedAt
                    dueDate
                    estimate
                    cycle {
                        id
                        name
                        number
                    }
                    url
                }
            }
        """, {"id": issue_id})
        issue = result.get("issue")
        if not issue:
            error_exit(f"Issue '{issue_id}' not found")
        output(issue)
    except Exception as e:
        handle_api_error(e)


@issues.command("create")
@click.option("--title", required=True, help="Issue title")
@click.option("--team", required=True, help="Team ID or key")
@click.option("--description", help="Issue description (markdown)")
@click.option("--assignee", help="Assignee ID")
@click.option("--state", help="State ID")
@click.option("--priority", type=int, help="Priority (0=none, 1=urgent, 2=high, 3=normal, 4=low)")
@click.option("--project", help="Project ID")
@click.option("--milestone", help="Milestone ID")
@click.option("--estimate", type=int, help="Estimate (points)")
@click.option("--due-date", help="Due date (YYYY-MM-DD)")
def issues_create(
    title: str,
    team: str,
    description: Optional[str],
    assignee: Optional[str],
    state: Optional[str],
    priority: Optional[int],
    project: Optional[str],
    milestone: Optional[str],
    estimate: Optional[int],
    due_date: Optional[str],
):
    """Create a new issue."""
    try:
        # Resolve team key to ID if needed
        team = resolve_team_id(team)

        input_data = {
            "title": title,
            "teamId": team,
        }
        if description:
            input_data["description"] = description
        if assignee:
            input_data["assigneeId"] = assignee
        if state:
            input_data["stateId"] = state
        if priority is not None:
            input_data["priority"] = priority
        if project:
            input_data["projectId"] = project
        if milestone:
            input_data["projectMilestoneId"] = milestone
        if estimate:
            input_data["estimate"] = estimate
        if due_date:
            input_data["dueDate"] = due_date

        result = mutation("""
            mutation($input: IssueCreateInput!) {
                issueCreate(input: $input) {
                    success
                    issue {
                        id
                        identifier
                        title
                        url
                    }
                }
            }
        """, {"input": input_data})

        if result.get("issueCreate", {}).get("success"):
            issue = result["issueCreate"]["issue"]
            log_operation(
                service="linear",
                operation="create",
                resource_type="issue",
                resource_id=issue.get("identifier") or issue.get("id"),
                details={"title": title, "team": team},
            )
            output(issue)
        else:
            error_exit("Failed to create issue")
    except Exception as e:
        handle_api_error(e)


@issues.command("update")
@click.argument("issue_id")
@click.option("--title", help="Issue title")
@click.option("--description", help="Issue description (markdown)")
@click.option("--assignee", help="Assignee ID")
@click.option("--state", help="State ID")
@click.option("--priority", type=int, help="Priority (0=none, 1=urgent, 2=high, 3=normal, 4=low)")
@click.option("--project", help="Project ID")
@click.option("--milestone", help="Milestone ID (use 'none' to clear)")
@click.option("--estimate", type=int, help="Estimate (points)")
@click.option("--due-date", help="Due date (YYYY-MM-DD)")
def issues_update(
    issue_id: str,
    title: Optional[str],
    description: Optional[str],
    assignee: Optional[str],
    state: Optional[str],
    priority: Optional[int],
    project: Optional[str],
    milestone: Optional[str],
    estimate: Optional[int],
    due_date: Optional[str],
):
    """Update an existing issue."""
    try:
        input_data = {}
        if title:
            input_data["title"] = title
        if description:
            input_data["description"] = description
        if assignee:
            input_data["assigneeId"] = assignee
        if state:
            input_data["stateId"] = state
        if priority is not None:
            input_data["priority"] = priority
        if project:
            input_data["projectId"] = project
        if milestone is not None:
            # Support 'none' to clear milestone
            input_data["projectMilestoneId"] = None if milestone.lower() == "none" else milestone
        if estimate:
            input_data["estimate"] = estimate
        if due_date:
            input_data["dueDate"] = due_date

        if not input_data:
            error_exit("No fields to update")

        result = mutation("""
            mutation($id: String!, $input: IssueUpdateInput!) {
                issueUpdate(id: $id, input: $input) {
                    success
                    issue {
                        id
                        identifier
                        title
                        url
                    }
                }
            }
        """, {"id": issue_id, "input": input_data})

        if result.get("issueUpdate", {}).get("success"):
            log_operation(
                service="linear",
                operation="update",
                resource_type="issue",
                resource_id=issue_id,
                details=input_data if input_data else None,
            )
            output(result["issueUpdate"]["issue"])
        else:
            error_exit("Failed to update issue")
    except Exception as e:
        handle_api_error(e)


@issues.command("search")
@click.argument("query_text")
@click.option("--limit", "-l", default=20, help="Maximum results")
def issues_search(query_text: str, limit: int):
    """Search issues by text."""
    try:
        result = query("""
            query($query: String!, $first: Int!) {
                issueSearch(query: $query, first: $first) {
                    nodes {
                        id
                        identifier
                        title
                        state {
                            name
                        }
                        assignee {
                            name
                        }
                        team {
                            key
                        }
                        url
                    }
                }
            }
        """, {"query": query_text, "first": limit})
        output(flatten_nodes(result, "issueSearch"))
    except Exception as e:
        handle_api_error(e)


# --- Users commands ---

@cli.group()
def users():
    """Manage Linear users."""
    pass


@users.command("list")
@click.option("--limit", "-l", default=50, help="Maximum number of users")
@click.option("--no-cache", is_flag=True, help="Bypass cache and fetch fresh data")
def users_list(limit: int, no_cache: bool):
    """List all users in the organization."""
    try:
        cache_key = f"users_list_{limit}"

        # Check cache first (unless bypassed)
        if not no_cache:
            cached = cache.get(cache_key)
            if cached:
                output(cached)
                return

        result = query("""
            query($first: Int!) {
                users(first: $first) {
                    nodes {
                        id
                        name
                        email
                        displayName
                        admin
                        active
                        createdAt
                    }
                }
            }
        """, {"first": limit})
        users_data = flatten_nodes(result, "users")

        # Cache the result
        cache.set(cache_key, users_data, TTL_USERS)

        output(users_data)
    except Exception as e:
        handle_api_error(e)


@users.command("get")
@click.argument("user_id")
def users_get(user_id: str):
    """Get a user by ID."""
    try:
        result = query("""
            query($id: String!) {
                user(id: $id) {
                    id
                    name
                    email
                    displayName
                    admin
                    active
                    avatarUrl
                    createdAt
                    assignedIssues {
                        nodes {
                            id
                            identifier
                            title
                        }
                    }
                }
            }
        """, {"id": user_id})
        user = result.get("user")
        if not user:
            error_exit(f"User '{user_id}' not found")
        output(user)
    except Exception as e:
        handle_api_error(e)


# --- Cycles commands ---

@cli.group()
def cycles():
    """Manage Linear cycles (sprints)."""
    pass


@cycles.command("list")
@click.option("--team", help="Filter by team ID or key")
@click.option("--limit", "-l", default=20, help="Maximum number of cycles")
def cycles_list(team: Optional[str], limit: int):
    """List cycles with optional team filter."""
    try:
        filters = []
        if team:
            filters.append(build_team_filter(team))

        filter_str = ", ".join(filters) if filters else ""
        filter_clause = f", filter: {{{filter_str}}}" if filter_str else ""

        result = query(f"""
            query($first: Int!) {{
                cycles(first: $first{filter_clause}) {{
                    nodes {{
                        id
                        name
                        number
                        startsAt
                        endsAt
                        progress
                        completedAt
                        team {{
                            id
                            name
                            key
                        }}
                    }}
                }}
            }}
        """, {"first": limit})
        output(flatten_nodes(result, "cycles"))
    except Exception as e:
        handle_api_error(e)


@cycles.command("current")
@click.option("--team", required=True, help="Team ID or key")
def cycles_current(team: str):
    """Get the current active cycle for a team."""
    try:
        if is_uuid(team):
            team_filter = f'id: {{ eq: "{team}" }}'
        else:
            team_filter = f'key: {{ eq: "{team}" }}'

        result = query(f"""
            query {{
                teams(filter: {{{team_filter}}}) {{
                    nodes {{
                        activeCycle {{
                            id
                            name
                            number
                            startsAt
                            endsAt
                            progress
                            issues {{
                                nodes {{
                                    id
                                    identifier
                                    title
                                    state {{
                                        name
                                    }}
                                }}
                            }}
                        }}
                    }}
                }}
            }}
        """)
        teams = flatten_nodes(result, "teams")
        if not teams:
            error_exit(f"Team '{team}' not found")
        cycle = teams[0].get("activeCycle")
        if not cycle:
            output({"message": "No active cycle"})
        else:
            output(cycle)
    except Exception as e:
        handle_api_error(e)


# --- Labels commands ---

@cli.group()
def labels():
    """Manage Linear labels."""
    pass


@labels.command("list")
@click.option("--team", help="Filter by team ID or key")
@click.option("--limit", "-l", default=100, help="Maximum number of labels")
@click.option("--no-cache", is_flag=True, help="Bypass cache and fetch fresh data")
def labels_list(team: Optional[str], limit: int, no_cache: bool):
    """List labels."""
    try:
        cache_key = f"labels_list_{team or 'all'}_{limit}"

        # Check cache first (unless bypassed)
        if not no_cache:
            cached = cache.get(cache_key)
            if cached:
                output(cached)
                return

        filters = []
        if team:
            filters.append(build_team_filter(team))

        filter_str = ", ".join(filters) if filters else ""
        filter_clause = f", filter: {{{filter_str}}}" if filter_str else ""

        result = query(f"""
            query($first: Int!) {{
                issueLabels(first: $first{filter_clause}) {{
                    nodes {{
                        id
                        name
                        description
                        color
                        team {{
                            id
                            name
                            key
                        }}
                    }}
                }}
            }}
        """, {"first": limit})
        labels_data = flatten_nodes(result, "issueLabels")

        # Cache the result
        cache.set(cache_key, labels_data, TTL_LABELS)

        output(labels_data)
    except Exception as e:
        handle_api_error(e)


# --- States commands ---

@cli.group()
def states():
    """Manage Linear workflow states."""
    pass


@states.command("list")
@click.option("--team", help="Filter by team ID or key")
@click.option("--limit", "-l", default=100, help="Maximum number of states")
@click.option("--no-cache", is_flag=True, help="Bypass cache and fetch fresh data")
def states_list(team: Optional[str], limit: int, no_cache: bool):
    """List workflow states."""
    try:
        cache_key = f"states_list_{team or 'all'}_{limit}"

        # Check cache first (unless bypassed)
        if not no_cache:
            cached = cache.get(cache_key)
            if cached:
                output(cached)
                return

        filters = []
        if team:
            filters.append(build_team_filter(team))

        filter_str = ", ".join(filters) if filters else ""
        filter_clause = f", filter: {{{filter_str}}}" if filter_str else ""

        result = query(f"""
            query($first: Int!) {{
                workflowStates(first: $first{filter_clause}) {{
                    nodes {{
                        id
                        name
                        type
                        color
                        position
                        description
                        team {{
                            id
                            name
                            key
                        }}
                    }}
                }}
            }}
        """, {"first": limit})
        states_data = flatten_nodes(result, "workflowStates")

        # Cache the result
        cache.set(cache_key, states_data, TTL_STATES)

        output(states_data)
    except Exception as e:
        handle_api_error(e)


# --- Comments commands ---

@cli.group()
def comments():
    """Manage issue comments."""
    pass


@comments.command("list")
@click.argument("issue_id")
def comments_list(issue_id: str):
    """List comments on an issue."""
    try:
        result = query("""
            query($id: String!) {
                issue(id: $id) {
                    comments {
                        nodes {
                            id
                            body
                            createdAt
                            updatedAt
                            user {
                                id
                                name
                            }
                        }
                    }
                }
            }
        """, {"id": issue_id})
        issue = result.get("issue")
        if not issue:
            error_exit(f"Issue '{issue_id}' not found")
        output(flatten_nodes(issue, "comments"))
    except Exception as e:
        handle_api_error(e)


@comments.command("create")
@click.argument("issue_id")
@click.option("--body", required=True, help="Comment body (markdown)")
def comments_create(issue_id: str, body: str):
    """Add a comment to an issue."""
    try:
        result = mutation("""
            mutation($input: CommentCreateInput!) {
                commentCreate(input: $input) {
                    success
                    comment {
                        id
                        body
                        createdAt
                    }
                }
            }
        """, {"input": {"issueId": issue_id, "body": body}})

        if result.get("commentCreate", {}).get("success"):
            comment = result["commentCreate"]["comment"]
            log_operation(
                service="linear",
                operation="create",
                resource_type="comment",
                resource_id=comment.get("id"),
                details={"issue_id": issue_id},
            )
            output(comment)
        else:
            error_exit("Failed to create comment")
    except Exception as e:
        handle_api_error(e)


# --- More Project commands ---

@projects.command("create")
@click.option("--name", required=True, help="Project name")
@click.option("--team", required=True, help="Team ID or key")
@click.option("--description", help="Full project description (markdown)")
@click.option("--state", default="planned", help="Project state (planned, started, completed, canceled, paused)")
@click.option("--priority", type=int, help="Priority (0-4)")
@click.option("--start-date", help="Start date (YYYY-MM-DD)")
@click.option("--target-date", help="Target date (YYYY-MM-DD)")
@click.option("--lead", help="Lead user ID")
def projects_create(
    name: str,
    team: str,
    description: Optional[str],
    state: str,
    priority: Optional[int],
    start_date: Optional[str],
    target_date: Optional[str],
    lead: Optional[str],
):
    """Create a new project."""
    try:
        # Resolve team key to ID if needed
        team = resolve_team_id(team)

        input_data = {
            "name": name,
            "teamIds": [team],
            "state": state,
        }
        if description:
            input_data["description"] = description
        if priority is not None:
            input_data["priority"] = priority
        if start_date:
            input_data["startDate"] = start_date
        if target_date:
            input_data["targetDate"] = target_date
        if lead:
            input_data["leadId"] = lead

        result = mutation("""
            mutation($input: ProjectCreateInput!) {
                projectCreate(input: $input) {
                    success
                    project {
                        id
                        name
                        state
                        createdAt
                    }
                }
            }
        """, {"input": input_data})

        if result.get("projectCreate", {}).get("success"):
            project = result["projectCreate"]["project"]
            log_operation(
                service="linear",
                operation="create",
                resource_type="project",
                resource_id=project.get("id"),
                details={"name": name, "team": team},
            )
            output(project)
        else:
            error_exit("Failed to create project")
    except Exception as e:
        handle_api_error(e)


@projects.command("update")
@click.argument("project_id")
@click.option("--name", help="Project name")
@click.option("--description", help="Project description (markdown)")
@click.option("--state", help="Project state")
@click.option("--priority", type=int, help="Priority (0-4)")
@click.option("--start-date", help="Start date (YYYY-MM-DD)")
@click.option("--target-date", help="Target date (YYYY-MM-DD)")
@click.option("--lead", help="Lead user ID")
def projects_update(
    project_id: str,
    name: Optional[str],
    description: Optional[str],
    state: Optional[str],
    priority: Optional[int],
    start_date: Optional[str],
    target_date: Optional[str],
    lead: Optional[str],
):
    """Update a project."""
    try:
        input_data = {}
        if name:
            input_data["name"] = name
        if description:
            input_data["description"] = description
        if state:
            input_data["state"] = state
        if priority is not None:
            input_data["priority"] = priority
        if start_date:
            input_data["startDate"] = start_date
        if target_date:
            input_data["targetDate"] = target_date
        if lead:
            input_data["leadId"] = lead

        if not input_data:
            error_exit("No fields to update")

        result = mutation("""
            mutation($id: String!, $input: ProjectUpdateInput!) {
                projectUpdate(id: $id, input: $input) {
                    success
                    project {
                        id
                        name
                        state
                        updatedAt
                    }
                }
            }
        """, {"id": project_id, "input": input_data})

        if result.get("projectUpdate", {}).get("success"):
            log_operation(
                service="linear",
                operation="update",
                resource_type="project",
                resource_id=project_id,
                details=input_data if input_data else None,
            )
            output(result["projectUpdate"]["project"])
        else:
            error_exit("Failed to update project")
    except Exception as e:
        handle_api_error(e)


@projects.command("delete")
@click.argument("project_id")
@dry_run_option
@confirm_option
@force_option
def projects_delete(project_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a project (moves to trash)."""
    try:
        items = [{"id": project_id, "type": "project"}]

        # Run safety checks
        blocked = run_safety_checks(
            operation="delete",
            resource_type="project",
            tool="ruffly-linear",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        result = mutation("""
            mutation($id: String!) {
                projectDelete(id: $id) {
                    success
                }
            }
        """, {"id": project_id})

        if result.get("projectDelete", {}).get("success"):
            log_operation(
                service="linear",
                operation="delete",
                resource_type="project",
                resource_id=project_id,
            )
            output(format_destructive_result("delete", "project", items))
        else:
            error_exit("Failed to delete project")
    except Exception as e:
        handle_api_error(e)


@projects.command("stats")
@click.argument("project_id")
def projects_stats(project_id: str):
    """Get issue statistics for a project."""
    try:
        result = query("""
            query($id: String!) {
                project(id: $id) {
                    id
                    name
                    issues {
                        nodes {
                            id
                            state {
                                name
                                type
                            }
                        }
                    }
                }
            }
        """, {"id": project_id})

        project = result.get("project")
        if not project:
            error_exit(f"Project '{project_id}' not found")

        issues = flatten_nodes(project, "issues")
        status_counts = {}
        done_count = 0

        for issue in issues:
            state = issue.get("state", {})
            state_name = state.get("name", "Unknown")
            state_type = state.get("type", "unknown")

            if state_name not in status_counts:
                status_counts[state_name] = 0
            status_counts[state_name] += 1

            if state_type in ["completed", "canceled"]:
                done_count += 1

        total = len(issues)
        completion_pct = (done_count / total * 100) if total > 0 else 0

        output({
            "project_id": project_id,
            "project_name": project.get("name"),
            "total_issues": total,
            "done_issues": done_count,
            "completion_percentage": round(completion_pct, 2),
            "by_status": [{"status": s, "count": c} for s, c in sorted(status_counts.items())],
        })
    except Exception as e:
        handle_api_error(e)


# --- More Issue commands ---

@issues.command("delete")
@click.argument("issue_id")
@click.option("--archive", is_flag=True, help="Archive instead of trash")
@dry_run_option
@confirm_option
@force_option
def issues_delete(issue_id: str, archive: bool, dry_run: bool, confirm: bool, force: bool):
    """Delete (trash) or archive an issue."""
    try:
        operation = "archive" if archive else "delete"
        items = [{"id": issue_id, "type": "issue"}]

        # Run safety checks
        blocked = run_safety_checks(
            operation=operation,
            resource_type="issue",
            tool="ruffly-linear",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        if archive:
            result = mutation("""
                mutation($id: String!) {
                    issueArchive(id: $id) {
                        success
                    }
                }
            """, {"id": issue_id})
            key = "issueArchive"
            action = "archived"
        else:
            result = mutation("""
                mutation($id: String!) {
                    issueDelete(id: $id) {
                        success
                    }
                }
            """, {"id": issue_id})
            key = "issueDelete"
            action = "deleted"

        if result.get(key, {}).get("success"):
            log_operation(
                service="linear",
                operation=operation,
                resource_type="issue",
                resource_id=issue_id,
            )
            output(format_destructive_result(operation, "issue", items))
        else:
            error_exit(f"Failed to {action[:-1]} issue")
    except Exception as e:
        handle_api_error(e)


# --- Initiatives commands ---

@cli.group()
def initiatives():
    """Manage Linear initiatives."""
    pass


@initiatives.command("list")
@click.option("--limit", "-l", default=50, help="Maximum number of initiatives")
def initiatives_list(limit: int):
    """List all initiatives."""
    try:
        result = query("""
            query($first: Int!) {
                initiatives(first: $first) {
                    nodes {
                        id
                        name
                        description
                        targetDate
                        createdAt
                        updatedAt
                        projects { nodes { id name } }
                    }
                }
            }
        """, {"first": limit})
        output(flatten_nodes(result, "initiatives"))
    except Exception as e:
        handle_api_error(e)


@initiatives.command("get")
@click.argument("initiative_id")
def initiatives_get(initiative_id: str):
    """Get an initiative by ID."""
    try:
        result = query("""
            query($id: String!) {
                initiative(id: $id) {
                    id
                    name
                    description
                    content
                    targetDate
                    url
                    projects {
                        nodes {
                            id
                            name
                            state
                        }
                    }
                    createdAt
                    updatedAt
                }
            }
        """, {"id": initiative_id})
        initiative = result.get("initiative")
        if not initiative:
            error_exit(f"Initiative '{initiative_id}' not found")
        output(initiative)
    except Exception as e:
        handle_api_error(e)


@initiatives.command("create")
@click.option("--name", required=True, help="Initiative name")
@click.option("--description", help="Description (markdown)")
@click.option("--target-date", help="Target date (YYYY-MM-DD)")
def initiatives_create(name: str, description: Optional[str], target_date: Optional[str]):
    """Create a new initiative."""
    try:
        input_data = {"name": name}
        if description:
            input_data["description"] = description
        if target_date:
            input_data["targetDate"] = target_date

        result = mutation("""
            mutation($input: InitiativeCreateInput!) {
                initiativeCreate(input: $input) {
                    success
                    initiative {
                        id
                        name
                        url
                    }
                }
            }
        """, {"input": input_data})

        if result.get("initiativeCreate", {}).get("success"):
            initiative = result["initiativeCreate"]["initiative"]
            log_operation(
                service="linear",
                operation="create",
                resource_type="initiative",
                resource_id=initiative.get("id"),
                details={"name": name},
            )
            output(initiative)
        else:
            error_exit("Failed to create initiative")
    except Exception as e:
        handle_api_error(e)


@initiatives.command("update")
@click.argument("initiative_id")
@click.option("--name", help="Initiative name")
@click.option("--description", help="Description (markdown)")
@click.option("--target-date", help="Target date (YYYY-MM-DD)")
def initiatives_update(initiative_id: str, name: Optional[str], description: Optional[str], target_date: Optional[str]):
    """Update an initiative."""
    try:
        input_data = {}
        if name:
            input_data["name"] = name
        if description:
            input_data["description"] = description
        if target_date:
            input_data["targetDate"] = target_date

        if not input_data:
            error_exit("No fields to update")

        result = mutation("""
            mutation($id: String!, $input: InitiativeUpdateInput!) {
                initiativeUpdate(id: $id, input: $input) {
                    success
                    initiative {
                        id
                        name
                    }
                }
            }
        """, {"id": initiative_id, "input": input_data})

        if result.get("initiativeUpdate", {}).get("success"):
            log_operation(
                service="linear",
                operation="update",
                resource_type="initiative",
                resource_id=initiative_id,
                details=input_data if input_data else None,
            )
            output(result["initiativeUpdate"]["initiative"])
        else:
            error_exit("Failed to update initiative")
    except Exception as e:
        handle_api_error(e)


@initiatives.command("delete")
@click.argument("initiative_id")
@dry_run_option
@confirm_option
@force_option
def initiatives_delete(initiative_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete an initiative."""
    try:
        items = [{"id": initiative_id, "type": "initiative"}]

        # Run safety checks
        blocked = run_safety_checks(
            operation="delete",
            resource_type="initiative",
            tool="ruffly-linear",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        result = mutation("""
            mutation($id: String!) {
                initiativeDelete(id: $id) {
                    success
                }
            }
        """, {"id": initiative_id})

        if result.get("initiativeDelete", {}).get("success"):
            log_operation(
                service="linear",
                operation="delete",
                resource_type="initiative",
                resource_id=initiative_id,
            )
            output(format_destructive_result("delete", "initiative", items))
        else:
            error_exit("Failed to delete initiative")
    except Exception as e:
        handle_api_error(e)


@initiatives.command("add-project")
@click.argument("initiative_id")
@click.argument("project_id")
def initiatives_add_project(initiative_id: str, project_id: str):
    """Add a project to an initiative."""
    try:
        result = mutation("""
            mutation($input: InitiativeToProjectCreateInput!) {
                initiativeToProjectCreate(input: $input) {
                    success
                    initiativeToProject {
                        id
                        initiative { id name }
                        project { id name }
                    }
                }
            }
        """, {"input": {"initiativeId": initiative_id, "projectId": project_id}})

        if result.get("initiativeToProjectCreate", {}).get("success"):
            output(result["initiativeToProjectCreate"]["initiativeToProject"])
        else:
            error_exit("Failed to add project to initiative")
    except Exception as e:
        handle_api_error(e)


@initiatives.command("remove-project")
@click.argument("relation_id")
@dry_run_option
@confirm_option
@force_option
def initiatives_remove_project(relation_id: str, dry_run: bool, confirm: bool, force: bool):
    """Remove a project from an initiative (by relation ID)."""
    try:
        items = [{"id": relation_id, "type": "initiative-project-relation"}]

        # Run safety checks
        blocked = run_safety_checks(
            operation="remove",
            resource_type="initiative-project-relation",
            tool="ruffly-linear",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        result = mutation("""
            mutation($id: String!) {
                initiativeToProjectDelete(id: $id) {
                    success
                }
            }
        """, {"id": relation_id})

        if result.get("initiativeToProjectDelete", {}).get("success"):
            output(format_destructive_result("remove", "initiative-project-relation", items))
        else:
            error_exit("Failed to remove project from initiative")
    except Exception as e:
        handle_api_error(e)


# --- Roadmaps commands ---

@cli.group()
def roadmaps():
    """Manage Linear roadmaps."""
    pass


@roadmaps.command("list")
@click.option("--limit", "-l", default=50, help="Maximum number of roadmaps")
def roadmaps_list(limit: int):
    """List all roadmaps."""
    try:
        result = query("""
            query($first: Int!) {
                roadmaps(first: $first) {
                    nodes {
                        id
                        name
                        description
                        slugId
                        createdAt
                        updatedAt
                        owner { id name }
                    }
                }
            }
        """, {"first": limit})
        output(flatten_nodes(result, "roadmaps"))
    except Exception as e:
        handle_api_error(e)


@roadmaps.command("get")
@click.argument("roadmap_id")
def roadmaps_get(roadmap_id: str):
    """Get a roadmap by ID."""
    try:
        result = query("""
            query($id: String!) {
                roadmap(id: $id) {
                    id
                    name
                    description
                    slugId
                    createdAt
                    updatedAt
                    owner { id name email }
                    creator { id name email }
                }
            }
        """, {"id": roadmap_id})
        roadmap = result.get("roadmap")
        if not roadmap:
            error_exit(f"Roadmap '{roadmap_id}' not found")
        output(roadmap)
    except Exception as e:
        handle_api_error(e)


@roadmaps.command("create")
@click.option("--name", required=True, help="Roadmap name")
@click.option("--description", help="Description")
@click.option("--owner", help="Owner user ID")
def roadmaps_create(name: str, description: Optional[str], owner: Optional[str]):
    """Create a new roadmap."""
    try:
        variables = {"name": name}
        if description:
            variables["description"] = description
        if owner:
            variables["ownerId"] = owner

        result = mutation("""
            mutation($name: String!, $description: String, $ownerId: String) {
                roadmapCreate(input: { name: $name, description: $description, ownerId: $ownerId }) {
                    success
                    roadmap { id name slugId }
                }
            }
        """, variables)

        if result.get("roadmapCreate", {}).get("success"):
            roadmap = result["roadmapCreate"]["roadmap"]
            log_operation(
                service="linear",
                operation="create",
                resource_type="roadmap",
                resource_id=roadmap.get("id"),
                details={"name": name},
            )
            output(roadmap)
        else:
            error_exit("Failed to create roadmap")
    except Exception as e:
        handle_api_error(e)


@roadmaps.command("update")
@click.argument("roadmap_id")
@click.option("--name", help="Roadmap name")
@click.option("--description", help="Description")
@click.option("--owner", help="Owner user ID")
def roadmaps_update(roadmap_id: str, name: Optional[str], description: Optional[str], owner: Optional[str]):
    """Update a roadmap."""
    try:
        variables = {"id": roadmap_id}
        if name:
            variables["name"] = name
        if description:
            variables["description"] = description
        if owner:
            variables["ownerId"] = owner

        if len(variables) == 1:
            error_exit("No fields to update")

        result = mutation("""
            mutation($id: String!, $name: String, $description: String, $ownerId: String) {
                roadmapUpdate(id: $id, input: { name: $name, description: $description, ownerId: $ownerId }) {
                    success
                    roadmap { id name }
                }
            }
        """, variables)

        if result.get("roadmapUpdate", {}).get("success"):
            changes = {k: v for k, v in variables.items() if k != "id"}
            log_operation(
                service="linear",
                operation="update",
                resource_type="roadmap",
                resource_id=roadmap_id,
                details=changes if changes else None,
            )
            output(result["roadmapUpdate"]["roadmap"])
        else:
            error_exit("Failed to update roadmap")
    except Exception as e:
        handle_api_error(e)


@roadmaps.command("delete")
@click.argument("roadmap_id")
@dry_run_option
@confirm_option
@force_option
def roadmaps_delete(roadmap_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete (archive) a roadmap."""
    try:
        items = [{"id": roadmap_id, "type": "roadmap"}]

        # Run safety checks
        blocked = run_safety_checks(
            operation="archive",
            resource_type="roadmap",
            tool="ruffly-linear",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        result = mutation("""
            mutation($id: String!) {
                roadmapArchive(id: $id) {
                    success
                }
            }
        """, {"id": roadmap_id})

        if result.get("roadmapArchive", {}).get("success"):
            log_operation(
                service="linear",
                operation="archive",
                resource_type="roadmap",
                resource_id=roadmap_id,
            )
            output(format_destructive_result("archive", "roadmap", items))
        else:
            error_exit("Failed to archive roadmap")
    except Exception as e:
        handle_api_error(e)


# --- Documents commands ---

@cli.group()
def documents():
    """Manage Linear documents."""
    pass


@documents.command("list")
@click.option("--project", help="Filter by project ID")
@click.option("--limit", "-l", default=50, help="Maximum number of documents")
def documents_list(project: Optional[str], limit: int):
    """List documents."""
    try:
        filters = []
        if project:
            filters.append(f'project: {{ id: {{ eq: "{project}" }} }}')

        filter_str = ", ".join(filters) if filters else ""
        filter_clause = f", filter: {{{filter_str}}}" if filter_str else ""

        result = query(f"""
            query($first: Int!) {{
                documents(first: $first{filter_clause}) {{
                    nodes {{
                        id
                        title
                        icon
                        slugId
                        url
                        createdAt
                        updatedAt
                        creator {{ id name }}
                        project {{ id name }}
                    }}
                }}
            }}
        """, {"first": limit})
        output(flatten_nodes(result, "documents"))
    except Exception as e:
        handle_api_error(e)


@documents.command("get")
@click.argument("document_id")
def documents_get(document_id: str):
    """Get a document by ID."""
    try:
        result = query("""
            query($id: String!) {
                document(id: $id) {
                    id
                    title
                    icon
                    content
                    slugId
                    url
                    createdAt
                    updatedAt
                    creator { id name email }
                    project { id name }
                }
            }
        """, {"id": document_id})
        doc = result.get("document")
        if not doc:
            error_exit(f"Document '{document_id}' not found")
        output(doc)
    except Exception as e:
        handle_api_error(e)


@documents.command("create")
@click.option("--title", required=True, help="Document title")
@click.option("--content", help="Document content (markdown)")
@click.option("--project", help="Project ID to attach to")
@click.option("--icon", help="Document icon")
def documents_create(title: str, content: Optional[str], project: Optional[str], icon: Optional[str]):
    """Create a new document."""
    try:
        input_data = {"title": title}
        if content:
            input_data["content"] = content
        if project:
            input_data["projectId"] = project
        if icon:
            input_data["icon"] = icon

        result = mutation("""
            mutation($input: DocumentCreateInput!) {
                documentCreate(input: $input) {
                    success
                    document {
                        id
                        title
                        slugId
                        url
                    }
                }
            }
        """, {"input": input_data})

        if result.get("documentCreate", {}).get("success"):
            document = result["documentCreate"]["document"]
            log_operation(
                service="linear",
                operation="create",
                resource_type="document",
                resource_id=document.get("id"),
                details={"title": title},
            )
            output(document)
        else:
            error_exit("Failed to create document")
    except Exception as e:
        handle_api_error(e)


@documents.command("update")
@click.argument("document_id")
@click.option("--title", help="Document title")
@click.option("--content", help="Document content (markdown)")
@click.option("--project", help="Project ID")
@click.option("--icon", help="Document icon")
def documents_update(document_id: str, title: Optional[str], content: Optional[str], project: Optional[str], icon: Optional[str]):
    """Update a document."""
    try:
        input_data = {}
        if title:
            input_data["title"] = title
        if content:
            input_data["content"] = content
        if project:
            input_data["projectId"] = project
        if icon:
            input_data["icon"] = icon

        if not input_data:
            error_exit("No fields to update")

        result = mutation("""
            mutation($id: String!, $input: DocumentUpdateInput!) {
                documentUpdate(id: $id, input: $input) {
                    success
                    document {
                        id
                        title
                        updatedAt
                    }
                }
            }
        """, {"id": document_id, "input": input_data})

        if result.get("documentUpdate", {}).get("success"):
            log_operation(
                service="linear",
                operation="update",
                resource_type="document",
                resource_id=document_id,
                details=input_data if input_data else None,
            )
            output(result["documentUpdate"]["document"])
        else:
            error_exit("Failed to update document")
    except Exception as e:
        handle_api_error(e)


@documents.command("delete")
@click.argument("document_id")
@dry_run_option
@confirm_option
@force_option
def documents_delete(document_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a document."""
    try:
        items = [{"id": document_id, "type": "document"}]

        # Run safety checks
        blocked = run_safety_checks(
            operation="delete",
            resource_type="document",
            tool="ruffly-linear",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        result = mutation("""
            mutation($id: String!) {
                documentDelete(id: $id) {
                    success
                }
            }
        """, {"id": document_id})

        if result.get("documentDelete", {}).get("success"):
            log_operation(
                service="linear",
                operation="delete",
                resource_type="document",
                resource_id=document_id,
            )
            output(format_destructive_result("delete", "document", items))
        else:
            error_exit("Failed to delete document")
    except Exception as e:
        handle_api_error(e)


@documents.command("search")
@click.argument("term")
@click.option("--limit", "-l", default=50, help="Maximum results")
def documents_search(term: str, limit: int):
    """Search documents by text."""
    try:
        result = query("""
            query($term: String!, $first: Int!) {
                searchDocuments(term: $term, first: $first) {
                    nodes {
                        id
                        title
                        icon
                        slugId
                        url
                        createdAt
                        creator { id name }
                        project { id name }
                    }
                }
            }
        """, {"term": term, "first": limit})
        output(flatten_nodes(result, "searchDocuments"))
    except Exception as e:
        handle_api_error(e)


# --- Attachments commands ---

@cli.group()
def attachments():
    """Manage Linear attachments."""
    pass


@attachments.command("list")
@click.option("--issue", help="Filter by issue ID")
@click.option("--limit", "-l", default=50, help="Maximum number of attachments")
def attachments_list(issue: Optional[str], limit: int):
    """List attachments."""
    try:
        filter_clause = ""
        if issue:
            filter_clause = f', filter: {{ issue: {{ id: {{ eq: "{issue}" }} }} }}'

        result = query(f"""
            query($first: Int!) {{
                attachments(first: $first{filter_clause}) {{
                    nodes {{
                        id
                        title
                        subtitle
                        url
                        sourceType
                        createdAt
                        issue {{
                            id
                            identifier
                            title
                        }}
                        creator {{
                            id
                            name
                        }}
                    }}
                }}
            }}
        """, {"first": limit})
        output(flatten_nodes(result, "attachments"))
    except Exception as e:
        handle_api_error(e)


@attachments.command("get")
@click.argument("attachment_id")
def attachments_get(attachment_id: str):
    """Get an attachment by ID."""
    try:
        result = query("""
            query($id: String!) {
                attachment(id: $id) {
                    id
                    title
                    subtitle
                    url
                    sourceType
                    createdAt
                    updatedAt
                    issue {
                        id
                        identifier
                        title
                    }
                    creator {
                        id
                        name
                        email
                    }
                }
            }
        """, {"id": attachment_id})
        attachment = result.get("attachment")
        if not attachment:
            error_exit(f"Attachment '{attachment_id}' not found")
        output(attachment)
    except Exception as e:
        handle_api_error(e)


@attachments.command("create")
@click.option("--issue", required=True, help="Issue ID to attach to")
@click.option("--title", required=True, help="Attachment title")
@click.option("--url", required=True, help="Attachment URL")
@click.option("--subtitle", help="Optional subtitle")
def attachments_create(issue: str, title: str, url: str, subtitle: Optional[str]):
    """Create an attachment on an issue."""
    try:
        input_data = {
            "issueId": issue,
            "title": title,
            "url": url,
        }
        if subtitle:
            input_data["subtitle"] = subtitle

        result = mutation("""
            mutation($input: AttachmentCreateInput!) {
                attachmentCreate(input: $input) {
                    success
                    attachment {
                        id
                        title
                        url
                        issue { identifier }
                    }
                }
            }
        """, {"input": input_data})

        if result.get("attachmentCreate", {}).get("success"):
            attachment = result["attachmentCreate"]["attachment"]
            log_operation(
                service="linear",
                operation="create",
                resource_type="attachment",
                resource_id=attachment.get("id"),
                details={"issue_id": issue, "title": title},
            )
            output(attachment)
        else:
            error_exit("Failed to create attachment")
    except Exception as e:
        handle_api_error(e)


@attachments.command("delete")
@click.argument("attachment_id")
@dry_run_option
@confirm_option
@force_option
def attachments_delete(attachment_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete an attachment."""
    try:
        items = [{"id": attachment_id, "type": "attachment"}]

        # Run safety checks
        blocked = run_safety_checks(
            operation="delete",
            resource_type="attachment",
            tool="ruffly-linear",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        result = mutation("""
            mutation($id: String!) {
                attachmentDelete(id: $id) {
                    success
                }
            }
        """, {"id": attachment_id})

        if result.get("attachmentDelete", {}).get("success"):
            log_operation(
                service="linear",
                operation="delete",
                resource_type="attachment",
                resource_id=attachment_id,
            )
            output(format_destructive_result("delete", "attachment", items))
        else:
            error_exit("Failed to delete attachment")
    except Exception as e:
        handle_api_error(e)


# --- Milestones commands ---

@cli.group()
def milestones():
    """Manage project milestones."""
    pass


@milestones.command("list")
@click.option("--project", help="Filter by project ID")
@click.option("--limit", "-l", default=50, help="Maximum number of milestones")
def milestones_list(project: Optional[str], limit: int):
    """List milestones."""
    try:
        filter_clause = ""
        if project:
            filter_clause = f', filter: {{ projects: {{ id: {{ eq: "{project}" }} }} }}'

        result = query(f"""
            query($first: Int!) {{
                projectMilestones(first: $first{filter_clause}) {{
                    nodes {{
                        id
                        name
                        description
                        targetDate
                        progress
                        createdAt
                        project {{
                            id
                            name
                        }}
                    }}
                }}
            }}
        """, {"first": limit})
        output(flatten_nodes(result, "projectMilestones"))
    except Exception as e:
        handle_api_error(e)


@milestones.command("get")
@click.argument("milestone_id")
def milestones_get(milestone_id: str):
    """Get a milestone by ID."""
    try:
        result = query("""
            query($id: String!) {
                projectMilestone(id: $id) {
                    id
                    name
                    description
                    targetDate
                    progress
                    createdAt
                    updatedAt
                    project {
                        id
                        name
                        state
                    }
                }
            }
        """, {"id": milestone_id})
        milestone = result.get("projectMilestone")
        if not milestone:
            error_exit(f"Milestone '{milestone_id}' not found")
        output(milestone)
    except Exception as e:
        handle_api_error(e)


@milestones.command("create")
@click.option("--name", required=True, help="Milestone name")
@click.option("--project", required=True, help="Project ID")
@click.option("--description", help="Description")
@click.option("--target-date", help="Target date (YYYY-MM-DD)")
def milestones_create(name: str, project: str, description: Optional[str], target_date: Optional[str]):
    """Create a new milestone."""
    try:
        variables = {
            "name": name,
            "projectId": project,
        }
        if description:
            variables["description"] = description
        if target_date:
            variables["targetDate"] = target_date

        result = mutation("""
            mutation($name: String!, $projectId: String!, $description: String, $targetDate: TimelessDate) {
                projectMilestoneCreate(input: {
                    name: $name,
                    projectId: $projectId,
                    description: $description,
                    targetDate: $targetDate
                }) {
                    success
                    projectMilestone {
                        id
                        name
                        targetDate
                    }
                }
            }
        """, variables)

        if result.get("projectMilestoneCreate", {}).get("success"):
            milestone = result["projectMilestoneCreate"]["projectMilestone"]
            log_operation(
                service="linear",
                operation="create",
                resource_type="milestone",
                resource_id=milestone.get("id"),
                details={"name": name, "project_id": project},
            )
            output(milestone)
        else:
            error_exit("Failed to create milestone")
    except Exception as e:
        handle_api_error(e)


@milestones.command("update")
@click.argument("milestone_id")
@click.option("--name", help="Milestone name")
@click.option("--description", help="Description")
@click.option("--target-date", help="Target date (YYYY-MM-DD)")
def milestones_update(milestone_id: str, name: Optional[str], description: Optional[str], target_date: Optional[str]):
    """Update a milestone."""
    try:
        variables = {"id": milestone_id}
        if name:
            variables["name"] = name
        if description:
            variables["description"] = description
        if target_date:
            variables["targetDate"] = target_date

        if len(variables) == 1:
            error_exit("No fields to update")

        result = mutation("""
            mutation($id: String!, $name: String, $description: String, $targetDate: TimelessDate) {
                projectMilestoneUpdate(id: $id, input: {
                    name: $name,
                    description: $description,
                    targetDate: $targetDate
                }) {
                    success
                    projectMilestone {
                        id
                        name
                        targetDate
                    }
                }
            }
        """, variables)

        if result.get("projectMilestoneUpdate", {}).get("success"):
            changes = {k: v for k, v in variables.items() if k != "id"}
            log_operation(
                service="linear",
                operation="update",
                resource_type="milestone",
                resource_id=milestone_id,
                details=changes if changes else None,
            )
            output(result["projectMilestoneUpdate"]["projectMilestone"])
        else:
            error_exit("Failed to update milestone")
    except Exception as e:
        handle_api_error(e)


@milestones.command("delete")
@click.argument("milestone_id")
@dry_run_option
@confirm_option
@force_option
def milestones_delete(milestone_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a milestone."""
    try:
        items = [{"id": milestone_id, "type": "milestone"}]

        # Run safety checks
        blocked = run_safety_checks(
            operation="delete",
            resource_type="milestone",
            tool="ruffly-linear",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        result = mutation("""
            mutation($id: String!) {
                projectMilestoneDelete(id: $id) {
                    success
                }
            }
        """, {"id": milestone_id})

        if result.get("projectMilestoneDelete", {}).get("success"):
            log_operation(
                service="linear",
                operation="delete",
                resource_type="milestone",
                resource_id=milestone_id,
            )
            output(format_destructive_result("delete", "milestone", items))
        else:
            error_exit("Failed to delete milestone")
    except Exception as e:
        handle_api_error(e)


@milestones.command("issues")
@click.argument("milestone_id")
@click.option("--limit", "-l", default=50, help="Maximum number of issues")
def milestones_issues(milestone_id: str, limit: int):
    """List issues in a milestone."""
    try:
        result = query("""
            query($id: String!, $first: Int!) {
                projectMilestone(id: $id) {
                    id
                    name
                    issues(first: $first) {
                        nodes {
                            id
                            identifier
                            title
                            state { name type }
                            priority
                            assignee { name }
                        }
                    }
                }
            }
        """, {"id": milestone_id, "first": limit})

        milestone = result.get("projectMilestone")
        if not milestone:
            error_exit(f"Milestone '{milestone_id}' not found")

        output(flatten_nodes(milestone, "issues"))
    except Exception as e:
        handle_api_error(e)


@milestones.command("add-issue")
@click.argument("milestone_id")
@click.argument("issue_id")
def milestones_add_issue(milestone_id: str, issue_id: str):
    """Add an issue to a milestone."""
    try:
        result = mutation("""
            mutation($id: String!, $milestoneId: String!) {
                issueUpdate(id: $id, input: { projectMilestoneId: $milestoneId }) {
                    success
                    issue {
                        id
                        identifier
                        projectMilestone { id name }
                    }
                }
            }
        """, {"id": issue_id, "milestoneId": milestone_id})

        if result.get("issueUpdate", {}).get("success"):
            output(result["issueUpdate"]["issue"])
        else:
            error_exit("Failed to add issue to milestone")
    except Exception as e:
        handle_api_error(e)


@milestones.command("remove-issue")
@click.argument("issue_id")
@dry_run_option
@confirm_option
@force_option
def milestones_remove_issue(issue_id: str, dry_run: bool, confirm: bool, force: bool):
    """Remove an issue from its milestone."""
    try:
        items = [{"id": issue_id, "type": "issue-milestone-relation"}]

        # Run safety checks
        blocked = run_safety_checks(
            operation="remove",
            resource_type="issue-milestone-relation",
            tool="ruffly-linear",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        result = mutation("""
            mutation($id: String!) {
                issueUpdate(id: $id, input: { projectMilestoneId: null }) {
                    success
                    issue {
                        id
                        identifier
                    }
                }
            }
        """, {"id": issue_id})

        if result.get("issueUpdate", {}).get("success"):
            output(format_destructive_result("remove", "issue-milestone-relation", items))
        else:
            error_exit("Failed to remove issue from milestone")
    except Exception as e:
        handle_api_error(e)


# --- Webhooks commands ---

@cli.group()
def webhooks():
    """Manage Linear webhooks."""
    pass


@webhooks.command("list")
@click.option("--limit", "-l", default=50, help="Maximum number of webhooks")
def webhooks_list(limit: int):
    """List all webhooks."""
    try:
        result = query("""
            query($first: Int!) {
                webhooks(first: $first) {
                    nodes {
                        id
                        label
                        url
                        enabled
                        createdAt
                        team { id name key }
                        creator { id name }
                        resourceTypes
                    }
                }
            }
        """, {"first": limit})
        output(flatten_nodes(result, "webhooks"))
    except Exception as e:
        handle_api_error(e)


@webhooks.command("get")
@click.argument("webhook_id")
def webhooks_get(webhook_id: str):
    """Get a webhook by ID."""
    try:
        result = query("""
            query($id: String!) {
                webhook(id: $id) {
                    id
                    label
                    url
                    enabled
                    secret
                    createdAt
                    updatedAt
                    team { id name key }
                    creator { id name email }
                    resourceTypes
                    allPublicTeams
                }
            }
        """, {"id": webhook_id})
        webhook = result.get("webhook")
        if not webhook:
            error_exit(f"Webhook '{webhook_id}' not found")
        output(webhook)
    except Exception as e:
        handle_api_error(e)


@webhooks.command("create")
@click.option("--url", required=True, help="Webhook URL")
@click.option("--label", help="Webhook label")
@click.option("--team", help="Team ID to scope webhook to")
@click.option("--resource-types", help="Comma-separated resource types (Issue,Project,Comment,etc)")
def webhooks_create(url: str, label: Optional[str], team: Optional[str], resource_types: Optional[str]):
    """Create a new webhook."""
    try:
        variables = {"url": url, "resourceTypes": []}
        if label:
            variables["label"] = label
        if team:
            variables["teamId"] = team
        if resource_types:
            variables["resourceTypes"] = resource_types.split(",")

        result = mutation("""
            mutation($url: String!, $label: String, $teamId: String, $resourceTypes: [String!]!) {
                webhookCreate(input: {
                    url: $url,
                    label: $label,
                    teamId: $teamId,
                    resourceTypes: $resourceTypes
                }) {
                    success
                    webhook {
                        id
                        label
                        url
                        enabled
                    }
                }
            }
        """, variables)

        if result.get("webhookCreate", {}).get("success"):
            webhook = result["webhookCreate"]["webhook"]
            log_operation(
                service="linear",
                operation="create",
                resource_type="webhook",
                resource_id=webhook.get("id"),
                details={"url": url, "label": label},
            )
            output(webhook)
        else:
            error_exit("Failed to create webhook")
    except Exception as e:
        handle_api_error(e)


@webhooks.command("update")
@click.argument("webhook_id")
@click.option("--url", help="Webhook URL")
@click.option("--label", help="Webhook label")
@click.option("--enabled/--disabled", default=None, help="Enable or disable webhook")
def webhooks_update(webhook_id: str, url: Optional[str], label: Optional[str], enabled: Optional[bool]):
    """Update a webhook."""
    try:
        variables = {"id": webhook_id}
        if url:
            variables["url"] = url
        if label:
            variables["label"] = label
        if enabled is not None:
            variables["enabled"] = enabled

        if len(variables) == 1:
            error_exit("No fields to update")

        result = mutation("""
            mutation($id: String!, $url: String, $label: String, $enabled: Boolean) {
                webhookUpdate(id: $id, input: { url: $url, label: $label, enabled: $enabled }) {
                    success
                    webhook {
                        id
                        label
                        enabled
                    }
                }
            }
        """, variables)

        if result.get("webhookUpdate", {}).get("success"):
            changes = {k: v for k, v in variables.items() if k != "id"}
            log_operation(
                service="linear",
                operation="update",
                resource_type="webhook",
                resource_id=webhook_id,
                details=changes if changes else None,
            )
            output(result["webhookUpdate"]["webhook"])
        else:
            error_exit("Failed to update webhook")
    except Exception as e:
        handle_api_error(e)


@webhooks.command("delete")
@click.argument("webhook_id")
@dry_run_option
@confirm_option
@force_option
def webhooks_delete(webhook_id: str, dry_run: bool, confirm: bool, force: bool):
    """Delete a webhook."""
    try:
        items = [{"id": webhook_id, "type": "webhook"}]

        # Run safety checks
        blocked = run_safety_checks(
            operation="delete",
            resource_type="webhook",
            tool="ruffly-linear",
            affected_items=items,
            dry_run=dry_run,
            confirm=confirm,
            force=force,
        )
        if blocked:
            output(blocked)
            sys.exit(2 if blocked.get("status") else 0)

        result = mutation("""
            mutation($id: String!) {
                webhookDelete(id: $id) {
                    success
                }
            }
        """, {"id": webhook_id})

        if result.get("webhookDelete", {}).get("success"):
            log_operation(
                service="linear",
                operation="delete",
                resource_type="webhook",
                resource_id=webhook_id,
            )
            output(format_destructive_result("delete", "webhook", items))
        else:
            error_exit("Failed to delete webhook")
    except Exception as e:
        handle_api_error(e)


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
@click.argument("cache_type", required=False)
def cache_clear(cache_type: Optional[str]):
    """Clear cached data.

    CACHE_TYPE can be: teams, users, states, labels, or omit to clear all.
    """
    if cache_type:
        # Clear specific cache type
        valid_types = ["teams", "users", "states", "labels", "team_key"]
        if cache_type not in valid_types:
            error_exit(f"Unknown cache type: {cache_type}. Valid: {', '.join(valid_types)}")

        count = cache.invalidate_pattern(f"{cache_type}_")
        output({
            "cleared": True,
            "type": cache_type,
            "entries_removed": count,
        })
    else:
        # Clear all cache
        count = cache.clear()
        output({
            "cleared": True,
            "type": "all",
            "entries_removed": count,
        })


@cache_group.command("cleanup")
def cache_cleanup():
    """Remove expired cache entries."""
    count = cache.cleanup()
    output({
        "cleaned": True,
        "expired_entries_removed": count,
    })


# --- Audit commands ---

from ruffly_utils.audit import get_audit_log, clear_audit_log, get_audit_stats


@cli.group()
def audit():
    """View audit log of mutations."""
    pass


@audit.command("list")
@click.option("--days", "-d", default=7, help="Days to look back")
@click.option("--operation", "-o", type=click.Choice(["create", "update", "delete", "archive"]), help="Filter by operation")
@click.option("--type", "-t", "resource_type", help="Filter by resource type")
@click.option("--limit", "-n", default=50, help="Maximum entries")
def audit_list(days: int, operation: Optional[str], resource_type: Optional[str], limit: int):
    """List recent audit log entries."""
    entries = get_audit_log(
        service="linear",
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
    if "linear" in stats.get("services", {}):
        output(stats["services"]["linear"])
    else:
        output({"entries": 0, "message": "No audit logs for linear"})


@audit.command("cleanup")
@click.option("--days", "-d", default=30, help="Keep logs newer than this many days")
def audit_cleanup(days: int):
    """Remove old audit log files."""
    removed = clear_audit_log(service="linear", days_to_keep=days)
    output({"removed_files": removed, "kept_days": days})


if __name__ == "__main__":
    cli()
