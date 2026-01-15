#!/usr/bin/env python3
"""Chrome DevTools Protocol CLI wrapper.

Provides a simplified interface to Chrome via CDP WebSocket connection.
Also supports React Native Hermes debugger.
"""

import asyncio
import base64
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

import click

from ruffly_utils.update_check import add_update_check_to_cli

# Session file for connection state
SESSION_DIR = Path.home() / ".ruffly"
SESSION_FILE = SESSION_DIR / "chrome_session.json"

# Default CDP port
DEFAULT_PORT = 9222

# Global websocket connection (lazy-loaded)
_ws_connection = None


class CDPError(Exception):
    """Exception raised for CDP errors."""

    def __init__(self, message: str, code: Optional[int] = None):
        self.message = message
        self.code = code
        super().__init__(self.message)


def output(data) -> None:
    """Print data as JSON."""
    print(json.dumps(data, indent=2, default=str))


def error_exit(message: str, code: int = 1) -> None:
    """Print error as JSON and exit."""
    print(json.dumps({"error": message}), file=sys.stderr)
    sys.exit(code)


def get_session() -> Optional[dict]:
    """Load session data from file."""
    try:
        if SESSION_FILE.exists():
            with open(SESSION_FILE) as f:
                return json.load(f)
    except (json.JSONDecodeError, IOError):
        pass
    return None


def save_session(data: dict) -> None:
    """Save session data to file."""
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    with open(SESSION_FILE, "w") as f:
        json.dump(data, f, indent=2)


def clear_session() -> None:
    """Remove session file."""
    if SESSION_FILE.exists():
        SESSION_FILE.unlink()


def get_cdp_url(port: int = DEFAULT_PORT) -> str:
    """Get the WebSocket URL for CDP connection."""
    session = get_session()
    if session and session.get("ws_url"):
        return session["ws_url"]
    return f"ws://localhost:{port}"


async def cdp_request(
    method: str,
    params: Optional[dict] = None,
    port: int = DEFAULT_PORT,
    target_id: Optional[str] = None,
) -> dict:
    """Make a CDP request via WebSocket."""
    try:
        import websockets
    except ImportError:
        error_exit(
            "websockets not installed. Install with:\n"
            "  pip install websockets"
        )

    session = get_session()
    if not session:
        error_exit(
            "Not connected to Chrome. Connect first:\n"
            "  ruffly-chrome connect"
        )

    ws_url = session.get("ws_url")
    if not ws_url:
        error_exit("No WebSocket URL in session. Reconnect with: ruffly-chrome connect")

    # If targeting a specific page, use its devtools URL
    if target_id and session.get("targets"):
        for target in session["targets"]:
            if target.get("id") == target_id:
                ws_url = target.get("webSocketDebuggerUrl", ws_url)
                break

    try:
        async with websockets.connect(ws_url, close_timeout=5) as ws:
            msg_id = 1
            request = {"id": msg_id, "method": method}
            if params:
                request["params"] = params

            await ws.send(json.dumps(request))

            # Wait for response with matching ID
            while True:
                response = await asyncio.wait_for(ws.recv(), timeout=30)
                data = json.loads(response)
                if data.get("id") == msg_id:
                    if "error" in data:
                        raise CDPError(
                            data["error"].get("message", "CDP error"),
                            data["error"].get("code"),
                        )
                    return data.get("result", {})
    except asyncio.TimeoutError:
        error_exit("CDP request timed out")
    except ConnectionRefusedError:
        error_exit(
            f"Cannot connect to Chrome on port {port}.\n"
            "Start Chrome with remote debugging:\n"
            "  ruffly-chrome start"
        )
    except Exception as e:
        if "websockets" in str(type(e).__module__):
            error_exit(f"WebSocket error: {str(e)}")
        raise


def run_cdp(method: str, params: Optional[dict] = None, target_id: Optional[str] = None) -> dict:
    """Synchronous wrapper for CDP request."""
    try:
        return asyncio.get_event_loop().run_until_complete(
            cdp_request(method, params, target_id=target_id)
        )
    except Exception as e:
        if isinstance(e, CDPError):
            error_exit(f"CDP error: {e.message}")
        elif isinstance(e, SystemExit):
            raise
        else:
            error_exit(f"Error: {str(e)}")
    return {}


async def capture_console_logs(
    level: Optional[str] = None,
    duration: int = 5,
    limit: int = 100,
) -> list:
    """Capture console logs for a specified duration."""
    try:
        import websockets
    except ImportError:
        error_exit("websockets not installed. Install with: pip install websockets")

    session = get_session()
    if not session:
        error_exit("Not connected. Use: ruffly-chrome connect")

    ws_url = session.get("ws_url")
    if not ws_url:
        error_exit("No WebSocket URL in session. Reconnect with: ruffly-chrome connect")

    logs = []
    msg_id = 1

    try:
        async with websockets.connect(ws_url, close_timeout=5) as ws:
            # Enable Runtime domain for console API messages
            await ws.send(json.dumps({"id": msg_id, "method": "Runtime.enable"}))
            msg_id += 1

            # Enable Log domain for browser logs
            await ws.send(json.dumps({"id": msg_id, "method": "Log.enable"}))
            msg_id += 1

            # Capture logs for the specified duration
            end_time = asyncio.get_event_loop().time() + duration

            while asyncio.get_event_loop().time() < end_time and len(logs) < limit:
                try:
                    response = await asyncio.wait_for(ws.recv(), timeout=0.5)
                    data = json.loads(response)

                    # Handle console API calls (console.log, console.error, etc.)
                    if data.get("method") == "Runtime.consoleAPICalled":
                        params = data.get("params", {})
                        log_type = params.get("type", "log")

                        # Filter by level if specified
                        if level and log_type != level:
                            continue

                        # Extract message text from args
                        args = params.get("args", [])
                        message_parts = []
                        for arg in args:
                            if arg.get("type") == "string":
                                message_parts.append(arg.get("value", ""))
                            elif arg.get("type") == "object":
                                message_parts.append(
                                    arg.get("description", str(arg.get("value", "")))
                                )
                            else:
                                message_parts.append(str(arg.get("value", "")))

                        logs.append({
                            "type": log_type,
                            "message": " ".join(message_parts),
                            "timestamp": params.get("timestamp"),
                            "stackTrace": params.get("stackTrace"),
                        })

                    # Handle Log.entryAdded (browser-level logs)
                    elif data.get("method") == "Log.entryAdded":
                        entry = data.get("params", {}).get("entry", {})
                        log_level = entry.get("level", "log")

                        if level and log_level != level:
                            continue

                        logs.append({
                            "type": log_level,
                            "message": entry.get("text", ""),
                            "timestamp": entry.get("timestamp"),
                            "source": entry.get("source"),
                            "url": entry.get("url"),
                        })

                except asyncio.TimeoutError:
                    continue

            return logs
    except Exception as e:
        error_exit(f"Error capturing logs: {str(e)}")
    return []


