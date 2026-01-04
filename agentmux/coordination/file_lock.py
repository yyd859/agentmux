"""File locking system for preventing conflicts."""

import asyncio
import hashlib
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Optional, Set


@dataclass(frozen=True)
class FileLock:
    """Represents a file lock."""

    file_path: str
    agent_id: str
    acquired_at: float
    lock_type: str  # 'read' or 'write'
    task_id: str = ""

    def to_dict(self) -> Dict:
        """Convert to dictionary."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "FileLock":
        """Create from dictionary."""
        return cls(**data)


class FileLockManager:
    """
    Manages file locks to prevent concurrent modifications.

    Features:
    - Read/write locks (multiple readers, single writer)
    - Timeout-based automatic lock release
    - Persistent lock files for crash recovery
    - Deadlock prevention
    """

    def __init__(self, workspace_root: str, lock_timeout: int = 600):
        """
        Initialize file lock manager.

        Args:
            workspace_root: Root directory of the workspace
            lock_timeout: Timeout for locks in seconds (default: 10 minutes)
        """
        self.workspace_root = Path(workspace_root)
        self.lock_dir = self.workspace_root / ".agentmux" / "locks"
        self.lock_dir.mkdir(parents=True, exist_ok=True)

        self.lock_timeout = lock_timeout

        # In-memory registry of active locks
        self.active_locks: Dict[str, Set[FileLock]] = {}
        self._lock = asyncio.Lock()  # Protect active_locks dict

    async def acquire_lock(
        self,
        file_path: str,
        agent_id: str,
        lock_type: str = "write",
        task_id: str = "",
    ) -> bool:
        """
        Acquire a lock on a file.

        Args:
            file_path: Path to the file to lock
            agent_id: ID of the agent requesting the lock
            lock_type: Type of lock ('read' or 'write')
            task_id: Optional task ID

        Returns:
            True if lock was acquired, False otherwise
        """
        if lock_type not in ("read", "write"):
            raise ValueError(f"Invalid lock type: {lock_type}")

        async with self._lock:
            # Cleanup expired locks first
            await self._cleanup_expired_locks()

            # Normalize file path
            file_path = str(Path(file_path).resolve())

            # Check if lock can be acquired
            if not await self._can_acquire(file_path, agent_id, lock_type):
                return False

            # Create lock
            lock = FileLock(
                file_path=file_path,
                agent_id=agent_id,
                acquired_at=time.time(),
                lock_type=lock_type,
                task_id=task_id,
            )

            # Add to in-memory registry
            if file_path not in self.active_locks:
                self.active_locks[file_path] = set()
            self.active_locks[file_path].add(lock)

            # Write to persistent storage
            await self._write_lock_file(file_path, lock)

            return True

    async def release_lock(self, file_path: str, agent_id: str) -> None:
        """
        Release a lock on a file.

        Args:
            file_path: Path to the locked file
            agent_id: ID of the agent releasing the lock
        """
        async with self._lock:
            # Normalize file path
            file_path = str(Path(file_path).resolve())

            if file_path not in self.active_locks:
                return

            # Remove locks for this agent
            locks = self.active_locks[file_path]
            locks = {lock for lock in locks if lock.agent_id != agent_id}

            if locks:
                self.active_locks[file_path] = locks
                # Update lock file with remaining locks
                await self._write_lock_file(file_path, next(iter(locks)))
            else:
                # No more locks, remove from registry and delete lock file
                del self.active_locks[file_path]
                lock_file = self._get_lock_file_path(file_path)
                lock_file.unlink(missing_ok=True)

    async def release_all_locks(self, agent_id: str) -> None:
        """
        Release all locks held by an agent.

        Args:
            agent_id: ID of the agent
        """
        async with self._lock:
            files_to_remove = []

            for file_path, locks in self.active_locks.items():
                # Remove locks for this agent
                locks = {lock for lock in locks if lock.agent_id != agent_id}

                if locks:
                    self.active_locks[file_path] = locks
                else:
                    files_to_remove.append(file_path)

            # Clean up empty entries
            for file_path in files_to_remove:
                del self.active_locks[file_path]
                lock_file = self._get_lock_file_path(file_path)
                lock_file.unlink(missing_ok=True)

    async def is_locked(self, file_path: str) -> bool:
        """
        Check if a file is locked.

        Args:
            file_path: Path to check

        Returns:
            True if locked
        """
        async with self._lock:
            await self._cleanup_expired_locks()
            file_path = str(Path(file_path).resolve())
            return file_path in self.active_locks and len(self.active_locks[file_path]) > 0

    async def get_lock_owner(self, file_path: str) -> Optional[str]:
        """
        Get the agent ID that holds a write lock on a file.

        Args:
            file_path: Path to check

        Returns:
            Agent ID or None if not locked
        """
        async with self._lock:
            await self._cleanup_expired_locks()
            file_path = str(Path(file_path).resolve())

            if file_path not in self.active_locks:
                return None

            # Find write lock
            for lock in self.active_locks[file_path]:
                if lock.lock_type == "write":
                    return lock.agent_id

            return None

    async def get_all_locks(self, agent_id: Optional[str] = None) -> Dict[str, list]:
        """
        Get all active locks, optionally filtered by agent.

        Args:
            agent_id: Optional agent ID to filter

        Returns:
            Dictionary mapping file paths to lists of locks
        """
        async with self._lock:
            await self._cleanup_expired_locks()

            result = {}
            for file_path, locks in self.active_locks.items():
                if agent_id:
                    filtered = [lock for lock in locks if lock.agent_id == agent_id]
                    if filtered:
                        result[file_path] = [lock.to_dict() for lock in filtered]
                else:
                    result[file_path] = [lock.to_dict() for lock in locks]

            return result

    async def _can_acquire(self, file_path: str, agent_id: str, lock_type: str) -> bool:
        """
        Check if a lock can be acquired.

        Args:
            file_path: File to lock
            agent_id: Agent requesting lock
            lock_type: Type of lock

        Returns:
            True if lock can be acquired
        """
        if file_path not in self.active_locks:
            return True

        existing_locks = self.active_locks[file_path]

        # Same agent can reacquire locks
        if all(lock.agent_id == agent_id for lock in existing_locks):
            return True

        # Write lock: cannot acquire if any other locks exist
        if lock_type == "write":
            return len(existing_locks) == 0

        # Read lock: can acquire if only read locks exist
        return all(lock.lock_type == "read" for lock in existing_locks)

    async def _cleanup_expired_locks(self) -> None:
        """Remove locks that have exceeded the timeout."""
        now = time.time()
        expired_files = []

        for file_path, locks in self.active_locks.items():
            # Filter out expired locks
            valid_locks = {lock for lock in locks if (now - lock.acquired_at) < self.lock_timeout}

            if valid_locks:
                self.active_locks[file_path] = valid_locks
            else:
                expired_files.append(file_path)

        # Remove expired entries
        for file_path in expired_files:
            del self.active_locks[file_path]
            lock_file = self._get_lock_file_path(file_path)
            lock_file.unlink(missing_ok=True)

    def _get_lock_file_path(self, file_path: str) -> Path:
        """
        Get the lock file path for a given file.

        Args:
            file_path: Original file path

        Returns:
            Path to the lock file
        """
        # Hash the file path to create a safe filename
        path_hash = hashlib.sha256(file_path.encode()).hexdigest()[:16]
        return self.lock_dir / f"{path_hash}.lock"

    async def _write_lock_file(self, file_path: str, lock: FileLock) -> None:
        """
        Write lock information to a persistent file.

        Args:
            file_path: File being locked
            lock: Lock information
        """
        lock_file = self._get_lock_file_path(file_path)

        # Get all locks for this file
        locks = self.active_locks.get(file_path, set())
        locks_data = [lock.to_dict() for lock in locks]

        # Write to file
        with open(lock_file, "w", encoding="utf-8") as f:
            json.dump({"file_path": file_path, "locks": locks_data}, f, indent=2)

    async def load_locks_from_disk(self) -> None:
        """
        Load existing locks from disk (for recovery after crash).

        This should be called during initialization.
        """
        async with self._lock:
            if not self.lock_dir.exists():
                return

            for lock_file in self.lock_dir.glob("*.lock"):
                try:
                    with open(lock_file, "r", encoding="utf-8") as f:
                        data = json.load(f)

                    file_path = data["file_path"]
                    locks = {FileLock.from_dict(lock_data) for lock_data in data["locks"]}

                    # Filter out expired locks
                    now = time.time()
                    valid_locks = {
                        lock for lock in locks if (now - lock.acquired_at) < self.lock_timeout
                    }

                    if valid_locks:
                        self.active_locks[file_path] = valid_locks
                    else:
                        # All locks expired, delete file
                        lock_file.unlink(missing_ok=True)

                except Exception as e:
                    print(f"Error loading lock file {lock_file}: {e}")
                    # Delete corrupted lock file
                    lock_file.unlink(missing_ok=True)

    async def clear_all_locks(self) -> None:
        """Clear all locks (emergency use only)."""
        async with self._lock:
            self.active_locks.clear()

            # Delete all lock files
            for lock_file in self.lock_dir.glob("*.lock"):
                lock_file.unlink(missing_ok=True)
