#!/usr/bin/env python3
"""Zendesk CLI for Help Center articles, tickets, users, and analytics.

Provides commands to manage Help Center content, support tickets, users,
and view analytics/reporting.
"""

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional
from html.parser import HTMLParser

import click

from ruffly_utils.audit import log_operation
from ruffly_utils.cache import Cache
from ruffly_utils.safety import (
    dry_run_option,
    confirm_option,
    force_option,
    max_batch_option,
    run_safety_checks,
    format_destructive_result,
)
from ruffly_utils.update_check import add_update_check_to_cli

# Auth type for credential lookup (team credentials shared via 1Password)
AUTH_TYPE = "team"

# Lazy import for optional dependencies
_requests_session = None
_config: dict[str, Any] | None = None

# Cache configuration
cache = Cache("zendesk")

# TTL constants (in seconds) - Zendesk reference data is fairly stable
FIVE_DAYS = 5 * 24 * 60 * 60  # 432000 seconds

TTL_CATEGORIES = FIVE_DAYS  # KB categories rarely change
TTL_SECTIONS = FIVE_DAYS  # KB sections rarely change
TTL_GROUPS = FIVE_DAYS  # Support groups rarely change


def get_config() -> dict[str, Any]:
    """Load config from config.yml next to this file."""
    global _config
    if _config is not None:
        return _config

    config_path = Path(__file__).parent / "config.yml"
    _config = {}

    if config_path.exists():
        try:
            import yaml
            with open(config_path) as f:
                _config = yaml.safe_load(f) or {}
        except ImportError:
            # Fall back to simple parsing if PyYAML not installed
            try:
                with open(config_path) as f:
                    for line in f:
                        line = line.strip()
                        if line and not line.startswith("#") and ":" in line:
                            key, value = line.split(":", 1)
                            _config[key.strip()] = value.strip()
            except Exception:
                pass
        except Exception:
            pass

    return _config


def output(data: Any) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


class HTMLToMarkdown(HTMLParser):
    """Simple HTML to Markdown converter."""

    def __init__(self):
        super().__init__()
        self.result = []
        self.list_stack = []
        self.in_code_block = False
        self.in_pre = False
        self.code_lang = ""

    def handle_starttag(self, tag, attrs):
        attrs_dict = dict(attrs)
        if tag == "h1":
            self.result.append("\n# ")
        elif tag == "h2":
            self.result.append("\n## ")
        elif tag == "h3":
            self.result.append("\n### ")
        elif tag == "h4":
            self.result.append("\n#### ")
        elif tag == "h5":
            self.result.append("\n##### ")
        elif tag == "h6":
            self.result.append("\n###### ")
        elif tag == "p":
            self.result.append("\n")
        elif tag == "br":
            self.result.append("\n")
        elif tag == "strong" or tag == "b":
            self.result.append("**")
        elif tag == "em" or tag == "i":
            self.result.append("*")
        elif tag == "code" and not self.in_pre:
            self.result.append("`")
        elif tag == "pre":
            self.in_pre = True
            self.result.append("\n```")
        elif tag == "ul":
            self.list_stack.append("ul")
            self.result.append("\n")
        elif tag == "ol":
            self.list_stack.append(("ol", 1))
            self.result.append("\n")
        elif tag == "li":
            indent = "  " * (len(self.list_stack) - 1)
            if self.list_stack and self.list_stack[-1] == "ul":
                self.result.append(f"{indent}- ")
            elif self.list_stack and isinstance(self.list_stack[-1], tuple):
                num = self.list_stack[-1][1]
                self.result.append(f"{indent}{num}. ")
                self.list_stack[-1] = ("ol", num + 1)
        elif tag == "a":
            href = attrs_dict.get("href", "")
            self.result.append("[")
            self._pending_href = href
        elif tag == "img":
            src = attrs_dict.get("src", "")
            alt = attrs_dict.get("alt", "")
            self.result.append(f"![{alt}]({src})")
        elif tag == "blockquote":
            self.result.append("\n> ")
        elif tag == "hr":
            self.result.append("\n---\n")
        elif tag == "table":
            self.result.append("\n")
        elif tag == "tr":
            self.result.append("|")
        elif tag == "th" or tag == "td":
            self.result.append(" ")

    def handle_endtag(self, tag):
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.result.append("\n")
        elif tag == "p":
            self.result.append("\n")
        elif tag == "strong" or tag == "b":
            self.result.append("**")
        elif tag == "em" or tag == "i":
            self.result.append("*")
        elif tag == "code" and not self.in_pre:
            self.result.append("`")
        elif tag == "pre":
            self.in_pre = False
            self.result.append("\n```\n")
        elif tag == "ul":
            if self.list_stack:
                self.list_stack.pop()
            self.result.append("\n")
        elif tag == "ol":
            if self.list_stack:
                self.list_stack.pop()
            self.result.append("\n")
        elif tag == "li":
            self.result.append("\n")
        elif tag == "a":
            href = getattr(self, "_pending_href", "")
            self.result.append(f"]({href})")
        elif tag == "blockquote":
            self.result.append("\n")
        elif tag == "th" or tag == "td":
            self.result.append(" |")
        elif tag == "tr":
            self.result.append("\n")
        elif tag == "thead":
            # Add separator row after header
            self.result.append("|---|")
            self.result.append("\n")

    def handle_data(self, data):
        self.result.append(data)

    def get_markdown(self):
        return "".join(self.result).strip()


def html_to_markdown(html: str) -> str:
    """Convert HTML to Markdown."""
    parser = HTMLToMarkdown()
    parser.feed(html)
    return parser.get_markdown()


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