async def capture_screencast_frames(
    duration: int,
    output_dir: Path,
    format: str = "png",
    quality: int = 80,
    max_width: int = 1920,
    max_height: int = 1080,
) -> list:
    """Capture screencast frames for video recording."""
    try:
        import websockets
    except ImportError:
        error_exit("websockets not installed. Install with: pip install websockets")

    session = get_session()
    if not session:
        error_exit("Not connected. Use: ruffly-chrome connect")

    ws_url = session.get("ws_url")
    if not ws_url:
        error_exit("No WebSocket URL in session. Reconnect with: ruffly-chrome connect")

    frames = []
    msg_id = 1

    try:
        async with websockets.connect(ws_url, close_timeout=5) as ws:
            # Start screencast
            await ws.send(json.dumps({
                "id": msg_id,
                "method": "Page.startScreencast",
                "params": {
                    "format": "jpeg" if format == "jpeg" else "png",
                    "quality": quality,
                    "maxWidth": max_width,
                    "maxHeight": max_height,
                },
            }))
            msg_id += 1

            end_time = asyncio.get_event_loop().time() + duration
            frame_count = 0

            while asyncio.get_event_loop().time() < end_time:
                try:
                    response = await asyncio.wait_for(ws.recv(), timeout=0.5)
                    data = json.loads(response)

                    if data.get("method") == "Page.screencastFrame":
                        params = data.get("params", {})
                        session_id = params.get("sessionId")

                        # Acknowledge the frame
                        await ws.send(json.dumps({
                            "id": msg_id,
                            "method": "Page.screencastFrameAck",
                            "params": {"sessionId": session_id},
                        }))
                        msg_id += 1

                        # Save frame to disk
                        frame_data = params.get("data", "")
                        if frame_data:
                            frame_path = output_dir / f"frame_{frame_count:05d}.{format}"
                            with open(frame_path, "wb") as f:
                                f.write(base64.b64decode(frame_data))
                            frames.append({
                                "frame": frame_count,
                                "path": str(frame_path),
                                "timestamp": params.get("metadata", {}).get("timestamp"),
                            })
                            frame_count += 1

                except asyncio.TimeoutError:
                    continue

            # Stop screencast
            await ws.send(json.dumps({
                "id": msg_id,
                "method": "Page.stopScreencast",
            }))

            return frames
    except Exception as e:
        error_exit(f"Error capturing frames: {str(e)}")
    return []


def fetch_targets(port: int = DEFAULT_PORT) -> list:
    """Fetch available debugging targets from Chrome."""
    import urllib.request
    import urllib.error

    try:
        url = f"http://localhost:{port}/json"
        with urllib.request.urlopen(url, timeout=5) as response:
            return json.loads(response.read().decode())
    except urllib.error.URLError:
        return []
    except Exception:
        return []


# --- CLI ---

@click.group()
def cli():
    """Chrome DevTools Protocol CLI for browser debugging."""
    pass


# Add update check after commands complete
add_update_check_to_cli(cli)


# --- Connection commands ---

