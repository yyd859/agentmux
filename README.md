# AgentMux

AI Coding Agent Orchestration System - Coordinate multiple coding agents to collaborate on projects.

## Overview

AgentMux enables multiple AI coding agents (Claude Code, Aider, Codex, etc.) to work together on a single project without conflicts. It provides:

- **Multi-Agent Coordination**: Run multiple coding agents in parallel
- **Task Distribution**: Assign different modules to different agents based on configuration
- **Progress Monitoring**: Automatic 15-minute progress checks and reporting
- **Conflict Prevention**: File locking to prevent concurrent modifications
- **Real-time Dashboard**: Monitor all agents and their progress

## Architecture

```
Orchestrator (Main Coordinator)
    ├── AgentManager (Process Management)
    ├── ResourceCoordinator (File Locks & Workspace Isolation)
    ├── ProgressMonitor (15min Checks & Reporting)
    ├── TaskPlanner (Idea → Tasks)
    └── MessageBus (Event Communication)
```

## Installation

```bash
# Install in development mode
cd agentmux
pip install -e .

# Install with development dependencies
pip install -e ".[dev]"
```

## Quick Start

### 1. Initialize a Project

```bash
agentmux init "My Project" ./workspace -o my_config.yaml
```

### 2. Configure Your Agents

Edit `my_config.yaml` to define your project modules and assign agents:

```yaml
project:
  name: "My Project"
  root: "./workspace"

modules:
  backend:
    description: "Backend API"
    directory: "backend/"
    files: ["backend/**/*.py"]

  frontend:
    description: "Frontend UI"
    directory: "frontend/"
    files: ["frontend/src/**/*.tsx"]

agents:
  - agent_id: "claude_backend"
    type: "claude"
    executable: "claude"
    assigned_modules: ["backend"]
    environment:
      ANTHROPIC_API_KEY: "${ANTHROPIC_API_KEY}"

  - agent_id: "aider_frontend"
    type: "aider"
    executable: "aider"
    assigned_modules: ["frontend"]
    environment:
      OPENAI_API_KEY: "${OPENAI_API_KEY}"
```

### 3. Validate Configuration

```bash
agentmux validate -c my_config.yaml
```

### 4. Start Orchestration

```bash
agentmux start --config my_config.yaml
```

### 5. Monitor Progress

In another terminal:

```bash
# One-time status check
agentmux status -c my_config.yaml

# Continuous monitoring
agentmux status -c my_config.yaml --follow

# Output as JSON
agentmux status -c my_config.yaml --format json
```

## Configuration Reference

### Project Section

```yaml
project:
  name: "Project Name"
  root: "./workspace"  # Workspace directory
  description: "Optional description"
```

### Modules Section

Define logical modules of your project:

```yaml
modules:
  module_name:
    description: "Module description"
    directory: "relative/path"  # Optional
    files:  # File patterns (glob)
      - "path/**/*.py"
    dependencies:  # Other modules this depends on
      - other_module
```

### Agents Section

Configure coding agents:

```yaml
agents:
  - agent_id: "unique_agent_id"
    type: "claude"  # claude, aider, or codex
    executable: "claude"  # Path to executable
    assigned_modules:  # Modules this agent works on
      - module_name
    environment:  # Environment variables
      API_KEY: "${API_KEY}"  # Can reference env vars
    config:  # Agent-specific config
      model: "claude-sonnet-4-5"
      max_tokens: 8000
```

### Monitoring Section

```yaml
monitoring:
  interval_seconds: 900  # Progress check interval (15 min)
  git_tracking: true  # Track Git commits
  file_watching: true  # Watch file changes
  progress_reports: true  # Generate reports
```

### Coordination Section

```yaml
coordination:
  file_locking: true  # Enable file locking
  lock_timeout_seconds: 600  # Lock timeout (10 min)
  conflict_detection: true  # Detect conflicts
  auto_merge: false  # Auto-merge conflicts
```

## Examples

See `configs/examples/` for complete examples:

- `web_app.yaml` - Full-stack web application
- `default.yaml` - Simple single-agent setup

## CLI Commands

```bash
# Initialize new project
agentmux init <project_name> <workspace_dir>

# Validate configuration
agentmux validate -c <config.yaml>

# Start orchestration
agentmux start -c <config.yaml>

# Check status
agentmux status -c <config.yaml> [--format text|json|markdown] [--follow]

# Stop orchestration
agentmux stop -c <config.yaml>
```

## Development Status

- [x] Phase 1: Core Infrastructure
- [x] Phase 2: Coordination Mechanisms
- [x] Phase 3: Monitoring System
- [x] Phase 4: Orchestrator Core
- [x] CLI Interface

## How It Works

1. **Initialization**: Orchestrator loads configuration and creates workspace
2. **Agent Startup**: All configured agents are started in parallel
3. **File Locking**: Agents request locks before modifying files
4. **Progress Monitoring**: Every 15 minutes (configurable), progress is checked:
   - Git commits analyzed
   - File changes detected
   - Agent output parsed
5. **Conflict Detection**: File access conflicts are detected and reported
6. **Health Checks**: Agents are monitored and auto-restarted if they fail

## Architecture Details

### Agent Adapters

AgentMux uses adapters to support different coding agents:

- **Claude Adapter**: Supports Claude Code CLI
- **Aider Adapter**: Supports Aider CLI tool
- **Codex Adapter**: Supports OpenAI Codex CLI

Each adapter translates tasks into agent-specific commands and parses agent output.

### File Locking

Read/write locks prevent conflicts:
- Multiple agents can hold read locks
- Only one agent can hold a write lock
- Locks auto-expire after timeout
- Persistent lock files survive crashes

### Progress Tracking

Multiple detection methods:
1. Parse agent stdout for progress indicators
2. Analyze Git commits (with author attribution)
3. Monitor file system changes
4. Track task completion events

## Contributing

Contributions welcome! This is an alpha release.

## License

MIT
