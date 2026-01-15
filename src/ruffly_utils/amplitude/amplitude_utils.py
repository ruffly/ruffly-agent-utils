#!/usr/bin/env python3
"""Amplitude Analytics CLI wrapper with JSON output.

Provides commands for:
- Charts: Query saved dashboard charts
- Segments: Event segmentation queries
- Funnels: Funnel analysis
- Retention: User retention analysis
- Users: User lookup and activity
- Events: Event export
- Cohorts: Cohort management
- Taxonomy: Event and property definitions
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

import click
import requests

from ruffly_utils.update_check import add_update_check_to_cli

# Cache configuration
CACHE_DIR = Path.home() / ".cache" / "ruffly-amplitude"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

# Project credentials cache file (legacy, now uses .env)
PROJECT_CREDS_FILE = CACHE_DIR / "project_credentials.json"

# .env file for project credentials
ENV_FILE = Path.cwd() / ".env"

# TTL in seconds for different cache types
TTL_TAXONOMY = 3600  # 1 hour - taxonomy changes rarely
TTL_COHORTS = 300  # 5 minutes
TTL_CHARTS = 60  # 1 minute

# Amplitude API endpoints
API_BASE = "https://amplitude.com/api/2"
DASHBOARD_API = "https://amplitude.com/api/3"
EXPORT_API = "https://amplitude.com/api/2"

# Credential names
CREDENTIAL_API_KEY = "AMPLITUDE_API_KEY"
CREDENTIAL_SECRET_KEY = "AMPLITUDE_SECRET_KEY"

# Default auth type for credentials lookup
AUTH_TYPE = "team"

# Default project (frontend/client is most common)
DEFAULT_PROJECT = "frontend"


def _normalize_project_key(project_name: str) -> str:
    """Normalize project name to env var suffix (FRONTEND, BACKEND, etc.)."""
    name = project_name.lower()
    if "frontend" in name or "client" in name:
        return "FRONTEND"
    elif "backend" in name:
        return "BACKEND"
    else:
        # Use the name as-is, uppercased
        return name.upper().replace(" ", "_").replace("-", "_")


def _read_env_file() -> dict[str, str]:
    """Read .env file into a dict."""
    env_vars = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                env_vars[key.strip()] = value.strip().strip('"').strip("'")
    return env_vars


def _write_env_var(key: str, value: str) -> None:
    """Write or update a variable in .env file."""
    env_vars = _read_env_file()
    env_vars[key] = value

    # Write back
    lines = []
    for k, v in env_vars.items():
        lines.append(f'{k}="{v}"')
    ENV_FILE.write_text("\n".join(lines) + "\n")


def get_cached_project_credentials() -> dict[str, dict[str, str]]:
    """Get cached project credentials from .env file."""
    env_vars = _read_env_file()
    projects = {}

    # Look for AMPLITUDE_API_KEY_<PROJECT> patterns
    for key, value in env_vars.items():
        if key.startswith("AMPLITUDE_API_KEY_") and not key.endswith("_SECRET"):
            project = key.replace("AMPLITUDE_API_KEY_", "").lower()
            secret_key = env_vars.get(f"AMPLITUDE_SECRET_KEY_{project.upper()}", "")
            if secret_key:
                projects[project] = {
                    "api_key": value,
                    "secret_key": secret_key,
                }

    return projects


def save_project_credentials(project_name: str, api_key: str, secret_key: str) -> None:
    """Cache project credentials in .env for fast switching."""
    project_key = _normalize_project_key(project_name)
    _write_env_var(f"AMPLITUDE_API_KEY_{project_key}", api_key)
    _write_env_var(f"AMPLITUDE_SECRET_KEY_{project_key}", secret_key)


def get_current_project() -> Optional[str]:
    """Get the currently active project name from .env."""
    env_vars = _read_env_file()
    return env_vars.get("AMPLITUDE_CURRENT_PROJECT")


def set_current_project(project_name: str) -> None:
    """Set the current project name in .env."""
    project_key = _normalize_project_key(project_name)
    _write_env_var("AMPLITUDE_CURRENT_PROJECT", project_key.lower())


def output(data: Any) -> None:
    """Print data as JSON to stdout."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


