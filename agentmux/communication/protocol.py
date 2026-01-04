"""Event protocol definitions."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional


class EventType(Enum):
    """Standard event types used throughout the system."""

    # Agent events
    AGENT_STARTED = "agent.started"
    AGENT_STOPPED = "agent.stopped"
    AGENT_FAILED = "agent.failed"
    AGENT_IDLE = "agent.idle"
    AGENT_WORKING = "agent.working"
    AGENT_STUCK = "agent.stuck"

    # Task events
    TASK_ASSIGNED = "task.assigned"
    TASK_STARTED = "task.started"
    TASK_PROGRESS = "task.progress"
    TASK_COMPLETED = "task.completed"
    TASK_FAILED = "task.failed"

    # File events
    FILE_LOCKED = "file.locked"
    FILE_UNLOCKED = "file.unlocked"
    FILE_MODIFIED = "file.modified"
    FILE_CONFLICT = "file.conflict"

    # Progress events
    PROGRESS_UPDATE = "progress.update"
    PROGRESS_REPORT = "progress.report"

    # System events
    SYSTEM_STARTED = "system.started"
    SYSTEM_STOPPED = "system.stopped"
    SYSTEM_ERROR = "system.error"
    SYSTEM_WARNING = "system.warning"


@dataclass
class Message:
    """Represents a message in the event bus."""

    event: str  # Event type (from EventType or custom)
    data: Any  # Event payload
    sender: str  # Who sent the message
    timestamp: datetime  # When the message was created
    correlation_id: Optional[str] = None  # For tracking related events

    def to_dict(self) -> Dict[str, Any]:
        """
        Convert message to dictionary.

        Returns:
            Dictionary representation
        """
        return {
            "event": self.event,
            "data": self.data,
            "sender": self.sender,
            "timestamp": self.timestamp.isoformat(),
            "correlation_id": self.correlation_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Message":
        """
        Create message from dictionary.

        Args:
            data: Dictionary with message data

        Returns:
            Message instance
        """
        return cls(
            event=data["event"],
            data=data["data"],
            sender=data["sender"],
            timestamp=datetime.fromisoformat(data["timestamp"]),
            correlation_id=data.get("correlation_id"),
        )


# Event data structures for common events

@dataclass
class AgentEvent:
    """Data for agent-related events."""

    agent_id: str
    status: str
    message: str = ""


@dataclass
class TaskEvent:
    """Data for task-related events."""

    task_id: str
    agent_id: str
    status: str
    progress: float = 0.0  # 0-100
    message: str = ""


@dataclass
class FileEvent:
    """Data for file-related events."""

    file_path: str
    agent_id: str
    operation: str  # lock, unlock, modify, conflict
    message: str = ""


@dataclass
class ProgressEvent:
    """Data for progress events."""

    overall_progress: float  # 0-100
    agents_count: int
    active_count: int
    completed_tasks: int
    total_tasks: int


@dataclass
class SystemEvent:
    """Data for system-level events."""

    level: str  # info, warning, error
    message: str
    details: Dict[str, Any] = None

    def __post_init__(self) -> None:
        if self.details is None:
            self.details = {}
