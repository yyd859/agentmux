"""Aider agent adapter."""

from typing import Any, Dict, List

from .base import SimplePatternAdapter, Task


class AiderAdapter(SimplePatternAdapter):
    """Adapter for Aider CLI tool."""

    def __init__(self, agent_id: str, config: Dict[str, Any]):
        super().__init__(agent_id, config)

        # Define output patterns for Aider
        self.output_patterns = {
            "file_modified": r"Applied edit to\s+(.+)",
            "file_created": r"Added\s+(.+)",
            "commit": r"Commit\s+[a-f0-9]+",
            "error": r"Error:\s*(.+)",
            "search": r"Searching for\s+(.+)",
        }

    def build_command(self) -> List[str]:
        """
        Build command to start Aider.

        Returns:
            Command list for subprocess execution
        """
        cmd = [self.executable or "aider"]

        # Aider options
        cmd.append("--yes")  # Auto-confirm prompts

        # Model selection
        model = self.get_model()
        if model:
            cmd.extend(["--model", model])

        # Auto-commits controlled by config
        if not self.should_auto_commit():
            cmd.append("--no-auto-commits")

        # Working directory will be set via cwd in subprocess

        return cmd

    def format_task(self, task: Task) -> str:
        """
        Format a task for Aider.

        Aider uses a /ask command for requests.

        Args:
            task: Task to execute

        Returns:
            Formatted command string
        """
        # Aider command format
        prompt = f"/ask {task.description}"

        # Add file context if specified
        if task.files:
            prompt += f"\n\nFocus on these files: {', '.join(task.files)}"

        # Add requirements
        if task.requirements:
            prompt += "\n\nRequirements:\n"
            for req in task.requirements:
                prompt += f"- {req}\n"

        return prompt

    def should_auto_commit(self) -> bool:
        """
        Aider can auto-commit changes.

        Returns:
            True if auto-commits are enabled
        """
        return self.agent_config.get("auto_commits", False)
