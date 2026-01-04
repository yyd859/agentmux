"""Progress tracking and monitoring."""

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional

from ..core.agent_manager import AgentManager, AgentStatus, AgentWorker
from .git_analyzer import GitAnalyzer


class AgentState(Enum):
    """Agent state enumeration."""

    ACTIVE = "active"
    IDLE = "idle"
    STUCK = "stuck"
    ERROR = "error"
    STOPPED = "stopped"


@dataclass
class AgentProgress:
    """Progress information for a single agent."""

    agent_id: str
    state: AgentState
    current_task: str = ""
    completed_tasks: int = 0
    total_tasks: int = 0
    files_modified: List[str] = field(default_factory=list)
    commits_made: int = 0
    last_activity: Optional[datetime] = None
    uptime_seconds: float = 0.0


@dataclass
class ProgressReport:
    """Overall progress report for all agents."""

    timestamp: datetime
    overall_progress: float  # 0-100
    agents: Dict[str, AgentProgress] = field(default_factory=dict)
    conflicts: List[str] = field(default_factory=list)
    estimated_completion: Optional[datetime] = None
    total_commits: int = 0
    total_files_modified: int = 0


class ProgressTracker:
    """
    Tracks progress of all agents.

    Features:
    - Collect agent progress periodically
    - Analyze Git commits
    - Detect stuck agents
    - Generate progress reports
    """

    def __init__(
        self,
        agent_manager: AgentManager,
        workspace_root: str,
        check_interval: int = 900,  # 15 minutes
    ):
        """
        Initialize progress tracker.

        Args:
            agent_manager: Reference to agent manager
            workspace_root: Workspace root directory
            check_interval: Progress check interval in seconds
        """
        self.agent_manager = agent_manager
        self.workspace_root = workspace_root
        self.check_interval = check_interval

        self.git_analyzer = GitAnalyzer(workspace_root)

        # Progress history
        self.progress_history: List[ProgressReport] = []
        self.max_history = 100

        # Task tracking
        self.agent_tasks: Dict[str, int] = {}  # agent_id -> total tasks

        # Last check time
        self.last_check_time: Optional[datetime] = None

        # Monitoring task
        self._monitoring_task: Optional[asyncio.Task] = None

    async def start_monitoring(self) -> None:
        """Start the progress monitoring loop."""
        if self._monitoring_task and not self._monitoring_task.done():
            return

        self._monitoring_task = asyncio.create_task(self._monitoring_loop())

    async def stop_monitoring(self) -> None:
        """Stop the progress monitoring loop."""
        if self._monitoring_task:
            self._monitoring_task.cancel()
            try:
                await self._monitoring_task
            except asyncio.CancelledError:
                pass

    async def _monitoring_loop(self) -> None:
        """Main monitoring loop - runs every check_interval seconds."""
        while True:
            try:
                await asyncio.sleep(self.check_interval)
                report = await self.collect_progress()
                await self._emit_progress_report(report)

            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Error in monitoring loop: {e}")

    async def collect_progress(self) -> ProgressReport:
        """
        Collect current progress from all agents.

        Returns:
            ProgressReport with current status
        """
        agents_progress = {}
        total_commits = 0
        all_files_modified = set()

        # Collect progress from each agent
        for agent_id, worker in self.agent_manager.get_all_agents().items():
            progress = await self._get_agent_progress(worker)
            agents_progress[agent_id] = progress

            total_commits += progress.commits_made
            all_files_modified.update(progress.files_modified)

        # Analyze Git commits
        recent_commits = await self.git_analyzer.get_recent_commits(since=self.last_check_time)
        total_commits += len(recent_commits)

        # Detect conflicts
        conflicts = await self.git_analyzer.detect_conflicts()

        # Calculate overall progress
        overall_progress = self._calculate_overall_progress(agents_progress)

        # Estimate completion
        estimated_completion = self._estimate_completion(overall_progress)

        # Create report
        report = ProgressReport(
            timestamp=datetime.now(),
            overall_progress=overall_progress,
            agents=agents_progress,
            conflicts=conflicts,
            estimated_completion=estimated_completion,
            total_commits=total_commits,
            total_files_modified=len(all_files_modified),
        )

        # Save to history
        self._add_to_history(report)

        # Update last check time
        self.last_check_time = datetime.now()

        return report

    async def _get_agent_progress(self, worker: AgentWorker) -> AgentProgress:
        """
        Get progress for a single agent.

        Args:
            worker: AgentWorker instance

        Returns:
            AgentProgress object
        """
        # Get progress info from adapter
        progress_info = worker.get_progress()

        # Determine state
        state = self._determine_agent_state(worker)

        # Get task counts
        completed = len(worker.completed_tasks)
        total = self.agent_tasks.get(worker.agent_id, 0)

        # Last activity
        last_activity = None
        if worker.last_activity_time:
            last_activity = datetime.fromtimestamp(worker.last_activity_time)

        return AgentProgress(
            agent_id=worker.agent_id,
            state=state,
            current_task=progress_info.current_task,
            completed_tasks=completed,
            total_tasks=total,
            files_modified=progress_info.files_modified,
            commits_made=progress_info.commits_made,
            last_activity=last_activity,
            uptime_seconds=worker.get_uptime(),
        )

    def _determine_agent_state(self, worker: AgentWorker) -> AgentState:
        """
        Determine the current state of an agent.

        Args:
            worker: AgentWorker instance

        Returns:
            AgentState enum
        """
        if worker.status == AgentStatus.ERROR:
            return AgentState.ERROR

        if worker.status == AgentStatus.STOPPED:
            return AgentState.STOPPED

        # Check if stuck (no activity for 10 minutes)
        last_activity_age = worker.get_last_activity_age()
        if last_activity_age > 600:  # 10 minutes
            return AgentState.STUCK

        if worker.current_task:
            return AgentState.ACTIVE

        return AgentState.IDLE

    def _calculate_overall_progress(self, agents_progress: Dict[str, AgentProgress]) -> float:
        """
        Calculate overall progress percentage.

        Args:
            agents_progress: Dictionary of agent progress

        Returns:
            Progress percentage (0-100)
        """
        if not agents_progress:
            return 0.0

        total_tasks = sum(p.total_tasks for p in agents_progress.values())
        completed_tasks = sum(p.completed_tasks for p in agents_progress.values())

        if total_tasks == 0:
            return 0.0

        return (completed_tasks / total_tasks) * 100

    def _estimate_completion(self, current_progress: float) -> Optional[datetime]:
        """
        Estimate completion time based on progress rate.

        Args:
            current_progress: Current progress percentage

        Returns:
            Estimated completion datetime or None if cannot estimate
        """
        if current_progress >= 100:
            return datetime.now()

        if len(self.progress_history) < 2:
            return None

        # Calculate progress rate from history
        recent_reports = self.progress_history[-10:]  # Last 10 reports
        if len(recent_reports) < 2:
            return None

        first_report = recent_reports[0]
        last_report = recent_reports[-1]

        progress_delta = last_report.overall_progress - first_report.overall_progress
        time_delta = (last_report.timestamp - first_report.timestamp).total_seconds()

        if progress_delta <= 0 or time_delta <= 0:
            return None

        # Calculate progress rate (% per second)
        progress_rate = progress_delta / time_delta

        # Calculate remaining time
        remaining_progress = 100 - current_progress
        remaining_seconds = remaining_progress / progress_rate

        return datetime.now().fromtimestamp(datetime.now().timestamp() + remaining_seconds)

    def _add_to_history(self, report: ProgressReport) -> None:
        """
        Add report to history, maintaining max size.

        Args:
            report: Report to add
        """
        self.progress_history.append(report)
        if len(self.progress_history) > self.max_history:
            self.progress_history.pop(0)

    async def _emit_progress_report(self, report: ProgressReport) -> None:
        """
        Emit progress report (to message bus in future).

        Args:
            report: Progress report
        """
        # Future: send to message bus
        # For now, just print a summary
        print(f"\n=== Progress Report at {report.timestamp.strftime('%H:%M:%S')} ===")
        print(f"Overall Progress: {report.overall_progress:.1f}%")
        print(f"Total Commits: {report.total_commits}")
        print(f"Files Modified: {report.total_files_modified}")

        if report.conflicts:
            print(f"Conflicts: {len(report.conflicts)} files")

        for agent_id, progress in report.agents.items():
            print(
                f"  {agent_id}: {progress.state.value} - "
                f"{progress.completed_tasks}/{progress.total_tasks} tasks"
            )

    def set_agent_tasks(self, agent_id: str, total_tasks: int) -> None:
        """
        Set total number of tasks for an agent.

        Args:
            agent_id: Agent ID
            total_tasks: Total number of tasks
        """
        self.agent_tasks[agent_id] = total_tasks

    def get_latest_report(self) -> Optional[ProgressReport]:
        """
        Get the most recent progress report.

        Returns:
            Latest ProgressReport or None if no reports yet
        """
        if self.progress_history:
            return self.progress_history[-1]
        return None

    def get_progress_history(self, limit: int = 10) -> List[ProgressReport]:
        """
        Get recent progress reports.

        Args:
            limit: Maximum number of reports to return

        Returns:
            List of ProgressReport objects
        """
        return self.progress_history[-limit:]