def get_credentials() -> dict[str, str]:
    """Get Zendesk credentials using ruffly-credentials, env vars, and config."""
    creds = {}
    config = get_config()

    # Get subdomain: ruffly-credentials -> env -> config
    try:
        result = subprocess.run(
            ["ruffly-credentials", "get", "ZENDESK_SUBDOMAIN"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            creds["subdomain"] = data["value"]
    except (json.JSONDecodeError, KeyError, FileNotFoundError):
        pass

    if not creds.get("subdomain"):
        creds["subdomain"] = os.environ.get("ZENDESK_SUBDOMAIN", "")

    # Fall back to config.yml
    if not creds.get("subdomain"):
        creds["subdomain"] = config.get("subdomain", "")

    # Try OAuth token first
    try:
        result = subprocess.run(
            ["ruffly-credentials", "get", "ZENDESK_OAUTH_TOKEN"],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            data = json.loads(result.stdout)
            creds["oauth_token"] = data["value"]
    except (json.JSONDecodeError, KeyError, FileNotFoundError):
        pass

    if not creds.get("oauth_token"):
        creds["oauth_token"] = os.environ.get("ZENDESK_OAUTH_TOKEN", "")

    # If no OAuth, try API token auth
    if not creds.get("oauth_token"):
        try:
            result = subprocess.run(
                ["ruffly-credentials", "get", "ZENDESK_API_TOKEN"],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0:
                data = json.loads(result.stdout)
                creds["api_token"] = data["value"]
        except (json.JSONDecodeError, KeyError, FileNotFoundError):
            pass

        if not creds.get("api_token"):
            creds["api_token"] = os.environ.get("ZENDESK_API_TOKEN", "")

        # Get email for API token auth
        try:
            result = subprocess.run(
                ["ruffly-credentials", "get", "ZENDESK_EMAIL"],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0:
                data = json.loads(result.stdout)
                creds["email"] = data["value"]
        except (json.JSONDecodeError, KeyError, FileNotFoundError):
            pass

        if not creds.get("email"):
            creds["email"] = os.environ.get("ZENDESK_EMAIL", "")

    return creds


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

        if creds.get("oauth_token"):
            _requests_session.headers.update({
                "Authorization": f"Bearer {creds['oauth_token']}",
                "Content-Type": "application/json"
            })
        elif creds.get("api_token") and creds.get("email"):
            _requests_session.auth = (f"{creds['email']}/token", creds["api_token"])
        else:
            error_exit(
                "Zendesk credentials not found. Set up with:\n"
                "  ruffly-credentials set ZENDESK_SUBDOMAIN <subdomain>\n"
                "  ruffly-credentials set ZENDESK_OAUTH_TOKEN <token>\n\n"
                "Or use API token auth:\n"
                "  ruffly-credentials set ZENDESK_EMAIL <email>\n"
                "  ruffly-credentials set ZENDESK_API_TOKEN <token>"
            )

    return _requests_session


class ZendeskClient:
    """Client for interacting with the Zendesk Help Center API."""

    def __init__(self, creds: dict[str, str], locale: str = "en-us"):
        self.subdomain = creds.get("subdomain", "")
        if not self.subdomain:
            error_exit(
                "Zendesk subdomain required. Set with:\n"
                "  ruffly-credentials set ZENDESK_SUBDOMAIN <subdomain>"
            )

        self.base_url = f"https://{self.subdomain}.zendesk.com/api/v2/help_center"
        self.locale = locale
        self.session = get_session(creds)
        self.creds = creds

    def _request(
        self,
        method: str,
        endpoint: str,
        data: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, Any]] = None,
        full_url: Optional[str] = None,
    ) -> dict[str, Any]:
        """Make a request to the Zendesk API."""
        if full_url:
            url = full_url
        else:
            endpoint = endpoint.strip("/")
            url = f"{self.base_url}/{endpoint}"
        response = self.session.request(method, url, json=data, params=params)

        # Handle specific HTTP error codes
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "60")
            error_exit(
                f"Rate limit exceeded. Retry after {retry_after} seconds.\n"
                "See: https://developer.zendesk.com/api-reference/introduction/rate-limits/"
            )
        elif response.status_code == 401:
            error_exit(
                "Authentication failed. Check your credentials.\n"
                "Try: ruffly-credentials refresh ZENDESK_OAUTH_TOKEN  # Check for updates\n"
                "Or:  ruffly-credentials set ZENDESK_OAUTH_TOKEN <token>"
            )
        elif response.status_code == 403:
            error_exit(
                "Permission denied. Your token may lack required permissions for this operation."
            )
        elif response.status_code == 404:
            error_exit(f"Resource not found: {endpoint}")

        try:
            response.raise_for_status()
        except Exception as e:
            try:
                err_body = response.json()
                error_exit(f"Zendesk API error: {err_body.get('error', str(e))}")
            except Exception:
                error_exit(f"Zendesk API error: {response.status_code} {str(e)}")
        return response.json()

    def search_articles(self, query: str, per_page: int = 10) -> list[dict[str, Any]]:
        """Search for existing articles by title or content."""
        result = self._request(
            "GET",
            "articles/search.json",
            params={"query": query, "per_page": per_page}
        )
        return result.get("results", [])

    def find_similar_articles(
        self,
        title: str,
        body: str = "",
        threshold: int = 3,
    ) -> dict[str, Any]:
        """Find existing articles that might overlap with new content."""
        stop_words = {
            "how", "to", "the", "a", "an", "in", "on", "at", "for", "with",
            "about", "what", "when", "where", "why", "is", "are", "and", "or"
        }
        title_words = [
            w.lower() for w in re.findall(r"\w+", title)
            if w.lower() not in stop_words and len(w) > 3
        ]

        similar = []
        if title_words:
            results = self.search_articles(title, per_page=5)
            similar.extend(results)

            if len(results) < threshold and len(title_words) >= 2:
                for word in title_words[:3]:
                    results = self.search_articles(word, per_page=3)
                    similar.extend(results)

        seen = set()
        unique_similar = []
        for article in similar:
            if article["id"] not in seen:
                seen.add(article["id"])
                unique_similar.append(article)

        for article in unique_similar:
            article_title = article.get("title", "").lower()
            matching_words = sum(1 for word in title_words if word in article_title)
            article["relevance_score"] = matching_words

        unique_similar.sort(key=lambda x: x.get("relevance_score", 0), reverse=True)

        matches = unique_similar[:threshold * 2]
        high_relevance = [a for a in matches if a.get("relevance_score", 0) >= 3]

        return {
            "matches": matches,
            "high_relevance": high_relevance,
            "has_duplicates": len(high_relevance) > 0,
            "total_found": len(unique_similar),
        }

    def list_articles(
        self,
        section_id: Optional[int] = None,
        page: int = 1,
        per_page: int = 30,
        sort_by: str = "position",
        sort_order: str = "asc",
    ) -> dict[str, Any]:
        """List articles with pagination."""
        params = {
            "page": page,
            "per_page": per_page,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }

        if section_id:
            endpoint = f"sections/{section_id}/articles.json"
        else:
            endpoint = "articles.json"

        result = self._request("GET", endpoint, params=params)
        return {
            "articles": result.get("articles", []),
            "page": result.get("page", page),
            "per_page": result.get("per_page", per_page),
            "page_count": result.get("page_count", 1),
            "count": result.get("count", len(result.get("articles", []))),
            "next_page": result.get("next_page"),
            "previous_page": result.get("previous_page"),
        }

    def list_categories(self) -> list[dict[str, Any]]:
        """List all categories."""
        result = self._request("GET", "categories.json")
        return result.get("categories", [])

    def get_category(self, category_id: int) -> dict[str, Any]:
        """Get a category by ID."""
        result = self._request("GET", f"categories/{category_id}.json")
        return result.get("category", {})

    def create_category(
        self,
        name: str,
        description: str = "",
        position: Optional[int] = None,
    ) -> dict[str, Any]:
        """Create a new category."""
        data = {
            "category": {
                "name": name,
                "locale": self.locale,
            }
        }
        if description:
            data["category"]["description"] = description
        if position is not None:
            data["category"]["position"] = position

        result = self._request("POST", "categories.json", data=data)
        return result.get("category", {})

    def update_category(
        self,
        category_id: int,
        name: Optional[str] = None,
        description: Optional[str] = None,
        position: Optional[int] = None,
    ) -> dict[str, Any]:
        """Update a category."""
        data: dict[str, Any] = {"category": {}}
        if name:
            data["category"]["name"] = name
        if description is not None:
            data["category"]["description"] = description
        if position is not None:
            data["category"]["position"] = position

        result = self._request("PUT", f"categories/{category_id}.json", data=data)
        return result.get("category", {})

    def delete_category(self, category_id: int) -> bool:
        """Delete a category by ID."""
        endpoint = f"categories/{category_id}.json"
        url = f"{self.base_url}/{endpoint}"
        response = self.session.delete(url)
        response.raise_for_status()
        return response.status_code == 204

    def list_sections(
        self,
        category_id: Optional[int] = None,
    ) -> list[dict[str, Any]]:
        """List all sections, optionally filtered by category."""
        if category_id:
            endpoint = f"categories/{category_id}/sections.json"
        else:
            endpoint = "sections.json"

        result = self._request("GET", endpoint)
        return result.get("sections", [])

    def get_section(self, section_id: int) -> dict[str, Any]:
        """Get a section by ID."""
        result = self._request("GET", f"sections/{section_id}.json")
        return result.get("section", {})

    def create_section(
        self,
        name: str,
        category_id: int,
        description: str = "",
        position: Optional[int] = None,
    ) -> dict[str, Any]:
        """Create a new section."""
        data = {
            "section": {
                "name": name,
                "locale": self.locale,
            }
        }
        if description:
            data["section"]["description"] = description
        if position is not None:
            data["section"]["position"] = position

        endpoint = f"categories/{category_id}/sections.json"
        result = self._request("POST", endpoint, data=data)
        return result.get("section", {})

    def update_section(
        self,
        section_id: int,
        name: Optional[str] = None,
        description: Optional[str] = None,
        position: Optional[int] = None,
        category_id: Optional[int] = None,
    ) -> dict[str, Any]:
        """Update a section."""
        data: dict[str, Any] = {"section": {}}
        if name:
            data["section"]["name"] = name
        if description is not None:
            data["section"]["description"] = description
        if position is not None:
            data["section"]["position"] = position
        if category_id is not None:
            data["section"]["category_id"] = category_id

        result = self._request("PUT", f"sections/{section_id}.json", data=data)
        return result.get("section", {})

    def delete_section(self, section_id: int) -> bool:
        """Delete a section by ID."""
        endpoint = f"sections/{section_id}.json"
        url = f"{self.base_url}/{endpoint}"
        response = self.session.delete(url)
        response.raise_for_status()
        return response.status_code == 204

    def move_article(self, article_id: int, section_id: int) -> dict[str, Any]:
        """Move an article to a different section."""
        data = {"article": {"section_id": section_id}}
        result = self._request("PUT", f"articles/{article_id}.json", data=data)
        return result.get("article", {})

    def set_article_draft(self, article_id: int, draft: bool = True) -> dict[str, Any]:
        """Set article draft status (publish/unpublish)."""
        endpoint = f"articles/{article_id}/translations/{self.locale}.json"
        data = {"translation": {"draft": draft}}
        result = self._request("PUT", endpoint, data=data)
        return result.get("translation", {})

    def export_article_markdown(self, article_id: int) -> dict[str, Any]:
        """Export an article as markdown."""
        article = self.get_article(article_id)
        html_body = article.get("body", "")
        markdown = html_to_markdown(html_body)

        return {
            "id": article.get("id"),
            "title": article.get("title", ""),
            "markdown": markdown,
            "labels": article.get("label_names", []),
            "section_id": article.get("section_id"),
            "draft": article.get("draft", False),
            "url": article.get("html_url", ""),
        }

    def get_article_labels(self, article_id: int) -> list[str]:
        """Get labels for an article."""
        article = self.get_article(article_id)
        return article.get("label_names", [])

    def set_article_labels(self, article_id: int, labels: list[str]) -> dict[str, Any]:
        """Set labels for an article."""
        data = {"article": {"label_names": labels}}
        result = self._request("PUT", f"articles/{article_id}.json", data=data)
        return result.get("article", {})

    def get_article(self, article_id: int) -> dict[str, Any]:
        """Get an article by ID."""
        result = self._request("GET", f"articles/{article_id}.json")
        return result.get("article", {})

    def delete_article(self, article_id: int) -> bool:
        """Delete an article by ID."""
        endpoint = f"articles/{article_id}.json"
        url = f"{self.base_url}/{endpoint}"
        response = self.session.delete(url)
        response.raise_for_status()
        return response.status_code == 204

    def create_article(
        self,
        title: str,
        body: str,
        section_id: int,
        labels: Optional[list[str]] = None,
        draft: bool = False,
    ) -> dict[str, Any]:
        """Create new article in Zendesk."""
        # Get permission group
        url = f"https://{self.subdomain}.zendesk.com/api/v2/guide/permission_groups.json"
        response = self.session.get(url)
        response.raise_for_status()
        groups = response.json().get("permission_groups", [])
        permission_group_id = groups[0]["id"] if groups else None

        data = {
            "article": {
                "title": title,
                "body": body,
                "locale": self.locale,
                "permission_group_id": permission_group_id,
                "user_segment_id": None,
                "draft": draft,
            }
        }

        if labels:
            data["article"]["label_names"] = labels

        endpoint = f"{self.locale}/sections/{section_id}/articles.json"
        result = self._request("POST", endpoint, data=data)
        article = result.get("article", {})

        if not draft and article.get("id"):
            self.publish_article(article["id"])
            article["draft"] = False

        return article

    def publish_article(self, article_id: int) -> dict[str, Any]:
        """Publish an article by setting draft=false on its translation."""
        endpoint = f"articles/{article_id}/translations/{self.locale}.json"
        data = {"translation": {"draft": False}}
        result = self._request("PUT", endpoint, data=data)
        return result.get("translation", {})

    def update_article(
        self,
        article_id: int,
        title: Optional[str] = None,
        body: Optional[str] = None,
        labels: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Update existing article."""
        article = None

        if title or body:
            translation_data: dict[str, Any] = {"translation": {}}

            if title:
                translation_data["translation"]["title"] = title
            if body:
                translation_data["translation"]["body"] = body

            endpoint = f"articles/{article_id}/translations/{self.locale}.json"
            result = self._request("PUT", endpoint, data=translation_data)

            translation = result.get("translation", {})
            article = {
                "id": translation.get("source_id"),
                "title": translation.get("title"),
                "body": translation.get("body"),
                "locale": translation.get("locale"),
                "updated_at": translation.get("updated_at"),
            }

        if labels:
            metadata = {"article": {"label_names": labels}}
            endpoint = f"articles/{article_id}.json"
            result = self._request("PUT", endpoint, data=metadata)

            if article:
                article["label_names"] = result.get("article", {}).get("label_names", [])
            else:
                article = result.get("article", {})

        return article if article else {}

    def validate_content(self, title: str, body: str) -> dict[str, Any]:
        """Validate article content for quality and completeness."""
        errors = []
        warnings = []

        placeholder_patterns = [
            (r"\b(TODO|TBD|FIXME|XXX|PLACEHOLDER)\b", "Contains TODO/placeholder markers"),
            (r"\[.*?insert.*?\]", "Contains [insert...] placeholder"),
            (r"\{.*?placeholder.*?\}", "Contains {placeholder} marker"),
            (r"lorem ipsum", "Contains lorem ipsum placeholder text"),
        ]

        for pattern, message in placeholder_patterns:
            if re.search(pattern, body, re.IGNORECASE):
                errors.append(message)

        image_patterns = [
            r"!\[.*?\]\(.*?placeholder.*?\)",
            r"!\[.*?\]\(.*?screenshot.*?\.png\)",
        ]

        for pattern in image_patterns:
            matches = re.findall(pattern, body, re.IGNORECASE)
            if matches:
                errors.append("Contains placeholder image reference")

        text_content = re.sub(r"#+\s.*?\n", "", body)
        text_content = re.sub(r"!\[.*?\]\(.*?\)", "", text_content)
        text_content = re.sub(r"\[.*?\]\(.*?\)", "", text_content)
        text_content = text_content.strip()

        if len(text_content) < 100:
            warnings.append("Article content is very short (< 100 chars)")

        if len(title) < 5:
            errors.append("Title is too short (< 5 characters)")

        if len(title) > 100:
            warnings.append("Title is very long (> 100 characters)")

        return {
            "errors": errors,
            "warnings": warnings,
            "has_errors": len(errors) > 0,
            "has_warnings": len(warnings) > 0,
        }

    def markdown_to_html(self, markdown_content: str) -> str:
        """Convert markdown to Zendesk-compatible HTML."""
        try:
            import markdown as md
        except ImportError:
            error_exit(
                "markdown not installed. Install with:\n"
                "  pip install markdown"
            )

        content = markdown_content
        if content.startswith("---"):
            parts = content.split("---", 2)
            if len(parts) >= 3:
                content = parts[2].strip()

        content = re.sub(r"^#\s+[^\n]+\n+", "", content, count=1)
        content = re.sub(r"^\s*-\s*\[\s*\]\s*", "- ", content, flags=re.MULTILINE)
        content = re.sub(r"^\s*-\s*\[[xX]\]\s*", "- check ", content, flags=re.MULTILINE)
        content = re.sub(r"(:)\n(-\s)", r"\1\n\n\2", content)
        content = re.sub(r"(:)\n(\d+\.\s)", r"\1\n\n\2", content)

        html = md.markdown(
            content,
            extensions=[
                "extra",
                "codehilite",
                "tables",
                "fenced_code",
                "sane_lists",
            ]
        )

        html = html.replace(
            "<table>",
            '<table style="border-collapse: collapse; width: 100%; margin-bottom: 1em;">'
        )
        html = html.replace(
            "<th>",
            '<th style="text-align: left; padding: 8px 12px; border-bottom: 2px solid #ddd; background-color: #f5f5f5;">'
        )
        html = html.replace(
            "<td>",
            '<td style="text-align: left; padding: 8px 12px; border-bottom: 1px solid #eee;">'
        )

        return html


class SupportClient:
    """Client for interacting with the Zendesk Support API (tickets, users, etc.)."""

    def __init__(self, creds: dict[str, str]):
        self.subdomain = creds.get("subdomain", "")
        if not self.subdomain:
            error_exit(
                "Zendesk subdomain required. Set with:\n"
                "  ruffly-credentials set ZENDESK_SUBDOMAIN <subdomain>"
            )

        self.base_url = f"https://{self.subdomain}.zendesk.com/api/v2"
        self.session = get_session(creds)
        self.creds = creds

    def _request(
        self,
        method: str,
        endpoint: str,
        data: Optional[dict[str, Any]] = None,
        params: Optional[dict[str, Any]] = None,
    ) -> dict[str, Any]:
        """Make a request to the Zendesk Support API."""
        endpoint = endpoint.strip("/")
        url = f"{self.base_url}/{endpoint}"
        response = self.session.request(method, url, json=data, params=params)

        # Handle specific HTTP error codes
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "60")
            error_exit(
                f"Rate limit exceeded. Retry after {retry_after} seconds.\n"
                "See: https://developer.zendesk.com/api-reference/introduction/rate-limits/"
            )
        elif response.status_code == 401:
            error_exit(
                "Authentication failed. Check your credentials.\n"
                "Try: ruffly-credentials refresh ZENDESK_OAUTH_TOKEN  # Check for updates\n"
                "Or:  ruffly-credentials set ZENDESK_OAUTH_TOKEN <token>"
            )
        elif response.status_code == 403:
            error_exit(
                "Permission denied. Your token may lack required permissions for this operation."
            )
        elif response.status_code == 404:
            error_exit(f"Resource not found: {endpoint}")

        try:
            response.raise_for_status()
        except Exception as e:
            try:
                err_body = response.json()
                error_exit(f"Zendesk API error: {err_body.get('error', str(e))}")
            except Exception:
                error_exit(f"Zendesk API error: {response.status_code} {str(e)}")
        return response.json()

    # -------------------------------------------------------------------------
    # Tickets
    # -------------------------------------------------------------------------

    def list_tickets(
        self,
        status: Optional[str] = None,
        assignee_id: Optional[int] = None,
        page: int = 1,
        per_page: int = 100,
        sort_by: str = "created_at",
        sort_order: str = "desc",
    ) -> dict[str, Any]:
        """List tickets with filtering and pagination."""
        params = {
            "page": page,
            "per_page": per_page,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }

        # Use different endpoints based on filters
        if assignee_id:
            endpoint = f"users/{assignee_id}/tickets/assigned.json"
        else:
            endpoint = "tickets.json"

        result = self._request("GET", endpoint, params=params)
        tickets = result.get("tickets", [])

        # Filter by status if specified
        if status:
            tickets = [t for t in tickets if t.get("status") == status]

        return {
            "tickets": tickets,
            "count": result.get("count", len(tickets)),
            "next_page": result.get("next_page"),
            "previous_page": result.get("previous_page"),
        }

    def get_ticket(self, ticket_id: int) -> dict[str, Any]:
        """Get a ticket by ID."""
        result = self._request("GET", f"tickets/{ticket_id}.json")
        return result.get("ticket", {})

    def create_ticket(
        self,
        subject: str,
        description: str,
        requester_email: Optional[str] = None,
        requester_name: Optional[str] = None,
        priority: Optional[str] = None,
        ticket_type: Optional[str] = None,
        tags: Optional[list[str]] = None,
        assignee_id: Optional[int] = None,
        group_id: Optional[int] = None,
        custom_fields: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        """Create a new ticket."""
        data: dict[str, Any] = {
            "ticket": {
                "subject": subject,
                "comment": {"body": description},
            }
        }

        if requester_email:
            data["ticket"]["requester"] = {"email": requester_email}
            if requester_name:
                data["ticket"]["requester"]["name"] = requester_name

        if priority:
            data["ticket"]["priority"] = priority
        if ticket_type:
            data["ticket"]["type"] = ticket_type
        if tags:
            data["ticket"]["tags"] = tags
        if assignee_id:
            data["ticket"]["assignee_id"] = assignee_id
        if group_id:
            data["ticket"]["group_id"] = group_id
        if custom_fields:
            data["ticket"]["custom_fields"] = custom_fields

        result = self._request("POST", "tickets.json", data=data)
        return result.get("ticket", {})

    def update_ticket(
        self,
        ticket_id: int,
        subject: Optional[str] = None,
        status: Optional[str] = None,
        priority: Optional[str] = None,
        ticket_type: Optional[str] = None,
        tags: Optional[list[str]] = None,
        assignee_id: Optional[int] = None,
        group_id: Optional[int] = None,
        comment: Optional[str] = None,
        public: bool = True,
    ) -> dict[str, Any]:
        """Update a ticket."""
        data: dict[str, Any] = {"ticket": {}}

        if subject:
            data["ticket"]["subject"] = subject
        if status:
            data["ticket"]["status"] = status
        if priority:
            data["ticket"]["priority"] = priority
        if ticket_type:
            data["ticket"]["type"] = ticket_type
        if tags is not None:
            data["ticket"]["tags"] = tags
        if assignee_id is not None:
            data["ticket"]["assignee_id"] = assignee_id
        if group_id is not None:
            data["ticket"]["group_id"] = group_id
        if comment:
            data["ticket"]["comment"] = {"body": comment, "public": public}

        result = self._request("PUT", f"tickets/{ticket_id}.json", data=data)
        return result.get("ticket", {})

    def search_tickets(
        self,
        query: str,
        sort_by: str = "created_at",
        sort_order: str = "desc",
        page: int = 1,
        per_page: int = 100,
    ) -> dict[str, Any]:
        """Search tickets using Zendesk search syntax."""
        params = {
            "query": f"type:ticket {query}",
            "sort_by": sort_by,
            "sort_order": sort_order,
            "page": page,
            "per_page": per_page,
        }
        result = self._request("GET", "search.json", params=params)
        return {
            "results": result.get("results", []),
            "count": result.get("count", 0),
            "next_page": result.get("next_page"),
            "previous_page": result.get("previous_page"),
        }

    def get_ticket_comments(self, ticket_id: int) -> list[dict[str, Any]]:
        """Get all comments for a ticket."""
        result = self._request("GET", f"tickets/{ticket_id}/comments.json")
        return result.get("comments", [])

    def add_ticket_comment(
        self,
        ticket_id: int,
        body: str,
        public: bool = True,
        author_id: Optional[int] = None,
    ) -> dict[str, Any]:
        """Add a comment to a ticket."""
        data: dict[str, Any] = {
            "ticket": {
                "comment": {
                    "body": body,
                    "public": public,
                }
            }
        }
        if author_id:
            data["ticket"]["comment"]["author_id"] = author_id

        result = self._request("PUT", f"tickets/{ticket_id}.json", data=data)
        return result.get("ticket", {})

    def close_ticket(self, ticket_id: int, comment: Optional[str] = None) -> dict[str, Any]:
        """Close a ticket."""
        return self.update_ticket(ticket_id, status="closed", comment=comment)

    def assign_ticket(
        self,
        ticket_id: int,
        assignee_id: Optional[int] = None,
        group_id: Optional[int] = None,
    ) -> dict[str, Any]:
        """Assign a ticket to a user or group."""
        return self.update_ticket(ticket_id, assignee_id=assignee_id, group_id=group_id)

    def delete_ticket(self, ticket_id: int) -> bool:
        """Delete a ticket."""
        url = f"{self.base_url}/tickets/{ticket_id}.json"
        response = self.session.delete(url)
        response.raise_for_status()
        return response.status_code == 204

    # -------------------------------------------------------------------------
    # Users
    # -------------------------------------------------------------------------

    def list_users(
        self,
        role: Optional[str] = None,
        page: int = 1,
        per_page: int = 100,
    ) -> dict[str, Any]:
        """List users with optional role filter."""
        params = {"page": page, "per_page": per_page}
        if role:
            params["role"] = role

        result = self._request("GET", "users.json", params=params)
        return {
            "users": result.get("users", []),
            "count": result.get("count", 0),
            "next_page": result.get("next_page"),
            "previous_page": result.get("previous_page"),
        }

    def get_user(self, user_id: int) -> dict[str, Any]:
        """Get a user by ID."""
        result = self._request("GET", f"users/{user_id}.json")
        return result.get("user", {})

    def search_users(
        self,
        query: str,
        page: int = 1,
        per_page: int = 100,
    ) -> dict[str, Any]:
        """Search for users."""
        params = {
            "query": query,
            "page": page,
            "per_page": per_page,
        }
        result = self._request("GET", "users/search.json", params=params)
        return {
            "users": result.get("users", []),
            "count": result.get("count", 0),
            "next_page": result.get("next_page"),
        }

    def get_current_user(self) -> dict[str, Any]:
        """Get the current authenticated user."""
        result = self._request("GET", "users/me.json")
        return result.get("user", {})

    # -------------------------------------------------------------------------
    # Analytics / Stats
    # -------------------------------------------------------------------------

    def get_ticket_stats(self) -> dict[str, Any]:
        """Get ticket statistics overview."""
        # Get tickets by status
        stats = {
            "by_status": {},
            "by_priority": {},
            "total": 0,
        }

        # Get all open tickets (new, open, pending, hold)
        for status in ["new", "open", "pending", "hold", "solved", "closed"]:
            result = self._request(
                "GET",
                "search.json",
                params={"query": f"type:ticket status:{status}"}
            )
            count = result.get("count", 0)
            stats["by_status"][status] = count
            if status not in ["solved", "closed"]:
                stats["total"] += count

        # Get by priority
        for priority in ["low", "normal", "high", "urgent"]:
            result = self._request(
                "GET",
                "search.json",
                params={"query": f"type:ticket priority:{priority} status<solved"}
            )
            stats["by_priority"][priority] = result.get("count", 0)

        return stats

    def get_agent_stats(self, agent_id: Optional[int] = None, days: int = 30) -> dict[str, Any]:
        """Get statistics for agents."""
        since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

        if agent_id:
            # Stats for specific agent
            assigned = self._request(
                "GET",
                "search.json",
                params={"query": f"type:ticket assignee:{agent_id} created>{since}"}
            )
            solved = self._request(
                "GET",
                "search.json",
                params={"query": f"type:ticket assignee:{agent_id} status:solved created>{since}"}
            )
            return {
                "agent_id": agent_id,
                "period_days": days,
                "assigned_count": assigned.get("count", 0),
                "solved_count": solved.get("count", 0),
            }
        else:
            # Get list of agents
            agents_result = self.list_users(role="agent")
            agent_stats = []
            for agent in agents_result.get("users", [])[:10]:  # Limit to 10 agents
                assigned = self._request(
                    "GET",
                    "search.json",
                    params={"query": f"type:ticket assignee:{agent['id']} created>{since}"}
                )
                solved = self._request(
                    "GET",
                    "search.json",
                    params={"query": f"type:ticket assignee:{agent['id']} status:solved created>{since}"}
                )
                agent_stats.append({
                    "id": agent["id"],
                    "name": agent.get("name", ""),
                    "assigned_count": assigned.get("count", 0),
                    "solved_count": solved.get("count", 0),
                })

            return {
                "period_days": days,
                "agents": agent_stats,
            }

    def get_recent_activity(self, days: int = 7, limit: int = 50) -> dict[str, Any]:
        """Get recent ticket activity."""
        since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

        # Recently created
        created = self._request(
            "GET",
            "search.json",
            params={
                "query": f"type:ticket created>{since}",
                "sort_by": "created_at",
                "sort_order": "desc",
                "per_page": limit,
            }
        )

        # Recently updated
        updated = self._request(
            "GET",
            "search.json",
            params={
                "query": f"type:ticket updated>{since}",
                "sort_by": "updated_at",
                "sort_order": "desc",
                "per_page": limit,
            }
        )

        return {
            "period_days": days,
            "recently_created": {
                "tickets": created.get("results", []),
                "count": created.get("count", 0),
            },
            "recently_updated": {
                "tickets": updated.get("results", []),
                "count": updated.get("count", 0),
            },
        }

    # -------------------------------------------------------------------------
    # Admin: Groups
    # -------------------------------------------------------------------------

    def list_groups(self) -> list[dict[str, Any]]:
        """List all groups."""
        result = self._request("GET", "groups.json")
        return result.get("groups", [])

    def get_group(self, group_id: int) -> dict[str, Any]:
        """Get a group by ID."""
        result = self._request("GET", f"groups/{group_id}.json")
        return result.get("group", {})

    def create_group(self, name: str, description: str = "") -> dict[str, Any]:
        """Create a new group."""
        data = {"group": {"name": name}}
        if description:
            data["group"]["description"] = description
        result = self._request("POST", "groups.json", data=data)
        return result.get("group", {})

    def update_group(
        self,
        group_id: int,
        name: Optional[str] = None,
        description: Optional[str] = None,
    ) -> dict[str, Any]:
        """Update a group."""
        data: dict[str, Any] = {"group": {}}
        if name:
            data["group"]["name"] = name
        if description is not None:
            data["group"]["description"] = description
        result = self._request("PUT", f"groups/{group_id}.json", data=data)
        return result.get("group", {})

    def delete_group(self, group_id: int) -> bool:
        """Delete a group."""
        url = f"{self.base_url}/groups/{group_id}.json"
        response = self.session.delete(url)
        response.raise_for_status()
        return response.status_code == 204

    def list_group_memberships(self, group_id: int) -> list[dict[str, Any]]:
        """List members of a group."""
        result = self._request("GET", f"groups/{group_id}/memberships.json")
        return result.get("group_memberships", [])

    # -------------------------------------------------------------------------
    # Admin: Views
    # -------------------------------------------------------------------------

    def list_views(self, active_only: bool = True) -> list[dict[str, Any]]:
        """List all views."""
        endpoint = "views/active.json" if active_only else "views.json"
        result = self._request("GET", endpoint)
        return result.get("views", [])

    def get_view(self, view_id: int) -> dict[str, Any]:
        """Get a view by ID."""
        result = self._request("GET", f"views/{view_id}.json")
        return result.get("view", {})

    def get_view_tickets(
        self,
        view_id: int,
        page: int = 1,
        per_page: int = 100,
    ) -> dict[str, Any]:
        """Get tickets for a view."""
        params = {"page": page, "per_page": per_page}
        result = self._request("GET", f"views/{view_id}/tickets.json", params=params)
        return {
            "tickets": result.get("tickets", []),
            "count": result.get("count", 0),
            "next_page": result.get("next_page"),
        }

    def get_view_count(self, view_id: int) -> dict[str, Any]:
        """Get ticket count for a view."""
        result = self._request("GET", f"views/{view_id}/count.json")
        return result.get("view_count", {})

    # -------------------------------------------------------------------------
    # Admin: Macros
    # -------------------------------------------------------------------------

    def list_macros(self, active_only: bool = True) -> list[dict[str, Any]]:
        """List all macros."""
        endpoint = "macros/active.json" if active_only else "macros.json"
        result = self._request("GET", endpoint)
        return result.get("macros", [])

    def get_macro(self, macro_id: int) -> dict[str, Any]:
        """Get a macro by ID."""
        result = self._request("GET", f"macros/{macro_id}.json")
        return result.get("macro", {})

    def apply_macro(self, ticket_id: int, macro_id: int) -> dict[str, Any]:
        """Apply a macro to a ticket."""
        result = self._request("GET", f"tickets/{ticket_id}/macros/{macro_id}/apply.json")
        return result.get("result", {})

    # -------------------------------------------------------------------------
    # Admin: Triggers
    # -------------------------------------------------------------------------

    def list_triggers(self, active_only: bool = True) -> list[dict[str, Any]]:
        """List all triggers."""
        endpoint = "triggers/active.json" if active_only else "triggers.json"
        result = self._request("GET", endpoint)
        return result.get("triggers", [])

    def get_trigger(self, trigger_id: int) -> dict[str, Any]:
        """Get a trigger by ID."""
        result = self._request("GET", f"triggers/{trigger_id}.json")
        return result.get("trigger", {})

    def update_trigger_active(self, trigger_id: int, active: bool) -> dict[str, Any]:
        """Enable or disable a trigger."""
        data = {"trigger": {"active": active}}
        result = self._request("PUT", f"triggers/{trigger_id}.json", data=data)
        return result.get("trigger", {})

    # -------------------------------------------------------------------------
    # Admin: Automations
    # -------------------------------------------------------------------------

    def list_automations(self, active_only: bool = True) -> list[dict[str, Any]]:
        """List all automations."""
        endpoint = "automations/active.json" if active_only else "automations.json"
        result = self._request("GET", endpoint)
        return result.get("automations", [])

    def get_automation(self, automation_id: int) -> dict[str, Any]:
        """Get an automation by ID."""
        result = self._request("GET", f"automations/{automation_id}.json")
        return result.get("automation", {})

    # -------------------------------------------------------------------------
    # Satisfaction Ratings (CSAT)
    # -------------------------------------------------------------------------

    def list_satisfaction_ratings(
        self,
        score: Optional[str] = None,
        start_time: Optional[int] = None,
        end_time: Optional[int] = None,
        page: int = 1,
        per_page: int = 100,
    ) -> dict[str, Any]:
        """List satisfaction ratings with optional filtering."""
        params = {"page": page, "per_page": per_page}
        if score:
            params["score"] = score
        if start_time:
            params["start_time"] = start_time
        if end_time:
            params["end_time"] = end_time

        result = self._request("GET", "satisfaction_ratings.json", params=params)
        return {
            "satisfaction_ratings": result.get("satisfaction_ratings", []),
            "count": result.get("count", 0),
            "next_page": result.get("next_page"),
            "previous_page": result.get("previous_page"),
        }

    def get_satisfaction_rating(self, rating_id: int) -> dict[str, Any]:
        """Get a satisfaction rating by ID."""
        result = self._request("GET", f"satisfaction_ratings/{rating_id}.json")
        return result.get("satisfaction_rating", {})

    def get_ticket_satisfaction_rating(self, ticket_id: int) -> Optional[dict[str, Any]]:
        """Get satisfaction rating for a specific ticket."""
        ticket = self.get_ticket(ticket_id)
        rating_id = ticket.get("satisfaction_rating", {}).get("id")
        if rating_id:
            return self.get_satisfaction_rating(rating_id)
        return ticket.get("satisfaction_rating")

    def get_satisfaction_reasons(self) -> list[dict[str, Any]]:
        """List satisfaction rating reasons."""
        result = self._request("GET", "satisfaction_reasons.json")
        return result.get("reasons", [])

    # -------------------------------------------------------------------------
    # Tags
    # -------------------------------------------------------------------------

    def list_tags(self) -> list[dict[str, Any]]:
        """List all tags in the account."""
        result = self._request("GET", "tags.json")
        return result.get("tags", [])

    def get_ticket_tags(self, ticket_id: int) -> list[str]:
        """Get tags for a specific ticket."""
        ticket = self.get_ticket(ticket_id)
        return ticket.get("tags", [])

    def set_ticket_tags(self, ticket_id: int, tags: list[str]) -> dict[str, Any]:
        """Set tags for a ticket (replaces existing tags)."""
        data = {"ticket": {"tags": tags}}
        result = self._request("PUT", f"tickets/{ticket_id}.json", data=data)
        return result.get("ticket", {})

    def add_ticket_tags(self, ticket_id: int, tags: list[str]) -> dict[str, Any]:
        """Add tags to a ticket (preserves existing tags)."""
        data = {"tags": tags}
        result = self._request("PUT", f"tickets/{ticket_id}/tags.json", data=data)
        return result

    def remove_ticket_tags(self, ticket_id: int, tags: list[str]) -> dict[str, Any]:
        """Remove specific tags from a ticket."""
        data = {"tags": tags}
        url = f"{self.base_url}/tickets/{ticket_id}/tags.json"
        response = self.session.delete(url, json=data)
        response.raise_for_status()
        return response.json() if response.content else {"status": "removed"}

    def autocomplete_tags(self, name: str) -> list[dict[str, Any]]:
        """Autocomplete tag names."""
        result = self._request("GET", "autocomplete/tags.json", params={"name": name})
        return result.get("tags", [])

    # -------------------------------------------------------------------------
    # Ticket Fields
    # -------------------------------------------------------------------------

    def list_ticket_fields(self) -> list[dict[str, Any]]:
        """List all ticket fields."""
        result = self._request("GET", "ticket_fields.json")
        return result.get("ticket_fields", [])

    def get_ticket_field(self, field_id: int) -> dict[str, Any]:
        """Get a ticket field by ID."""
        result = self._request("GET", f"ticket_fields/{field_id}.json")
        return result.get("ticket_field", {})

    def create_ticket_field(
        self,
        title: str,
        field_type: str,
        description: str = "",
        required: bool = False,
        active: bool = True,
        custom_field_options: Optional[list[dict[str, str]]] = None,
    ) -> dict[str, Any]:
        """Create a new ticket field."""
        data: dict[str, Any] = {
            "ticket_field": {
                "type": field_type,
                "title": title,
                "active": active,
            }
        }
        if description:
            data["ticket_field"]["description"] = description
        if required:
            data["ticket_field"]["required"] = required
        if custom_field_options:
            data["ticket_field"]["custom_field_options"] = custom_field_options

        result = self._request("POST", "ticket_fields.json", data=data)
        return result.get("ticket_field", {})

    def update_ticket_field(
        self,
        field_id: int,
        title: Optional[str] = None,
        description: Optional[str] = None,
        required: Optional[bool] = None,
        active: Optional[bool] = None,
    ) -> dict[str, Any]:
        """Update a ticket field."""
        data: dict[str, Any] = {"ticket_field": {}}
        if title:
            data["ticket_field"]["title"] = title
        if description is not None:
            data["ticket_field"]["description"] = description
        if required is not None:
            data["ticket_field"]["required"] = required
        if active is not None:
            data["ticket_field"]["active"] = active

        result = self._request("PUT", f"ticket_fields/{field_id}.json", data=data)
        return result.get("ticket_field", {})

    def delete_ticket_field(self, field_id: int) -> bool:
        """Delete a ticket field."""
        url = f"{self.base_url}/ticket_fields/{field_id}.json"
        response = self.session.delete(url)
        response.raise_for_status()
        return response.status_code == 204

    def list_ticket_field_options(self, field_id: int) -> list[dict[str, Any]]:
        """List options for a dropdown ticket field."""
        result = self._request("GET", f"ticket_fields/{field_id}/options.json")
        return result.get("custom_field_options", [])

    # -------------------------------------------------------------------------
    # Ticket Forms
    # -------------------------------------------------------------------------

    def list_ticket_forms(self, active_only: bool = True) -> list[dict[str, Any]]:
        """List all ticket forms."""
        endpoint = "ticket_forms.json"
        params = {"active": active_only} if active_only else {}
        result = self._request("GET", endpoint, params=params)
        return result.get("ticket_forms", [])

    def get_ticket_form(self, form_id: int) -> dict[str, Any]:
        """Get a ticket form by ID."""
        result = self._request("GET", f"ticket_forms/{form_id}.json")
        return result.get("ticket_form", {})

    def create_ticket_form(
        self,
        name: str,
        ticket_field_ids: list[int],
        active: bool = True,
        default: bool = False,
        end_user_visible: bool = True,
    ) -> dict[str, Any]:
        """Create a new ticket form."""
        data = {
            "ticket_form": {
                "name": name,
                "ticket_field_ids": ticket_field_ids,
                "active": active,
                "default": default,
                "end_user_visible": end_user_visible,
            }
        }
        result = self._request("POST", "ticket_forms.json", data=data)
        return result.get("ticket_form", {})

    def update_ticket_form(
        self,
        form_id: int,
        name: Optional[str] = None,
        ticket_field_ids: Optional[list[int]] = None,
        active: Optional[bool] = None,
        default: Optional[bool] = None,
        end_user_visible: Optional[bool] = None,
    ) -> dict[str, Any]:
        """Update a ticket form."""
        data: dict[str, Any] = {"ticket_form": {}}
        if name:
            data["ticket_form"]["name"] = name
        if ticket_field_ids is not None:
            data["ticket_form"]["ticket_field_ids"] = ticket_field_ids
        if active is not None:
            data["ticket_form"]["active"] = active
        if default is not None:
            data["ticket_form"]["default"] = default
        if end_user_visible is not None:
            data["ticket_form"]["end_user_visible"] = end_user_visible

        result = self._request("PUT", f"ticket_forms/{form_id}.json", data=data)
        return result.get("ticket_form", {})

    def delete_ticket_form(self, form_id: int) -> bool:
        """Delete a ticket form."""
        url = f"{self.base_url}/ticket_forms/{form_id}.json"
        response = self.session.delete(url)
        response.raise_for_status()
        return response.status_code == 204

    # -------------------------------------------------------------------------
    # Organizations
    # -------------------------------------------------------------------------

    def list_organizations(
        self,
        page: int = 1,
        per_page: int = 100,
    ) -> dict[str, Any]:
        """List all organizations."""
        params = {"page": page, "per_page": per_page}
        result = self._request("GET", "organizations.json", params=params)
        return {
            "organizations": result.get("organizations", []),
            "count": result.get("count", 0),
            "next_page": result.get("next_page"),
            "previous_page": result.get("previous_page"),
        }

    def get_organization(self, org_id: int) -> dict[str, Any]:
        """Get an organization by ID."""
        result = self._request("GET", f"organizations/{org_id}.json")
        return result.get("organization", {})

    def search_organizations(
        self,
        external_id: Optional[str] = None,
        name: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """Search organizations by external ID or name."""
        if external_id:
            result = self._request(
                "GET",
                "organizations/search.json",
                params={"external_id": external_id}
            )
        elif name:
            result = self._request(
                "GET",
                "organizations/autocomplete.json",
                params={"name": name}
            )
        else:
            return []
        return result.get("organizations", [])

    def create_organization(
        self,
        name: str,
        external_id: Optional[str] = None,
        domain_names: Optional[list[str]] = None,
        details: Optional[str] = None,
        notes: Optional[str] = None,
        tags: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Create a new organization."""
        data: dict[str, Any] = {
            "organization": {
                "name": name,
            }
        }
        if external_id:
            data["organization"]["external_id"] = external_id
        if domain_names:
            data["organization"]["domain_names"] = domain_names
        if details:
            data["organization"]["details"] = details
        if notes:
            data["organization"]["notes"] = notes
        if tags:
            data["organization"]["tags"] = tags

        result = self._request("POST", "organizations.json", data=data)
        return result.get("organization", {})

    def update_organization(
        self,
        org_id: int,
        name: Optional[str] = None,
        external_id: Optional[str] = None,
        domain_names: Optional[list[str]] = None,
        details: Optional[str] = None,
        notes: Optional[str] = None,
        tags: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        """Update an organization."""
        data: dict[str, Any] = {"organization": {}}
        if name:
            data["organization"]["name"] = name
        if external_id is not None:
            data["organization"]["external_id"] = external_id
        if domain_names is not None:
            data["organization"]["domain_names"] = domain_names
        if details is not None:
            data["organization"]["details"] = details
        if notes is not None:
            data["organization"]["notes"] = notes
        if tags is not None:
            data["organization"]["tags"] = tags

        result = self._request("PUT", f"organizations/{org_id}.json", data=data)
        return result.get("organization", {})

    def delete_organization(self, org_id: int) -> bool:
        """Delete an organization."""
        url = f"{self.base_url}/organizations/{org_id}.json"
        response = self.session.delete(url)
        response.raise_for_status()
        return response.status_code == 204

    def list_organization_users(self, org_id: int) -> list[dict[str, Any]]:
        """List users in an organization."""
        result = self._request("GET", f"organizations/{org_id}/users.json")
        return result.get("users", [])

    def list_organization_tickets(
        self,
        org_id: int,
        page: int = 1,
        per_page: int = 100,
    ) -> dict[str, Any]:
        """List tickets for an organization."""
        params = {"page": page, "per_page": per_page}
        result = self._request(
            "GET",
            f"organizations/{org_id}/tickets.json",
            params=params
        )
        return {
            "tickets": result.get("tickets", []),
            "count": result.get("count", 0),
            "next_page": result.get("next_page"),
        }

    # -------------------------------------------------------------------------
    # SLA Policies
    # -------------------------------------------------------------------------

    def list_sla_policies(self) -> list[dict[str, Any]]:
        """List all SLA policies."""
        result = self._request("GET", "slas/policies.json")
        return result.get("sla_policies", [])

    def get_sla_policy(self, policy_id: int) -> dict[str, Any]:
        """Get an SLA policy by ID."""
        result = self._request("GET", f"slas/policies/{policy_id}.json")
        return result.get("sla_policy", {})

    def create_sla_policy(
        self,
        title: str,
        filter_all: Optional[list[dict[str, Any]]] = None,
        filter_any: Optional[list[dict[str, Any]]] = None,
        policy_metrics: Optional[list[dict[str, Any]]] = None,
        description: str = "",
    ) -> dict[str, Any]:
        """Create a new SLA policy."""
        data: dict[str, Any] = {
            "sla_policy": {
                "title": title,
                "filter": {},
            }
        }
        if description:
            data["sla_policy"]["description"] = description
        if filter_all:
            data["sla_policy"]["filter"]["all"] = filter_all
        if filter_any:
            data["sla_policy"]["filter"]["any"] = filter_any
        if policy_metrics:
            data["sla_policy"]["policy_metrics"] = policy_metrics

        result = self._request("POST", "slas/policies.json", data=data)
        return result.get("sla_policy", {})

    def update_sla_policy(
        self,
        policy_id: int,
        title: Optional[str] = None,
        description: Optional[str] = None,
        filter_all: Optional[list[dict[str, Any]]] = None,
        filter_any: Optional[list[dict[str, Any]]] = None,
        policy_metrics: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        """Update an SLA policy."""
        data: dict[str, Any] = {"sla_policy": {}}
        if title:
            data["sla_policy"]["title"] = title
        if description is not None:
            data["sla_policy"]["description"] = description
        if filter_all is not None or filter_any is not None:
            data["sla_policy"]["filter"] = {}
            if filter_all:
                data["sla_policy"]["filter"]["all"] = filter_all
            if filter_any:
                data["sla_policy"]["filter"]["any"] = filter_any
        if policy_metrics is not None:
            data["sla_policy"]["policy_metrics"] = policy_metrics

        result = self._request("PUT", f"slas/policies/{policy_id}.json", data=data)
        return result.get("sla_policy", {})

    def delete_sla_policy(self, policy_id: int) -> bool:
        """Delete an SLA policy."""
        url = f"{self.base_url}/slas/policies/{policy_id}.json"
        response = self.session.delete(url)
        response.raise_for_status()
        return response.status_code == 204

    def reorder_sla_policies(self, policy_ids: list[int]) -> list[dict[str, Any]]:
        """Reorder SLA policies by providing list of policy IDs in desired order."""
        data = {"sla_policy_ids": policy_ids}
        result = self._request("PUT", "slas/policies/reorder.json", data=data)
        return result.get("sla_policies", [])

    # -------------------------------------------------------------------------
    # Ticket Metrics
    # -------------------------------------------------------------------------

    def get_ticket_metrics(self, ticket_id: int) -> dict[str, Any]:
        """Get metrics for a specific ticket."""
        result = self._request("GET", f"tickets/{ticket_id}/metrics.json")
        return result.get("ticket_metric", {})

    def list_ticket_metrics(
        self,
        page: int = 1,
        per_page: int = 100,
    ) -> dict[str, Any]:
        """List ticket metrics for all tickets."""
        params = {"page": page, "per_page": per_page}
        result = self._request("GET", "ticket_metrics.json", params=params)
        return {
            "ticket_metrics": result.get("ticket_metrics", []),
            "count": result.get("count", 0),
            "next_page": result.get("next_page"),
            "previous_page": result.get("previous_page"),
        }

    def get_ticket_metric(self, metric_id: int) -> dict[str, Any]:
        """Get a specific ticket metric by ID."""
        result = self._request("GET", f"ticket_metrics/{metric_id}.json")
        return result.get("ticket_metric", {})

    # -------------------------------------------------------------------------
    # Attachments
    # -------------------------------------------------------------------------

    def upload_attachment(
        self,
        file_path: str,
        filename: Optional[str] = None,
    ) -> dict[str, Any]:
        """Upload a file as an attachment."""
        if not os.path.exists(file_path):
            error_exit(f"File not found: {file_path}")

        if not filename:
            filename = os.path.basename(file_path)

        url = f"{self.base_url}/uploads.json"
        params = {"filename": filename}

        with open(file_path, "rb") as f:
            content = f.read()

        # Detect content type
        import mimetypes
        content_type = mimetypes.guess_type(file_path)[0] or "application/octet-stream"

        headers = {"Content-Type": content_type}
        response = self.session.post(url, params=params, data=content, headers=headers)
        response.raise_for_status()
        return response.json().get("upload", {})

    def get_attachment(self, attachment_id: int) -> dict[str, Any]:
        """Get attachment metadata."""
        result = self._request("GET", f"attachments/{attachment_id}.json")
        return result.get("attachment", {})

    def delete_attachment(self, attachment_id: int) -> bool:
        """Delete an attachment."""
        url = f"{self.base_url}/attachments/{attachment_id}.json"
        response = self.session.delete(url)
        response.raise_for_status()
        return response.status_code == 204

    def download_attachment(self, attachment_id: int, output_path: str) -> dict[str, Any]:
        """Download an attachment to a file."""
        attachment = self.get_attachment(attachment_id)
        content_url = attachment.get("content_url")
        if not content_url:
            error_exit("Attachment has no content URL")

        response = self.session.get(content_url, stream=True)
        response.raise_for_status()

        with open(output_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)

        return {
            "status": "downloaded",
            "attachment_id": attachment_id,
            "output_path": output_path,
            "size": attachment.get("size"),
            "filename": attachment.get("file_name"),
        }

    def add_attachment_to_ticket(
        self,
        ticket_id: int,
        file_path: str,
        comment: str = "Attachment added",
        public: bool = True,
    ) -> dict[str, Any]:
        """Upload a file and attach it to a ticket via a comment."""
        upload = self.upload_attachment(file_path)
        token = upload.get("token")
        if not token:
            error_exit("Failed to get upload token")

        data = {
            "ticket": {
                "comment": {
                    "body": comment,
                    "public": public,
                    "uploads": [token],
                }
            }
        }
        result = self._request("PUT", f"tickets/{ticket_id}.json", data=data)
        return {
            "ticket": result.get("ticket", {}),
            "upload": upload,
        }

    # -------------------------------------------------------------------------
    # Bulk Operations
    # -------------------------------------------------------------------------

    def bulk_update_tickets(
        self,
        ticket_ids: list[int],
        status: Optional[str] = None,
        priority: Optional[str] = None,
        ticket_type: Optional[str] = None,
        assignee_id: Optional[int] = None,
        group_id: Optional[int] = None,
        tags: Optional[list[str]] = None,
        additional_tags: Optional[list[str]] = None,
        remove_tags: Optional[list[str]] = None,
        comment: Optional[str] = None,
        public: bool = True,
    ) -> dict[str, Any]:
        """Bulk update multiple tickets."""
        data: dict[str, Any] = {
            "tickets": []
        }

        for ticket_id in ticket_ids:
            ticket_data: dict[str, Any] = {"id": ticket_id}
            if status:
                ticket_data["status"] = status
            if priority:
                ticket_data["priority"] = priority
            if ticket_type:
                ticket_data["type"] = ticket_type
            if assignee_id is not None:
                ticket_data["assignee_id"] = assignee_id
            if group_id is not None:
                ticket_data["group_id"] = group_id
            if tags is not None:
                ticket_data["tags"] = tags
            if additional_tags:
                ticket_data["additional_tags"] = additional_tags
            if remove_tags:
                ticket_data["remove_tags"] = remove_tags
            if comment:
                ticket_data["comment"] = {"body": comment, "public": public}

            data["tickets"].append(ticket_data)

        result = self._request("PUT", "tickets/update_many.json", data=data)
        return {
            "job_status": result.get("job_status", {}),
            "ticket_count": len(ticket_ids),
        }

    def bulk_delete_tickets(self, ticket_ids: list[int]) -> dict[str, Any]:
        """Bulk delete multiple tickets."""
        ids_param = ",".join(str(tid) for tid in ticket_ids)
        result = self._request(
            "DELETE",
            "tickets/destroy_many.json",
            params={"ids": ids_param}
        )
        return {
            "job_status": result.get("job_status", {}),
            "ticket_count": len(ticket_ids),
        }

    def get_job_status(self, job_id: str) -> dict[str, Any]:
        """Get the status of a background job."""
        result = self._request("GET", f"job_statuses/{job_id}.json")
        return result.get("job_status", {})


# ============================================================================
# CLI Commands
# ============================================================================

@click.group()
@click.version_option()
def cli():
    """Zendesk CLI - Manage Help Center, tickets, users, and more."""
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


# ----------------------------------------------------------------------------
# Auth commands
# ----------------------------------------------------------------------------

def set_credential(name: str, value: str) -> None:
    """Store a credential using ruffly-credentials."""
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
    """Delete a credential using ruffly-credentials."""
    try:
        subprocess.run(
            ["ruffly-credentials", "delete", name],
            capture_output=True,
            text=True,
        )
    except subprocess.CalledProcessError:
        pass


@cli.group()
def auth():
    """Authentication commands."""
    pass


def _get_oauth_client_credentials() -> tuple[str, str]:
    """Get OAuth client_id and client_secret from credentials.

    These should be stored in 1Password (team shared) or keychain (personal).
    Admin sets up OAuth client in Zendesk Admin Center and stores credentials.
    """
    client_id = ""
    client_secret = ""

    # Try 1Password directly with reveal (checks both accounts)
    op_accounts = ["team.1password.com", "my.1password.com"]

    for account in op_accounts:
        if client_id:
            break
        for field in ["password", "credential"]:
            try:
                result = subprocess.run(
                    ["op", "item", "get", "ZENDESK_OAUTH_CLIENT_ID",
                     "--field", field, "--account", account, "--reveal"],
                    capture_output=True,
                    text=True,
                )
                if result.returncode == 0 and result.stdout.strip():
                    client_id = result.stdout.strip()
                    break
            except Exception:
                pass

    for account in op_accounts:
        if client_secret:
            break
        for field in ["password", "credential"]:
            try:
                result = subprocess.run(
                    ["op", "item", "get", "ZENDESK_OAUTH_CLIENT_SECRET",
                     "--field", field, "--account", account, "--reveal"],
                    capture_output=True,
                    text=True,
                )
                if result.returncode == 0 and result.stdout.strip():
                    client_secret = result.stdout.strip()
                    break
            except Exception:
                pass

    # Fall back to environment variables
    if not client_id:
        client_id = os.environ.get("ZENDESK_OAUTH_CLIENT_ID", "")
    if not client_secret:
        client_secret = os.environ.get("ZENDESK_OAUTH_CLIENT_SECRET", "")

    return client_id, client_secret


@auth.command("login")
def auth_login():
    """Log in with your Zendesk account via OAuth.

    Opens a browser for Zendesk sign-in. Your personal token is stored locally.

    PREREQUISITE: Admin must set up OAuth client in Zendesk Admin Center and store
    ZENDESK_OAUTH_CLIENT_ID and ZENDESK_OAUTH_CLIENT_SECRET in 1Password.

    See: ruffly-zendesk auth login-setup --help
    """
    import http.server
    import secrets
    import urllib.parse
    import webbrowser
    from threading import Thread

    config = get_config()
    subdomain = config.get("subdomain", "yourcompany")

    client_id, client_secret = _get_oauth_client_credentials()

    if not client_id or not client_secret:
        output({
            "error": "OAuth client not configured",
            "message": "Admin must set up OAuth client in Zendesk Admin Center",
            "setup_steps": [
                "1. Go to Zendesk Admin Center > Apps and integrations > APIs > Zendesk API > OAuth Clients",
                "2. Click 'Add OAuth client'",
                "3. Set name (e.g., 'ruffly-cli'), redirect URL: http://localhost:8089/callback",
                "4. Copy the Client ID and Secret",
                "5. Store in 1Password: ruffly-op create 'ZENDESK_OAUTH_CLIENT_ID' -f password=<client_id>",
                "6. Store in 1Password: ruffly-op create 'ZENDESK_OAUTH_CLIENT_SECRET' -f password=<secret>",
            ],
        })
        sys.exit(1)

    # OAuth configuration
    redirect_uri = "http://localhost:8080/callback"
    auth_url = f"https://{subdomain}.zendesk.com/oauth/authorizations/new"
    token_url = f"https://{subdomain}.zendesk.com/oauth/tokens"

    # Generate state for CSRF protection
    state = secrets.token_urlsafe(32)

    # Build authorization URL
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "scope": "read write",
        "state": state,
    }
    full_auth_url = f"{auth_url}?{urllib.parse.urlencode(params)}"

    # Storage for callback result
    callback_result = {"code": None, "error": None}

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            query = urllib.parse.parse_qs(parsed.query)

            if "error" in query:
                callback_result["error"] = query.get("error_description", query["error"])[0]
                self.send_response(400)
                self.send_header("Content-type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html><body><h1>Authorization Failed</h1><p>You can close this window.</p></body></html>")
            elif "code" in query:
                received_state = query.get("state", [""])[0]
                if received_state != state:
                    callback_result["error"] = "State mismatch - possible CSRF attack"
                else:
                    callback_result["code"] = query["code"][0]
                self.send_response(200)
                self.send_header("Content-type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html><body><h1>Authorization Successful!</h1><p>You can close this window and return to the terminal.</p></body></html>")
            else:
                self.send_response(400)
                self.send_header("Content-type", "text/html")
                self.end_headers()
                self.wfile.write(b"<html><body><h1>Invalid Request</h1></body></html>")

        def log_message(self, format, *args):
            pass  # Suppress server logs

    # Start local server
    server = http.server.HTTPServer(("localhost", 8080), CallbackHandler)
    server_thread = Thread(target=server.handle_request)
    server_thread.start()

    # Open browser
    print(f"Opening browser for Zendesk login...", file=sys.stderr)
    webbrowser.open(full_auth_url)

    # Wait for callback
    server_thread.join(timeout=120)
    server.server_close()

    if callback_result["error"]:
        output({"error": callback_result["error"]})
        sys.exit(1)

    if not callback_result["code"]:
        output({"error": "No authorization code received (timeout or cancelled)"})
        sys.exit(1)

    # Exchange code for token
    try:
        import requests
        response = requests.post(
            token_url,
            data={
                "grant_type": "authorization_code",
                "code": callback_result["code"],
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "scope": "read write",
            },
        )
        response.raise_for_status()
        token_data = response.json()

        access_token = token_data.get("access_token")
        if not access_token:
            output({"error": "No access token in response", "response": token_data})
            sys.exit(1)

        # Store the token
        set_credential("ZENDESK_OAUTH_TOKEN", access_token)

        # Validate by getting current user
        creds = get_credentials()
        try:
            support = SupportClient(creds)
            user = support.get_current_user()
            output({
                "logged_in": True,
                "user": user.get("name", user.get("email")),
                "user_id": user.get("id"),
                "subdomain": subdomain,
                "message": f"Successfully logged in as {user.get('name', user.get('email'))}",
            })
        except Exception:
            output({
                "logged_in": True,
                "subdomain": subdomain,
                "message": "Token stored successfully",
            })
    except Exception as e:
        output({"error": f"Failed to exchange code for token: {e}"})
        sys.exit(1)


@auth.command("setup")
@click.argument("token")
def auth_setup(token: str):
    """Set up Zendesk authentication.

    TOKEN is your Zendesk OAuth token or API token.
    Subdomain defaults to config.yml (yourcompany) - only tokens need to be set up.

    Get a token from Zendesk Admin > Apps and integrations > APIs > Zendesk API.
    """
    # Determine token type and store appropriately
    if token.startswith("oauth_"):
        set_credential("ZENDESK_OAUTH_TOKEN", token)
        token_type = "OAuth"
    else:
        set_credential("ZENDESK_API_TOKEN", token)
        token_type = "API"

    # Validate by testing connection
    creds = get_credentials()
    try:
        support = SupportClient(creds)
        user = support.get_current_user()
        output({
            "configured": True,
            "subdomain": creds.get("subdomain"),
            "token_type": token_type,
            "user": user.get("name", user.get("email", "Unknown")),
            "message": f"Zendesk configured for {creds.get('subdomain')}.zendesk.com",
        })
    except Exception as e:
        output({
            "configured": True,
            "subdomain": creds.get("subdomain"),
            "token_type": token_type,
            "warning": f"Token stored but validation failed: {e}",
        })


@auth.command("status")
def auth_status():
    """Check authentication status."""
    creds = get_credentials()
    config = get_config()

    if not creds.get("subdomain"):
        output({
            "configured": False,
            "message": "No subdomain configured. Check config.yml or run: ruffly-credentials set ZENDESK_SUBDOMAIN <subdomain>",
        })
        return

    has_oauth = bool(creds.get("oauth_token"))
    has_api = bool(creds.get("api_token") and creds.get("email"))

    if not has_oauth and not has_api:
        output({
            "configured": False,
            "subdomain": creds.get("subdomain"),
            "subdomain_source": "config" if creds.get("subdomain") == config.get("subdomain") else "credentials",
            "message": "Subdomain set but no token configured. Run: ruffly-zendesk auth setup <token>",
        })
        return

    # Test the connection
    try:
        support = SupportClient(creds)
        user = support.get_current_user()
        output({
            "configured": True,
            "ready": True,
            "subdomain": creds.get("subdomain"),
            "subdomain_source": "config" if creds.get("subdomain") == config.get("subdomain") else "credentials",
            "token_type": "OAuth" if has_oauth else "API",
            "user": user.get("name", user.get("email")),
            "user_id": user.get("id"),
        })
    except Exception as e:
        output({
            "configured": True,
            "ready": False,
            "subdomain": creds.get("subdomain"),
            "error": str(e),
        })


@auth.command("logout")
def auth_logout():
    """Remove stored Zendesk credentials."""
    delete_credential("ZENDESK_SUBDOMAIN")
    delete_credential("ZENDESK_OAUTH_TOKEN")
    delete_credential("ZENDESK_API_TOKEN")
    delete_credential("ZENDESK_EMAIL")
    output({"logged_out": True, "note": "Subdomain default from config.yml remains active"})


# ----------------------------------------------------------------------------
# Articles command group
# ----------------------------------------------------------------------------

@cli.group()
def articles():
    """Manage Zendesk Help Center articles."""
    pass


@articles.command("search")
@click.argument("query")
@click.option("--limit", default=10, help="Maximum number of results")
def articles_search(query: str, limit: int):
    """Search for existing articles.

    QUERY is the search string to find matching articles.
    """
    creds = get_credentials()
    client = ZendeskClient(creds)
    results = client.search_articles(query, per_page=limit)
    output({"results": results, "count": len(results)})


@articles.command("find-similar")
@click.option("--title", required=True, help="Article title to check")
@click.option("--body-file", help="File containing article body")
@click.option("--threshold", default=3, help="Minimum match threshold")
def articles_find_similar(title: str, body_file: str, threshold: int):
    """Find similar existing articles to avoid duplicates."""
    body = ""
    if body_file and os.path.exists(body_file):
        with open(body_file, "r") as f:
            body = f.read()

    creds = get_credentials()
    client = ZendeskClient(creds)
    result = client.find_similar_articles(title, body, threshold)
    output(result)


@articles.command("get")
@click.argument("article_id", type=int)
def articles_get(article_id: int):
    """Get an article by ID."""
    creds = get_credentials()
    client = ZendeskClient(creds)
    article = client.get_article(article_id)
    output(article)


@articles.command("create")
@click.option("--title", required=True, help="Article title")
@click.option("--body-file", required=True, help="Markdown file to publish")
@click.option("--section", required=True, help="Section name or ID")
@click.option("--labels", help="Comma-separated labels")
@click.option("--draft", is_flag=True, help="Create as draft (not published)")
@click.option("--skip-validation", is_flag=True, help="Skip content validation")
@click.option("--skip-similar-check", is_flag=True, help="Skip similar article check")
def articles_create(
    title: str,
    body_file: str,
    section: str,
    labels: str,
    draft: bool,
    skip_validation: bool,
    skip_similar_check: bool,
):
    """Create a new article in Zendesk."""
    if not os.path.exists(body_file):
        error_exit(f"File not found: {body_file}")

    with open(body_file, "r") as f:
        markdown_content = f.read()

    if markdown_content.startswith("---"):
        parts = markdown_content.split("---", 2)
        if len(parts) >= 3:
            markdown_content = parts[2].strip()

    creds = get_credentials()
    client = ZendeskClient(creds)

    if not skip_validation:
        validation = client.validate_content(title, markdown_content)
        if validation["has_errors"]:
            error_exit(f"Content validation errors: {validation['errors']}")

    if not skip_similar_check:
        similar = client.find_similar_articles(title, markdown_content[:500])
        if similar["has_duplicates"]:
            error_exit(
                f"Similar articles found: {[a['title'] for a in similar['high_relevance'][:3]]}. "
                "Use --skip-similar-check to proceed anyway."
            )

    section_id = None
    if section.isdigit():
        section_id = int(section)
    else:
        sections = client.list_sections()
        for s in sections:
            if s["name"].lower() == section.lower():
                section_id = s["id"]
                break

        if not section_id:
            available = [s["name"] for s in sections]
            error_exit(f"Section '{section}' not found. Available: {available}")

    html_body = client.markdown_to_html(markdown_content)

    label_list = None
    if labels:
        label_list = [lbl.strip() for lbl in labels.split(",")]

    article = client.create_article(
        title=title,
        body=html_body,
        section_id=section_id,
        labels=label_list,
        draft=draft,
    )
    log_operation(
        service="zendesk",
        operation="create",
        resource_type="article",
        resource_id=str(article.get("id")),
        details={"title": title, "section_id": section_id, "draft": draft},
    )
    output(article)


@articles.command("update")
@click.argument("article_id", type=int)
@click.option("--title", help="New title")
@click.option("--body-file", help="Markdown file with updated content")
@click.option("--labels", help="Comma-separated labels")
def articles_update(
    article_id: int,
    title: str,
    body_file: str,
    labels: str,
):
    """Update an existing article."""
    body = None
    creds = get_credentials()
    client = ZendeskClient(creds)

    if body_file:
        if not os.path.exists(body_file):
            error_exit(f"File not found: {body_file}")

        with open(body_file, "r") as f:
            markdown_content = f.read()

        if markdown_content.startswith("---"):
            parts = markdown_content.split("---", 2)
            if len(parts) >= 3:
                markdown_content = parts[2].strip()

        body = client.markdown_to_html(markdown_content)

    label_list = None
    if labels:
        label_list = [lbl.strip() for lbl in labels.split(",")]

    article = client.update_article(
        article_id=article_id,
        title=title,
        body=body,
        labels=label_list,
    )
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="article",
        resource_id=str(article_id),
        details={"title": title} if title else None,
    )
    output(article)


@articles.command("delete")
@click.argument("article_id", type=int)
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def articles_delete(article_id: int, force: bool):
    """Delete an article by ID."""
    creds = get_credentials()
    client = ZendeskClient(creds)

    if not force:
        try:
            article = client.get_article(article_id)
            title = article.get("title", "Unknown")
        except Exception:
            title = "Unknown"

        click.echo(f"About to delete article: {title} (ID: {article_id})")
        if not click.confirm("Are you sure? This cannot be undone"):
            output({"status": "cancelled"})
            return

    try:
        client.delete_article(article_id)
        log_operation(
            service="zendesk",
            operation="delete",
            resource_type="article",
            resource_id=str(article_id),
        )
        output({"status": "deleted", "article_id": article_id})
    except Exception as e:
        error_exit(f"Failed to delete article: {e}")


@articles.command("validate")
@click.option("--title", required=True, help="Article title")
@click.option("--body-file", required=True, help="Markdown file to validate")
def articles_validate(title: str, body_file: str):
    """Validate article content for quality."""
    if not os.path.exists(body_file):
        error_exit(f"File not found: {body_file}")

    with open(body_file, "r") as f:
        content = f.read()

    creds = get_credentials()
    client = ZendeskClient(creds)
    result = client.validate_content(title, content)
    output(result)


@articles.command("list")
@click.option("--section", type=int, help="Filter by section ID")
@click.option("--page", default=1, help="Page number")
@click.option("--limit", default=30, help="Results per page")
@click.option("--sort", default="position", help="Sort by: position, title, created_at, updated_at")
@click.option("--order", default="asc", help="Sort order: asc, desc")
def articles_list(section: int, page: int, limit: int, sort: str, order: str):
    """List articles with pagination."""
    creds = get_credentials()
    client = ZendeskClient(creds)
    result = client.list_articles(
        section_id=section,
        page=page,
        per_page=limit,
        sort_by=sort,
        sort_order=order,
    )
    output(result)


@articles.command("export")
@click.argument("article_id", type=int)
@click.option("--output-file", "-o", help="Output markdown file")
def articles_export(article_id: int, output_file: str):
    """Export an article to Markdown."""
    creds = get_credentials()
    client = ZendeskClient(creds)
    result = client.export_article_markdown(article_id)

    if output_file:
        with open(output_file, "w") as f:
            f.write(f"# {result['title']}\n\n")
            f.write(result['markdown'])
        output({
            "status": "exported",
            "article_id": article_id,
            "output_file": output_file,
        })
    else:
        output(result)


@articles.command("publish")
@click.argument("article_id", type=int)
def articles_publish(article_id: int):
    """Publish an article (set draft=false)."""
    creds = get_credentials()
    client = ZendeskClient(creds)
    result = client.set_article_draft(article_id, draft=False)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="article",
        resource_id=str(article_id),
        details={"action": "publish"},
    )
    output({"status": "published", "article_id": article_id, "translation": result})


@articles.command("unpublish")
@click.argument("article_id", type=int)
def articles_unpublish(article_id: int):
    """Unpublish an article (set draft=true)."""
    creds = get_credentials()
    client = ZendeskClient(creds)
    result = client.set_article_draft(article_id, draft=True)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="article",
        resource_id=str(article_id),
        details={"action": "unpublish"},
    )
    output({"status": "unpublished", "article_id": article_id, "translation": result})


@articles.command("move")
@click.argument("article_id", type=int)
@click.argument("section_id", type=int)
def articles_move(article_id: int, section_id: int):
    """Move an article to a different section."""
    creds = get_credentials()
    client = ZendeskClient(creds)
    result = client.move_article(article_id, section_id)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="article",
        resource_id=str(article_id),
        details={"action": "move", "section_id": section_id},
    )
    output(result)


