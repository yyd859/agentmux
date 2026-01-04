"""Agent process manager."""

import asyncio
import time
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional

from ..agents.aider_adapter import AiderAdapter
from ..agents.base import BaseAgentAdapter, ProgressInfo, Task
from ..agents.claude_adapter import ClaudeAdapter
from ..agents.codex_adapter import CodexAdapter
from .config import AgentConfig


class AgentStatus(Enum):
    """Agent status enumeration."""

    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    IDLE = "idle"
    WORKING = "working"
    ERROR = "error"
    STOPPING = "stopping"


class AgentWorker:
    """
    Manages a single agent process.

    Handles:
    - Process lifecycle (start/stop)
    - I/O communication
    - Output buffering and parsing
    - Task execution
    """

    def __init__(self, config: AgentConfig, adapter: BaseAgentAdapter):
        """
        Initialize agent worker.

        Args:
            config: Agent configuration
            adapter: Agent adapter instance
        """
        self.config = config
        self.adapter = adapter
        self.agent_id = config.agent_id

        # Process management
        self.process: Optional[asyncio.subprocess.Process] = None
        self.status = AgentStatus.STOPPED

        # Task tracking
        self.current_task: Optional[Task] = None
        self.completed_tasks: List[str] = []

        # Output buffering
        self.stdout_buffer: List[str] = []
        self.stderr_buffer: List[str] = []
        self.max_buffer_lines = 1000

        # Timing
        self.start_time: Optional[float] = None
        self.last_activity_time: Optional[float] = None

        # Background tasks
        self._stdout_task: Optional[asyncio.Task] = None
        self._stderr_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """
        Start the agent process.

        Raises:
            RuntimeError: If agent is already running
        """
        if self.status != AgentStatus.STOPPED:
            raise RuntimeError(f"Agent {self.agent_id} is already running")

        self.status = AgentStatus.STARTING

        try:
            # Build command
            command = self.adapter.build_command()

            # Start process
            self.process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self.config.working_directory,
                env={**self.adapter.environment},
            )

            self.start_time = time.time()
            self.last_activity_time = time.time()
            self.status = AgentStatus.RUNNING

            # Start output readers
            self._stdout_task = asyncio.create_task(self._read_stdout())
            self._stderr_task = asyncio.create_task(self._read_stderr())

        except Exception as e:
            self.status = AgentStatus.ERROR
            raise RuntimeError(f"Failed to start agent {self.agent_id}: {e}") from e

    async def stop(self, timeout: int = 30) -> None:
        """
        Stop the agent process gracefully.

        Args:
            timeout: Maximum time to wait for graceful shutdown (seconds)
        """
        if self.status == AgentStatus.STOPPED:
            return

        self.status = AgentStatus.STOPPING

        if self.process:
            # Send termination signal
            self.process.terminate()

            try:
                # Wait for process to exit
                await asyncio.wait_for(self.process.wait(), timeout=timeout)
            except asyncio.TimeoutError:
                # Force kill if timeout
                self.process.kill()
                await self.process.wait()

            # Cancel I/O tasks
            if self._stdout_task:
                self._stdout_task.cancel()
            if self._stderr_task:
                self._stderr_task.cancel()

        self.status = AgentStatus.STOPPED
        self.process = None

    async def send_task(self, task: Task) -> None:
        """
        Send a task to the agent.

        Args:
            task: Task to execute

        Raises:
            RuntimeError: If agent is not running or stdin is unavailable
        """
        if self.status != AgentStatus.RUNNING:
            raise RuntimeError(f"Agent {self.agent_id} is not running")

        if not self.process or not self.process.stdin:
            raise RuntimeError(f"Agent {self.agent_id} stdin not available")

        self.current_task = task
        self.status = AgentStatus.WORKING

        # Format task using adapter
        command = self.adapter.format_task(task)

        # Send to agent
        self.process.stdin.write(command.encode() + b"\n")
        await self.process.stdin.drain()

        self.last_activity_time = time.time()

    async def _read_stdout(self) -> None:
        """Read and buffer stdout from the agent process."""
        if not self.process or not self.process.stdout:
            return

        try:
            while True:
                line = await self.process.stdout.readline()
                if not line:
                    break

                decoded = line.decode().rstrip()
                self._add_to_buffer(self.stdout_buffer, decoded)

                # Update activity time
                self.last_activity_time = time.time()

                # Parse output for events
                event = self.adapter.parse_output(decoded)
                if event:
                    await self._handle_event(event)

        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"Error reading stdout from {self.agent_id}: {e}")

    async def _read_stderr(self) -> None:
        """Read and buffer stderr from the agent process."""
        if not self.process or not self.process.stderr:
            return

        try:
            while True:
                line = await self.process.stderr.readline()
                if not line:
                    break

                decoded = line.decode().rstrip()
                self._add_to_buffer(self.stderr_buffer, decoded)

                # Check for errors
                if "error" in decoded.lower() or "failed" in decoded.lower():
                    self.status = AgentStatus.ERROR

        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"Error reading stderr from {self.agent_id}: {e}")

    def _add_to_buffer(self, buffer: List[str], line: str) -> None:
        """
        Add a line to buffer, maintaining max size.

        Args:
            buffer: Buffer to add to
            line: Line to add
        """
        buffer.append(line)
        if len(buffer) > self.max_buffer_lines:
            buffer.pop(0)

    async def _handle_event(self, event: Dict) -> None:
        """
        Handle an event from agent output.

        Args:
            event: Event dictionary with 'type' and 'data'
        """
        event_type = event.get("type")

        if event_type == "task_completed":
            if self.current_task:
                self.completed_tasks.append(self.current_task.task_id)
                self.current_task = None
                self.status = AgentStatus.IDLE

        elif event_type == "error":
            self.status = AgentStatus.ERROR

        # Future: emit events to message bus here

    def get_progress(self) -> ProgressInfo:
        """
        Get current progress information.

        Returns:
            ProgressInfo object
        """
        # Get recent output for parsing
        recent_output = self.stdout_buffer[-100:]  # Last 100 lines

        progress = self.adapter.parse_progress(recent_output)
        return progress

    def is_healthy(self) -> bool:
        """
        Check if agent is healthy.

        Returns:
            True if agent is healthy
        """
        if not self.process or self.status in (AgentStatus.STOPPED, AgentStatus.ERROR):
            return False

        # Check if process is still running
        if self.process.returncode is not None:
            return False

        return True

    def is_idle(self) -> bool:
        """
        Check if agent is idle (not working on a task).

        Returns:
            True if idle
        """
        return self.status in (AgentStatus.IDLE, AgentStatus.RUNNING) and not self.current_task

    def get_uptime(self) -> float:
        """
        Get agent uptime in seconds.

        Returns:
            Uptime in seconds, or 0 if not running
        """
        if self.start_time:
            return time.time() - self.start_time
        return 0.0

    def get_last_activity_age(self) -> float:
        """
        Get time since last activity in seconds.

        Returns:
            Seconds since last activity, or inf if never active
        """
        if self.last_activity_time:
            return time.time() - self.last_activity_time
        return float("inf")


