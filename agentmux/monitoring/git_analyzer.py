"""Git repository analysis for progress tracking."""

import asyncio
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class GitCommit:
    """Represents a Git commit."""

    hash: str
    author: str
    email: str
    timestamp: int
    message: str
    files_changed: int = 0
    insertions: int = 0
    deletions: int = 0


class GitAnalyzer:
    """
    Analyzes Git repository for tracking code changes.

    Features:
    - Parse recent commits
    - Attribute commits to agents
    - Detect conflicts
    - Calculate statistics
    """

    def __init__(self, repo_path: str):
        """
        Initialize Git analyzer.

        Args:
            repo_path: Path to the Git repository
        """
        self.repo_path = Path(repo_path).resolve()

    async def get_recent_commits(
        self,
        since: Optional[datetime] = None,
        author: Optional[str] = None,
        max_count: int = 100,
    ) -> List[GitCommit]:
        """
        Get recent commits from the repository.

        Args:
            since: Only get commits after this time
            author: Filter by author name/email
            max_count: Maximum number of commits to return

        Returns:
            List of GitCommit objects
        """
        if since is None:
            since = datetime.now() - timedelta(minutes=15)

        cmd = [
            "git",
            "log",
            f"--since={since.isoformat()}",
            f"--max-count={max_count}",
            "--format=%H|%an|%ae|%at|%s",
            "--shortstat",
        ]

        if author:
            cmd.append(f"--author={author}")

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(self.repo_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            stdout, stderr = await proc.communicate()

            if proc.returncode != 0:
                error_msg = stderr.decode().strip()
                raise RuntimeError(f"Git command failed: {error_msg}")

            return self._parse_git_log(stdout.decode())

        except FileNotFoundError:
            raise RuntimeError("Git executable not found")

    async def get_file_history(self, file_path: str, max_count: int = 10) -> List[GitCommit]:
        """
        Get commit history for a specific file.

        Args:
            file_path: Path to the file
            max_count: Maximum number of commits

        Returns:
            List of commits that modified this file
        """
        cmd = [
            "git",
            "log",
            f"--max-count={max_count}",
            "--format=%H|%an|%ae|%at|%s",
            "--",
            file_path,
        ]

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(self.repo_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            stdout, stderr = await proc.communicate()

            if proc.returncode != 0:
                return []

            return self._parse_git_log(stdout.decode())

        except Exception:
            return []

    async def detect_conflicts(self) -> List[str]:
        """
        Detect unresolved conflicts in the working directory.

        Returns:
            List of files with conflicts
        """
        cmd = ["git", "diff", "--name-only", "--diff-filter=U"]

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(self.repo_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            stdout, _ = await proc.communicate()

            if proc.returncode != 0:
                return []

            conflicted_files = stdout.decode().strip().split("\n")
            return [f for f in conflicted_files if f]

        except Exception:
            return []

    async def get_uncommitted_changes(self) -> List[str]:
        """
        Get list of files with uncommitted changes.

        Returns:
            List of modified file paths
        """
        cmd = ["git", "status", "--porcelain"]

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(self.repo_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            stdout, _ = await proc.communicate()

            if proc.returncode != 0:
                return []

            lines = stdout.decode().strip().split("\n")
            files = []

            for line in lines:
                if line:
                    # Format: "XY filename"
                    parts = line.split(maxsplit=1)
                    if len(parts) == 2:
                        files.append(parts[1])

            return files

        except Exception:
            return []

    async def get_branch_name(self) -> Optional[str]:
        """
        Get current branch name.

        Returns:
            Branch name or None if failed
        """
        cmd = ["git", "rev-parse", "--abbrev-ref", "HEAD"]

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(self.repo_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            stdout, _ = await proc.communicate()

            if proc.returncode == 0:
                return stdout.decode().strip()

        except Exception:
            pass

        return None

    async def is_git_repo(self) -> bool:
        """
        Check if the directory is a Git repository.

        Returns:
            True if it's a Git repo
        """
        cmd = ["git", "rev-parse", "--git-dir"]

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(self.repo_path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            await proc.communicate()
            return proc.returncode == 0

        except Exception:
            return False

    def _parse_git_log(self, output: str) -> List[GitCommit]:
        """
        Parse git log output into GitCommit objects.

        Args:
            output: Raw git log output

        Returns:
            List of GitCommit objects
        """
        commits = []
        lines = output.strip().split("\n")
        i = 0

        while i < len(lines):
            line = lines[i].strip()

            if not line:
                i += 1
                continue

            # Parse commit line
            if "|" in line:
                parts = line.split("|")
                if len(parts) >= 5:
                    commit = GitCommit(
                        hash=parts[0],
                        author=parts[1],
                        email=parts[2],
                        timestamp=int(parts[3]),
                        message=parts[4],
                    )

                    # Check next line for stats
                    i += 1
                    if i < len(lines):
                        stats_line = lines[i].strip()
                        if "files changed" in stats_line or "file changed" in stats_line:
                            self._parse_stats(commit, stats_line)

                    commits.append(commit)

            i += 1

        return commits

    def _parse_stats(self, commit: GitCommit, stats_line: str) -> None:
        """
        Parse shortstat line and add to commit.

        Args:
            commit: GitCommit to update
            stats_line: Shortstat line (e.g., "3 files changed, 45 insertions(+), 12 deletions(-)")
        """
        # Parse files changed
        files_match = re.search(r"(\d+) files? changed", stats_line)
        if files_match:
            commit.files_changed = int(files_match.group(1))

        # Parse insertions
        insertions_match = re.search(r"(\d+) insertions?", stats_line)
        if insertions_match:
            commit.insertions = int(insertions_match.group(1))

        # Parse deletions
        deletions_match = re.search(r"(\d+) deletions?", stats_line)
        if deletions_match:
            commit.deletions = int(deletions_match.group(1))

    def attribute_commit_to_agent(self, commit: GitCommit, agent_emails: Dict[str, str]) -> Optional[str]:
        """
        Determine which agent made a commit based on email.

        Args:
            commit: The commit to attribute
            agent_emails: Dictionary mapping agent IDs to email addresses

        Returns:
            Agent ID or None if not found
        """
        for agent_id, email in agent_emails.items():
            if commit.email == email:
                return agent_id

        return None