@cli.command()
@click.option("--port", "-p", default=DEFAULT_PORT, help="CDP port")
@click.option("--headless", is_flag=True, help="Start in headless mode")
@click.option("--url", "-u", help="Initial URL to open")
def start(port: int, headless: bool, url: Optional[str]):
    """Start Chrome with remote debugging enabled."""
    # Find Chrome executable
    chrome_paths = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
    ]

    chrome_path = None
    for path in chrome_paths:
        if os.path.exists(path):
            chrome_path = path
            break

    if not chrome_path:
        error_exit(
            "Chrome not found. Install Chrome or set CHROME_PATH environment variable."
        )

    args = [
        chrome_path,
        f"--remote-debugging-port={port}",
        "--no-first-run",
        "--no-default-browser-check",
    ]

    if headless:
        args.append("--headless=new")

    if url:
        args.append(url)

    try:
        # Start Chrome in background
        process = subprocess.Popen(
            args,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # Wait a moment for Chrome to start
        import time
        time.sleep(2)

        # Try to fetch targets
        targets = fetch_targets(port)
        if targets:
            # Find a good target (page, not extension/devtools)
            page_targets = [t for t in targets if t.get("type") == "page"]
            ws_url = None
            if page_targets:
                ws_url = page_targets[0].get("webSocketDebuggerUrl")
            elif targets:
                ws_url = targets[0].get("webSocketDebuggerUrl")

            save_session({
                "port": port,
                "ws_url": ws_url,
                "pid": process.pid,
                "targets": targets,
            })

            output({
                "started": True,
                "port": port,
                "pid": process.pid,
                "targets": len(targets),
                "ws_url": ws_url,
            })
        else:
            output({
                "started": True,
                "port": port,
                "pid": process.pid,
                "message": "Chrome started but no targets found yet",
            })
    except Exception as e:
        error_exit(f"Failed to start Chrome: {str(e)}")


@cli.command()
@click.option("--port", "-p", default=DEFAULT_PORT, help="CDP port")
@click.option("--ws-url", help="Direct WebSocket URL (for Hermes/custom)")
def connect(port: int, ws_url: Optional[str]):
    """Connect to a running Chrome instance."""
    if ws_url:
        # Direct WebSocket URL provided (e.g., for React Native Hermes)
        save_session({
            "port": port,
            "ws_url": ws_url,
            "targets": [],
        })
        output({
            "connected": True,
            "ws_url": ws_url,
        })
        return

    targets = fetch_targets(port)
    if not targets:
        error_exit(
            f"No Chrome instance found on port {port}.\n"
            "Start Chrome with remote debugging:\n"
            f"  Google Chrome --remote-debugging-port={port}"
        )

    # Find a page target
    page_targets = [t for t in targets if t.get("type") == "page"]
    if page_targets:
        target = page_targets[0]
    else:
        target = targets[0]

    ws_url = target.get("webSocketDebuggerUrl")
    if not ws_url:
        error_exit("No WebSocket URL available for target")

    save_session({
        "port": port,
        "ws_url": ws_url,
        "targets": targets,
    })

    output({
        "connected": True,
        "port": port,
        "target": {
            "id": target.get("id"),
            "title": target.get("title"),
            "url": target.get("url"),
            "type": target.get("type"),
        },
        "ws_url": ws_url,
    })


@cli.command()
def status():
    """Show current connection status."""
    session = get_session()
    if not session:
        output({
            "connected": False,
            "message": "Not connected. Use: ruffly-chrome connect",
        })
        return

    # Try to verify connection by fetching targets
    port = session.get("port", DEFAULT_PORT)
    targets = fetch_targets(port)

    output({
        "connected": bool(targets),
        "port": port,
        "ws_url": session.get("ws_url"),
        "targets": len(targets),
        "session_file": str(SESSION_FILE),
    })


@cli.command()
def disconnect():
    """Disconnect from Chrome (clears session)."""
    clear_session()
    output({"disconnected": True})


# --- Pages commands ---

@cli.group()
def pages():
    """Manage browser pages/tabs."""
    pass


@pages.command("list")
def pages_list():
    """List all open pages."""
    session = get_session()
    if not session:
        error_exit("Not connected. Use: ruffly-chrome connect")

    port = session.get("port", DEFAULT_PORT)
    targets = fetch_targets(port)

    pages = [
        {
            "id": t.get("id"),
            "title": t.get("title"),
            "url": t.get("url"),
            "type": t.get("type"),
        }
        for t in targets
        if t.get("type") in ("page", "webview")
    ]
    output(pages)


@pages.command("new")
@click.argument("url")
def pages_new(url: str):
    """Open a new page."""
    result = run_cdp("Target.createTarget", {"url": url})
    output(result)


@pages.command("navigate")
@click.argument("url")
def pages_navigate(url: str):
    """Navigate current page to URL."""
    result = run_cdp("Page.navigate", {"url": url})
    output(result)


@pages.command("close")
@click.argument("target_id")
def pages_close(target_id: str):
    """Close a page by target ID."""
    result = run_cdp("Target.closeTarget", {"targetId": target_id})
    output(result)


@pages.command("reload")
@click.option("--ignore-cache", is_flag=True, help="Ignore cache")
def pages_reload(ignore_cache: bool):
    """Reload the current page."""
    result = run_cdp("Page.reload", {"ignoreCache": ignore_cache})
    output({"reloaded": True})


# --- DOM commands ---

@cli.group()
def dom():
    """DOM inspection and manipulation."""
    pass


@dom.command("document")
@click.option("--depth", "-d", default=3, help="Depth of DOM tree")
def dom_document(depth: int):
    """Get the document root."""
    result = run_cdp("DOM.getDocument", {"depth": depth})
    output(result)


@dom.command("query")
@click.argument("selector")
def dom_query(selector: str):
    """Query a single element by CSS selector."""
    # First get the document
    doc = run_cdp("DOM.getDocument")
    root_id = doc.get("root", {}).get("nodeId")
    if not root_id:
        error_exit("Could not get document root")

    result = run_cdp("DOM.querySelector", {
        "nodeId": root_id,
        "selector": selector,
    })
    node_id = result.get("nodeId")
    if not node_id:
        output({"found": False, "selector": selector})
        return

    # Get node details
    node = run_cdp("DOM.describeNode", {"nodeId": node_id})
    output({"found": True, "node": node.get("node")})


@dom.command("query-all")
@click.argument("selector")
def dom_query_all(selector: str):
    """Query all elements matching CSS selector."""
    doc = run_cdp("DOM.getDocument")
    root_id = doc.get("root", {}).get("nodeId")
    if not root_id:
        error_exit("Could not get document root")

    result = run_cdp("DOM.querySelectorAll", {
        "nodeId": root_id,
        "selector": selector,
    })
    node_ids = result.get("nodeIds", [])
    output({"count": len(node_ids), "nodeIds": node_ids})


@dom.command("html")
@click.argument("node_id", type=int)
def dom_html(node_id: int):
    """Get outer HTML of a node."""
    result = run_cdp("DOM.getOuterHTML", {"nodeId": node_id})
    output(result)


@dom.command("attributes")
@click.argument("node_id", type=int)
def dom_attributes(node_id: int):
    """Get attributes of a node."""
    result = run_cdp("DOM.getAttributes", {"nodeId": node_id})
    attrs = result.get("attributes", [])
    # Convert flat list to dict
    attr_dict = {}
    for i in range(0, len(attrs), 2):
        attr_dict[attrs[i]] = attrs[i + 1] if i + 1 < len(attrs) else ""
    output(attr_dict)


@dom.command("search")
@click.argument("text")
def dom_search(text: str):
    """Search DOM for text."""
    result = run_cdp("DOM.performSearch", {"query": text})
    search_id = result.get("searchId")
    count = result.get("resultCount", 0)

    if count > 0 and search_id:
        # Get first few results
        results = run_cdp("DOM.getSearchResults", {
            "searchId": search_id,
            "fromIndex": 0,
            "toIndex": min(count, 10),
        })
        output({
            "count": count,
            "nodeIds": results.get("nodeIds", []),
        })
    else:
        output({"count": 0, "nodeIds": []})


# --- Eval command ---

@cli.command("eval")
@click.argument("code", required=False)
@click.option("--file", "-f", "code_file", help="Read code from file")
def eval_code(code: Optional[str], code_file: Optional[str]):
    """Execute JavaScript in the page context."""
    if not code and not code_file:
        error_exit("Provide code argument or --file")

    if code_file:
        try:
            with open(code_file) as f:
                code = f.read()
        except FileNotFoundError:
            error_exit(f"File not found: {code_file}")

    result = run_cdp("Runtime.evaluate", {
        "expression": code,
        "returnByValue": True,
        "awaitPromise": True,
    })

    if result.get("exceptionDetails"):
        error_exit(f"JavaScript error: {result['exceptionDetails'].get('text')}")

    output(result.get("result", {}))


# --- Console commands ---

@cli.group()
def console():
    """Console log management."""
    pass


@console.command("logs")
@click.option("--level", type=click.Choice(["log", "warning", "error", "info", "debug"]))
@click.option("--duration", "-d", default=5, help="Seconds to capture logs")
@click.option("--limit", "-l", default=100, help="Maximum number of logs")
def console_logs(level: Optional[str], duration: int, limit: int):
    """Capture console logs for a duration."""
    try:
        logs = asyncio.get_event_loop().run_until_complete(
            capture_console_logs(level, duration, limit)
        )
        output({"logs": logs, "count": len(logs)})
    except Exception as e:
        if isinstance(e, SystemExit):
            raise
        error_exit(f"Error capturing logs: {str(e)}")


@console.command("errors")
def console_errors():
    """Get JavaScript errors."""
    run_cdp("Console.enable")
    output({"message": "Console enabled for errors."})


@console.command("clear")
@click.option("--confirm", is_flag=True, help="Confirm clear")
def console_clear(confirm: bool):
    """Clear console."""
    if not confirm:
        output({
            "dry_run": True,
            "message": "Would clear console. Use --confirm to execute.",
        })
        return
    run_cdp("Console.clearMessages")
    output({"cleared": True})


# --- Network commands ---

@cli.group()
def network():
    """Network request inspection."""
    pass


@network.command("requests")
@click.option("--domain", "-d", help="Filter by domain")
@click.option("--status", "-s", type=int, help="Filter by status code")
def network_requests(domain: Optional[str], status: Optional[int]):
    """List network requests (enables network tracking)."""
    run_cdp("Network.enable")
    output({
        "message": "Network tracking enabled. Requests will be captured.",
        "tip": "Use Chrome DevTools Network tab to see captured requests.",
    })


@network.command("response")
@click.argument("request_id")
def network_response(request_id: str):
    """Get response body for a request."""
    result = run_cdp("Network.getResponseBody", {"requestId": request_id})
    output(result)


@network.command("clear")
@click.option("--confirm", is_flag=True, help="Confirm clear")
def network_clear(confirm: bool):
    """Clear network cache."""
    if not confirm:
        output({
            "dry_run": True,
            "message": "Would clear network cache. Use --confirm to execute.",
        })
        return
    run_cdp("Network.clearBrowserCache")
    output({"cleared": True})


# --- Screenshot command ---

@cli.command()
@click.option("--selector", "-s", help="CSS selector to capture")
@click.option("--path", "-p", default="screenshot.png", help="Output path")
@click.option("--format", "-f", "fmt", default="png", type=click.Choice(["png", "jpeg", "webp"]))
@click.option("--quality", "-q", default=80, help="JPEG/WebP quality (1-100)")
def screenshot(selector: Optional[str], path: str, fmt: str, quality: int):
    """Take a screenshot of the page or element."""
    params = {"format": fmt}
    if fmt in ("jpeg", "webp"):
        params["quality"] = quality

    if selector:
        # Get element bounds first
        doc = run_cdp("DOM.getDocument")
        root_id = doc.get("root", {}).get("nodeId")
        node_result = run_cdp("DOM.querySelector", {
            "nodeId": root_id,
            "selector": selector,
        })
        node_id = node_result.get("nodeId")
        if not node_id:
            error_exit(f"Element not found: {selector}")

        box_result = run_cdp("DOM.getBoxModel", {"nodeId": node_id})
        content = box_result.get("model", {}).get("content", [])
        if len(content) >= 8:
            params["clip"] = {
                "x": content[0],
                "y": content[1],
                "width": content[2] - content[0],
                "height": content[5] - content[1],
                "scale": 1,
            }

    result = run_cdp("Page.captureScreenshot", params)
    data = result.get("data")
    if data:
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))
        output({"saved": path, "format": fmt})
    else:
        error_exit("Failed to capture screenshot")


