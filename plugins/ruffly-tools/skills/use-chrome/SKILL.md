---
name: use-chrome
description: Manages Chrome DevTools Protocol automation including debugging, console logging, DOM inspection, network monitoring, and screenshots. Use for debugging React/React Native apps, capturing console output, taking screenshots, or automating browser interactions.
---

# Chrome DevTools Automation

Chrome DevTools Protocol (CDP) operations for debugging, console capture, DOM inspection, network monitoring, and screenshots.

## When to use this skill

- Debugging React and React Native applications
- Capturing console logs and errors
- Taking screenshots and page captures
- Inspecting and manipulating DOM elements
- Monitoring network requests
- Analyzing CSS and computed styles
- Performance profiling and tracing

## Quick Reference

| Operation | Command |
|-----------|---------|
| Start Chrome | `ruffly-chrome start` |
| Start and navigate | `ruffly-chrome start --url "https://example.com"` |
| Get console logs | `ruffly-chrome console logs` |
| Get console errors | `ruffly-chrome console errors` |
| Take screenshot | `ruffly-chrome screenshot` |
| Execute JavaScript | `ruffly-chrome js "document.title"` |
| Get DOM | `ruffly-chrome dom get` |

## Installation

```bash
# Install ruffly-chrome
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[chrome]"

# Verify installation
ruffly-chrome --help
```

## Authentication

No external authentication required. Chrome is launched locally with remote debugging enabled.

```bash
# Start Chrome with debugging enabled
ruffly-chrome start

# Start Chrome and navigate to URL
ruffly-chrome start --url "https://localhost:3000"

# Start in headless mode
ruffly-chrome start --headless

# Connect to existing Chrome instance
ruffly-chrome connect --port 9222
```

## Commands

### Browser Control

```bash
# Start Chrome with remote debugging
ruffly-chrome start
ruffly-chrome start --port 9222
ruffly-chrome start --url "https://example.com"
ruffly-chrome start --headless

# Connect to running Chrome
ruffly-chrome connect
ruffly-chrome connect --port 9222

# Navigate to URL
ruffly-chrome navigate "https://example.com"

# Get connection status
ruffly-chrome status

# Disconnect from browser
ruffly-chrome disconnect
```

### Console Logging

```bash
# Get all console logs
ruffly-chrome console logs
ruffly-chrome console logs --limit 100

# Get only errors
ruffly-chrome console errors

# Get logs by level
ruffly-chrome console logs --level error
ruffly-chrome console logs --level warn
ruffly-chrome console logs --level info

# Get error summary
ruffly-chrome console summary

# Monitor console in real-time
ruffly-chrome console monitor
ruffly-chrome console monitor --duration 30

# Clear console
ruffly-chrome console clear

# Inspect a JavaScript object
ruffly-chrome console inspect "window.myApp"
ruffly-chrome console inspect "document.querySelector('#root').__reactFiber$"
```

### JavaScript Execution

```bash
# Execute JavaScript
ruffly-chrome js "document.title"
ruffly-chrome js "window.location.href"
ruffly-chrome js "document.querySelectorAll('button').length"

# Execute in all frames
ruffly-chrome js-all "document.title"

# Complex JavaScript
ruffly-chrome js "JSON.stringify(localStorage)"
ruffly-chrome js "Array.from(document.querySelectorAll('a')).map(a => a.href)"
```

### DOM Inspection

```bash
# Get document structure
ruffly-chrome dom get
ruffly-chrome dom get --depth 3
ruffly-chrome dom get --pierce  # Include shadow DOM

# Query selector
ruffly-chrome dom query "#app"
ruffly-chrome dom query ".button" --all

# Get element HTML
ruffly-chrome dom html NODE_ID

# Get element attributes
ruffly-chrome dom attributes NODE_ID

# Get element at position
ruffly-chrome dom at-position 100 200

# Search elements
ruffly-chrome dom search "login"

# Focus element
ruffly-chrome dom focus NODE_ID

# Get element box model
ruffly-chrome dom box NODE_ID
```

