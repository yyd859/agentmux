"""Base agent adapter interface."""

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass
class Task:
    """Represents a task to be executed by an agent."""

    task_id: str
    title: str
    description: str
    assigned_agent: str
    assigned_module: str
    priority: int = 1
    dependencies: List[str] = None
    estimated_duration: int = 60  # minutes
    files: List[str] = None
    requirements: List[str] = None

    def __post_init__(self) -> None:
        if self.dependencies is None:
            self.dependencies = []
        if self.files is None:
            self.files = []
        if self.requirements is None:
            self.requirements = []


@dataclass
class ProgressInfo:
    """Progress information extracted from agent output."""

    files_modified: List[str] = None
    tasks_completed: int = 0
    current_task: str = ""
    commits_made: int = 0

    def __post_init__(self) -> None:
        if self.files_modified is None:
            self.files_modified = []


class BaseAgentAdapter(ABC):
    """
    Abstract base class for agent adapters.

    Each agent type (Claude, Aider, Codex) should implement this interface
    to provide a unified way to interact with different coding agents.
    """

    def __init__(self, agent_id: str, config: Dict[str, Any]):
        """
        Initialize the adapter.

        Args:
            agent_id: Unique identifier for this agent instance
            config: Agent-specific configuration
        """
        self.agent_id = agent_id
        self.config = config
        self.executable = config.get("executable", "")
        self.working_directory = config.get("working_directory", ".")
        self.environment = config.get("environment", {})
        self.agent_config = config.get("config", {})

    @abstractmethod
    def build_command(self) -> List[str]:
        """
        Build the command to start the agent process.

        Returns:
            List of command arguments (e.g., ["claude", "code", "--workspace", "..."])
        """
        pass

    @abstractmethod
    def format_task(self, task: Task) -> str:
        """
        Format a task into a command/prompt that the agent can understand.

        Args:
            task: The task to format

        Returns:
            Formatted task string to send to the agent
        """
        pass

    @abstractmethod
    def parse_output(self, output: str) -> Optional[Dict[str, Any]]:
        """
        Parse a single line of agent output to extract events.

        Args:
            output: A single line of agent output

        Returns:
            Event dictionary with 'type' and 'data' keys, or None if no event detected
            Event types: 'file_created', 'file_modified', 'task_completed', 'error', etc.
        """
        pass

    def parse_progress(self, output_lines: List[str]) -> ProgressInfo:
        """
        Parse multiple output lines to extract progress information.

        Args:
            output_lines: List of recent output lines from the agent

        Returns:
            ProgressInfo object with extracted progress data
        """
        info = ProgressInfo()

        for line in output_lines:
            event = self.parse_output(line)
            if event:
                event_type = event.get("type")
                data = event.get("data")

                if event_type in ("file_created", "file_modified"):
                    if data and data not in info.files_modified:
                        info.files_modified.append(data)

                elif event_type == "task_completed":
                    info.tasks_completed += 1

                elif event_type == "commit":
                    info.commits_made += 1

        # Try to extract current task from last few lines
        if output_lines:
            info.current_task = output_lines[-1][:100]  # Last line, truncated

        return info

    def get_startup_timeout(self) -> int:
        """
        Get the timeout for agent startup in seconds.

        Returns:
            Timeout in seconds (default: 30)
        """
        return self.agent_config.get("startup_timeout", 30)

    def get_task_timeout(self) -> int:
        """
        Get the timeout for task execution in seconds.

        Returns:
            Timeout in seconds (default: 3600, i.e., 1 hour)
        """
        return self.config.get("timeout_seconds", 3600)

    def should_auto_commit(self) -> bool:
        """
        Check if the agent should auto-commit changes.

        Returns:
            True if auto-commit is enabled
        """
        return self.agent_config.get("auto_commits", False)

    def get_model(self) -> Optional[str]:
        """
        Get the model identifier being used by this agent.

        Returns:
            Model name/ID, or None if not specified
        """
        return self.agent_config.get("model")


class SimplePatternAdapter(BaseAgentAdapter):
    """
    Base class for adapters that use regex patterns to parse output.

    Subclasses should define output_patterns in their __init__.
    """

    def __init__(self, agent_id: str, config: Dict[str, Any]):
        super().__init__(agent_id, config)
        self.output_patterns: Dict[str, str] = {}

    def parse_output(self, output: str) -> Optional[Dict[str, Any]]:
        """
        Parse output using predefined regex patterns.

        Args:
            output: A single line of agent output

        Returns:
            Event dictionary or None
        """
        for event_type, pattern in self.output_patterns.items():
            match = re.search(pattern, output)
            if match:
                # If pattern has groups, use the first group as data
                data = match.group(1) if match.groups() else output
                return {"type": event_type, "data": data.strip()}

        return None