@articles.command("labels")
@click.argument("article_id", type=int)
@click.option("--set", "set_labels", help="Set labels (comma-separated)")
def articles_labels(article_id: int, set_labels: str):
    """Get or set labels for an article."""
    creds = get_credentials()
    client = ZendeskClient(creds)

    if set_labels:
        labels = [lbl.strip() for lbl in set_labels.split(",")]
        result = client.set_article_labels(article_id, labels)
        log_operation(
            service="zendesk",
            operation="update",
            resource_type="article",
            resource_id=str(article_id),
            details={"action": "set_labels", "labels": labels},
        )
        output(result)
    else:
        labels = client.get_article_labels(article_id)
        output({"article_id": article_id, "labels": labels})


# ----------------------------------------------------------------------------
# Categories command group
# ----------------------------------------------------------------------------

@cli.group()
def categories():
    """Manage Zendesk Help Center categories."""
    pass


@categories.command("list")
@click.option("--no-cache", is_flag=True, help="Bypass cache and fetch fresh data")
def categories_list(no_cache: bool):
    """List all categories."""
    cache_key = "categories_list"

    # Check cache first (unless bypassed)
    if not no_cache:
        cached = cache.get(cache_key)
        if cached:
            output(cached)
            return

    creds = get_credentials()
    client = ZendeskClient(creds)
    cats = client.list_categories()
    result = {"categories": cats, "count": len(cats)}

    # Cache the result
    cache.set(cache_key, result, TTL_CATEGORIES)

    output(result)