# --- Performance commands ---

@cli.group()
def perf():
    """Performance metrics."""
    pass


@perf.command("metrics")
def perf_metrics():
    """Get performance metrics."""
    run_cdp("Performance.enable")
    result = run_cdp("Performance.getMetrics")
    metrics = {m["name"]: m["value"] for m in result.get("metrics", [])}
    output(metrics)


@perf.command("info")
def perf_info():
    """Get browser version and info."""
    result = run_cdp("Browser.getVersion")
    output(result)


# --- Storage commands ---

@cli.group()
def storage():
    """Browser storage management."""
    pass


@storage.command("cookies")
@click.option("--domain", "-d", help="Filter by domain")
def storage_cookies(domain: Optional[str]):
    """Get cookies."""
    result = run_cdp("Network.getCookies")
    cookies = result.get("cookies", [])
    if domain:
        cookies = [c for c in cookies if domain in c.get("domain", "")]
    output(cookies)


@storage.command("set-cookie")
@click.option("--name", "-n", required=True, help="Cookie name")
@click.option("--value", "-v", required=True, help="Cookie value")
@click.option("--domain", "-d", required=True, help="Cookie domain")
@click.option("--path", default="/", help="Cookie path")
def storage_set_cookie(name: str, value: str, domain: str, path: str):
    """Set a cookie."""
    result = run_cdp("Network.setCookie", {
        "name": name,
        "value": value,
        "domain": domain,
        "path": path,
    })
    output({"success": result.get("success", False)})


@storage.command("clear")
@click.option("--origin", "-o", required=True, help="Origin to clear")
@click.option("--confirm", is_flag=True, help="Confirm clear")
def storage_clear(origin: str, confirm: bool):
    """Clear storage for an origin."""
    if not confirm:
        output({
            "dry_run": True,
            "origin": origin,
            "message": "Would clear storage. Use --confirm to execute.",
        })
        return
    run_cdp("Storage.clearDataForOrigin", {
        "origin": origin,
        "storageTypes": "all",
    })
    output({"cleared": True, "origin": origin})


# --- CSS commands ---

@cli.group()
def css():
    """CSS inspection."""
    pass


@css.command("computed")
@click.argument("node_id", type=int)
def css_computed(node_id: int):
    """Get computed styles for a node."""
    run_cdp("CSS.enable")
    result = run_cdp("CSS.getComputedStyleForNode", {"nodeId": node_id})
    styles = {s["name"]: s["value"] for s in result.get("computedStyle", [])}
    output(styles)


@css.command("matched")
@click.argument("node_id", type=int)
def css_matched(node_id: int):
    """Get matched CSS rules for a node."""
    run_cdp("CSS.enable")
    result = run_cdp("CSS.getMatchedStylesForNode", {"nodeId": node_id})
    output(result)


# --- Input commands ---

@cli.group()
def input():
    """Input simulation."""
    pass


