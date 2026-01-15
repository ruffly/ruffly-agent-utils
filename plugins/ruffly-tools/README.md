# ruffly-tools

A Claude Code plugin providing skills for productivity CLI utilities.

## Installation

```bash
/plugin install ruffly-tools
```

Or install from local path:
```bash
/plugin install ~/Dev/ruffly-utils/plugins/ruffly-tools
```

## Available Skills

### Google Workspace
- **use-google-calendar** - Calendar events and scheduling
- **use-google-docs** - Document management
- **use-google-drive** - File management
- **use-google-mail** - Gmail operations
- **use-google-sheets** - Spreadsheet operations
- **use-google-slides** - Presentation management

### Project Management & Communication
- **use-linear** - Linear issues, projects, and initiatives
- **use-slack** - Slack messaging with user tokens
- **use-granola** - Granola meeting transcripts

### CRM & Support
- **use-hubspot** - HubSpot CRM operations
- **use-zendesk** - Zendesk tickets and Help Center

### Analytics
- **use-amplitude** - Amplitude product analytics

### Automation
- **use-scheduler** - Schedule Claude Code prompts
- **use-hookdeck** - Webhook management
- **use-workflows** - Workflow orchestration
- **scheduling-tasks** - Route async tasks to scheduler or hookdeck

### Infrastructure
- **use-tool-auth** - Unified credential management
- **use-onepassword** - 1Password operations
- **use-chrome** - Chrome DevTools Protocol

## Prerequisites

Install the ruffly-utils CLI tools:

```bash
pip install "git+https://github.com/ruffly/ruffly-agent-utils.git#egg=ruffly-utils[all]"
```

## Usage

Skills are automatically invoked when relevant. For example:

- Ask about calendar events → triggers `use-google-calendar`
- Ask to send a Slack message → triggers `use-slack`
- Ask about Linear issues → triggers `use-linear`

You can also invoke skills directly:
```
/use-google-calendar
/use-slack
/use-linear
```

## License

MIT