@categories.command("get")
@click.argument("category_id", type=int)
def categories_get(category_id: int):
    """Get a category by ID."""
    creds = get_credentials()
    client = ZendeskClient(creds)
    category = client.get_category(category_id)
    output(category)


@categories.command("create")
@click.argument("name")
@click.option("--description", "-d", default="", help="Category description")
@click.option("--position", type=int, help="Display position")
def categories_create(name: str, description: str, position: int):
    """Create a new category."""
    creds = get_credentials()
    client = ZendeskClient(creds)
    category = client.create_category(name, description, position)
    log_operation(
        service="zendesk",
        operation="create",
        resource_type="category",
        resource_id=str(category.get("id")),
        details={"name": name},
    )
    output(category)


@categories.command("update")
@click.argument("category_id", type=int)
@click.option("--name", help="New name")
@click.option("--description", "-d", help="New description")
@click.option("--position", type=int, help="New position")
def categories_update(category_id: int, name: str, description: str, position: int):
    """Update a category."""
    creds = get_credentials()
    client = ZendeskClient(creds)
    category = client.update_category(category_id, name, description, position)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="category",
        resource_id=str(category_id),
        details={"name": name} if name else None,
    )
    output(category)


@categories.command("delete")
@click.argument("category_id", type=int)
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def categories_delete(category_id: int, force: bool):
    """Delete a category."""
    creds = get_credentials()
    client = ZendeskClient(creds)

    if not force:
        try:
            category = client.get_category(category_id)
            name = category.get("name", "Unknown")
        except Exception:
            name = "Unknown"

        click.echo(f"About to delete category: {name} (ID: {category_id})")
        if not click.confirm("Are you sure? This will delete all sections and articles"):
            output({"status": "cancelled"})
            return

    try:
        client.delete_category(category_id)
        log_operation(
            service="zendesk",
            operation="delete",
            resource_type="category",
            resource_id=str(category_id),
        )
        output({"status": "deleted", "category_id": category_id})
    except Exception as e:
        error_exit(f"Failed to delete category: {e}")