@input.command("click")
@click.argument("x", type=int)
@click.argument("y", type=int)
def input_click(x: int, y: int):
    """Simulate a click at coordinates."""
    run_cdp("Input.dispatchMouseEvent", {
        "type": "mousePressed",
        "x": x,
        "y": y,
        "button": "left",
        "clickCount": 1,
    })
    run_cdp("Input.dispatchMouseEvent", {
        "type": "mouseReleased",
        "x": x,
        "y": y,
        "button": "left",
        "clickCount": 1,
    })
    output({"clicked": True, "x": x, "y": y})


@input.command("type")
@click.argument("text")
def input_type(text: str):
    """Type text."""
    for char in text:
        run_cdp("Input.dispatchKeyEvent", {
            "type": "keyDown",
            "text": char,
        })
        run_cdp("Input.dispatchKeyEvent", {
            "type": "keyUp",
            "text": char,
        })
    output({"typed": text})


@input.command("key")
@click.argument("key")
def input_key(key: str):
    """Press a key (e.g., Enter, Tab, Escape)."""
    run_cdp("Input.dispatchKeyEvent", {
        "type": "keyDown",
        "key": key,
    })
    run_cdp("Input.dispatchKeyEvent", {
        "type": "keyUp",
        "key": key,
    })
    output({"pressed": key})


# --- Video recording commands ---

@cli.group()
def video():
    """Video recording via screencast."""
    pass


@video.command("record")
@click.option("--duration", "-d", default=10, help="Recording duration in seconds")
@click.option("--output", "-o", default="recording", help="Output directory for frames")
@click.option("--format", "-f", "fmt", default="jpeg", type=click.Choice(["png", "jpeg"]))
@click.option("--quality", "-q", default=80, help="JPEG quality (1-100)")
@click.option("--width", default=1920, help="Max frame width")
@click.option("--height", default=1080, help="Max frame height")
@click.option("--create-video", is_flag=True, help="Combine frames into video with ffmpeg")
@click.option("--fps", default=10, help="Frames per second for video output")
def video_record(
    duration: int,
    output: str,
    fmt: str,
    quality: int,
    width: int,
    height: int,
    create_video: bool,
    fps: int,
):
    """Record browser activity as video frames.

    Captures screenshots continuously for the specified duration.
    Optionally combines frames into a video file using ffmpeg.
    """
    output_dir = Path(output)
    output_dir.mkdir(parents=True, exist_ok=True)

    try:
        frames = asyncio.get_event_loop().run_until_complete(
            capture_screencast_frames(
                duration=duration,
                output_dir=output_dir,
                format=fmt,
                quality=quality,
                max_width=width,
                max_height=height,
            )
        )

        result = {
            "frames_captured": len(frames),
            "output_dir": str(output_dir),
            "format": fmt,
            "duration": duration,
        }

        if create_video and frames:
            # Try to combine frames with ffmpeg
            video_path = output_dir / f"recording.mp4"
            frame_pattern = output_dir / f"frame_%05d.{fmt}"

            try:
                ffmpeg_result = subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-framerate", str(fps),
                        "-i", str(frame_pattern),
                        "-c:v", "libx264",
                        "-pix_fmt", "yuv420p",
                        str(video_path),
                    ],
                    capture_output=True,
                    text=True,
                )
                if ffmpeg_result.returncode == 0:
                    result["video_path"] = str(video_path)
                    result["video_created"] = True
                else:
                    result["video_created"] = False
                    result["ffmpeg_error"] = ffmpeg_result.stderr[:500]
            except FileNotFoundError:
                result["video_created"] = False
                result["ffmpeg_error"] = "ffmpeg not found. Install with: brew install ffmpeg"

        output(result)
    except Exception as e:
        if isinstance(e, SystemExit):
            raise
        error_exit(f"Error recording: {str(e)}")


@video.command("frames")
@click.argument("directory")
@click.option("--fps", default=10, help="Frames per second")
@click.option("--output", "-o", default="video.mp4", help="Output video path")
def video_frames(directory: str, fps: int, output_path: str):
    """Combine existing frames into a video using ffmpeg."""
    frames_dir = Path(directory)
    if not frames_dir.exists():
        error_exit(f"Directory not found: {directory}")

    # Detect frame format
    png_frames = list(frames_dir.glob("frame_*.png"))
    jpeg_frames = list(frames_dir.glob("frame_*.jpeg")) + list(frames_dir.glob("frame_*.jpg"))

    if png_frames:
        fmt = "png"
        frame_count = len(png_frames)
    elif jpeg_frames:
        fmt = "jpeg"
        frame_count = len(jpeg_frames)
    else:
        error_exit("No frame files found (frame_*.png or frame_*.jpeg)")

    frame_pattern = frames_dir / f"frame_%05d.{fmt}"

    try:
        result = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-framerate", str(fps),
                "-i", str(frame_pattern),
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                output_path,
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            output({
                "success": True,
                "video_path": output_path,
                "frames": frame_count,
                "fps": fps,
            })
        else:
            error_exit(f"ffmpeg error: {result.stderr[:500]}")
    except FileNotFoundError:
        error_exit("ffmpeg not found. Install with: brew install ffmpeg")


# --- Emulation commands ---

@cli.group()
def emulate():
    """Device and network emulation."""
    pass


# Common device presets
DEVICE_PRESETS = {
    "iphone-14": {"width": 390, "height": 844, "deviceScaleFactor": 3, "mobile": True},
    "iphone-14-pro-max": {"width": 430, "height": 932, "deviceScaleFactor": 3, "mobile": True},
    "iphone-se": {"width": 375, "height": 667, "deviceScaleFactor": 2, "mobile": True},
    "ipad": {"width": 768, "height": 1024, "deviceScaleFactor": 2, "mobile": True},
    "ipad-pro": {"width": 1024, "height": 1366, "deviceScaleFactor": 2, "mobile": True},
    "pixel-7": {"width": 412, "height": 915, "deviceScaleFactor": 2.625, "mobile": True},
    "galaxy-s21": {"width": 360, "height": 800, "deviceScaleFactor": 3, "mobile": True},
    "desktop-hd": {"width": 1920, "height": 1080, "deviceScaleFactor": 1, "mobile": False},
    "desktop-4k": {"width": 3840, "height": 2160, "deviceScaleFactor": 1, "mobile": False},
    "laptop": {"width": 1366, "height": 768, "deviceScaleFactor": 1, "mobile": False},
}