class AgentManager:
    """
    Manages multiple agent workers.

    Handles:
    - Agent creation and initialization
    - Batch start/stop operations
    - Health monitoring
    - Agent registry
    """

    # Agent type to adapter class mapping
    ADAPTER_CLASSES = {
        "claude": ClaudeAdapter,
        "aider": AiderAdapter,
        "codex": CodexAdapter,
    }

    def __init__(self):
        """Initialize agent manager."""
        self.agents: Dict[str, AgentWorker] = {}

    def create_agents(self, agent_configs: List[AgentConfig]) -> None:
        """
        Create agent workers from configurations.

        Args:
            agent_configs: List of agent configurations

        Raises:
            ValueError: If unknown agent type
        """
        for config in agent_configs:
            adapter_class = self.ADAPTER_CLASSES.get(config.type)
            if not adapter_class:
                raise ValueError(
                    f"Unknown agent type '{config.type}'. "
                    f"Valid types: {list(self.ADAPTER_CLASSES.keys())}"
                )

            # Create adapter
            adapter = adapter_class(
                agent_id=config.agent_id,
                config={
                    "executable": config.executable,
                    "working_directory": config.working_directory,
                    "environment": config.environment,
                    "config": config.config,
                    "timeout_seconds": config.timeout_seconds,
                },
            )

            # Create worker
            worker = AgentWorker(config, adapter)
            self.agents[config.agent_id] = worker

    async def start_all(self) -> None:
        """Start all agents in parallel."""
        start_tasks = [agent.start() for agent in self.agents.values()]
        await asyncio.gather(*start_tasks, return_exceptions=True)

    async def stop_all(self, timeout: int = 30) -> None:
        """
        Stop all agents.

        Args:
            timeout: Timeout for each agent stop operation
        """
        stop_tasks = [agent.stop(timeout) for agent in self.agents.values()]
        await asyncio.gather(*stop_tasks, return_exceptions=True)

    async def start_agent(self, agent_id: str) -> None:
        """
        Start a specific agent.

        Args:
            agent_id: Agent ID to start

        Raises:
            KeyError: If agent not found
        """
        agent = self.agents.get(agent_id)
        if not agent:
            raise KeyError(f"Agent not found: {agent_id}")

        await agent.start()

    async def stop_agent(self, agent_id: str, timeout: int = 30) -> None:
        """
        Stop a specific agent.

        Args:
            agent_id: Agent ID to stop
            timeout: Timeout for stop operation
        """
        agent = self.agents.get(agent_id)
        if agent:
            await agent.stop(timeout)

    async def restart_agent(self, agent_id: str) -> None:
        """
        Restart a specific agent.

        Args:
            agent_id: Agent ID to restart
        """
        agent = self.agents.get(agent_id)
        if not agent:
            raise KeyError(f"Agent not found: {agent_id}")

        await agent.stop()
        await asyncio.sleep(1)  # Brief pause
        await agent.start()

    def get_health_status(self) -> Dict[str, bool]:
        """
        Get health status of all agents.

        Returns:
            Dictionary mapping agent ID to health status
        """
        return {agent_id: agent.is_healthy() for agent_id, agent in self.agents.items()}

    def get_agent(self, agent_id: str) -> Optional[AgentWorker]:
        """
        Get an agent worker by ID.

        Args:
            agent_id: Agent ID

        Returns:
            AgentWorker or None if not found
        """
        return self.agents.get(agent_id)

    def get_all_agents(self) -> Dict[str, AgentWorker]:
        """
        Get all agent workers.

        Returns:
            Dictionary of all agents
        """
        return self.agents.copy()

    def get_idle_agents(self) -> List[AgentWorker]:
        """
        Get list of idle agents.

        Returns:
            List of idle agent workers
        """
        return [agent for agent in self.agents.values() if agent.is_idle()]

    async def health_check_loop(self, interval: int = 60) -> None:
        """
        Continuous health check loop.

        Args:
            interval: Check interval in seconds
        """
        while True:
            await asyncio.sleep(interval)

            for agent_id, agent in self.agents.items():
                if not agent.is_healthy():
                    print(f"Agent {agent_id} is unhealthy, attempting restart...")
                    try:
                        await self.restart_agent(agent_id)
                    except Exception as e:
                        print(f"Failed to restart agent {agent_id}: {e}")