# ----------------------------------------------------------------------------
# Sections command group
# ----------------------------------------------------------------------------

@cli.group()
def sections():
    """Manage Zendesk Help Center sections."""
    pass


@sections.command("list")
@click.option("--category", help="Filter by category name")
@click.option("--category-id", type=int, help="Filter by category ID")
@click.option("--no-cache", is_flag=True, help="Bypass cache and fetch fresh data")
def sections_list(category: str, category_id: int, no_cache: bool):
    """List all sections."""
    cache_key = f"sections_list_{category or 'all'}_{category_id or 'all'}"

    # Check cache first (unless bypassed)
    if not no_cache:
        cached = cache.get(cache_key)
        if cached:
            output(cached)
            return

    creds = get_credentials()
    client = ZendeskClient(creds)

    if category and not category_id:
        cats = client.list_categories()
        for cat in cats:
            if cat["name"].lower() == category.lower():
                category_id = cat["id"]
                break
        if not category_id:
            error_exit(f"Category '{category}' not found")

    sects = client.list_sections(category_id=category_id)
    result = {"sections": sects, "count": len(sects)}

    # Cache the result
    cache.set(cache_key, result, TTL_SECTIONS)

    output(result)


@sections.command("get")
@click.argument("section_id", type=int)
def sections_get(section_id: int):
    """Get a section by ID."""
    creds = get_credentials()
    client = ZendeskClient(creds)
    section = client.get_section(section_id)
    output(section)