@emulate.command("device")
@click.option("--preset", "-p", type=click.Choice(list(DEVICE_PRESETS.keys())), help="Device preset")
@click.option("--width", "-w", type=int, help="Viewport width")
@click.option("--height", "-h", type=int, help="Viewport height")
@click.option("--scale", type=float, default=1, help="Device scale factor")
@click.option("--mobile", is_flag=True, help="Enable mobile mode")
@click.option("--touch", is_flag=True, help="Enable touch events")
def emulate_device(
    preset: Optional[str],
    width: Optional[int],
    height: Optional[int],
    scale: float,
    mobile: bool,
    touch: bool,
):
    """Emulate a device viewport and characteristics.

    Examples:
      ruffly-chrome emulate device --preset iphone-14
      ruffly-chrome emulate device --width 375 --height 667 --mobile --touch
    """
    if preset:
        config = DEVICE_PRESETS[preset]
        width = config["width"]
        height = config["height"]
        scale = config["deviceScaleFactor"]
        mobile = config["mobile"]
        touch = mobile  # Touch usually follows mobile

    if not width or not height:
        error_exit("Provide --preset or both --width and --height")

    # Set device metrics
    run_cdp("Emulation.setDeviceMetricsOverride", {
        "width": width,
        "height": height,
        "deviceScaleFactor": scale,
        "mobile": mobile,
    })

    # Enable touch if requested
    if touch:
        run_cdp("Emulation.setTouchEmulationEnabled", {
            "enabled": True,
            "maxTouchPoints": 5,
        })

    output({
        "emulating": True,
        "preset": preset,
        "width": width,
        "height": height,
        "deviceScaleFactor": scale,
        "mobile": mobile,
        "touch": touch,
    })


@emulate.command("reset")
def emulate_reset():
    """Reset device emulation to defaults."""
    run_cdp("Emulation.clearDeviceMetricsOverride")
    run_cdp("Emulation.setTouchEmulationEnabled", {"enabled": False})
    output({"reset": True})


@emulate.command("geolocation")
@click.option("--lat", type=float, required=True, help="Latitude")
@click.option("--lon", type=float, required=True, help="Longitude")
@click.option("--accuracy", type=float, default=100, help="Accuracy in meters")
def emulate_geolocation(lat: float, lon: float, accuracy: float):
    """Override geolocation."""
    run_cdp("Emulation.setGeolocationOverride", {
        "latitude": lat,
        "longitude": lon,
        "accuracy": accuracy,
    })
    output({"geolocation": {"latitude": lat, "longitude": lon, "accuracy": accuracy}})


@emulate.command("timezone")
@click.argument("timezone_id")
def emulate_timezone(timezone_id: str):
    """Override timezone (e.g., America/New_York, Europe/London)."""
    run_cdp("Emulation.setTimezoneOverride", {"timezoneId": timezone_id})
    output({"timezone": timezone_id})


@emulate.command("locale")
@click.argument("locale")
def emulate_locale(locale: str):
    """Override locale (e.g., en-US, fr-FR, ja-JP)."""
    run_cdp("Emulation.setLocaleOverride", {"locale": locale})
    output({"locale": locale})


@emulate.command("presets")
def emulate_presets():
    """List available device presets."""
    output({"presets": DEVICE_PRESETS})


# Network throttling presets (download/upload in bytes/sec, latency in ms)
NETWORK_PRESETS = {
    "offline": {"offline": True, "downloadThroughput": 0, "uploadThroughput": 0, "latency": 0},
    "slow-3g": {"offline": False, "downloadThroughput": 50000, "uploadThroughput": 50000, "latency": 2000},
    "fast-3g": {"offline": False, "downloadThroughput": 180000, "uploadThroughput": 84000, "latency": 562},
    "4g": {"offline": False, "downloadThroughput": 4000000, "uploadThroughput": 3000000, "latency": 20},
    "wifi": {"offline": False, "downloadThroughput": 30000000, "uploadThroughput": 15000000, "latency": 2},
}


@emulate.command("network")
@click.option("--preset", "-p", type=click.Choice(list(NETWORK_PRESETS.keys())), help="Network preset")
@click.option("--download", type=int, help="Download speed in bytes/sec")
@click.option("--upload", type=int, help="Upload speed in bytes/sec")
@click.option("--latency", type=int, help="Latency in milliseconds")
@click.option("--offline", is_flag=True, help="Simulate offline mode")
def emulate_network(
    preset: Optional[str],
    download: Optional[int],
    upload: Optional[int],
    latency: Optional[int],
    offline: bool,
):
    """Throttle network connection.

    Examples:
      ruffly-chrome emulate network --preset slow-3g
      ruffly-chrome emulate network --download 100000 --latency 500
      ruffly-chrome emulate network --offline
    """
    run_cdp("Network.enable")

    if preset:
        config = NETWORK_PRESETS[preset]
        run_cdp("Network.emulateNetworkConditions", config)
        output({"throttling": preset, **config})
    elif offline:
        run_cdp("Network.emulateNetworkConditions", {
            "offline": True,
            "downloadThroughput": 0,
            "uploadThroughput": 0,
            "latency": 0,
        })
        output({"throttling": "offline"})
    else:
        config = {
            "offline": False,
            "downloadThroughput": download or -1,  # -1 means no throttling
            "uploadThroughput": upload or -1,
            "latency": latency or 0,
        }
        run_cdp("Network.emulateNetworkConditions", config)
        output({"throttling": "custom", **config})


@emulate.command("network-presets")
def emulate_network_presets():
    """List available network throttling presets."""
    output({"presets": NETWORK_PRESETS})


# --- PDF Export ---

