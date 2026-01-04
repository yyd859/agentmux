"""Main orchestrator - coordinates all subsystems."""

import asyncio
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional

from ..communication.message_bus import MessageBus
from ..communication.protocol import (
    AgentEvent,
    EventType,
    ProgressEvent,
    SystemEvent,
)
from ..coordination.file_lock import FileLockManager
from ..coordination.workspace import WorkspaceManager
from ..monitoring.progress_tracker import ProgressTracker
from .agent_manager import AgentManager
from .config import OrchestratorConfig


class OrchestratorState(Enum):
    """Orchestrator state enumeration."""

    IDLE = "idle"
    INITIALIZING = "initializing"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPING = "stopping"
    STOPPED = "stopped"
    ERROR = "error"


class Orchestrator:
    """
    Main orchestrator - the brain of AgentMux.

    Coordinates:
    - Agent lifecycle management
    - Task distribution
    - Resource coordination
    - Progress monitoring
    - Event communication
    """

    def __init__(self, config: OrchestratorConfig):
        """
        Initialize orchestrator.

        Args:
            config: Orchestrator configuration
        """
        self.config = config
        self.state = OrchestratorState.IDLE

        # Subsystems (initialized in _initialize)
        self.agent_manager: Optional[AgentManager] = None
        self.workspace_manager: Optional[WorkspaceManager] = None
        self.file_lock_manager: Optional[FileLockManager] = None
        self.progress_tracker: Optional[ProgressTracker] = None
        self.message_bus: Optional[MessageBus] = None

        # Event loop
        self.loop: Optional[asyncio.AbstractEventLoop] = None

        # Background tasks
        self._health_check_task: Optional[asyncio.Task] = None

    async def initialize(self) -> None:
        """
        Initialize all subsystems.

        Raises:
            RuntimeError: If initialization fails
        """
        if self.state != OrchestratorState.IDLE:
            raise RuntimeError(f"Cannot initialize from state {self.state.value}")

        self.state = OrchestratorState.INITIALIZING

        try:
            # Create workspace directory if needed
            workspace_root = Path(self.config.project.root)
            workspace_root.mkdir(parents=True, exist_ok=True)

            # Initialize message bus first (other systems may use it)
            self.message_bus = MessageBus()
            await self._publish_event(
                EventType.SYSTEM_STARTED,
                SystemEvent(level="info", message="Orchestrator initializing"),
            )

            # Initialize workspace manager
            self.workspace_manager = WorkspaceManager(self.config)
            self.workspace_manager.create_workspace_directories()

            # Validate workspace configuration
            warnings = self.workspace_manager.validate_file_assignments()
            for warning in warnings:
                await self._publish_event(
                    EventType.SYSTEM_WARNING,
                    SystemEvent(level="warning", message=warning),
                )

            # Initialize file lock manager
            self.file_lock_manager = FileLockManager(
                workspace_root=str(workspace_root),
                lock_timeout=self.config.coordination.lock_timeout_seconds,
            )

            # Load existing locks from disk (recovery)
            await self.file_lock_manager.load_locks_from_disk()

            # Initialize agent manager
            self.agent_manager = AgentManager()
            self.agent_manager.create_agents(self.config.agents)

            # Initialize progress tracker
            self.progress_tracker = ProgressTracker(
                agent_manager=self.agent_manager,
                workspace_root=str(workspace_root),
                check_interval=self.config.monitoring.interval_seconds,
            )

            # Setup event handlers
            self._setup_event_handlers()

            self.state = OrchestratorState.IDLE

            await self._publish_event(
                EventType.SYSTEM_STARTED,
                SystemEvent(
                    level="info",
                    message=f"Orchestrator initialized with {len(self.config.agents)} agents",
                ),
            )

        except Exception as e:
            self.state = OrchestratorState.ERROR
            await self._publish_event(
                EventType.SYSTEM_ERROR,
                SystemEvent(level="error", message=f"Initialization failed: {e}"),
            )
            raise

    async def start(self) -> None:
        """
        Start the orchestration system.

        This starts all agents and begins monitoring.
        """
        if self.state not in (OrchestratorState.IDLE,):
            raise RuntimeError(f"Cannot start from state {self.state.value}")

        self.state = OrchestratorState.RUNNING

        try:
            # Start all agents
            await self.agent_manager.start_all()

            # Publish agent started events
            for agent_id in self.agent_manager.get_all_agents():
                await self._publish_event(
                    EventType.AGENT_STARTED,
                    AgentEvent(agent_id=agent_id, status="running", message="Agent started"),
                )

            # Start progress monitoring
            if self.config.monitoring.progress_reports:
                await self.progress_tracker.start_monitoring()

            # Start health check loop
            self._health_check_task = asyncio.create_task(self._health_check_loop())

            await self._publish_event(
                EventType.SYSTEM_STARTED,
                SystemEvent(level="info", message="All agents started successfully"),
            )

        except Exception as e:
            self.state = OrchestratorState.ERROR
            await self._publish_event(
                EventType.SYSTEM_ERROR,
                SystemEvent(level="error", message=f"Failed to start: {e}"),
            )
            raise

    async def stop(self, timeout: int = 30) -> None:
        """
        Stop the orchestration system gracefully.

        Args:
            timeout: Timeout for stopping each component
        """
        if self.state == OrchestratorState.STOPPED:
            return

        self.state = OrchestratorState.STOPPING

        try:
            # Stop health check loop
            if self._health_check_task:
                self._health_check_task.cancel()
                try:
                    await self._health_check_task
                except asyncio.CancelledError:
                    pass

            # Stop progress monitoring
            if self.progress_tracker:
                await self.progress_tracker.stop_monitoring()

            # Stop all agents
            if self.agent_manager:
                await self.agent_manager.stop_all(timeout=timeout)

                # Publish agent stopped events
                for agent_id in self.agent_manager.get_all_agents():
                    await self._publish_event(
                        EventType.AGENT_STOPPED,
                        AgentEvent(agent_id=agent_id, status="stopped", message="Agent stopped"),
                    )

            # Release all locks
            if self.file_lock_manager:
                await self.file_lock_manager.clear_all_locks()

            self.state = OrchestratorState.STOPPED

            await self._publish_event(
                EventType.SYSTEM_STOPPED,
                SystemEvent(level="info", message="Orchestrator stopped"),
            )

        except Exception as e:
            self.state = OrchestratorState.ERROR
            await self._publish_event(
                EventType.SYSTEM_ERROR,
                SystemEvent(level="error", message=f"Error during shutdown: {e}"),
            )
            raise

    async def pause(self) -> None:
        """Pause the orchestration (keep agents running but stop new tasks)."""
        if self.state != OrchestratorState.RUNNING:
            return

        self.state = OrchestratorState.PAUSED
        await self._publish_event(
            EventType.SYSTEM_WARNING,
            SystemEvent(level="info", message="Orchestrator paused"),
        )

    async def resume(self) -> None:
        """Resume orchestration from paused state."""
        if self.state != OrchestratorState.PAUSED:
            return

        self.state = OrchestratorState.RUNNING
        await self._publish_event(
            EventType.SYSTEM_STARTED,
            SystemEvent(level="info", message="Orchestrator resumed"),
        )

    async def get_status(self) -> Dict:
        """
        Get current status of the orchestration system.

        Returns:
            Status dictionary
        """
        status = {
            "state": self.state.value,
            "project": self.config.project.name,
            "agents": {},
        }

        if self.agent_manager:
            health = self.agent_manager.get_health_status()
            for agent_id, is_healthy in health.items():
                agent = self.agent_manager.get_agent(agent_id)
                if agent:
                    status["agents"][agent_id] = {
                        "healthy": is_healthy,
                        "status": agent.status.value,
                        "uptime": agent.get_uptime(),
                    }

        if self.progress_tracker:
            latest_report = self.progress_tracker.get_latest_report()
            if latest_report:
                status["progress"] = latest_report.overall_progress
                status["total_commits"] = latest_report.total_commits

        return status

    def _setup_event_handlers(self) -> None:
        """Setup event handlers for the message bus."""
        # Subscribe to agent events
        self.message_bus.subscribe(EventType.AGENT_FAILED.value, self._on_agent_failed)
        self.message_bus.subscribe(EventType.AGENT_STUCK.value, self._on_agent_stuck)

        # Subscribe to file conflict events
        self.message_bus.subscribe(EventType.FILE_CONFLICT.value, self._on_file_conflict)

    async def _on_agent_failed(self, message) -> None:
        """
        Handle agent failure event.

        Args:
            message: Message containing failure details
        """
        agent_id = message.data.agent_id if hasattr(message.data, "agent_id") else "unknown"

        print(f"Agent {agent_id} failed, attempting restart...")

        try:
            await self.agent_manager.restart_agent(agent_id)
        except Exception as e:
            print(f"Failed to restart agent {agent_id}: {e}")

    async def _on_agent_stuck(self, message) -> None:
        """
        Handle agent stuck event.

        Args:
            message: Message containing stuck agent details
        """
        agent_id = message.data.agent_id if hasattr(message.data, "agent_id") else "unknown"

        print(f"Agent {agent_id} appears stuck, attempting restart...")

        try:
            await self.agent_manager.restart_agent(agent_id)
        except Exception as e:
            print(f"Failed to restart stuck agent {agent_id}: {e}")

    async def _on_file_conflict(self, message) -> None:
        """
        Handle file conflict event.

        Args:
            message: Message containing conflict details
        """
        print(f"File conflict detected: {message.data}")

        # Future: implement conflict resolution strategies

    async def _health_check_loop(self) -> None:
        """Continuous health check loop."""
        while self.state == OrchestratorState.RUNNING:
            try:
                await asyncio.sleep(60)  # Check every minute

                # Get health status
                health = self.agent_manager.get_health_status()

                # Publish health events for unhealthy agents
                for agent_id, is_healthy in health.items():
                    if not is_healthy:
                        await self._publish_event(
                            EventType.AGENT_FAILED,
                            AgentEvent(
                                agent_id=agent_id,
                                status="failed",
                                message="Health check failed",
                            ),
                        )

            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"Error in health check loop: {e}")

    async def _publish_event(self, event_type: EventType, data) -> None:
        """
        Publish an event to the message bus.

        Args:
            event_type: Type of event
            data: Event data
        """
        if self.message_bus:
            await self.message_bus.publish(event_type.value, data, sender="orchestrator")

    @classmethod
    async def from_config_file(cls, config_path: str) -> "Orchestrator":
        """
        Create and initialize orchestrator from a configuration file.

        Args:
            config_path: Path to configuration file

        Returns:
            Initialized Orchestrator instance
        """
        from .config import ConfigManager

        config = ConfigManager.load_from_file(config_path)
        orchestrator = cls(config)
        await orchestrator.initialize()
        return orchestrator
