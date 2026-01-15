"""Tests for the Chrome DevTools Protocol CLI wrapper."""

import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch, AsyncMock

import pytest
from click.testing import CliRunner

from ruffly_utils.chrome.chrome_utils import (
    cli,
    output,
    get_session,
    save_session,
    clear_session,
    SESSION_FILE,
)


class TestSessionManagement:
    """Tests for session management."""

    def setup_method(self):
        self.runner = CliRunner()
        # Clear any existing session
        if SESSION_FILE.exists():
            SESSION_FILE.unlink()

    def teardown_method(self):
        # Clean up session file
        if SESSION_FILE.exists():
            SESSION_FILE.unlink()

    def test_save_and_get_session(self):
        """Should save and retrieve session."""
        session_data = {
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        }
        save_session(session_data)

        loaded = get_session()
        assert loaded["port"] == 9222
        assert loaded["ws_url"] == "ws://localhost:9222/devtools/page/ABC123"

    def test_clear_session(self):
        """Should clear session file."""
        save_session({"port": 9222})
        assert SESSION_FILE.exists()

        clear_session()
        assert not SESSION_FILE.exists()

    def test_get_session_when_none(self):
        """Should return None when no session."""
        clear_session()
        assert get_session() is None


class TestConnectionCommands:
    """Tests for connection commands."""

    def setup_method(self):
        self.runner = CliRunner()

    def teardown_method(self):
        if SESSION_FILE.exists():
            SESSION_FILE.unlink()

    def test_status_not_connected(self):
        """Should show not connected when no session."""
        clear_session()
        result = self.runner.invoke(cli, ["status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["connected"] is False

    @patch("ruffly_utils.chrome.chrome_utils.fetch_targets")
    def test_status_connected(self, mock_fetch):
        """Should show connected status."""
        save_session({
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        })
        mock_fetch.return_value = [{"id": "ABC123", "type": "page"}]

        result = self.runner.invoke(cli, ["status"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["connected"] is True
        assert data["port"] == 9222

    def test_disconnect(self):
        """Should clear session on disconnect."""
        save_session({"port": 9222})
        result = self.runner.invoke(cli, ["disconnect"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["disconnected"] is True
        assert not SESSION_FILE.exists()

    @patch("ruffly_utils.chrome.chrome_utils.fetch_targets")
    def test_connect_no_chrome(self, mock_fetch):
        """Should error when Chrome not running."""
        mock_fetch.return_value = []

        result = self.runner.invoke(cli, ["connect"])

        assert result.exit_code == 1

    @patch("ruffly_utils.chrome.chrome_utils.fetch_targets")
    def test_connect_success(self, mock_fetch):
        """Should connect to running Chrome."""
        mock_fetch.return_value = [
            {
                "id": "ABC123",
                "title": "Test Page",
                "url": "https://example.com",
                "type": "page",
                "webSocketDebuggerUrl": "ws://localhost:9222/devtools/page/ABC123",
            }
        ]

        result = self.runner.invoke(cli, ["connect"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["connected"] is True
        assert data["target"]["id"] == "ABC123"

    def test_connect_with_ws_url(self):
        """Should connect with direct WebSocket URL."""
        result = self.runner.invoke(
            cli, ["connect", "--ws-url", "ws://localhost:8765"]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["connected"] is True
        assert data["ws_url"] == "ws://localhost:8765"


class TestPagesCommands:
    """Tests for pages subcommands."""

    def setup_method(self):
        self.runner = CliRunner()
        save_session({
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        })

    def teardown_method(self):
        clear_session()

    @patch("ruffly_utils.chrome.chrome_utils.fetch_targets")
    def test_pages_list(self, mock_fetch):
        """Should list open pages."""
        mock_fetch.return_value = [
            {"id": "1", "title": "Page 1", "url": "https://example.com", "type": "page"},
            {"id": "2", "title": "Page 2", "url": "https://test.com", "type": "page"},
        ]

        result = self.runner.invoke(cli, ["pages", "list"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 2
        assert data[0]["title"] == "Page 1"

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_pages_new(self, mock_cdp):
        """Should open new page."""
        mock_cdp.return_value = {"targetId": "NEW123"}

        result = self.runner.invoke(cli, ["pages", "new", "https://example.com"])

        assert result.exit_code == 0
        mock_cdp.assert_called_with("Target.createTarget", {"url": "https://example.com"})

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_pages_navigate(self, mock_cdp):
        """Should navigate to URL."""
        mock_cdp.return_value = {"frameId": "FRAME1"}

        result = self.runner.invoke(cli, ["pages", "navigate", "https://example.com"])

        assert result.exit_code == 0
        mock_cdp.assert_called_with("Page.navigate", {"url": "https://example.com"})

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_pages_reload(self, mock_cdp):
        """Should reload page."""
        mock_cdp.return_value = {}

        result = self.runner.invoke(cli, ["pages", "reload"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["reloaded"] is True


class TestDOMCommands:
    """Tests for DOM subcommands."""

    def setup_method(self):
        self.runner = CliRunner()
        save_session({
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        })

    def teardown_method(self):
        clear_session()

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_dom_document(self, mock_cdp):
        """Should get document."""
        mock_cdp.return_value = {
            "root": {
                "nodeId": 1,
                "nodeName": "#document",
            }
        }

        result = self.runner.invoke(cli, ["dom", "document"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["root"]["nodeId"] == 1

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_dom_query(self, mock_cdp):
        """Should query element."""
        mock_cdp.side_effect = [
            {"root": {"nodeId": 1}},  # getDocument
            {"nodeId": 5},  # querySelector
            {"node": {"nodeName": "DIV"}},  # describeNode
        ]

        result = self.runner.invoke(cli, ["dom", "query", "div.test"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["found"] is True
        assert data["node"]["nodeName"] == "DIV"

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_dom_query_not_found(self, mock_cdp):
        """Should handle element not found."""
        mock_cdp.side_effect = [
            {"root": {"nodeId": 1}},
            {"nodeId": 0},  # Not found
        ]

        result = self.runner.invoke(cli, ["dom", "query", "div.missing"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["found"] is False

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_dom_html(self, mock_cdp):
        """Should get outer HTML."""
        mock_cdp.return_value = {"outerHTML": "<div>Test</div>"}

        result = self.runner.invoke(cli, ["dom", "html", "5"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["outerHTML"] == "<div>Test</div>"


class TestEvalCommand:
    """Tests for eval command."""

    def setup_method(self):
        self.runner = CliRunner()
        save_session({
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        })

    def teardown_method(self):
        clear_session()

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_eval_code(self, mock_cdp):
        """Should evaluate JavaScript."""
        mock_cdp.return_value = {
            "result": {"type": "number", "value": 42}
        }

        result = self.runner.invoke(cli, ["eval", "1 + 41"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["value"] == 42

    def test_eval_no_code(self):
        """Should error when no code provided."""
        result = self.runner.invoke(cli, ["eval"])

        assert result.exit_code == 1


class TestScreenshotCommand:
    """Tests for screenshot command."""

    def setup_method(self):
        self.runner = CliRunner()
        save_session({
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        })

    def teardown_method(self):
        clear_session()
        # Clean up any test screenshots
        for f in ["screenshot.png", "test.png"]:
            if os.path.exists(f):
                os.unlink(f)

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_screenshot(self, mock_cdp):
        """Should capture screenshot."""
        import base64
        # Minimal valid PNG (1x1 transparent pixel)
        png_data = base64.b64encode(
            b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01'
            b'\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89'
            b'\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01'
            b'\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
        ).decode()

        mock_cdp.return_value = {"data": png_data}

        result = self.runner.invoke(cli, ["screenshot", "--path", "test.png"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["saved"] == "test.png"
        assert os.path.exists("test.png")


class TestPerfCommands:
    """Tests for performance subcommands."""

    def setup_method(self):
        self.runner = CliRunner()
        save_session({
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        })

    def teardown_method(self):
        clear_session()

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_perf_metrics(self, mock_cdp):
        """Should get performance metrics."""
        mock_cdp.side_effect = [
            {},  # Performance.enable
            {
                "metrics": [
                    {"name": "JSHeapUsedSize", "value": 1000000},
                    {"name": "Documents", "value": 5},
                ]
            },
        ]

        result = self.runner.invoke(cli, ["perf", "metrics"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["JSHeapUsedSize"] == 1000000
        assert data["Documents"] == 5

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_perf_info(self, mock_cdp):
        """Should get browser info."""
        mock_cdp.return_value = {
            "product": "Chrome/120.0.0.0",
            "userAgent": "Mozilla/5.0...",
        }

        result = self.runner.invoke(cli, ["perf", "info"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "Chrome" in data["product"]


class TestStorageCommands:
    """Tests for storage subcommands."""

    def setup_method(self):
        self.runner = CliRunner()
        save_session({
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        })

    def teardown_method(self):
        clear_session()

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_storage_cookies(self, mock_cdp):
        """Should get cookies."""
        mock_cdp.return_value = {
            "cookies": [
                {"name": "session", "value": "abc", "domain": "example.com"},
            ]
        }

        result = self.runner.invoke(cli, ["storage", "cookies"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["name"] == "session"

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_storage_cookies_filter_domain(self, mock_cdp):
        """Should filter cookies by domain."""
        mock_cdp.return_value = {
            "cookies": [
                {"name": "a", "domain": "example.com"},
                {"name": "b", "domain": "other.com"},
            ]
        }

        result = self.runner.invoke(cli, ["storage", "cookies", "--domain", "example"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert len(data) == 1
        assert data[0]["name"] == "a"

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_storage_set_cookie(self, mock_cdp):
        """Should set cookie."""
        mock_cdp.return_value = {"success": True}

        result = self.runner.invoke(
            cli, ["storage", "set-cookie", "-n", "test", "-v", "value", "-d", "example.com"]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["success"] is True

    def test_storage_clear_dry_run(self):
        """Should preview storage clear."""
        result = self.runner.invoke(
            cli, ["storage", "clear", "--origin", "https://example.com"]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_storage_clear_confirm(self, mock_cdp):
        """Should clear storage with confirm."""
        mock_cdp.return_value = {}

        result = self.runner.invoke(
            cli, ["storage", "clear", "--origin", "https://example.com", "--confirm"]
        )

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["cleared"] is True


class TestCSSCommands:
    """Tests for CSS subcommands."""

    def setup_method(self):
        self.runner = CliRunner()
        save_session({
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        })

    def teardown_method(self):
        clear_session()

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_css_computed(self, mock_cdp):
        """Should get computed styles."""
        mock_cdp.side_effect = [
            {},  # CSS.enable
            {
                "computedStyle": [
                    {"name": "color", "value": "rgb(0, 0, 0)"},
                    {"name": "font-size", "value": "16px"},
                ]
            },
        ]

        result = self.runner.invoke(cli, ["css", "computed", "5"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["color"] == "rgb(0, 0, 0)"
        assert data["font-size"] == "16px"


class TestInputCommands:
    """Tests for input subcommands."""

    def setup_method(self):
        self.runner = CliRunner()
        save_session({
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        })

    def teardown_method(self):
        clear_session()

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_input_click(self, mock_cdp):
        """Should simulate click."""
        mock_cdp.return_value = {}

        result = self.runner.invoke(cli, ["input", "click", "100", "200"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["clicked"] is True
        assert data["x"] == 100
        assert data["y"] == 200

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_input_type(self, mock_cdp):
        """Should type text."""
        mock_cdp.return_value = {}

        result = self.runner.invoke(cli, ["input", "type", "hello"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["typed"] == "hello"

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_input_key(self, mock_cdp):
        """Should press key."""
        mock_cdp.return_value = {}

        result = self.runner.invoke(cli, ["input", "key", "Enter"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["pressed"] == "Enter"


class TestNetworkCommands:
    """Tests for network subcommands."""

    def setup_method(self):
        self.runner = CliRunner()
        save_session({
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        })

    def teardown_method(self):
        clear_session()

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_network_requests(self, mock_cdp):
        """Should enable network tracking."""
        mock_cdp.return_value = {}

        result = self.runner.invoke(cli, ["network", "requests"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "Network tracking enabled" in data["message"]

    def test_network_clear_dry_run(self):
        """Should preview network clear."""
        result = self.runner.invoke(cli, ["network", "clear"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True


class TestConsoleCommands:
    """Tests for console subcommands."""

    def setup_method(self):
        self.runner = CliRunner()
        save_session({
            "port": 9222,
            "ws_url": "ws://localhost:9222/devtools/page/ABC123",
        })

    def teardown_method(self):
        clear_session()

    @patch("ruffly_utils.chrome.chrome_utils.run_cdp")
    def test_console_logs(self, mock_cdp):
        """Should enable console."""
        mock_cdp.return_value = {}

        result = self.runner.invoke(cli, ["console", "logs"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert "Console enabled" in data["message"]

    def test_console_clear_dry_run(self):
        """Should preview console clear."""
        result = self.runner.invoke(cli, ["console", "clear"])

        assert result.exit_code == 0
        data = json.loads(result.output)
        assert data["dry_run"] is True