@cli.command("pdf")
@click.option("--path", "-p", default="page.pdf", help="Output PDF path")
@click.option("--landscape", is_flag=True, help="Landscape orientation")
@click.option("--scale", type=float, default=1.0, help="Scale factor (0.1 to 2.0)")
@click.option("--paper", type=click.Choice(["letter", "legal", "a4", "a3"]), default="letter")
@click.option("--print-background", is_flag=True, help="Include background graphics")
@click.option("--header", help="Header HTML template")
@click.option("--footer", help="Footer HTML template")
def pdf_export(
    path: str,
    landscape: bool,
    scale: float,
    paper: str,
    print_background: bool,
    header: Optional[str],
    footer: Optional[str],
):
    """Export page to PDF.

    Examples:
      ruffly-chrome pdf --path report.pdf
      ruffly-chrome pdf --landscape --paper a4 --print-background
    """
    # Paper sizes in inches
    paper_sizes = {
        "letter": (8.5, 11),
        "legal": (8.5, 14),
        "a4": (8.27, 11.69),
        "a3": (11.69, 16.54),
    }

    width, height = paper_sizes[paper]
    if landscape:
        width, height = height, width

    params = {
        "landscape": landscape,
        "scale": scale,
        "paperWidth": width,
        "paperHeight": height,
        "printBackground": print_background,
        "marginTop": 0.5,
        "marginBottom": 0.5,
        "marginLeft": 0.5,
        "marginRight": 0.5,
    }

    if header:
        params["displayHeaderFooter"] = True
        params["headerTemplate"] = header
    if footer:
        params["displayHeaderFooter"] = True
        params["footerTemplate"] = footer

    result = run_cdp("Page.printToPDF", params)
    data = result.get("data")
    if data:
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))
        output({"saved": path, "paper": paper, "landscape": landscape})
    else:
        error_exit("Failed to generate PDF")


# --- Coverage commands ---

@cli.group()
def coverage():
    """CSS and JavaScript coverage analysis."""
    pass


@coverage.command("start")
@click.option("--css", is_flag=True, help="Track CSS coverage")
@click.option("--js", is_flag=True, help="Track JavaScript coverage")
def coverage_start(css: bool, js: bool):
    """Start coverage tracking."""
    if not css and not js:
        css = js = True  # Default to both

    tracking = []
    if css:
        run_cdp("CSS.enable")
        run_cdp("CSS.startRuleUsageTracking")
        tracking.append("css")
    if js:
        run_cdp("Profiler.enable")
        run_cdp("Profiler.startPreciseCoverage", {
            "callCount": True,
            "detailed": True,
        })
        tracking.append("js")

    output({"tracking": tracking})


@coverage.command("stop")
@click.option("--css", is_flag=True, help="Get CSS coverage")
@click.option("--js", is_flag=True, help="Get JavaScript coverage")
def coverage_stop(css: bool, js: bool):
    """Stop coverage tracking and get results."""
    if not css and not js:
        css = js = True

    results = {}

    if css:
        try:
            css_result = run_cdp("CSS.stopRuleUsageTracking")
            rules = css_result.get("ruleUsage", [])
            used = sum(1 for r in rules if r.get("used"))
            total = len(rules)
            results["css"] = {
                "used_rules": used,
                "total_rules": total,
                "coverage_percent": round(used / total * 100, 2) if total > 0 else 0,
                "rules": rules[:50],  # Limit output
            }
        except Exception as e:
            results["css"] = {"error": str(e)}

    if js:
        try:
            js_result = run_cdp("Profiler.takePreciseCoverage")
            run_cdp("Profiler.stopPreciseCoverage")

            scripts = js_result.get("result", [])
            coverage_data = []
            for script in scripts[:20]:  # Limit to first 20 scripts
                functions = script.get("functions", [])
                total_bytes = 0
                covered_bytes = 0
                for func in functions:
                    for range_info in func.get("ranges", []):
                        size = range_info.get("endOffset", 0) - range_info.get("startOffset", 0)
                        total_bytes += size
                        if range_info.get("count", 0) > 0:
                            covered_bytes += size

                coverage_data.append({
                    "url": script.get("url", "inline"),
                    "scriptId": script.get("scriptId"),
                    "coverage_percent": round(covered_bytes / total_bytes * 100, 2) if total_bytes > 0 else 0,
                })

            results["js"] = {
                "scripts": coverage_data,
                "total_scripts": len(scripts),
            }
        except Exception as e:
            results["js"] = {"error": str(e)}

    output(results)


# --- Accessibility commands ---

@cli.group()
def a11y():
    """Accessibility inspection."""
    pass


@a11y.command("tree")
@click.option("--depth", "-d", type=int, help="Max depth to return")
def a11y_tree(depth: Optional[int]):
    """Get the full accessibility tree."""
    run_cdp("Accessibility.enable")
    params = {}
    if depth:
        params["depth"] = depth
    result = run_cdp("Accessibility.getFullAXTree", params)
    nodes = result.get("nodes", [])
    output({
        "nodes": nodes[:100],  # Limit output
        "total_nodes": len(nodes),
    })


@a11y.command("node")
@click.argument("node_id", type=int)
def a11y_node(node_id: int):
    """Get accessibility info for a DOM node."""
    run_cdp("Accessibility.enable")
    result = run_cdp("Accessibility.getPartialAXTree", {
        "nodeId": node_id,
        "fetchRelatives": True,
    })
    output(result)


@a11y.command("audit")
def a11y_audit():
    """Run a basic accessibility audit."""
    # Get the accessibility tree and analyze for common issues
    run_cdp("Accessibility.enable")
    result = run_cdp("Accessibility.getFullAXTree")
    nodes = result.get("nodes", [])

    issues = []
    stats = {
        "total_nodes": len(nodes),
        "images_without_alt": 0,
        "buttons_without_label": 0,
        "links_without_text": 0,
        "form_fields_without_label": 0,
    }

    for node in nodes:
        role = node.get("role", {}).get("value", "")
        name = node.get("name", {}).get("value", "")

        if role == "image" and not name:
            stats["images_without_alt"] += 1
            issues.append({"type": "missing_alt", "nodeId": node.get("nodeId")})

        if role == "button" and not name:
            stats["buttons_without_label"] += 1
            issues.append({"type": "missing_button_label", "nodeId": node.get("nodeId")})

        if role == "link" and not name:
            stats["links_without_text"] += 1
            issues.append({"type": "missing_link_text", "nodeId": node.get("nodeId")})

        if role in ("textbox", "combobox", "checkbox", "radio") and not name:
            stats["form_fields_without_label"] += 1
            issues.append({"type": "missing_form_label", "nodeId": node.get("nodeId"), "role": role})

    output({
        "stats": stats,
        "issues": issues[:50],  # Limit output
        "issue_count": len(issues),
    })


# --- DOM Storage (localStorage/sessionStorage) ---

@storage.command("local")
@click.option("--origin", "-o", help="Origin (defaults to current page origin)")
def storage_local(origin: Optional[str]):
    """Get localStorage items."""
    run_cdp("DOMStorage.enable")

    # Get current page URL to determine origin if not provided
    if not origin:
        result = run_cdp("Runtime.evaluate", {"expression": "window.location.origin"})
        origin = result.get("result", {}).get("value", "")

    if not origin:
        error_exit("Could not determine origin. Provide --origin")

    result = run_cdp("DOMStorage.getDOMStorageItems", {
        "storageId": {"securityOrigin": origin, "isLocalStorage": True},
    })
    items = result.get("entries", [])
    # Convert to dict
    storage_dict = {item[0]: item[1] for item in items}
    output({"origin": origin, "type": "localStorage", "items": storage_dict, "count": len(items)})