### CSS & Styles

```bash
# Get computed styles
ruffly-chrome css computed NODE_ID

# Get inline styles
ruffly-chrome css inline NODE_ID

# Get matched styles (all CSS rules)
ruffly-chrome css matched NODE_ID

# Get background colors
ruffly-chrome css background NODE_ID

# Get platform fonts
ruffly-chrome css fonts NODE_ID

# Get media queries
ruffly-chrome css media-queries

# Start CSS coverage tracking
ruffly-chrome css coverage start
ruffly-chrome css coverage stop
```

### Network Monitoring

```bash
# Get network requests
ruffly-chrome network requests
ruffly-chrome network requests --limit 50

# Filter by domain
ruffly-chrome network requests --domain "api.example.com"

# Filter by status
ruffly-chrome network requests --status 500
ruffly-chrome network requests --status 404

# Get response for a request
ruffly-chrome network response REQUEST_ID
```

### Screenshots

```bash
# Take viewport screenshot
ruffly-chrome screenshot
ruffly-chrome screenshot --output screenshot.png

# Full page screenshot
ruffly-chrome screenshot --full

# Element screenshot
ruffly-chrome screenshot --selector "#main-content"

# With specific dimensions
ruffly-chrome screenshot --width 1920 --height 1080

# As base64 (for embedding)
ruffly-chrome screenshot --base64
```

### Storage & Cookies

```bash
# Get all cookies
ruffly-chrome storage cookies
ruffly-chrome storage cookies --domain "example.com"

# Set a cookie
ruffly-chrome storage set-cookie --name "session" --value "abc123" --domain "example.com"

# Clear cookies
ruffly-chrome storage clear-cookies

# Get storage usage
ruffly-chrome storage usage "https://example.com"

# Clear storage for origin
ruffly-chrome storage clear "https://example.com"
ruffly-chrome storage clear "https://example.com" --types "local_storage,indexeddb"
```

### Performance

```bash
# Get page info and metrics
ruffly-chrome perf info

# Get performance metrics
ruffly-chrome perf metrics
```

## React Debugging

### Inspecting React Components

```bash
# Find React root fiber
ruffly-chrome js "document.querySelector('#root')._reactRootContainer"

# Get React component state
ruffly-chrome js "document.querySelector('#root').__reactContainer$"

# Find React DevTools hook
ruffly-chrome js "window.__REACT_DEVTOOLS_GLOBAL_HOOK__"

# List React component names in DOM
ruffly-chrome js "Array.from(document.querySelectorAll('[class]')).filter(el => el._reactRootContainer || Object.keys(el).some(k => k.startsWith('__react'))).length"
```

### React DevTools Connection

1. **Install React DevTools extension** in Chrome
2. **Start your React app** with development build
3. **Connect Chrome DevTools**:

```bash
# Start Chrome and navigate to your React app
ruffly-chrome start --url "http://localhost:3000"

# Check for React DevTools
ruffly-chrome js "typeof window.__REACT_DEVTOOLS_GLOBAL_HOOK__ !== 'undefined'"

# Get component tree (if React DevTools is installed)
ruffly-chrome js "window.__REACT_DEVTOOLS_GLOBAL_HOOK__.renderers"
```

### Debugging React Errors

```bash
# Monitor for React errors
ruffly-chrome console monitor --duration 60

# Get React error boundaries
ruffly-chrome console errors

# Check for hydration errors
ruffly-chrome console logs --level error | grep -i hydrat
```

### React Performance Profiling

```bash
# Check for React Profiler
ruffly-chrome js "typeof React.Profiler !== 'undefined'"

# Get render timing info
ruffly-chrome perf metrics

# Start performance trace
ruffly-chrome perf trace --duration 10000 --output react-trace.json
```

## React Native Debugging

### Metro Bundler Connection

For React Native apps using Metro bundler:

```bash
# React Native debugger typically runs on port 8081
# Open the debugger URL in Chrome
ruffly-chrome start --url "http://localhost:8081/debugger-ui"

# For Expo apps
ruffly-chrome start --url "http://localhost:19001/debugger-ui"
```