@sections.command("create")
@click.argument("name")
@click.option("--category", required=True, help="Category name or ID")
@click.option("--description", "-d", default="", help="Section description")
@click.option("--position", type=int, help="Display position")
def sections_create(name: str, category: str, description: str, position: int):
    """Create a new section in a category."""
    creds = get_credentials()
    client = ZendeskClient(creds)

    # Resolve category ID
    if category.isdigit():
        category_id = int(category)
    else:
        cats = client.list_categories()
        category_id = None
        for cat in cats:
            if cat["name"].lower() == category.lower():
                category_id = cat["id"]
                break
        if not category_id:
            error_exit(f"Category '{category}' not found")

    section = client.create_section(name, category_id, description, position)
    log_operation(
        service="zendesk",
        operation="create",
        resource_type="section",
        resource_id=str(section.get("id")),
        details={"name": name, "category_id": category_id},
    )
    output(section)


@sections.command("update")
@click.argument("section_id", type=int)
@click.option("--name", help="New name")
@click.option("--description", "-d", help="New description")
@click.option("--position", type=int, help="New position")
@click.option("--category-id", type=int, help="Move to different category")
def sections_update(
    section_id: int,
    name: str,
    description: str,
    position: int,
    category_id: int,
):
    """Update a section."""
    creds = get_credentials()
    client = ZendeskClient(creds)
    section = client.update_section(section_id, name, description, position, category_id)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="section",
        resource_id=str(section_id),
        details={"name": name} if name else None,
    )
    output(section)


@sections.command("delete")
@click.argument("section_id", type=int)
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def sections_delete(section_id: int, force: bool):
    """Delete a section."""
    creds = get_credentials()
    client = ZendeskClient(creds)

    if not force:
        try:
            section = client.get_section(section_id)
            name = section.get("name", "Unknown")
        except Exception:
            name = "Unknown"

        click.echo(f"About to delete section: {name} (ID: {section_id})")
        if not click.confirm("Are you sure? This will delete all articles in the section"):
            output({"status": "cancelled"})
            return

    try:
        client.delete_section(section_id)
        log_operation(
            service="zendesk",
            operation="delete",
            resource_type="section",
            resource_id=str(section_id),
        )
        output({"status": "deleted", "section_id": section_id})
    except Exception as e:
        error_exit(f"Failed to delete section: {e}")


# ----------------------------------------------------------------------------
# Structure command group
# ----------------------------------------------------------------------------

@cli.group()
def structure():
    """Sync and manage KB structure."""
    pass


@structure.command("sync")
@click.option("--output-file", "-o", help="Output file path", default="kb-structure.json")
def structure_sync(output_file: str):
    """Sync KB structure from Zendesk to local file."""
    creds = get_credentials()
    client = ZendeskClient(creds)

    categories = client.list_categories()
    all_sections = client.list_sections()

    structure_data = {
        "metadata": {
            "synced_at": datetime.utcnow().isoformat() + "Z",
            "total_categories": len(categories),
            "total_sections": len(all_sections),
            "locale": client.locale,
        },
        "categories": {}
    }

    for category in categories:
        cat_id = category["id"]
        cat_name = category["name"]

        cat_sections = [s for s in all_sections if s.get("category_id") == cat_id]

        structure_data["categories"][cat_name] = {
            "id": cat_id,
            "description": category.get("description", ""),
            "position": category.get("position", 0),
            "sections": []
        }

        for section in cat_sections:
            structure_data["categories"][cat_name]["sections"].append({
                "id": section["id"],
                "name": section["name"],
                "description": section.get("description", ""),
                "position": section.get("position", 0),
            })

        structure_data["categories"][cat_name]["sections"].sort(
            key=lambda x: x["position"]
        )

    output_path = Path(output_file)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w") as f:
        json.dump(structure_data, f, indent=2)

    output({
        "status": "synced",
        "output_file": str(output_path),
        "categories": len(categories),
        "sections": len(all_sections),
    })


# ----------------------------------------------------------------------------
# Tickets command group
# ----------------------------------------------------------------------------

@cli.group()
def tickets():
    """Manage Zendesk Support tickets."""
    pass


@tickets.command("list")
@click.option("--status", type=click.Choice(["new", "open", "pending", "hold", "solved", "closed"]))
@click.option("--assignee", type=int, help="Filter by assignee user ID")
@click.option("--page", default=1, help="Page number")
@click.option("--limit", default=100, help="Results per page")
@click.option("--sort", default="created_at", help="Sort by field")
@click.option("--order", default="desc", type=click.Choice(["asc", "desc"]))
def tickets_list(status: str, assignee: int, page: int, limit: int, sort: str, order: str):
    """List tickets with optional filtering."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_tickets(
        status=status,
        assignee_id=assignee,
        page=page,
        per_page=limit,
        sort_by=sort,
        sort_order=order,
    )
    output(result)


@tickets.command("get")
@click.argument("ticket_id", type=int)
def tickets_get(ticket_id: int):
    """Get a ticket by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    ticket = client.get_ticket(ticket_id)
    output(ticket)


@tickets.command("create")
@click.option("--subject", required=True, help="Ticket subject")
@click.option("--description", "-d", required=True, help="Ticket description")
@click.option("--requester-email", help="Requester email")
@click.option("--requester-name", help="Requester name")
@click.option("--priority", type=click.Choice(["low", "normal", "high", "urgent"]))
@click.option("--type", "ticket_type", type=click.Choice(["problem", "incident", "question", "task"]))
@click.option("--tags", help="Comma-separated tags")
@click.option("--assignee-id", type=int, help="Assignee user ID")
@click.option("--group-id", type=int, help="Group ID")
def tickets_create(
    subject: str,
    description: str,
    requester_email: str,
    requester_name: str,
    priority: str,
    ticket_type: str,
    tags: str,
    assignee_id: int,
    group_id: int,
):
    """Create a new ticket."""
    creds = get_credentials()
    client = SupportClient(creds)

    tag_list = None
    if tags:
        tag_list = [t.strip() for t in tags.split(",")]

    ticket = client.create_ticket(
        subject=subject,
        description=description,
        requester_email=requester_email,
        requester_name=requester_name,
        priority=priority,
        ticket_type=ticket_type,
        tags=tag_list,
        assignee_id=assignee_id,
        group_id=group_id,
    )
    log_operation(
        service="zendesk",
        operation="create",
        resource_type="ticket",
        resource_id=str(ticket.get("id")),
        details={"subject": subject},
    )
    output(ticket)


@tickets.command("update")
@click.argument("ticket_id", type=int)
@click.option("--subject", help="New subject")
@click.option("--status", type=click.Choice(["new", "open", "pending", "hold", "solved", "closed"]))
@click.option("--priority", type=click.Choice(["low", "normal", "high", "urgent"]))
@click.option("--type", "ticket_type", type=click.Choice(["problem", "incident", "question", "task"]))
@click.option("--tags", help="Comma-separated tags (replaces existing)")
@click.option("--assignee-id", type=int, help="Assignee user ID")
@click.option("--group-id", type=int, help="Group ID")
@click.option("--comment", "-c", help="Add a comment with the update")
@click.option("--internal", is_flag=True, help="Make comment internal (not visible to requester)")
def tickets_update(
    ticket_id: int,
    subject: str,
    status: str,
    priority: str,
    ticket_type: str,
    tags: str,
    assignee_id: int,
    group_id: int,
    comment: str,
    internal: bool,
):
    """Update a ticket."""
    creds = get_credentials()
    client = SupportClient(creds)

    tag_list = None
    if tags:
        tag_list = [t.strip() for t in tags.split(",")]

    ticket = client.update_ticket(
        ticket_id=ticket_id,
        subject=subject,
        status=status,
        priority=priority,
        ticket_type=ticket_type,
        tags=tag_list,
        assignee_id=assignee_id,
        group_id=group_id,
        comment=comment,
        public=not internal,
    )
    details = {}
    if status:
        details["status"] = status
    if priority:
        details["priority"] = priority
    if assignee_id:
        details["assignee_id"] = assignee_id
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="ticket",
        resource_id=str(ticket_id),
        details=details if details else None,
    )
    output(ticket)


@tickets.command("search")
@click.argument("query")
@click.option("--page", default=1, help="Page number")
@click.option("--limit", default=100, help="Results per page")
@click.option("--sort", default="created_at", help="Sort by field")
@click.option("--order", default="desc", type=click.Choice(["asc", "desc"]))
def tickets_search(query: str, page: int, limit: int, sort: str, order: str):
    """Search tickets using Zendesk search syntax.

    Examples:
        status:open priority:high
        requester:john@example.com
        created>2024-01-01 tags:urgent
    """
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.search_tickets(
        query=query,
        sort_by=sort,
        sort_order=order,
        page=page,
        per_page=limit,
    )
    output(result)


@tickets.command("comments")
@click.argument("ticket_id", type=int)
def tickets_comments(ticket_id: int):
    """Get all comments for a ticket."""
    creds = get_credentials()
    client = SupportClient(creds)
    comments = client.get_ticket_comments(ticket_id)
    output({"ticket_id": ticket_id, "comments": comments, "count": len(comments)})


@tickets.command("add-comment")
@click.argument("ticket_id", type=int)
@click.argument("body")
@click.option("--internal", is_flag=True, help="Make comment internal")
def tickets_add_comment(ticket_id: int, body: str, internal: bool):
    """Add a comment to a ticket."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.add_ticket_comment(ticket_id, body, public=not internal)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="ticket",
        resource_id=str(ticket_id),
        details={"action": "add_comment", "internal": internal},
    )
    output(result)


@tickets.command("close")
@click.argument("ticket_id", type=int)
@click.option("--comment", "-c", help="Add closing comment")
def tickets_close(ticket_id: int, comment: str):
    """Close a ticket."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.close_ticket(ticket_id, comment)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="ticket",
        resource_id=str(ticket_id),
        details={"action": "close"},
    )
    output(result)


@tickets.command("assign")
@click.argument("ticket_id", type=int)
@click.option("--user", type=int, help="Assignee user ID")
@click.option("--group", type=int, help="Group ID")
def tickets_assign(ticket_id: int, user: int, group: int):
    """Assign a ticket to a user or group."""
    if not user and not group:
        error_exit("Must specify --user or --group")

    creds = get_credentials()
    client = SupportClient(creds)
    result = client.assign_ticket(ticket_id, assignee_id=user, group_id=group)
    details = {"action": "assign"}
    if user:
        details["assignee_id"] = user
    if group:
        details["group_id"] = group
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="ticket",
        resource_id=str(ticket_id),
        details=details,
    )
    output(result)


@tickets.command("delete")
@click.argument("ticket_id", type=int)
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def tickets_delete(ticket_id: int, force: bool):
    """Delete a ticket."""
    creds = get_credentials()
    client = SupportClient(creds)

    if not force:
        try:
            ticket = client.get_ticket(ticket_id)
            subject = ticket.get("subject", "Unknown")
        except Exception:
            subject = "Unknown"

        click.echo(f"About to delete ticket: {subject} (ID: {ticket_id})")
        if not click.confirm("Are you sure? This cannot be undone"):
            output({"status": "cancelled"})
            return

    try:
        client.delete_ticket(ticket_id)
        log_operation(
            service="zendesk",
            operation="delete",
            resource_type="ticket",
            resource_id=str(ticket_id),
        )
        output({"status": "deleted", "ticket_id": ticket_id})
    except Exception as e:
        error_exit(f"Failed to delete ticket: {e}")


# ----------------------------------------------------------------------------
# Users command group
# ----------------------------------------------------------------------------

@cli.group()
def users():
    """Manage Zendesk users."""
    pass


@users.command("list")
@click.option("--role", type=click.Choice(["end-user", "agent", "admin"]))
@click.option("--page", default=1, help="Page number")
@click.option("--limit", default=100, help="Results per page")
def users_list(role: str, page: int, limit: int):
    """List users with optional role filter."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_users(role=role, page=page, per_page=limit)
    output(result)


@users.command("get")
@click.argument("user_id", type=int)
def users_get(user_id: int):
    """Get a user by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    user = client.get_user(user_id)
    output(user)


@users.command("search")
@click.argument("query")
@click.option("--page", default=1, help="Page number")
@click.option("--limit", default=100, help="Results per page")
def users_search(query: str, page: int, limit: int):
    """Search for users by name or email."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.search_users(query, page=page, per_page=limit)
    output(result)


@users.command("me")
def users_me():
    """Get the current authenticated user."""
    creds = get_credentials()
    client = SupportClient(creds)
    user = client.get_current_user()
    output(user)


# ----------------------------------------------------------------------------
# Analytics command group
# ----------------------------------------------------------------------------

@cli.group()
def analytics():
    """View Zendesk analytics and statistics."""
    pass


@analytics.command("stats")
def analytics_stats():
    """Get overall ticket statistics by status and priority."""
    creds = get_credentials()
    client = SupportClient(creds)
    stats = client.get_ticket_stats()
    output(stats)


@analytics.command("agents")
@click.option("--agent-id", type=int, help="Get stats for specific agent")
@click.option("--days", default=30, help="Period in days")
def analytics_agents(agent_id: int, days: int):
    """Get agent performance statistics."""
    creds = get_credentials()
    client = SupportClient(creds)
    stats = client.get_agent_stats(agent_id=agent_id, days=days)
    output(stats)


@analytics.command("recent")
@click.option("--days", default=7, help="Period in days")
@click.option("--limit", default=50, help="Maximum results")
def analytics_recent(days: int, limit: int):
    """Get recent ticket activity."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.get_recent_activity(days=days, limit=limit)
    output(result)


# ----------------------------------------------------------------------------
# Admin command group
# ----------------------------------------------------------------------------

@cli.group()
def admin():
    """Zendesk admin operations (groups, views, macros, triggers)."""
    pass


# --- Groups ---

@admin.group()
def groups():
    """Manage agent groups."""
    pass


@groups.command("list")
@click.option("--no-cache", is_flag=True, help="Bypass cache and fetch fresh data")
def groups_list(no_cache: bool):
    """List all groups."""
    cache_key = "groups_list"

    # Check cache first (unless bypassed)
    if not no_cache:
        cached = cache.get(cache_key)
        if cached:
            output(cached)
            return

    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_groups()
    data = {"groups": result, "count": len(result)}

    # Cache the result
    cache.set(cache_key, data, TTL_GROUPS)

    output(data)