@storage.command("session")
@click.option("--origin", "-o", help="Origin (defaults to current page origin)")
def storage_session(origin: Optional[str]):
    """Get sessionStorage items."""
    run_cdp("DOMStorage.enable")

    if not origin:
        result = run_cdp("Runtime.evaluate", {"expression": "window.location.origin"})
        origin = result.get("result", {}).get("value", "")

    if not origin:
        error_exit("Could not determine origin. Provide --origin")

    result = run_cdp("DOMStorage.getDOMStorageItems", {
        "storageId": {"securityOrigin": origin, "isLocalStorage": False},
    })
    items = result.get("entries", [])
    storage_dict = {item[0]: item[1] for item in items}
    output({"origin": origin, "type": "sessionStorage", "items": storage_dict, "count": len(items)})


@storage.command("set-local")
@click.option("--key", "-k", required=True, help="Storage key")
@click.option("--value", "-v", required=True, help="Storage value")
@click.option("--origin", "-o", help="Origin")
def storage_set_local(key: str, value: str, origin: Optional[str]):
    """Set a localStorage item."""
    run_cdp("DOMStorage.enable")

    if not origin:
        result = run_cdp("Runtime.evaluate", {"expression": "window.location.origin"})
        origin = result.get("result", {}).get("value", "")

    run_cdp("DOMStorage.setDOMStorageItem", {
        "storageId": {"securityOrigin": origin, "isLocalStorage": True},
        "key": key,
        "value": value,
    })
    output({"set": True, "key": key, "type": "localStorage"})


@storage.command("remove-local")
@click.option("--key", "-k", required=True, help="Storage key")
@click.option("--origin", "-o", help="Origin")
def storage_remove_local(key: str, origin: Optional[str]):
    """Remove a localStorage item."""
    run_cdp("DOMStorage.enable")

    if not origin:
        result = run_cdp("Runtime.evaluate", {"expression": "window.location.origin"})
        origin = result.get("result", {}).get("value", "")

    run_cdp("DOMStorage.removeDOMStorageItem", {
        "storageId": {"securityOrigin": origin, "isLocalStorage": True},
        "key": key,
    })
    output({"removed": True, "key": key, "type": "localStorage"})


# --- Overlay/Highlighting commands ---

@cli.group()
def overlay():
    """Element highlighting and visual debugging."""
    pass


@overlay.command("highlight")
@click.argument("node_id", type=int)
@click.option("--color", default="rgba(255, 0, 0, 0.3)", help="Highlight color")
@click.option("--border", default="rgba(255, 0, 0, 1)", help="Border color")
def overlay_highlight(node_id: int, color: str, border: str):
    """Highlight a DOM element."""
    run_cdp("Overlay.enable")

    # Parse colors (simple rgba format)
    def parse_rgba(color_str):
        if color_str.startswith("rgba("):
            parts = color_str[5:-1].split(",")
            return {"r": int(parts[0]), "g": int(parts[1]), "b": int(parts[2]), "a": float(parts[3])}
        return {"r": 255, "g": 0, "b": 0, "a": 0.3}

    run_cdp("Overlay.highlightNode", {
        "highlightConfig": {
            "contentColor": parse_rgba(color),
            "borderColor": parse_rgba(border),
            "showInfo": True,
        },
        "nodeId": node_id,
    })
    output({"highlighted": True, "nodeId": node_id})


@overlay.command("highlight-selector")
@click.argument("selector")
@click.option("--color", default="rgba(255, 0, 0, 0.3)", help="Highlight color")
def overlay_highlight_selector(selector: str, color: str):
    """Highlight elements matching a CSS selector."""
    # Get node first
    doc = run_cdp("DOM.getDocument")
    root_id = doc.get("root", {}).get("nodeId")
    result = run_cdp("DOM.querySelector", {"nodeId": root_id, "selector": selector})
    node_id = result.get("nodeId")

    if not node_id:
        error_exit(f"No element found for selector: {selector}")

    run_cdp("Overlay.enable")

    def parse_rgba(color_str):
        if color_str.startswith("rgba("):
            parts = color_str[5:-1].split(",")
            return {"r": int(parts[0]), "g": int(parts[1]), "b": int(parts[2]), "a": float(parts[3])}
        return {"r": 255, "g": 0, "b": 0, "a": 0.3}

    run_cdp("Overlay.highlightNode", {
        "highlightConfig": {
            "contentColor": parse_rgba(color),
            "showInfo": True,
        },
        "nodeId": node_id,
    })
    output({"highlighted": True, "selector": selector, "nodeId": node_id})


@overlay.command("hide")
def overlay_hide():
    """Hide all highlights."""
    run_cdp("Overlay.hideHighlight")
    output({"hidden": True})


@overlay.command("grid")
@click.argument("node_id", type=int)
def overlay_grid(node_id: int):
    """Show grid overlay for a grid container."""
    run_cdp("Overlay.enable")
    run_cdp("Overlay.setShowGridOverlays", {
        "gridNodeHighlightConfigs": [{
            "nodeId": node_id,
            "gridHighlightConfig": {
                "showGridExtensionLines": True,
                "showPositiveLineNumbers": True,
                "showNegativeLineNumbers": True,
                "gridBorderColor": {"r": 255, "g": 0, "b": 0, "a": 1},
            },
        }],
    })
    output({"gridOverlay": True, "nodeId": node_id})


@overlay.command("flex")
@click.argument("node_id", type=int)
def overlay_flex(node_id: int):
    """Show flexbox overlay for a flex container."""
    run_cdp("Overlay.enable")
    run_cdp("Overlay.setShowFlexOverlays", {
        "flexNodeHighlightConfigs": [{
            "nodeId": node_id,
            "flexContainerHighlightConfig": {
                "containerBorder": {"color": {"r": 255, "g": 0, "b": 0, "a": 1}},
                "itemSeparator": {"color": {"r": 0, "g": 255, "b": 0, "a": 1}},
            },
        }],
    })
    output({"flexOverlay": True, "nodeId": node_id})


if __name__ == "__main__":
    cli()