def get_credentials() -> dict[str, str]:
    """Get Amplitude credentials from ruffly-credentials or environment."""
    creds = {}

    # Try ruffly-credentials first
    try:
        result = subprocess.run(
            ["ruffly-credentials", "get", CREDENTIAL_API_KEY, "--auth-type", AUTH_TYPE],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            if data.get("value"):
                creds["api_key"] = data["value"]
    except (subprocess.SubprocessError, json.JSONDecodeError, FileNotFoundError):
        pass

    try:
        result = subprocess.run(
            ["ruffly-credentials", "get", CREDENTIAL_SECRET_KEY, "--auth-type", AUTH_TYPE],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            if data.get("value"):
                creds["secret_key"] = data["value"]
    except (subprocess.SubprocessError, json.JSONDecodeError, FileNotFoundError):
        pass

    # Fall back to environment variables
    if "api_key" not in creds:
        creds["api_key"] = os.environ.get("AMPLITUDE_API_KEY", "")
    if "secret_key" not in creds:
        creds["secret_key"] = os.environ.get("AMPLITUDE_SECRET_KEY", "")

    return creds


class AmplitudeAPIError(Exception):
    """Amplitude API error with status code."""

    def __init__(self, message: str, status_code: int = 0):
        super().__init__(message)
        self.status_code = status_code


class SimpleCache:
    """Simple file-based cache for API responses."""

    def __init__(self, cache_dir: Path = CACHE_DIR):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _get_cache_path(self, key: str) -> Path:
        safe_key = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
        return self.cache_dir / f"{safe_key}.json"

    def get(self, key: str, ttl: int) -> Optional[Any]:
        cache_path = self._get_cache_path(key)
        if not cache_path.exists():
            return None

        try:
            with open(cache_path) as f:
                cached = json.load(f)
            cached_at = datetime.fromisoformat(cached["cached_at"])
            if (datetime.utcnow() - cached_at).total_seconds() > ttl:
                return None
            return cached["data"]
        except (json.JSONDecodeError, KeyError, ValueError):
            return None

    def set(self, key: str, data: Any, ttl: int) -> None:
        cache_path = self._get_cache_path(key)
        with open(cache_path, "w") as f:
            json.dump({"cached_at": datetime.utcnow().isoformat(), "ttl": ttl, "data": data}, f)

    def clear(self) -> int:
        count = 0
        for f in self.cache_dir.glob("*.json"):
            f.unlink()
            count += 1
        return count

    def stats(self) -> dict:
        files = list(self.cache_dir.glob("*.json"))
        total_size = sum(f.stat().st_size for f in files)
        return {
            "entries": len(files),
            "total_size_bytes": total_size,
            "cache_dir": str(self.cache_dir),
        }


cache = SimpleCache()


class AmplitudeClient:
    """Amplitude API client."""

    def __init__(self, creds: dict[str, str]):
        self.api_key = creds.get("api_key", "")
        self.secret_key = creds.get("secret_key", "")
        self.session = self._get_session(creds)

    def _get_session(self, creds: dict) -> requests.Session:
        if not creds.get("api_key") or not creds.get("secret_key"):
            error_exit(
                "Amplitude credentials not found. Set up with:\n"
                "  ruffly-credentials set AMPLITUDE_API_KEY <your-api-key>\n"
                "  ruffly-credentials set AMPLITUDE_SECRET_KEY <your-secret-key>\n\n"
                "Get your keys from Amplitude:\n"
                "  Settings > Projects > API Keys"
            )
        session = requests.Session()
        session.auth = (creds["api_key"], creds["secret_key"])
        return session

    def _request(
        self,
        method: str,
        url: str,
        params: Optional[dict] = None,
        data: Optional[dict] = None,
    ) -> Any:
        """Make an API request."""
        try:
            resp = self.session.request(method, url, params=params, json=data)
            if resp.status_code == 401:
                raise AmplitudeAPIError(
                    "Authentication failed. Check your API key and secret.\n"
                    "Try: ruffly-credentials refresh AMPLITUDE_API_KEY",
                    status_code=401,
                )
            if resp.status_code == 429:
                raise AmplitudeAPIError(
                    "Rate limit exceeded. Amplitude limits: 5 concurrent requests, "
                    "1000 cost per 5 minutes.",
                    status_code=429,
                )
            if resp.status_code >= 400:
                error_msg = resp.text
                try:
                    error_data = resp.json()
                    error_msg = error_data.get("error", error_msg)
                except json.JSONDecodeError:
                    pass
                raise AmplitudeAPIError(f"API error: {error_msg}", status_code=resp.status_code)
            return resp.json() if resp.text else {}
        except requests.RequestException as e:
            raise AmplitudeAPIError(f"Request failed: {e}")

    # Chart queries (Dashboard REST API)
    def query_chart(
        self,
        chart_id: str,
        start: Optional[str] = None,
        end: Optional[str] = None,
    ) -> dict:
        """Query a saved chart and get results."""
        url = f"{DASHBOARD_API}/chart/{chart_id}/query"
        params = {}
        if start:
            params["start"] = start
        if end:
            params["end"] = end
        return self._request("GET", url, params=params)

    # Event Segmentation
    def segment_events(
        self,
        event: str,
        start: str,
        end: str,
        group_by: Optional[list[str]] = None,
        filters: Optional[list[dict]] = None,
    ) -> dict:
        """Run event segmentation query."""
        url = f"{API_BASE}/events/segmentation"

        # Build the event object
        event_obj = {"event_type": event}
        if filters:
            event_obj["filters"] = filters
        if group_by:
            event_obj["group_by"] = [{"type": "user", "value": g} for g in group_by]

        params = {
            "e": json.dumps(event_obj),
            "start": start,
            "end": end,
        }
        return self._request("GET", url, params=params)

    # Funnel Analysis
    def query_funnel(
        self,
        events: list[str],
        start: str,
        end: str,
    ) -> dict:
        """Run funnel analysis for a list of events."""
        url = f"{API_BASE}/funnels"
        event_objects = [{"event_type": e} for e in events]
        params = {
            "e": json.dumps(event_objects),
            "start": start,
            "end": end,
        }
        return self._request("GET", url, params=params)

    # Retention Analysis
    def query_retention(
        self,
        start_event: str,
        return_event: str,
        start: str,
        end: str,
    ) -> dict:
        """Run retention analysis."""
        url = f"{API_BASE}/retention"
        params = {
            "se": json.dumps({"event_type": start_event}),
            "re": json.dumps({"event_type": return_event}),
            "start": start,
            "end": end,
        }
        return self._request("GET", url, params=params)

    # User Activity
    def get_user(self, user_id: str) -> dict:
        """Get user properties."""
        url = f"{API_BASE}/useractivity"
        params = {"user": user_id}
        return self._request("GET", url, params=params)

    def get_user_events(
        self,
        user_id: str,
        offset: int = 0,
        limit: int = 100,
    ) -> dict:
        """Get events for a specific user."""
        url = f"{API_BASE}/useractivity"
        params = {
            "user": user_id,
            "offset": offset,
            "limit": limit,
        }
        return self._request("GET", url, params=params)

    # Cohorts
    def list_cohorts(self) -> list[dict]:
        """List all cohorts."""
        url = f"{API_BASE}/cohorts"
        result = self._request("GET", url)
        return result.get("cohorts", [])

    def get_cohort(self, cohort_id: str) -> dict:
        """Get cohort details."""
        url = f"{API_BASE}/cohorts/{cohort_id}"
        return self._request("GET", url)

    def export_cohort(self, cohort_id: str) -> dict:
        """Export cohort users."""
        url = f"{API_BASE}/cohorts/{cohort_id}/export"
        return self._request("GET", url)

    # Export API
    def export_events(
        self,
        start: str,
        end: str,
    ) -> dict:
        """Export raw events for a date range."""
        url = f"{EXPORT_API}/export"
        params = {
            "start": start,
            "end": end,
        }
        return self._request("GET", url, params=params)

    # Taxonomy API
    def list_event_types(self) -> list[dict]:
        """List all event types."""
        url = f"{API_BASE}/taxonomy/event"
        result = self._request("GET", url)
        return result.get("data", [])

    def get_event_properties(self, event_type: str) -> list[dict]:
        """Get properties for an event type."""
        url = f"{API_BASE}/taxonomy/event/{event_type}/properties"
        result = self._request("GET", url)
        return result.get("data", [])

    def list_user_properties(self) -> list[dict]:
        """List all user properties."""
        url = f"{API_BASE}/taxonomy/user-property"
        result = self._request("GET", url)
        return result.get("data", [])

    # Revenue LTV
    def query_revenue_ltv(
        self,
        start: str,
        end: str,
        interval: Optional[int] = None,
        m: Optional[int] = None,
    ) -> dict:
        """Query Revenue LTV data.

        Args:
            start: Start date (YYYYMMDD)
            end: End date (YYYYMMDD)
            interval: Aggregation interval in days (e.g., 7 for weekly)
            m: Number of paying users to consider
        """
        url = f"{API_BASE}/revenue/ltv"
        params = {"start": start, "end": end}
        if interval:
            params["i"] = interval
        if m:
            params["m"] = m
        return self._request("GET", url, params=params)

    # User Composition
    def query_user_composition(
        self,
        start: str,
        end: str,
        prop: str,
    ) -> dict:
        """Query user composition by property.

        Args:
            start: Start date (YYYYMMDD)
            end: End date (YYYYMMDD)
            prop: Property to analyze (e.g., 'country', 'platform', or 'gp:custom_prop')
        """
        url = f"{API_BASE}/composition"
        params = {"start": start, "end": end, "p": prop}
        return self._request("GET", url, params=params)

    # Active/New Users
    def query_active_users(
        self,
        start: str,
        end: str,
        interval: int = 1,
    ) -> dict:
        """Query active and new user counts.

        Args:
            start: Start date (YYYYMMDD)
            end: End date (YYYYMMDD)
            interval: Aggregation interval in days
        """
        url = f"{API_BASE}/users"
        params = {"start": start, "end": end, "i": interval}
        return self._request("GET", url, params=params)

    # User Sessions
    def query_sessions(
        self,
        start: str,
        end: str,
    ) -> dict:
        """Query session data.

        Args:
            start: Start date (YYYYMMDD)
            end: End date (YYYYMMDD)
        """
        url = f"{API_BASE}/sessions/length"
        params = {"start": start, "end": end}
        return self._request("GET", url, params=params)


def get_client() -> AmplitudeClient:
    """Get an authenticated Amplitude client."""
    creds = get_credentials()
    return AmplitudeClient(creds)


def handle_api_error(e: Exception) -> None:
    """Handle API errors consistently."""
    if isinstance(e, AmplitudeAPIError):
        error_exit(str(e))
    else:
        error_exit(f"Unexpected error: {e}")


def parse_date(date_str: str, default_days_ago: int = 7) -> str:
    """Parse date string or return default."""
    if date_str:
        return date_str
    return (datetime.now() - timedelta(days=default_days_ago)).strftime("%Y%m%d")


def format_date_range(start: Optional[str], end: Optional[str], days: int = 7) -> tuple[str, str]:
    """Format date range, defaulting to last N days."""
    if not end:
        end = datetime.now().strftime("%Y%m%d")
    if not start:
        end_dt = datetime.strptime(end, "%Y%m%d")
        start = (end_dt - timedelta(days=days)).strftime("%Y%m%d")
    return start, end


# --- CLI ---


@click.group()
def cli():
    """Amplitude Analytics CLI.

    Query charts, analyze events, manage cohorts, and explore user behavior.
    """
    pass


add_update_check_to_cli(cli)


# --- Auth commands ---


@cli.group()
def auth():
    """Authentication commands."""
    pass


@auth.command("status")
def auth_status():
    """Check authentication status and current project."""
    try:
        client = get_client()
        # Test with a simple taxonomy request
        events = client.list_event_types()
        current_project = get_current_project()

        # Show cached projects
        cached = get_cached_project_credentials()
        cached_projects = list(cached.keys()) if cached else []

        output({
            "authenticated": True,
            "api_key": client.api_key[:8] + "..." if client.api_key else None,
            "current_project": current_project,
            "cached_projects": cached_projects,
            "event_types_count": len(events),
        })
    except AmplitudeAPIError as e:
        if e.status_code == 401:
            output({
                "authenticated": False,
                "error": "Authentication failed",
                "current_project": get_current_project(),
            })
        else:
            handle_api_error(e)
    except Exception as e:
        handle_api_error(e)


@auth.command("setup")
@click.option("--api-key", required=True, help="Amplitude API key")
@click.option("--secret-key", required=True, help="Amplitude secret key")
def auth_setup(api_key: str, secret_key: str):
    """Set up Amplitude credentials."""
    try:
        # Store API key
        subprocess.run(
            ["ruffly-credentials", "set", CREDENTIAL_API_KEY, api_key],
            check=True,
            capture_output=True,
        )
        # Store secret key
        subprocess.run(
            ["ruffly-credentials", "set", CREDENTIAL_SECRET_KEY, secret_key],
            check=True,
            capture_output=True,
        )
        output({"success": True, "message": "Credentials stored successfully"})
    except subprocess.CalledProcessError as e:
        error_exit(f"Failed to store credentials: {e.stderr.decode() if e.stderr else str(e)}")


# --- Projects commands ---


@cli.group()
def projects():
    """Manage Amplitude projects.

    team has multiple Amplitude projects (backend, frontend).
    Use these commands to switch between them.
    """
    pass


@projects.command("list")
def projects_list():
    """List available Amplitude projects from 1Password.

    Looks for items named "Amplitude - <project-name>" in 1Password.
    """
    try:
        # Use team account for team credentials
        env = {**os.environ, "OP_ACCOUNT": "team"}

        # Query 1Password for Amplitude items
        result = subprocess.run(
            ["ruffly-onepassword", "list", "--tag", "amplitude"],
            capture_output=True,
            text=True,
            env=env,
        )

        items = []
        if result.returncode == 0:
            try:
                items = json.loads(result.stdout)
            except json.JSONDecodeError:
                pass

        # If no tagged items, try searching by name pattern
        if not items:
            result = subprocess.run(
                ["ruffly-onepassword", "list"],
                capture_output=True,
                text=True,
                env=env,
            )
            if result.returncode == 0:
                try:
                    all_items = json.loads(result.stdout)
                    items = [
                        item for item in all_items
                        if item.get("title", "").lower().startswith("amplitude")
                    ]
                except json.JSONDecodeError:
                    pass

        if not items:
            output({
                "projects": [],
                "message": "No Amplitude projects found in 1Password. Store credentials with:\n"
                           "  ruffly-onepassword create 'Amplitude - <project-name>' "
                           "-f api_key=xxx -f secret_key=xxx",
            })
            return

        projects_data = []
        for item in items:
            title = item.get("title", "")
            # Extract project name from "Amplitude - project (description)"
            if title.lower().startswith("amplitude"):
                name = title.replace("Amplitude - ", "").replace("Amplitude ", "")
                projects_data.append({
                    "name": name,
                    "item_title": title,
                    "id": item.get("id"),
                })

        output(projects_data)
    except Exception as e:
        error_exit(f"Failed to list projects: {e}")


@projects.command("use")
@click.argument("project_name")
@click.option("--refresh", is_flag=True, help="Force refresh from 1Password")
def projects_use(project_name: str, refresh: bool):
    """Switch to a different Amplitude project.

    PROJECT_NAME can be partial (e.g., "backend" matches "numbox (backend)").

    First checks local cache for credentials. If not found (or --refresh),
    loads from 1Password and caches locally for fast switching.

    Examples:
      ruffly-amplitude projects use frontend   # Switch to frontend (most common)
      ruffly-amplitude projects use backend    # Switch to backend
      ruffly-amplitude projects use backend --refresh  # Force 1Password refresh
    """
    try:
        project_lower = project_name.lower()

        # Normalize project name
        normalized = _normalize_project_key(project_name).lower()

        # Check .env cache first (unless refresh requested)
        if not refresh:
            cached_creds = get_cached_project_credentials()
            if normalized in cached_creds:
                creds = cached_creds[normalized]
                # Use cached credentials - just update current project and set active creds
                subprocess.run(
                    ["ruffly-credentials", "set", CREDENTIAL_API_KEY, creds["api_key"]],
                    check=True,
                    capture_output=True,
                )
                subprocess.run(
                    ["ruffly-credentials", "set", CREDENTIAL_SECRET_KEY, creds["secret_key"]],
                    check=True,
                    capture_output=True,
                )
                set_current_project(normalized)
                cache.clear()

                output({
                    "switched": True,
                    "project": normalized,
                    "source": ".env cache",
                    "message": f"Switched to {normalized} (from .env)",
                })
                return

        # Not in cache or refresh requested - fetch from 1Password
        # Use team account for team credentials
        env = {**os.environ, "OP_ACCOUNT": "team"}

        # First, list available projects
        result = subprocess.run(
            ["ruffly-onepassword", "list"],
            capture_output=True,
            text=True,
            env=env,
        )

        if result.returncode != 0:
            error_exit("Failed to query 1Password")

        all_items = json.loads(result.stdout)
        amplitude_items = [
            item for item in all_items
            if item.get("title", "").lower().startswith("amplitude")
        ]

        # Find matching project
        matching = None
        project_lower = project_name.lower()
        for item in amplitude_items:
            title = item.get("title", "").lower()
            if project_lower in title:
                matching = item
                break

        if not matching:
            available = [item.get("title") for item in amplitude_items]
            error_exit(
                f"Project '{project_name}' not found.\n"
                f"Available: {', '.join(available) if available else 'none'}"
            )

        # Get credentials from 1Password
        item_title = matching.get("title")
        result = subprocess.run(
            ["ruffly-onepassword", "get", item_title],
            capture_output=True,
            text=True,
            env=env,
        )

        if result.returncode != 0:
            error_exit(f"Failed to get credentials from 1Password: {result.stderr}")

        item_data = json.loads(result.stdout)
        fields = item_data.get("fields", [])

        # Extract api_key and secret_key
        api_key = None
        secret_key = None
        for field in fields:
            label = field.get("label", "").lower()
            value = field.get("value", "")
            if "api" in label and "key" in label:
                api_key = value
            elif "secret" in label:
                secret_key = value

        if not api_key or not secret_key:
            error_exit(
                f"Item '{item_title}' missing api_key or secret_key fields.\n"
                "Expected fields: 'api_key' and 'secret_key'"
            )

        # Normalize project key
        project_key = _normalize_project_key(project_name)

        # Store credentials locally via ruffly-credentials (for active use)
        subprocess.run(
            ["ruffly-credentials", "set", CREDENTIAL_API_KEY, api_key],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["ruffly-credentials", "set", CREDENTIAL_SECRET_KEY, secret_key],
            check=True,
            capture_output=True,
        )

        # Cache credentials in .env with project suffix for fast switching
        save_project_credentials(project_key, api_key, secret_key)
        set_current_project(project_key)

        # Clear cache since we're switching projects
        cache.clear()

        output({
            "switched": True,
            "project": project_key.lower(),
            "item_title": item_title,
            "source": "1Password",
            "message": f"Now using {project_key.lower()} ({item_title}). Cached to .env for fast switching.",
        })
    except json.JSONDecodeError:
        error_exit("Failed to parse 1Password response")
    except subprocess.CalledProcessError as e:
        error_exit(f"Failed to store credentials: {e}")
    except Exception as e:
        error_exit(f"Failed to switch project: {e}")


@cli.command()
def test():
    """Test API connection."""
    try:
        client = get_client()
        # Test with taxonomy request
        events = client.list_event_types()
        output({
            "connected": True,
            "message": "API connection successful",
            "event_types_count": len(events),
        })
    except Exception as e:
        handle_api_error(e)


# --- Charts commands ---


@cli.group()
def charts():
    """Query saved dashboard charts."""
    pass


@charts.command("query")
@click.argument("chart_id")
@click.option("--start", "-s", help="Start date (YYYYMMDD)")
@click.option("--end", "-e", help="End date (YYYYMMDD)")
@click.option("--format", "fmt", type=click.Choice(["json", "csv"]), default="json", help="Output format")
def charts_query(chart_id: str, start: Optional[str], end: Optional[str], fmt: str):
    """Query a saved chart and get results."""
    try:
        client = get_client()
        result = client.query_chart(chart_id, start, end)

        if fmt == "csv":
            # Convert to CSV-friendly format
            if "data" in result and isinstance(result["data"], list):
                import csv
                import io

                buffer = io.StringIO()
                if result["data"]:
                    writer = csv.DictWriter(buffer, fieldnames=result["data"][0].keys())
                    writer.writeheader()
                    writer.writerows(result["data"])
                print(buffer.getvalue())
            else:
                output(result)
        else:
            output(result)
    except Exception as e:
        handle_api_error(e)


# --- Segment commands ---


@cli.group()
def segment():
    """Event segmentation queries."""
    pass


@segment.command("query")
@click.option("--event", "-e", required=True, help="Event type to analyze")
@click.option("--start", "-s", help="Start date (YYYYMMDD)")
@click.option("--end", help="End date (YYYYMMDD)")
@click.option("--days", "-d", type=int, default=7, help="Number of days (default: 7)")
@click.option("--group-by", "-g", multiple=True, help="Group by property")
def segment_query(
    event: str,
    start: Optional[str],
    end: Optional[str],
    days: int,
    group_by: tuple[str, ...],
):
    """Run event segmentation query."""
    try:
        client = get_client()
        start_date, end_date = format_date_range(start, end, days)
        result = client.segment_events(
            event,
            start_date,
            end_date,
            group_by=list(group_by) if group_by else None,
        )
        output(result)
    except Exception as e:
        handle_api_error(e)


# --- Funnels commands ---


@cli.group()
def funnels():
    """Funnel analysis."""
    pass


@funnels.command("query")
@click.argument("chart_id", required=False)
@click.option("--events", "-e", help="Comma-separated event types for funnel")
@click.option("--start", "-s", help="Start date (YYYYMMDD)")
@click.option("--end", help="End date (YYYYMMDD)")
@click.option("--days", "-d", type=int, default=30, help="Number of days (default: 30)")
def funnels_query(
    chart_id: Optional[str],
    events: Optional[str],
    start: Optional[str],
    end: Optional[str],
    days: int,
):
    """Query funnel data. Use chart_id for saved funnels or --events for ad-hoc."""
    try:
        client = get_client()

        if chart_id:
            result = client.query_chart(chart_id, start, end)
        elif events:
            event_list = [e.strip() for e in events.split(",")]
            start_date, end_date = format_date_range(start, end, days)
            result = client.query_funnel(event_list, start_date, end_date)
        else:
            error_exit("Provide either CHART_ID or --events")

        output(result)
    except Exception as e:
        handle_api_error(e)


# --- Retention commands ---


@cli.group()
def retention():
    """Retention analysis."""
    pass


@retention.command("query")
@click.argument("chart_id", required=False)
@click.option("--start-event", "-s", help="Starting event type")
@click.option("--return-event", "-r", help="Return event type")
@click.option("--start", help="Start date (YYYYMMDD)")
@click.option("--end", help="End date (YYYYMMDD)")
@click.option("--days", "-d", type=int, default=30, help="Number of days (default: 30)")
def retention_query(
    chart_id: Optional[str],
    start_event: Optional[str],
    return_event: Optional[str],
    start: Optional[str],
    end: Optional[str],
    days: int,
):
    """Query retention data. Use chart_id for saved charts or --start-event/--return-event."""
    try:
        client = get_client()

        if chart_id:
            result = client.query_chart(chart_id, start, end)
        elif start_event and return_event:
            start_date, end_date = format_date_range(start, end, days)
            result = client.query_retention(start_event, return_event, start_date, end_date)
        else:
            error_exit("Provide either CHART_ID or both --start-event and --return-event")

        output(result)
    except Exception as e:
        handle_api_error(e)


# --- Users commands ---


@cli.group()
def users():
    """User lookup and activity."""
    pass


@users.command("get")
@click.argument("user_id")
def users_get(user_id: str):
    """Get user properties."""
    try:
        client = get_client()
        result = client.get_user(user_id)
        output(result)
    except Exception as e:
        handle_api_error(e)


@users.command("events")
@click.argument("user_id")
@click.option("--limit", "-l", type=int, default=100, help="Maximum events to return")
@click.option("--offset", type=int, default=0, help="Offset for pagination")
def users_events(user_id: str, limit: int, offset: int):
    """Get events for a specific user."""
    try:
        client = get_client()
        result = client.get_user_events(user_id, offset, limit)
        output(result)
    except Exception as e:
        handle_api_error(e)


# --- Events commands ---


@cli.group()
def events():
    """Event export."""
    pass


@events.command("export")
@click.option("--start", "-s", required=True, help="Start date (YYYYMMDD)")
@click.option("--end", "-e", required=True, help="End date (YYYYMMDD)")
def events_export(start: str, end: str):
    """Export raw events for a date range.

    Note: Large exports may take time. Maximum 4GB per request.
    """
    try:
        client = get_client()
        result = client.export_events(start, end)
        output(result)
    except Exception as e:
        handle_api_error(e)


# --- Cohorts commands ---


@cli.group()
def cohorts():
    """Cohort management."""
    pass


@cohorts.command("list")
@click.option("--no-cache", is_flag=True, help="Bypass cache")
def cohorts_list(no_cache: bool):
    """List all cohorts."""
    try:
        cache_key = "cohorts_list"
        if not no_cache:
            cached = cache.get(cache_key, TTL_COHORTS)
            if cached:
                output(cached)
                return

        client = get_client()
        result = client.list_cohorts()

        cache.set(cache_key, result, TTL_COHORTS)
        output(result)
    except Exception as e:
        handle_api_error(e)


@cohorts.command("get")
@click.argument("cohort_id")
def cohorts_get(cohort_id: str):
    """Get cohort details."""
    try:
        client = get_client()
        result = client.get_cohort(cohort_id)
        output(result)
    except Exception as e:
        handle_api_error(e)


@cohorts.command("users")
@click.argument("cohort_id")
def cohorts_users(cohort_id: str):
    """Export users in a cohort."""
    try:
        client = get_client()
        result = client.export_cohort(cohort_id)
        output(result)
    except Exception as e:
        handle_api_error(e)


# --- Taxonomy commands ---


@cli.group()
def taxonomy():
    """Event and property definitions."""
    pass


@taxonomy.command("events")
@click.option("--no-cache", is_flag=True, help="Bypass cache")
def taxonomy_events(no_cache: bool):
    """List all event types."""
    try:
        cache_key = "taxonomy_events"
        if not no_cache:
            cached = cache.get(cache_key, TTL_TAXONOMY)
            if cached:
                output(cached)
                return

        client = get_client()
        result = client.list_event_types()

        cache.set(cache_key, result, TTL_TAXONOMY)
        output(result)
    except Exception as e:
        handle_api_error(e)


@taxonomy.command("properties")
@click.argument("event_type")
def taxonomy_properties(event_type: str):
    """Get properties for an event type."""
    try:
        client = get_client()
        result = client.get_event_properties(event_type)
        output(result)
    except Exception as e:
        handle_api_error(e)


@taxonomy.command("user-properties")
@click.option("--no-cache", is_flag=True, help="Bypass cache")
def taxonomy_user_properties(no_cache: bool):
    """List all user properties."""
    try:
        cache_key = "taxonomy_user_properties"
        if not no_cache:
            cached = cache.get(cache_key, TTL_TAXONOMY)
            if cached:
                output(cached)
                return

        client = get_client()
        result = client.list_user_properties()

        cache.set(cache_key, result, TTL_TAXONOMY)
        output(result)
    except Exception as e:
        handle_api_error(e)


# --- Revenue commands ---


@cli.group()
def revenue():
    """Revenue and LTV analysis."""
    pass


@revenue.command("ltv")
@click.option("--start", "-s", help="Start date (YYYYMMDD)")
@click.option("--end", "-e", help="End date (YYYYMMDD)")
@click.option("--days", "-d", type=int, default=30, help="Number of days (default: 30)")
@click.option("--interval", "-i", type=int, help="Aggregation interval in days (e.g., 7 for weekly)")
def revenue_ltv(
    start: Optional[str],
    end: Optional[str],
    days: int,
    interval: Optional[int],
):
    """Query Revenue LTV data for new users."""
    try:
        client = get_client()
        start_date, end_date = format_date_range(start, end, days)
        result = client.query_revenue_ltv(start_date, end_date, interval=interval)
        output(result)
    except Exception as e:
        handle_api_error(e)


# --- Composition commands ---


@cli.group()
def composition():
    """User composition analysis."""
    pass


@composition.command("query")
@click.option("--property", "-p", "prop", required=True, help="Property to analyze (e.g., 'country', 'platform', or 'gp:custom_prop')")
@click.option("--start", "-s", help="Start date (YYYYMMDD)")
@click.option("--end", "-e", help="End date (YYYYMMDD)")
@click.option("--days", "-d", type=int, default=30, help="Number of days (default: 30)")
def composition_query(
    prop: str,
    start: Optional[str],
    end: Optional[str],
    days: int,
):
    """Query user composition by property."""
    try:
        client = get_client()
        start_date, end_date = format_date_range(start, end, days)
        result = client.query_user_composition(start_date, end_date, prop)
        output(result)
    except Exception as e:
        handle_api_error(e)


# --- Active users commands ---


@cli.group("active")
def active_group():
    """Active and new user metrics."""
    pass


@active_group.command("users")
@click.option("--start", "-s", help="Start date (YYYYMMDD)")
@click.option("--end", "-e", help="End date (YYYYMMDD)")
@click.option("--days", "-d", type=int, default=30, help="Number of days (default: 30)")
@click.option("--interval", "-i", type=int, default=1, help="Aggregation interval in days")
def active_users(
    start: Optional[str],
    end: Optional[str],
    days: int,
    interval: int,
):
    """Query active and new user counts."""
    try:
        client = get_client()
        start_date, end_date = format_date_range(start, end, days)
        result = client.query_active_users(start_date, end_date, interval=interval)
        output(result)
    except Exception as e:
        handle_api_error(e)


# --- Sessions commands ---


@cli.group()
def sessions():
    """Session analysis."""
    pass


@sessions.command("length")
@click.option("--start", "-s", help="Start date (YYYYMMDD)")
@click.option("--end", "-e", help="End date (YYYYMMDD)")
@click.option("--days", "-d", type=int, default=30, help="Number of days (default: 30)")
def sessions_length(
    start: Optional[str],
    end: Optional[str],
    days: int,
):
    """Query session length distribution."""
    try:
        client = get_client()
        start_date, end_date = format_date_range(start, end, days)
        result = client.query_sessions(start_date, end_date)
        output(result)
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
    output(cache.stats())


@cache_group.command("clear")
def cache_clear():
    """Clear all cached data."""
    count = cache.clear()
    output({"cleared": True, "entries_removed": count})


if __name__ == "__main__":
    cli()