### Remote JS Debugging

1. **Enable Remote Debugging** in your React Native app (shake device → Debug)
2. **Connect to the debugger**:

```bash
# Chrome DevTools will connect to the Metro bundler
ruffly-chrome start --url "http://localhost:8081/debugger-ui"

# Monitor console output from React Native
ruffly-chrome console monitor

# Get all console logs
ruffly-chrome console logs
```

### Hermes Debugger

For React Native apps using Hermes engine:

```bash
# Hermes debugger uses Chrome DevTools Protocol
# Connect to Hermes debug port (typically 8081)
ruffly-chrome connect --port 8081

# Or use Flipper/React Native Debugger for better experience
```

### React Native Console Capture

```bash
# Monitor console.log from React Native
ruffly-chrome console monitor --duration 120

# Filter for specific log patterns
ruffly-chrome console logs | jq '.[] | select(.text | contains("Error"))'

# Get network requests from React Native (if using fetch)
ruffly-chrome network requests
```

## Video & Screen Recording

### Screen Recording Approaches

Chrome DevTools Protocol doesn't have native video recording, but you can:

#### 1. Sequential Screenshots

```bash
# Take screenshots at intervals
for i in {1..30}; do
  ruffly-chrome screenshot --output "frame_$i.png"
  sleep 0.5
done

# Then combine with ffmpeg
ffmpeg -framerate 2 -i frame_%d.png -c:v libx264 recording.mp4
```

#### 2. Performance Trace (Timeline)

```bash
# Capture performance trace with screenshots
ruffly-chrome perf trace --duration 10000 --screenshots --output trace.json

# This creates a trace file that can be loaded in Chrome DevTools
# Performance tab → Load profile
```

#### 3. Screen Capture API

```bash
# Use browser's MediaRecorder API
ruffly-chrome js "
  navigator.mediaDevices.getDisplayMedia({video: true})
    .then(stream => {
      window._recorder = new MediaRecorder(stream);
      window._chunks = [];
      window._recorder.ondataavailable = e => window._chunks.push(e.data);
      window._recorder.start();
    })
"

# Stop recording
ruffly-chrome js "window._recorder.stop()"
```

## Output Format

All commands output JSON:

```json
// ruffly-chrome console logs
{
  "logs": [
    {
      "level": "log",
      "text": "App initialized",
      "timestamp": 1705748400000,
      "url": "http://localhost:3000/main.js",
      "lineNumber": 42
    },
    {
      "level": "error",
      "text": "TypeError: Cannot read property 'x' of undefined",
      "timestamp": 1705748401000,
      "stackTrace": "..."
    }
  ],
  "count": 2
}

// ruffly-chrome perf info
{
  "url": "http://localhost:3000",
  "title": "My React App",
  "documentReady": true,
  "domContentLoaded": 245,
  "loadEventFired": 890,
  "jsHeapSizeUsed": 15000000
}
```

## Troubleshooting

| Issue | Solution |
|-------|----------|
| "command not found: ruffly-chrome" | Run `pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[chrome]"` |
| "Cannot connect to Chrome" | Start Chrome with: `ruffly-chrome start` |
| "Port already in use" | Use different port: `ruffly-chrome start --port 9223` |
| "No Chrome found" | Specify path: `ruffly-chrome start --chrome-path /path/to/chrome` |
| "React DevTools not found" | Install React DevTools Chrome extension |
| "Empty console logs" | Navigate to page first, then check logs |

## Tips for Debugging

### React Apps
- Use development builds for better debugging
- Install React DevTools extension
- Check console for hydration errors
- Use `ruffly-chrome console monitor` during user actions

### React Native Apps
- Enable Remote JS Debugging in the app
- Use Metro bundler debugger URL
- Monitor console for native bridge errors
- Check network requests for API issues

### Performance Issues
- Use `ruffly-chrome perf metrics` for quick overview
- Capture traces for detailed analysis
- Monitor memory with heap size checks
- Watch for excessive re-renders in console
