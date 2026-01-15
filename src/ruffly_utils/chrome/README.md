# ruffly-chrome

Chrome DevTools Protocol CLI for browser automation with JSON output.

## Installation

```bash
pip install "git+https://github.com/ruffly/ruffly-utils.git"
```

Requires:
- Google Chrome or Chromium
- `websockets` Python package (installed automatically)
- `ffmpeg` (optional, for video recording)

## Configuration

No credentials required. Chrome is launched with remote debugging enabled.

## Commands

### Connection

```bash
# Start Chrome with debugging
ruffly-chrome start
ruffly-chrome start --headless
ruffly-chrome start --url "http://localhost:3000"

# Connect to existing Chrome
ruffly-chrome connect
ruffly-chrome connect --port 9222

# Check connection status
ruffly-chrome status

# Disconnect
ruffly-chrome disconnect
```

### Pages

```bash
# List open tabs
ruffly-chrome pages list

# Open new tab
ruffly-chrome pages new "https://example.com"

# Navigate current tab
ruffly-chrome pages navigate "https://example.com"

# Reload page
ruffly-chrome pages reload
ruffly-chrome pages reload --ignore-cache

# Close tab
ruffly-chrome pages close TARGET_ID
```

### DOM Inspection

```bash
# Get document structure
ruffly-chrome dom document
ruffly-chrome dom document --depth 5

# Query selector
ruffly-chrome dom query "div.error"

# Query all matching elements
ruffly-chrome dom query-all "button"

# Get outer HTML
ruffly-chrome dom html NODE_ID

# Get element attributes
ruffly-chrome dom attributes NODE_ID

# Search DOM for text
ruffly-chrome dom search "Login"
```

### JavaScript Execution

```bash
# Execute JavaScript
ruffly-chrome eval "document.title"
ruffly-chrome eval "document.querySelectorAll('a').length"

# Execute from file
ruffly-chrome eval --file script.js
```

### Console Logs

```bash
# Capture console logs
ruffly-chrome console logs
ruffly-chrome console logs --duration 10
ruffly-chrome console logs --level error
ruffly-chrome console logs --limit 50

# Get errors only
ruffly-chrome console errors

# Clear console
ruffly-chrome console clear --confirm
```

### Network

```bash
# Enable network tracking
ruffly-chrome network requests

# Get response body
ruffly-chrome network response REQUEST_ID

# Clear network cache
ruffly-chrome network clear --confirm
```

### Screenshots

```bash
# Full page screenshot
ruffly-chrome screenshot

# Element screenshot
ruffly-chrome screenshot --selector "#main"

# Custom format and path
ruffly-chrome screenshot --path "capture.jpeg" --format jpeg --quality 90
```

### Video Recording

```bash
# Record browser activity
ruffly-chrome video record --duration 10
ruffly-chrome video record --duration 30 --output ./recordings

# Record and create video
ruffly-chrome video record --duration 10 --create-video --fps 15

# Combine existing frames into video
ruffly-chrome video frames ./recordings --fps 10 --output video.mp4
```

### Performance

```bash
# Get performance metrics
ruffly-chrome perf metrics

# Get browser info
ruffly-chrome perf info
```

### Storage

```bash
# Get cookies
ruffly-chrome storage cookies
ruffly-chrome storage cookies --domain example.com

# Set cookie
ruffly-chrome storage set-cookie --name "session" --value "abc" --domain example.com

# Clear storage
ruffly-chrome storage clear --origin https://example.com --confirm

# Get localStorage
ruffly-chrome storage local
ruffly-chrome storage local --origin https://example.com

# Get sessionStorage
ruffly-chrome storage session

# Set localStorage item
ruffly-chrome storage set-local --key "token" --value "abc123"

# Remove localStorage item
ruffly-chrome storage remove-local --key "token"
```

### Device Emulation

```bash
# Emulate mobile device
ruffly-chrome emulate device --preset iphone-14
ruffly-chrome emulate device --preset ipad-pro
ruffly-chrome emulate device --preset pixel-7

# Custom viewport
ruffly-chrome emulate device --width 375 --height 667 --mobile --touch

# List available presets
ruffly-chrome emulate presets

# Override geolocation
ruffly-chrome emulate geolocation --lat 40.7128 --lon -74.0060

# Override timezone
ruffly-chrome emulate timezone America/New_York

# Override locale
ruffly-chrome emulate locale fr-FR

# Reset emulation
ruffly-chrome emulate reset
```

### Network Throttling

```bash
# Throttle network
ruffly-chrome emulate network --preset slow-3g
ruffly-chrome emulate network --preset 4g
ruffly-chrome emulate network --offline

# Custom throttling
ruffly-chrome emulate network --download 100000 --latency 500

# List network presets
ruffly-chrome emulate network-presets
```

### PDF Export

```bash
# Export page to PDF
ruffly-chrome pdf
ruffly-chrome pdf --path report.pdf

# Landscape with background
ruffly-chrome pdf --landscape --print-background

# A4 paper size
ruffly-chrome pdf --paper a4

# With header/footer
ruffly-chrome pdf --header "<div>Header</div>" --footer "<div>Page <span class='pageNumber'></span></div>"
```

### Coverage Analysis

```bash
# Start tracking CSS/JS coverage
ruffly-chrome coverage start
ruffly-chrome coverage start --css  # CSS only
ruffly-chrome coverage start --js   # JS only

# Stop and get results
ruffly-chrome coverage stop
```

### Accessibility Inspection

```bash
# Get full accessibility tree
ruffly-chrome a11y tree
ruffly-chrome a11y tree --depth 3

# Get accessibility info for node
ruffly-chrome a11y node NODE_ID

# Run accessibility audit
ruffly-chrome a11y audit
```

### Element Highlighting

```bash
# Highlight element by node ID
ruffly-chrome overlay highlight NODE_ID
ruffly-chrome overlay highlight NODE_ID --color "rgba(0, 255, 0, 0.3)"

# Highlight by CSS selector
ruffly-chrome overlay highlight-selector ".error-message"

# Show grid overlay (for CSS Grid containers)
ruffly-chrome overlay grid NODE_ID

# Show flexbox overlay
ruffly-chrome overlay flex NODE_ID

# Hide all highlights
ruffly-chrome overlay hide
```

### CSS Inspection

```bash
# Get computed styles
ruffly-chrome css computed NODE_ID

# Get matched CSS rules
ruffly-chrome css matched NODE_ID
```

### Input Simulation

```bash
# Click at coordinates
ruffly-chrome input click 100 200

# Type text
ruffly-chrome input type "Hello world"

# Press key
ruffly-chrome input key Enter
ruffly-chrome input key Tab
```

## Output Format

All commands output JSON:

```json
{
  "connected": true,
  "port": 9222,
  "target": {
    "id": "abc123",
    "title": "My App",
    "url": "http://localhost:3000"
  }
}
```

## React Native / Hermes Debugging

Connect to React Native Hermes debugger:

```bash
# Get WebSocket URL from Metro bundler, then:
ruffly-chrome connect --ws-url "ws://localhost:8081/debugger-proxy?..."
```
