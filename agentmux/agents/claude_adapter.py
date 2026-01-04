"""Claude Code agent adapter."""

from typing import Any, Dict, List

from .base import SimplePatternAdapter, Task


class ClaudeAdapter(SimplePatternAdapter):
    """Adapter for Claude Code CLI tool."""

    def __init__(self, agent_id: str, config: Dict[str, Any]):
        super().__init__(agent_id, config)

        # Define output patterns for Claude Code
        # These patterns match common output formats from Claude Code
        self.output_patterns = {
            "file_created": r"(?:Created|Writing new file):\s*(.+)",
            "file_modified": r"(?:Modified|Editing):\s*(.+)",
            "task_completed": r"✓\s*(.+)",
            "error": r"(?:Error|Failed):\s*(.+)",
            "thinking": r"<thinking>",
            "tool_use": r"<invoke name=\"(\w+)\">",
        }

    def build_command(self) -> List[str]:
        """
        Build command to start Claude Code.

        Returns:
            Command list for subprocess execution
        """
        cmd = [
            self.executable or "claude",
            "code",
            "--workspace",
            self.working_directory,
        ]

        # Add API key if provided in environment
        api_key = self.environment.get("ANTHROPIC_API_KEY")
        if api_key:
            # Note: Claude Code typically reads from environment variables,
            # so we don't need to pass it as a command-line argument
            pass

        # Add model if specified
        model = self.get_model()
        if model:
            cmd.extend(["--model", model])

        # Add any additional config options
        max_tokens = self.agent_config.get("max_tokens")
        if max_tokens:
            cmd.extend(["--max-tokens", str(max_tokens)])

        return cmd

    def format_task(self, task: Task) -> str:
        """
        Format a task into a prompt for Claude Code.

        Args:
            task: Task to execute

        Returns:
            Formatted prompt string
        """
        prompt_parts = []

        # Task title and description
        prompt_parts.append(f"# {task.title}\n")
        prompt_parts.append(f"{task.description}\n")

        # Files to work on
        if task.files:
            prompt_parts.append("\n## Files to modify:")
            for file in task.files:
                prompt_parts.append(f"- {file}")
            prompt_parts.append("")

        # Requirements
        if task.requirements:
            prompt_parts.append("\n## Requirements:")
            for req in task.requirements:
                prompt_parts.append(f"- {req}")
            prompt_parts.append("")

        # Module context
        if task.assigned_module:
            prompt_parts.append(f"\n## Module: {task.assigned_module}\n")

        # Dependencies note
        if task.dependencies:
            prompt_parts.append(
                f"\n## Note: This task depends on: {', '.join(task.dependencies)}\n"
            )

        return "\n".join(prompt_parts)

    def should_auto_commit(self) -> bool:
        """
        Claude Code can auto-commit if configured.

        Returns:
            True if auto-commits are enabled
        """
        # Default to False for Claude Code to give orchestrator control
        return self.agent_config.get("auto_commits", False)