@groups.command("get")
@click.argument("group_id", type=int)
def groups_get(group_id: int):
    """Get a group by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    group = client.get_group(group_id)
    output(group)


@groups.command("create")
@click.argument("name")
@click.option("--description", "-d", default="", help="Group description")
def groups_create(name: str, description: str):
    """Create a new group."""
    creds = get_credentials()
    client = SupportClient(creds)
    group = client.create_group(name, description)
    log_operation(
        service="zendesk",
        operation="create",
        resource_type="group",
        resource_id=str(group.get("id")),
        details={"name": name},
    )
    output(group)


@groups.command("update")
@click.argument("group_id", type=int)
@click.option("--name", help="New name")
@click.option("--description", "-d", help="New description")
def groups_update(group_id: int, name: str, description: str):
    """Update a group."""
    creds = get_credentials()
    client = SupportClient(creds)
    group = client.update_group(group_id, name, description)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="group",
        resource_id=str(group_id),
        details={"name": name} if name else None,
    )
    output(group)


@groups.command("delete")
@click.argument("group_id", type=int)
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def groups_delete(group_id: int, force: bool):
    """Delete a group."""
    creds = get_credentials()
    client = SupportClient(creds)

    if not force:
        try:
            group = client.get_group(group_id)
            name = group.get("name", "Unknown")
        except Exception:
            name = "Unknown"

        click.echo(f"About to delete group: {name} (ID: {group_id})")
        if not click.confirm("Are you sure?"):
            output({"status": "cancelled"})
            return

    try:
        client.delete_group(group_id)
        log_operation(
            service="zendesk",
            operation="delete",
            resource_type="group",
            resource_id=str(group_id),
        )
        output({"status": "deleted", "group_id": group_id})
    except Exception as e:
        error_exit(f"Failed to delete group: {e}")


@groups.command("members")
@click.argument("group_id", type=int)
def groups_members(group_id: int):
    """List members of a group."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_group_memberships(group_id)
    output({"group_id": group_id, "memberships": result, "count": len(result)})


# --- Views ---

@admin.group()
def views():
    """Manage ticket views."""
    pass


@views.command("list")
@click.option("--all", "show_all", is_flag=True, help="Include inactive views")
def views_list(show_all: bool):
    """List views."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_views(active_only=not show_all)
    output({"views": result, "count": len(result)})


@views.command("get")
@click.argument("view_id", type=int)
def views_get(view_id: int):
    """Get a view by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    view = client.get_view(view_id)
    output(view)


@views.command("tickets")
@click.argument("view_id", type=int)
@click.option("--page", default=1, help="Page number")
@click.option("--limit", default=100, help="Results per page")
def views_tickets(view_id: int, page: int, limit: int):
    """Get tickets in a view."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.get_view_tickets(view_id, page=page, per_page=limit)
    output(result)


@views.command("count")
@click.argument("view_id", type=int)
def views_count(view_id: int):
    """Get ticket count for a view."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.get_view_count(view_id)
    output(result)


# --- Macros ---

@admin.group()
def macros():
    """Manage ticket macros."""
    pass


@macros.command("list")
@click.option("--all", "show_all", is_flag=True, help="Include inactive macros")
def macros_list(show_all: bool):
    """List macros."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_macros(active_only=not show_all)
    output({"macros": result, "count": len(result)})


@macros.command("get")
@click.argument("macro_id", type=int)
def macros_get(macro_id: int):
    """Get a macro by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    macro = client.get_macro(macro_id)
    output(macro)


@macros.command("apply")
@click.argument("ticket_id", type=int)
@click.argument("macro_id", type=int)
def macros_apply(ticket_id: int, macro_id: int):
    """Apply a macro to a ticket."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.apply_macro(ticket_id, macro_id)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="ticket",
        resource_id=str(ticket_id),
        details={"action": "apply_macro", "macro_id": macro_id},
    )
    output(result)


# --- Triggers ---

@admin.group()
def triggers():
    """Manage ticket triggers."""
    pass


@triggers.command("list")
@click.option("--all", "show_all", is_flag=True, help="Include inactive triggers")
def triggers_list(show_all: bool):
    """List triggers."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_triggers(active_only=not show_all)
    output({"triggers": result, "count": len(result)})


@triggers.command("get")
@click.argument("trigger_id", type=int)
def triggers_get(trigger_id: int):
    """Get a trigger by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    trigger = client.get_trigger(trigger_id)
    output(trigger)


@triggers.command("enable")
@click.argument("trigger_id", type=int)
def triggers_enable(trigger_id: int):
    """Enable a trigger."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.update_trigger_active(trigger_id, active=True)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="trigger",
        resource_id=str(trigger_id),
        details={"action": "enable"},
    )
    output(result)


@triggers.command("disable")
@click.argument("trigger_id", type=int)
def triggers_disable(trigger_id: int):
    """Disable a trigger."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.update_trigger_active(trigger_id, active=False)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="trigger",
        resource_id=str(trigger_id),
        details={"action": "disable"},
    )
    output(result)


# --- Automations ---

@admin.group()
def automations():
    """Manage automations."""
    pass


@automations.command("list")
@click.option("--all", "show_all", is_flag=True, help="Include inactive automations")
def automations_list(show_all: bool):
    """List automations."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_automations(active_only=not show_all)
    output({"automations": result, "count": len(result)})


@automations.command("get")
@click.argument("automation_id", type=int)
def automations_get(automation_id: int):
    """Get an automation by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    automation = client.get_automation(automation_id)
    output(automation)


# ----------------------------------------------------------------------------
# Satisfaction Ratings (CSAT) command group
# ----------------------------------------------------------------------------

@cli.group()
def satisfaction():
    """Manage satisfaction ratings (CSAT)."""
    pass


@satisfaction.command("list")
@click.option("--score", type=click.Choice(["offered", "unoffered", "received", "received_with_comment", "received_without_comment", "good", "bad"]))
@click.option("--start-time", type=int, help="Unix timestamp for start of period")
@click.option("--end-time", type=int, help="Unix timestamp for end of period")
@click.option("--page", default=1, help="Page number")
@click.option("--limit", default=100, help="Results per page")
def satisfaction_list(score: str, start_time: int, end_time: int, page: int, limit: int):
    """List satisfaction ratings."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_satisfaction_ratings(
        score=score,
        start_time=start_time,
        end_time=end_time,
        page=page,
        per_page=limit,
    )
    output(result)


@satisfaction.command("get")
@click.argument("rating_id", type=int)
def satisfaction_get(rating_id: int):
    """Get a satisfaction rating by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    rating = client.get_satisfaction_rating(rating_id)
    output(rating)


@satisfaction.command("ticket")
@click.argument("ticket_id", type=int)
def satisfaction_ticket(ticket_id: int):
    """Get satisfaction rating for a ticket."""
    creds = get_credentials()
    client = SupportClient(creds)
    rating = client.get_ticket_satisfaction_rating(ticket_id)
    output({"ticket_id": ticket_id, "satisfaction_rating": rating})


@satisfaction.command("reasons")
def satisfaction_reasons():
    """List satisfaction rating reasons."""
    creds = get_credentials()
    client = SupportClient(creds)
    reasons = client.get_satisfaction_reasons()
    output({"reasons": reasons, "count": len(reasons)})


# ----------------------------------------------------------------------------
# Tags command group
# ----------------------------------------------------------------------------

@cli.group()
def tags():
    """Manage tags."""
    pass


@tags.command("list")
def tags_list():
    """List all tags in the account."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_tags()
    output({"tags": result, "count": len(result)})


@tags.command("ticket")
@click.argument("ticket_id", type=int)
def tags_ticket(ticket_id: int):
    """Get tags for a specific ticket."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.get_ticket_tags(ticket_id)
    output({"ticket_id": ticket_id, "tags": result})


@tags.command("set")
@click.argument("ticket_id", type=int)
@click.argument("tags_str")
def tags_set(ticket_id: int, tags_str: str):
    """Set tags for a ticket (replaces existing).

    TAGS_STR is a comma-separated list of tags.
    """
    creds = get_credentials()
    client = SupportClient(creds)
    tag_list = [t.strip() for t in tags_str.split(",")]
    result = client.set_ticket_tags(ticket_id, tag_list)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="ticket",
        resource_id=str(ticket_id),
        details={"action": "set_tags", "tags": tag_list},
    )
    output(result)


@tags.command("add")
@click.argument("ticket_id", type=int)
@click.argument("tags_str")
def tags_add(ticket_id: int, tags_str: str):
    """Add tags to a ticket (preserves existing).

    TAGS_STR is a comma-separated list of tags.
    """
    creds = get_credentials()
    client = SupportClient(creds)
    tag_list = [t.strip() for t in tags_str.split(",")]
    result = client.add_ticket_tags(ticket_id, tag_list)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="ticket",
        resource_id=str(ticket_id),
        details={"action": "add_tags", "tags": tag_list},
    )
    output({"ticket_id": ticket_id, "result": result})


@tags.command("remove")
@click.argument("ticket_id", type=int)
@click.argument("tags_str")
def tags_remove(ticket_id: int, tags_str: str):
    """Remove specific tags from a ticket.

    TAGS_STR is a comma-separated list of tags to remove.
    """
    creds = get_credentials()
    client = SupportClient(creds)
    tag_list = [t.strip() for t in tags_str.split(",")]
    result = client.remove_ticket_tags(ticket_id, tag_list)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="ticket",
        resource_id=str(ticket_id),
        details={"action": "remove_tags", "tags": tag_list},
    )
    output({"ticket_id": ticket_id, "result": result})


@tags.command("autocomplete")
@click.argument("name")
def tags_autocomplete(name: str):
    """Autocomplete tag names."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.autocomplete_tags(name)
    output({"query": name, "tags": result})


# ----------------------------------------------------------------------------
# Ticket Fields command group
# ----------------------------------------------------------------------------

@cli.group()
def fields():
    """Manage ticket fields."""
    pass


@fields.command("list")
def fields_list():
    """List all ticket fields."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_ticket_fields()
    output({"ticket_fields": result, "count": len(result)})


@fields.command("get")
@click.argument("field_id", type=int)
def fields_get(field_id: int):
    """Get a ticket field by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    field = client.get_ticket_field(field_id)
    output(field)


@fields.command("create")
@click.option("--title", required=True, help="Field title")
@click.option("--type", "field_type", required=True,
              type=click.Choice(["text", "textarea", "checkbox", "date", "integer", "decimal", "regexp", "tagger", "lookup"]),
              help="Field type")
@click.option("--description", "-d", default="", help="Field description")
@click.option("--required", is_flag=True, help="Make field required")
@click.option("--options", help="Comma-separated options for dropdown (tagger) fields")
def fields_create(title: str, field_type: str, description: str, required: bool, options: str):
    """Create a new ticket field."""
    creds = get_credentials()
    client = SupportClient(creds)

    custom_options = None
    if options and field_type == "tagger":
        custom_options = [{"name": opt.strip(), "value": opt.strip().lower().replace(" ", "_")} for opt in options.split(",")]

    field = client.create_ticket_field(
        title=title,
        field_type=field_type,
        description=description,
        required=required,
        custom_field_options=custom_options,
    )
    log_operation(
        service="zendesk",
        operation="create",
        resource_type="ticket_field",
        resource_id=str(field.get("id")),
        details={"title": title, "type": field_type},
    )
    output(field)


@fields.command("update")
@click.argument("field_id", type=int)
@click.option("--title", help="New title")
@click.option("--description", "-d", help="New description")
@click.option("--required/--not-required", default=None, help="Set required status")
@click.option("--active/--inactive", default=None, help="Set active status")
def fields_update(field_id: int, title: str, description: str, required: bool, active: bool):
    """Update a ticket field."""
    creds = get_credentials()
    client = SupportClient(creds)
    field = client.update_ticket_field(field_id, title, description, required, active)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="ticket_field",
        resource_id=str(field_id),
        details={"title": title} if title else None,
    )
    output(field)


@fields.command("delete")
@click.argument("field_id", type=int)
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def fields_delete(field_id: int, force: bool):
    """Delete a ticket field."""
    creds = get_credentials()
    client = SupportClient(creds)

    if not force:
        try:
            field = client.get_ticket_field(field_id)
            title = field.get("title", "Unknown")
        except Exception:
            title = "Unknown"

        click.echo(f"About to delete ticket field: {title} (ID: {field_id})")
        if not click.confirm("Are you sure?"):
            output({"status": "cancelled"})
            return

    try:
        client.delete_ticket_field(field_id)
        log_operation(
            service="zendesk",
            operation="delete",
            resource_type="ticket_field",
            resource_id=str(field_id),
        )
        output({"status": "deleted", "field_id": field_id})
    except Exception as e:
        error_exit(f"Failed to delete field: {e}")


@fields.command("options")
@click.argument("field_id", type=int)
def fields_options(field_id: int):
    """List options for a dropdown ticket field."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_ticket_field_options(field_id)
    output({"field_id": field_id, "options": result, "count": len(result)})


# ----------------------------------------------------------------------------
# Ticket Forms command group
# ----------------------------------------------------------------------------

@cli.group()
def forms():
    """Manage ticket forms."""
    pass


@forms.command("list")
@click.option("--all", "show_all", is_flag=True, help="Include inactive forms")
def forms_list(show_all: bool):
    """List ticket forms."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_ticket_forms(active_only=not show_all)
    output({"ticket_forms": result, "count": len(result)})


@forms.command("get")
@click.argument("form_id", type=int)
def forms_get(form_id: int):
    """Get a ticket form by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    form = client.get_ticket_form(form_id)
    output(form)


@forms.command("create")
@click.option("--name", required=True, help="Form name")
@click.option("--fields", "field_ids", required=True, help="Comma-separated field IDs")
@click.option("--default", is_flag=True, help="Set as default form")
@click.option("--end-user-visible/--end-user-hidden", default=True, help="Visible to end users")
def forms_create(name: str, field_ids: str, default: bool, end_user_visible: bool):
    """Create a new ticket form."""
    creds = get_credentials()
    client = SupportClient(creds)

    ids = [int(fid.strip()) for fid in field_ids.split(",")]
    form = client.create_ticket_form(
        name=name,
        ticket_field_ids=ids,
        default=default,
        end_user_visible=end_user_visible,
    )
    log_operation(
        service="zendesk",
        operation="create",
        resource_type="ticket_form",
        resource_id=str(form.get("id")),
        details={"name": name},
    )
    output(form)


@forms.command("update")
@click.argument("form_id", type=int)
@click.option("--name", help="New name")
@click.option("--fields", "field_ids", help="Comma-separated field IDs")
@click.option("--active/--inactive", default=None, help="Set active status")
@click.option("--default", is_flag=True, default=None, help="Set as default form")
@click.option("--end-user-visible/--end-user-hidden", default=None, help="Visible to end users")
def forms_update(form_id: int, name: str, field_ids: str, active: bool, default: bool, end_user_visible: bool):
    """Update a ticket form."""
    creds = get_credentials()
    client = SupportClient(creds)

    ids = None
    if field_ids:
        ids = [int(fid.strip()) for fid in field_ids.split(",")]

    form = client.update_ticket_form(
        form_id,
        name=name,
        ticket_field_ids=ids,
        active=active,
        default=default,
        end_user_visible=end_user_visible,
    )
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="ticket_form",
        resource_id=str(form_id),
        details={"name": name} if name else None,
    )
    output(form)


@forms.command("delete")
@click.argument("form_id", type=int)
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def forms_delete(form_id: int, force: bool):
    """Delete a ticket form."""
    creds = get_credentials()
    client = SupportClient(creds)

    if not force:
        try:
            form = client.get_ticket_form(form_id)
            name = form.get("name", "Unknown")
        except Exception:
            name = "Unknown"

        click.echo(f"About to delete ticket form: {name} (ID: {form_id})")
        if not click.confirm("Are you sure?"):
            output({"status": "cancelled"})
            return

    try:
        client.delete_ticket_form(form_id)
        log_operation(
            service="zendesk",
            operation="delete",
            resource_type="ticket_form",
            resource_id=str(form_id),
        )
        output({"status": "deleted", "form_id": form_id})
    except Exception as e:
        error_exit(f"Failed to delete form: {e}")


# ----------------------------------------------------------------------------
# Organizations command group
# ----------------------------------------------------------------------------

@cli.group()
def orgs():
    """Manage organizations."""
    pass


@orgs.command("list")
@click.option("--page", default=1, help="Page number")
@click.option("--limit", default=100, help="Results per page")
def orgs_list(page: int, limit: int):
    """List all organizations."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_organizations(page=page, per_page=limit)
    output(result)


