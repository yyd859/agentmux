"""Workspace management and access control."""

import fnmatch
from pathlib import Path
from typing import Dict, List, Set

from ..core.config import ModuleConfig, OrchestratorConfig


class WorkspaceManager:
    """
    Manages workspace boundaries and access control.

    Ensures that agents only access files within their assigned modules,
    preventing accidental modifications to unrelated code.
    """

    def __init__(self, config: OrchestratorConfig):
        """
        Initialize workspace manager.

        Args:
            config: Orchestrator configuration
        """
        self.config = config
        self.workspace_root = Path(config.project.root).resolve()

        # Agent boundaries: agent_id -> set of allowed file patterns
        self.agent_boundaries: Dict[str, Set[str]] = {}

        # Module files: module_name -> set of file patterns
        self.module_files: Dict[str, Set[str]] = {}

        self._setup_boundaries()

    def _setup_boundaries(self) -> None:
        """Set up access boundaries for all agents based on configuration."""
        # Build module files mapping
        for module_name, module_config in self.config.modules.items():
            self.module_files[module_name] = set(module_config.files)

        # Build agent boundaries
        for agent_config in self.config.agents:
            allowed_patterns = set()

            for module_name in agent_config.assigned_modules:
                module = self.config.modules.get(module_name)
                if module:
                    allowed_patterns.update(module.files)

            self.agent_boundaries[agent_config.agent_id] = allowed_patterns

    def is_access_allowed(self, agent_id: str, file_path: str) -> bool:
        """
        Check if an agent is allowed to access a file.

        Args:
            agent_id: Agent ID
            file_path: Path to the file (can be absolute or relative)

        Returns:
            True if access is allowed
        """
        allowed_patterns = self.agent_boundaries.get(agent_id, set())

        if not allowed_patterns:
            # No boundaries defined, allow all (permissive mode)
            return True

        # Normalize file path to be relative to workspace root
        try:
            file_path_obj = Path(file_path)
            if file_path_obj.is_absolute():
                rel_path = file_path_obj.relative_to(self.workspace_root)
            else:
                rel_path = file_path_obj
            file_path_str = str(rel_path).replace("\\", "/")
        except ValueError:
            # File is outside workspace
            return False

        # Check against patterns
        for pattern in allowed_patterns:
            # Support glob patterns
            if fnmatch.fnmatch(file_path_str, pattern):
                return True

            # Support directory patterns
            if pattern.endswith("/"):
                if file_path_str.startswith(pattern):
                    return True

        return False

    def get_allowed_files(self, agent_id: str) -> Set[str]:
        """
        Get all file patterns allowed for an agent.

        Args:
            agent_id: Agent ID

        Returns:
            Set of allowed file patterns
        """
        return self.agent_boundaries.get(agent_id, set())

    def get_shared_files(self) -> Set[str]:
        """
        Get files that are accessible by multiple agents.

        Returns:
            Set of file patterns that are shared
        """
        all_boundaries = list(self.agent_boundaries.values())

        if len(all_boundaries) < 2:
            return set()

        # Find intersection of all agent boundaries
        shared = set(all_boundaries[0])
        for boundaries in all_boundaries[1:]:
            shared &= boundaries

        return shared

    def get_module_agents(self, module_name: str) -> List[str]:
        """
        Get all agents assigned to a module.

        Args:
            module_name: Module name

        Returns:
            List of agent IDs assigned to this module
        """
        agents = []
        for agent_config in self.config.agents:
            if module_name in agent_config.assigned_modules:
                agents.append(agent_config.agent_id)

        return agents

    def get_agent_modules(self, agent_id: str) -> List[str]:
        """
        Get all modules assigned to an agent.

        Args:
            agent_id: Agent ID

        Returns:
            List of module names
        """
        for agent_config in self.config.agents:
            if agent_config.agent_id == agent_id:
                return list(agent_config.assigned_modules)

        return []

    def get_conflicting_access(self) -> Dict[str, List[str]]:
        """
        Identify file patterns that multiple agents can access.

        Returns:
            Dictionary mapping file patterns to lists of agent IDs that can access them
        """
        pattern_agents: Dict[str, List[str]] = {}

        for agent_id, patterns in self.agent_boundaries.items():
            for pattern in patterns:
                if pattern not in pattern_agents:
                    pattern_agents[pattern] = []
                pattern_agents[pattern].append(agent_id)

        # Filter to only conflicts (multiple agents)
        conflicts = {
            pattern: agents for pattern, agents in pattern_agents.items() if len(agents) > 1
        }

        return conflicts

    def validate_file_assignments(self) -> List[str]:
        """
        Validate that file assignments don't have obvious issues.

        Returns:
            List of warning messages
        """
        warnings = []

        # Check for conflicts
        conflicts = self.get_conflicting_access()
        if conflicts:
            warnings.append(
                f"Found {len(conflicts)} file patterns accessible by multiple agents. "
                "This may cause conflicts."
            )

        # Check for agents with no files
        for agent_id, patterns in self.agent_boundaries.items():
            if not patterns:
                warnings.append(f"Agent '{agent_id}' has no assigned files")

        # Check for modules with no agents
        for module_name in self.config.modules:
            agents = self.get_module_agents(module_name)
            if not agents:
                warnings.append(f"Module '{module_name}' has no assigned agents")

        return warnings

    def get_workspace_structure(self) -> Dict[str, List[str]]:
        """
        Get the workspace structure organized by modules.

        Returns:
            Dictionary mapping module names to file patterns
        """
        return {
            module_name: list(patterns) for module_name, patterns in self.module_files.items()
        }

    def create_workspace_directories(self) -> None:
        """
        Create necessary directories in the workspace.

        Creates directories for all modules that have a directory field defined.
        """
        for module_name, module_config in self.config.modules.items():
            if module_config.directory:
                module_dir = self.workspace_root / module_config.directory
                module_dir.mkdir(parents=True, exist_ok=True)

    def get_workspace_root(self) -> Path:
        """
        Get the workspace root directory.

        Returns:
            Path to workspace root
        """
        return self.workspace_root
