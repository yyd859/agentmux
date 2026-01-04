"""Dashboard for displaying progress."""

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table

from ..monitoring.progress_tracker import AgentState, ProgressReport


class Dashboard:
    """
    Terminal dashboard for displaying orchestration progress.

    Uses Rich library for beautiful terminal output.
    """

    def __init__(self):
        """Initialize dashboard."""
        self.console = Console()

    def display(self, report: ProgressReport) -> None:
        """
        Display a progress report.

        Args:
            report: Progress report to display
        """
        # Create layout
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body"),
            Layout(name="footer", size=3),
        )

        # Header
        layout["header"].update(
            Panel(
                f"[bold]AgentMux Dashboard[/bold] | Progress: {report.overall_progress:.1f}%",
                style="bold blue",
            )
        )

        # Body - Agent table
        agents_table = self._create_agents_table(report)
        layout["body"].update(agents_table)

        # Footer
        footer_text = (
            f"Commits: {report.total_commits} | "
            f"Files Modified: {report.total_files_modified}"
        )
        if report.conflicts:
            footer_text += f" | [red]Conflicts: {len(report.conflicts)}[/red]"

        layout["footer"].update(Panel(footer_text, style="bold green"))

        # Display
        self.console.print(layout)

    def display_live(self, report_generator, update_interval: int = 5):
        """
        Display live updating dashboard.

        Args:
            report_generator: Async generator yielding ProgressReports
            update_interval: Update interval in seconds
        """
        with Live(self._generate_layout(None), refresh_per_second=1 / update_interval) as live:
            for report in report_generator:
                layout = self._generate_layout(report)
                live.update(layout)

    def _generate_layout(self, report: ProgressReport) -> Layout:
        """
        Generate layout for a report.

        Args:
            report: Progress report

        Returns:
            Rich Layout object
        """
        layout = Layout()
        layout.split_column(
            Layout(name="header", size=3),
            Layout(name="body"),
            Layout(name="footer", size=3),
        )

        if report:
            # Header
            layout["header"].update(
                Panel(
                    f"[bold]AgentMux Dashboard[/bold] | Progress: {report.overall_progress:.1f}%",
                    style="bold blue",
                )
            )

            # Body
            agents_table = self._create_agents_table(report)
            layout["body"].update(agents_table)

            # Footer
            footer_text = (
                f"Commits: {report.total_commits} | "
                f"Files Modified: {report.total_files_modified}"
            )
            if report.conflicts:
                footer_text += f" | [red]Conflicts: {len(report.conflicts)}[/red]"

            layout["footer"].update(Panel(footer_text, style="bold green"))
        else:
            layout["header"].update(Panel("[bold]AgentMux Dashboard[/bold]", style="bold blue"))
            layout["body"].update(Panel("Waiting for data...", style="dim"))
            layout["footer"].update(Panel("", style="bold green"))

        return layout

    def _create_agents_table(self, report: ProgressReport) -> Table:
        """
        Create table showing agent status.

        Args:
            report: Progress report

        Returns:
            Rich Table object
        """
        table = Table(title="Agents Status", show_header=True, header_style="bold magenta")

        table.add_column("Agent ID", style="cyan", no_wrap=True)
        table.add_column("State", style="magenta")
        table.add_column("Current Task", style="green")
        table.add_column("Progress", style="yellow")
        table.add_column("Files", justify="right")
        table.add_column("Commits", justify="right")

        for agent_id, progress in report.agents.items():
            # State with emoji
            state_emoji = {
                AgentState.ACTIVE: "🟢",
                AgentState.IDLE: "🟡",
                AgentState.STUCK: "🔴",
                AgentState.ERROR: "❌",
                AgentState.STOPPED: "⚪",
            }.get(progress.state, "⚪")

            state_str = f"{state_emoji} {progress.state.value}"

            # Current task (truncated)
            current_task = progress.current_task[:40] if progress.current_task else "-"

            # Progress
            if progress.total_tasks > 0:
                progress_pct = (progress.completed_tasks / progress.total_tasks) * 100
                progress_str = f"{progress.completed_tasks}/{progress.total_tasks} ({progress_pct:.0f}%)"
            else:
                progress_str = "-"

            table.add_row(
                agent_id,
                state_str,
                current_task,
                progress_str,
                str(len(progress.files_modified)),
                str(progress.commits_made),
            )

        return table

    def print_summary(self, report: ProgressReport) -> None:
        """
        Print a brief summary of the report.

        Args:
            report: Progress report
        """
        from ..monitoring.reporter import ProgressReporter

        summary = ProgressReporter.format_summary(report)
        self.console.print(f"[bold]{summary}[/bold]")

    def print_error(self, message: str) -> None:
        """
        Print an error message.

        Args:
            message: Error message
        """
        self.console.print(f"[bold red]Error:[/bold red] {message}")

    def print_warning(self, message: str) -> None:
        """
        Print a warning message.

        Args:
            message: Warning message
        """
        self.console.print(f"[bold yellow]Warning:[/bold yellow] {message}")

    def print_success(self, message: str) -> None:
        """
        Print a success message.

        Args:
            message: Success message
        """
        self.console.print(f"[bold green]Success:[/bold green] {message}")
