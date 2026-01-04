"""Codex/OpenAI agent adapter."""

from typing import Any, Dict, List

from .base import SimplePatternAdapter, Task


class CodexAdapter(SimplePatternAdapter):
    """
    Adapter for Codex CLI or similar OpenAI-based coding agents.

    Note: This is a placeholder implementation. Adjust based on the
    actual CLI tool you're using (e.g., OpenAI's code interpreter,
    or a custom wrapper around the OpenAI API).
    """

    def __init__(self, agent_id: str, config: Dict[str, Any]):
        super().__init__(agent_id, config)

        # Define output patterns (adjust based on actual tool)
        self.output_patterns = {
            "file_created": r"Created:\s*(.+)",
            "file_modified": r"Modified:\s*(.+)",
            "task_completed": r"Done:\s*(.+)",
            "error": r"ERROR:\s*(.+)",
        }

    def build_command(self) -> List[str]:
        """
        Build command to start Codex agent.

        Returns:
            Command list for subprocess execution
        """
        cmd = [self.executable or "codex"]

        # Add model if specified
        model = self.get_model()
        if model:
            cmd.extend(["--model", model])

        # Add workspace
        cmd.extend(["--workspace", self.working_directory])

        return cmd

    def format_task(self, task: Task) -> str:
        """
        Format a task for Codex agent.

        Args:
            task: Task to execute

        Returns:
            Formatted task string
        """
        prompt = f"{task.title}\n\n{task.description}\n"

        if task.files:
            prompt += f"\nFiles: {', '.join(task.files)}\n"

        if task.requirements:
            prompt += "\nRequirements:\n"
            for req in task.requirements:
                prompt += f"- {req}\n"

        return prompt

    def should_auto_commit(self) -> bool:
        """
        Whether Codex should auto-commit.

        Returns:
            True if auto-commits are enabled
        """
        return self.agent_config.get("auto_commits", False)
