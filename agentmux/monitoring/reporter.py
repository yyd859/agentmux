"""Progress report generation and formatting."""

from datetime import datetime
from typing import Dict, List

from .progress_tracker import AgentProgress, AgentState, ProgressReport


class ProgressReporter:
    """
    Generates formatted progress reports.

    Supports multiple output formats:
    - Plain text
    - JSON
    - Markdown
    """

    @staticmethod
    def format_text(report: ProgressReport) -> str:
        """
        Format progress report as plain text.

        Args:
            report: Progress report to format

        Returns:
            Formatted text string
        """
        lines = []

        # Header
        lines.append("=" * 70)
        lines.append(f"AgentMux Progress Report - {report.timestamp.strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append("=" * 70)
        lines.append("")

        # Overall progress
        lines.append(f"Overall Progress: {report.overall_progress:.1f}%")
        progress_bar = ProgressReporter._create_progress_bar(report.overall_progress)
        lines.append(progress_bar)
        lines.append("")

        # Statistics
        lines.append("Statistics:")
        lines.append(f"  Total Commits: {report.total_commits}")
        lines.append(f"  Files Modified: {report.total_files_modified}")

        if report.estimated_completion:
            eta = report.estimated_completion.strftime("%Y-%m-%d %H:%M:%S")
            lines.append(f"  Estimated Completion: {eta}")

        lines.append("")

        # Agent status
        lines.append("Agent Status:")
        lines.append("-" * 70)

        for agent_id, progress in report.agents.items():
            lines.append(f"\n{agent_id}:")
            lines.append(f"  State: {ProgressReporter._format_state(progress.state)}")
            lines.append(
                f"  Tasks: {progress.completed_tasks}/{progress.total_tasks} "
                f"({ProgressReporter._calculate_percentage(progress.completed_tasks, progress.total_tasks):.1f}%)"
            )

            if progress.current_task:
                lines.append(f"  Current: {progress.current_task[:60]}...")

            lines.append(f"  Files Modified: {len(progress.files_modified)}")
            lines.append(f"  Commits: {progress.commits_made}")

            if progress.last_activity:
                age = (datetime.now() - progress.last_activity).total_seconds()
                lines.append(f"  Last Activity: {ProgressReporter._format_duration(age)} ago")

            uptime = ProgressReporter._format_duration(progress.uptime_seconds)
            lines.append(f"  Uptime: {uptime}")

        # Conflicts
        if report.conflicts:
            lines.append("")
            lines.append(f"Conflicts ({len(report.conflicts)}):")
            lines.append("-" * 70)
            for conflict_file in report.conflicts:
                lines.append(f"  - {conflict_file}")

        lines.append("")
        lines.append("=" * 70)

        return "\n".join(lines)

    @staticmethod
    def format_json(report: ProgressReport) -> Dict:
        """
        Format progress report as JSON-serializable dictionary.

        Args:
            report: Progress report to format

        Returns:
            Dictionary representation
        """
        return {
            "timestamp": report.timestamp.isoformat(),
            "overall_progress": report.overall_progress,
            "total_commits": report.total_commits,
            "total_files_modified": report.total_files_modified,
            "estimated_completion": (
                report.estimated_completion.isoformat() if report.estimated_completion else None
            ),
            "agents": {
                agent_id: {
                    "state": progress.state.value,
                    "current_task": progress.current_task,
                    "completed_tasks": progress.completed_tasks,
                    "total_tasks": progress.total_tasks,
                    "files_modified": progress.files_modified,
                    "commits_made": progress.commits_made,
                    "last_activity": (
                        progress.last_activity.isoformat() if progress.last_activity else None
                    ),
                    "uptime_seconds": progress.uptime_seconds,
                }
                for agent_id, progress in report.agents.items()
            },
            "conflicts": report.conflicts,
        }

    @staticmethod
    def format_markdown(report: ProgressReport) -> str:
        """
        Format progress report as Markdown.

        Args:
            report: Progress report to format

        Returns:
            Markdown string
        """
        lines = []

        # Header
        lines.append(f"# AgentMux Progress Report")
        lines.append(f"*{report.timestamp.strftime('%Y-%m-%d %H:%M:%S')}*\n")

        # Overall progress
        lines.append(f"## Overall Progress: {report.overall_progress:.1f}%\n")

        # Statistics
        lines.append("## Statistics\n")
        lines.append(f"- **Total Commits:** {report.total_commits}")
        lines.append(f"- **Files Modified:** {report.total_files_modified}")

        if report.estimated_completion:
            eta = report.estimated_completion.strftime("%Y-%m-%d %H:%M:%S")
            lines.append(f"- **Estimated Completion:** {eta}")

        lines.append("")

        # Agent status table
        lines.append("## Agent Status\n")
        lines.append("| Agent ID | State | Tasks | Progress | Files | Commits |")
        lines.append("|----------|-------|-------|----------|-------|---------|")

        for agent_id, progress in report.agents.items():
            state_emoji = {
                AgentState.ACTIVE: "🟢",
                AgentState.IDLE: "🟡",
                AgentState.STUCK: "🔴",
                AgentState.ERROR: "❌",
                AgentState.STOPPED: "⚪",
            }.get(progress.state, "⚪")

            task_progress = ProgressReporter._calculate_percentage(
                progress.completed_tasks, progress.total_tasks
            )

            lines.append(
                f"| {agent_id} | {state_emoji} {progress.state.value} | "
                f"{progress.completed_tasks}/{progress.total_tasks} | "
                f"{task_progress:.1f}% | {len(progress.files_modified)} | "
                f"{progress.commits_made} |"
            )

        lines.append("")

        # Conflicts
        if report.conflicts:
            lines.append(f"## Conflicts ({len(report.conflicts)})\n")
            for conflict_file in report.conflicts:
                lines.append(f"- `{conflict_file}`")
            lines.append("")

        return "\n".join(lines)

    @staticmethod
    def format_summary(report: ProgressReport) -> str:
        """
        Format a brief summary of the progress report.

        Args:
            report: Progress report to summarize

        Returns:
            Summary string
        """
        active_agents = sum(
            1 for p in report.agents.values() if p.state == AgentState.ACTIVE
        )
        idle_agents = sum(1 for p in report.agents.values() if p.state == AgentState.IDLE)
        stuck_agents = sum(1 for p in report.agents.values() if p.state == AgentState.STUCK)
        error_agents = sum(1 for p in report.agents.values() if p.state == AgentState.ERROR)

        summary = (
            f"Progress: {report.overall_progress:.1f}% | "
            f"Agents: {active_agents} active, {idle_agents} idle"
        )

        if stuck_agents > 0:
            summary += f", {stuck_agents} stuck"
        if error_agents > 0:
            summary += f", {error_agents} error"

        if report.conflicts:
            summary += f" | Conflicts: {len(report.conflicts)}"

        return summary

    @staticmethod
    def _create_progress_bar(percentage: float, width: int = 50) -> str:
        """
        Create a text-based progress bar.

        Args:
            percentage: Progress percentage (0-100)
            width: Width of the progress bar in characters

        Returns:
            Progress bar string
        """
        filled = int(width * percentage / 100)
        empty = width - filled

        bar = "█" * filled + "░" * empty
        return f"[{bar}] {percentage:.1f}%"

    @staticmethod
    def _format_state(state: AgentState) -> str:
        """
        Format agent state with color/emoji.

        Args:
            state: Agent state

        Returns:
            Formatted state string
        """
        emoji_map = {
            AgentState.ACTIVE: "🟢",
            AgentState.IDLE: "🟡",
            AgentState.STUCK: "🔴",
            AgentState.ERROR: "❌",
            AgentState.STOPPED: "⚪",
        }

        emoji = emoji_map.get(state, "⚪")
        return f"{emoji} {state.value.upper()}"

    @staticmethod
    def _calculate_percentage(completed: int, total: int) -> float:
        """
        Calculate percentage.

        Args:
            completed: Completed count
            total: Total count

        Returns:
            Percentage (0-100)
        """
        if total == 0:
            return 0.0
        return (completed / total) * 100

    @staticmethod
    def _format_duration(seconds: float) -> str:
        """
        Format duration in seconds to human-readable string.

        Args:
            seconds: Duration in seconds

        Returns:
            Formatted string (e.g., "2h 30m")
        """
        if seconds < 60:
            return f"{int(seconds)}s"

        minutes = int(seconds // 60)
        if minutes < 60:
            return f"{minutes}m"

        hours = minutes // 60
        minutes = minutes % 60
        if hours < 24:
            return f"{hours}h {minutes}m"

        days = hours // 24
        hours = hours % 24
        return f"{days}d {hours}h"