@orgs.command("get")
@click.argument("org_id", type=int)
def orgs_get(org_id: int):
    """Get an organization by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    org = client.get_organization(org_id)
    output(org)


@orgs.command("search")
@click.option("--name", help="Search by organization name")
@click.option("--external-id", help="Search by external ID")
def orgs_search(name: str, external_id: str):
    """Search for organizations."""
    if not name and not external_id:
        error_exit("Must specify --name or --external-id")

    creds = get_credentials()
    client = SupportClient(creds)
    result = client.search_organizations(external_id=external_id, name=name)
    output({"organizations": result, "count": len(result)})


@orgs.command("create")
@click.argument("name")
@click.option("--external-id", help="External ID for CRM integration")
@click.option("--domains", help="Comma-separated domain names")
@click.option("--details", help="Organization details")
@click.option("--notes", help="Notes about the organization")
@click.option("--tags", help="Comma-separated tags")
def orgs_create(name: str, external_id: str, domains: str, details: str, notes: str, tags: str):
    """Create a new organization."""
    creds = get_credentials()
    client = SupportClient(creds)

    domain_list = None
    if domains:
        domain_list = [d.strip() for d in domains.split(",")]

    tag_list = None
    if tags:
        tag_list = [t.strip() for t in tags.split(",")]

    org = client.create_organization(
        name=name,
        external_id=external_id,
        domain_names=domain_list,
        details=details,
        notes=notes,
        tags=tag_list,
    )
    log_operation(
        service="zendesk",
        operation="create",
        resource_type="organization",
        resource_id=str(org.get("id")),
        details={"name": name},
    )
    output(org)


@orgs.command("update")
@click.argument("org_id", type=int)
@click.option("--name", help="New name")
@click.option("--external-id", help="External ID")
@click.option("--domains", help="Comma-separated domain names")
@click.option("--details", help="Organization details")
@click.option("--notes", help="Notes")
@click.option("--tags", help="Comma-separated tags")
def orgs_update(org_id: int, name: str, external_id: str, domains: str, details: str, notes: str, tags: str):
    """Update an organization."""
    creds = get_credentials()
    client = SupportClient(creds)

    domain_list = None
    if domains is not None:
        domain_list = [d.strip() for d in domains.split(",")] if domains else []

    tag_list = None
    if tags is not None:
        tag_list = [t.strip() for t in tags.split(",")] if tags else []

    org = client.update_organization(
        org_id,
        name=name,
        external_id=external_id,
        domain_names=domain_list,
        details=details,
        notes=notes,
        tags=tag_list,
    )
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="organization",
        resource_id=str(org_id),
        details={"name": name} if name else None,
    )
    output(org)


@orgs.command("delete")
@click.argument("org_id", type=int)
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def orgs_delete(org_id: int, force: bool):
    """Delete an organization."""
    creds = get_credentials()
    client = SupportClient(creds)

    if not force:
        try:
            org = client.get_organization(org_id)
            name = org.get("name", "Unknown")
        except Exception:
            name = "Unknown"

        click.echo(f"About to delete organization: {name} (ID: {org_id})")
        if not click.confirm("Are you sure?"):
            output({"status": "cancelled"})
            return

    try:
        client.delete_organization(org_id)
        log_operation(
            service="zendesk",
            operation="delete",
            resource_type="organization",
            resource_id=str(org_id),
        )
        output({"status": "deleted", "org_id": org_id})
    except Exception as e:
        error_exit(f"Failed to delete organization: {e}")


@orgs.command("users")
@click.argument("org_id", type=int)
def orgs_users(org_id: int):
    """List users in an organization."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_organization_users(org_id)
    output({"org_id": org_id, "users": result, "count": len(result)})


@orgs.command("tickets")
@click.argument("org_id", type=int)
@click.option("--page", default=1, help="Page number")
@click.option("--limit", default=100, help="Results per page")
def orgs_tickets(org_id: int, page: int, limit: int):
    """List tickets for an organization."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_organization_tickets(org_id, page=page, per_page=limit)
    output(result)


# ----------------------------------------------------------------------------
# SLA Policies command group
# ----------------------------------------------------------------------------

@admin.group()
def sla():
    """Manage SLA policies."""
    pass


@sla.command("list")
def sla_list():
    """List all SLA policies."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_sla_policies()
    output({"sla_policies": result, "count": len(result)})


@sla.command("get")
@click.argument("policy_id", type=int)
def sla_get(policy_id: int):
    """Get an SLA policy by ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    policy = client.get_sla_policy(policy_id)
    output(policy)


@sla.command("delete")
@click.argument("policy_id", type=int)
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def sla_delete(policy_id: int, force: bool):
    """Delete an SLA policy."""
    creds = get_credentials()
    client = SupportClient(creds)

    if not force:
        try:
            policy = client.get_sla_policy(policy_id)
            title = policy.get("title", "Unknown")
        except Exception:
            title = "Unknown"

        click.echo(f"About to delete SLA policy: {title} (ID: {policy_id})")
        if not click.confirm("Are you sure?"):
            output({"status": "cancelled"})
            return

    try:
        client.delete_sla_policy(policy_id)
        log_operation(
            service="zendesk",
            operation="delete",
            resource_type="sla_policy",
            resource_id=str(policy_id),
        )
        output({"status": "deleted", "policy_id": policy_id})
    except Exception as e:
        error_exit(f"Failed to delete SLA policy: {e}")


@sla.command("reorder")
@click.argument("policy_ids")
def sla_reorder(policy_ids: str):
    """Reorder SLA policies.

    POLICY_IDS is a comma-separated list of policy IDs in desired order.
    """
    creds = get_credentials()
    client = SupportClient(creds)
    ids = [int(pid.strip()) for pid in policy_ids.split(",")]
    result = client.reorder_sla_policies(ids)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="sla_policy",
        details={"action": "reorder", "order": ids},
    )
    output({"sla_policies": result})


# ----------------------------------------------------------------------------
# Ticket Metrics command group
# ----------------------------------------------------------------------------

@cli.group()
def metrics():
    """View ticket metrics."""
    pass


@metrics.command("get")
@click.argument("ticket_id", type=int)
def metrics_get(ticket_id: int):
    """Get metrics for a specific ticket."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.get_ticket_metrics(ticket_id)
    output(result)


@metrics.command("list")
@click.option("--page", default=1, help="Page number")
@click.option("--limit", default=100, help="Results per page")
def metrics_list(page: int, limit: int):
    """List ticket metrics for all tickets."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.list_ticket_metrics(page=page, per_page=limit)
    output(result)


@metrics.command("by-id")
@click.argument("metric_id", type=int)
def metrics_by_id(metric_id: int):
    """Get a specific ticket metric by metric ID."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.get_ticket_metric(metric_id)
    output(result)


# ----------------------------------------------------------------------------
# Attachments command group
# ----------------------------------------------------------------------------

@cli.group()
def attachments():
    """Manage ticket attachments."""
    pass


@attachments.command("upload")
@click.argument("file_path")
@click.option("--filename", help="Override filename")
def attachments_upload(file_path: str, filename: str):
    """Upload a file as an attachment."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.upload_attachment(file_path, filename)
    output(result)


@attachments.command("get")
@click.argument("attachment_id", type=int)
def attachments_get(attachment_id: int):
    """Get attachment metadata."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.get_attachment(attachment_id)
    output(result)


@attachments.command("download")
@click.argument("attachment_id", type=int)
@click.argument("output_path")
def attachments_download(attachment_id: int, output_path: str):
    """Download an attachment to a file."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.download_attachment(attachment_id, output_path)
    output(result)


@attachments.command("delete")
@click.argument("attachment_id", type=int)
@click.option("--force", "-f", is_flag=True, help="Skip confirmation")
def attachments_delete(attachment_id: int, force: bool):
    """Delete an attachment."""
    creds = get_credentials()
    client = SupportClient(creds)

    if not force:
        click.echo(f"About to delete attachment ID: {attachment_id}")
        if not click.confirm("Are you sure?"):
            output({"status": "cancelled"})
            return

    try:
        client.delete_attachment(attachment_id)
        log_operation(
            service="zendesk",
            operation="delete",
            resource_type="attachment",
            resource_id=str(attachment_id),
        )
        output({"status": "deleted", "attachment_id": attachment_id})
    except Exception as e:
        error_exit(f"Failed to delete attachment: {e}")


@attachments.command("add-to-ticket")
@click.argument("ticket_id", type=int)
@click.argument("file_path")
@click.option("--comment", "-c", default="Attachment added", help="Comment text")
@click.option("--internal", is_flag=True, help="Make comment internal")
def attachments_add_to_ticket(ticket_id: int, file_path: str, comment: str, internal: bool):
    """Upload a file and attach it to a ticket."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.add_attachment_to_ticket(ticket_id, file_path, comment, public=not internal)
    log_operation(
        service="zendesk",
        operation="update",
        resource_type="ticket",
        resource_id=str(ticket_id),
        details={"action": "add_attachment"},
    )
    output(result)


# ----------------------------------------------------------------------------
# Bulk Operations command group
# ----------------------------------------------------------------------------

@cli.group()
def bulk():
    """Bulk ticket operations."""
    pass


@bulk.command("update")
@click.argument("ticket_ids")
@click.option("--status", type=click.Choice(["new", "open", "pending", "hold", "solved", "closed"]))
@click.option("--priority", type=click.Choice(["low", "normal", "high", "urgent"]))
@click.option("--type", "ticket_type", type=click.Choice(["problem", "incident", "question", "task"]))
@click.option("--assignee-id", type=int, help="Assignee user ID")
@click.option("--group-id", type=int, help="Group ID")
@click.option("--tags", help="Comma-separated tags (replaces existing)")
@click.option("--add-tags", help="Comma-separated tags to add")
@click.option("--remove-tags", help="Comma-separated tags to remove")
@click.option("--comment", "-c", help="Add comment to all tickets")
@click.option("--internal", is_flag=True, help="Make comment internal")
@dry_run_option
@confirm_option
@force_option
@max_batch_option
def bulk_update(
    ticket_ids: str,
    status: str,
    priority: str,
    ticket_type: str,
    assignee_id: int,
    group_id: int,
    tags: str,
    add_tags: str,
    remove_tags: str,
    comment: str,
    internal: bool,
    dry_run: bool,
    confirm: bool,
    force: bool,
    max_batch: int,
):
    """Bulk update multiple tickets.

    TICKET_IDS is a comma-separated list of ticket IDs.

    Use --dry-run to preview what would be updated.
    Use --confirm to proceed with bulk updates (>10 tickets).
    Use --max-batch N to allow larger batch sizes (default: 20).
    """
    ids = [int(tid.strip()) for tid in ticket_ids.split(",")]

    # Create item dicts for safety module
    items = [{"id": tid, "type": "ticket"} for tid in ids]

    # Run safety checks
    blocked = run_safety_checks(
        operation="update",
        resource_type="ticket",
        tool="ruffly-zendesk",
        affected_items=items,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
        max_batch=max_batch,
    )

    if blocked:
        output(blocked)
        sys.exit(2 if blocked.get("status") else 0)

    # Proceed with update
    creds = get_credentials()
    client = SupportClient(creds)

    tag_list = [t.strip() for t in tags.split(",")] if tags else None
    add_tag_list = [t.strip() for t in add_tags.split(",")] if add_tags else None
    remove_tag_list = [t.strip() for t in remove_tags.split(",")] if remove_tags else None

    result = client.bulk_update_tickets(
        ticket_ids=ids,
        status=status,
        priority=priority,
        ticket_type=ticket_type,
        assignee_id=assignee_id,
        group_id=group_id,
        tags=tag_list,
        additional_tags=add_tag_list,
        remove_tags=remove_tag_list,
        comment=comment,
        public=not internal,
    )
    # Log each ticket update
    for tid in ids:
        log_operation(
            service="zendesk",
            operation="update",
            resource_type="ticket",
            resource_id=str(tid),
            details={"action": "bulk_update"},
        )
    output(format_destructive_result("update", "ticket", items, result))


@bulk.command("delete")
@click.argument("ticket_ids")
@dry_run_option
@confirm_option
@force_option
@max_batch_option
def bulk_delete(
    ticket_ids: str, dry_run: bool, confirm: bool, force: bool, max_batch: int
):
    """Bulk delete multiple tickets.

    TICKET_IDS is a comma-separated list of ticket IDs.

    Use --dry-run to preview what would be deleted.
    Use --confirm to proceed with bulk deletions.
    Use --max-batch N to allow larger batch sizes (default: 20).
    """
    ids = [int(tid.strip()) for tid in ticket_ids.split(",")]

    # Create item dicts for safety module (with id for summaries)
    items = [{"id": tid, "type": "ticket"} for tid in ids]

    # Run safety checks
    blocked = run_safety_checks(
        operation="delete",
        resource_type="ticket",
        tool="ruffly-zendesk",
        affected_items=items,
        dry_run=dry_run,
        confirm=confirm,
        force=force,
        max_batch=max_batch,
    )

    if blocked:
        output(blocked)
        # Exit 2 for "blocked" vs 1 for "error"
        sys.exit(2 if blocked.get("status") else 0)

    # Proceed with deletion
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.bulk_delete_tickets(ids)

    # Log each ticket deletion
    for tid in ids:
        log_operation(
            service="zendesk",
            operation="delete",
            resource_type="ticket",
            resource_id=str(tid),
            details={"action": "bulk_delete"},
        )

    # Wrap result with safety metadata
    output(format_destructive_result(
        operation="delete",
        resource_type="ticket",
        affected_items=items,
        details={"job_result": result},
    ))


@bulk.command("job-status")
@click.argument("job_id")
def bulk_job_status(job_id: str):
    """Get the status of a bulk operation job."""
    creds = get_credentials()
    client = SupportClient(creds)
    result = client.get_job_status(job_id)
    output(result)


# ----------------------------------------------------------------------------
# Test command
# ----------------------------------------------------------------------------

@cli.command("test")
def test():
    """Test API connection."""
    creds = get_credentials()
    try:
        client = ZendeskClient(creds)
        cats = client.list_categories()
        support = SupportClient(creds)
        user = support.get_current_user()
        output({
            "status": "connected",
            "subdomain": client.subdomain,
            "user": user.get("name", user.get("email", "Unknown")),
            "categories_found": len(cats),
        })
    except Exception as e:
        error_exit(f"Connection test failed: {e}")


# ----------------------------------------------------------------------------
# Cache commands
# ----------------------------------------------------------------------------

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

    CACHE_TYPE can be: categories, sections, groups, or omit to clear all.
    """
    if cache_type:
        valid_types = ["categories", "sections", "groups"]
        if cache_type not in valid_types:
            error_exit(f"Unknown cache type: {cache_type}. Valid: {', '.join(valid_types)}")

        count = cache.invalidate_pattern(f"{cache_type}")
        output({
            "cleared": True,
            "type": cache_type,
            "entries_removed": count,
        })
    else:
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


# ----------------------------------------------------------------------------
# Audit commands
# ----------------------------------------------------------------------------

from ruffly_utils.audit import get_audit_log, clear_audit_log, get_audit_stats


@cli.group()
def audit():
    """View audit log of mutations."""
    pass


@audit.command("list")
@click.option("--days", "-d", default=7, help="Days to look back")
@click.option(
    "--operation",
    "-o",
    type=click.Choice(["create", "update", "delete"]),
    help="Filter by operation",
)
@click.option("--type", "-t", "resource_type", help="Filter by resource type")
@click.option("--limit", "-n", default=50, help="Maximum entries")
def audit_list(days: int, operation: Optional[str], resource_type: Optional[str], limit: int):
    """List recent audit log entries."""
    entries = get_audit_log(
        service="zendesk",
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
    removed = clear_audit_log(service="zendesk", days_to_keep=days)
    output({"removed_files": removed, "days_kept": days})


if __name__ == "__main__":
    cli()
