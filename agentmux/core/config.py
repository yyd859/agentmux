"""Configuration management for AgentMux."""

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml


@dataclass
class ModuleConfig:
    """Configuration for a project module."""

    name: str
    description: str = ""
    directory: str = ""
    files: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)


@dataclass
class AgentConfig:
    """Configuration for a single agent."""

    agent_id: str
    type: str  # claude, aider, codex
    executable: str = ""
    assigned_modules: List[str] = field(default_factory=list)
    working_directory: str = ""
    environment: Dict[str, str] = field(default_factory=dict)
    config: Dict[str, Any] = field(default_factory=dict)
    max_memory_mb: int = 4096
    timeout_seconds: int = 3600


@dataclass
class ProjectConfig:
    """Project configuration."""

    name: str
    root: str
    description: str = ""


@dataclass
class MonitoringConfig:
    """Monitoring configuration."""

    interval_seconds: int = 900  # 15 minutes
    git_tracking: bool = True
    file_watching: bool = True
    progress_reports: bool = True


@dataclass
class CoordinationConfig:
    """Coordination configuration."""

    file_locking: bool = True
    lock_timeout_seconds: int = 600
    conflict_detection: bool = True
    auto_merge: bool = False


@dataclass
class WorkflowConfig:
    """Workflow configuration."""

    max_concurrent_agents: int = 3
    task_timeout_seconds: int = 3600
    retry_failed_tasks: bool = True
    max_retries: int = 3


@dataclass
class OrchestratorConfig:
    """Complete orchestrator configuration."""

    project: ProjectConfig
    modules: Dict[str, ModuleConfig] = field(default_factory=dict)
    agents: List[AgentConfig] = field(default_factory=list)
    monitoring: MonitoringConfig = field(default_factory=MonitoringConfig)
    coordination: CoordinationConfig = field(default_factory=CoordinationConfig)
    workflow: WorkflowConfig = field(default_factory=WorkflowConfig)


class ConfigManager:
    """Manages configuration loading and validation."""

    @staticmethod
    def load_from_file(config_path: str) -> OrchestratorConfig:
        """
        Load configuration from a YAML file.

        Args:
            config_path: Path to the configuration file

        Returns:
            OrchestratorConfig instance

        Raises:
            FileNotFoundError: If config file doesn't exist
            ValueError: If configuration is invalid
        """
        config_file = Path(config_path)
        if not config_file.exists():
            raise FileNotFoundError(f"Configuration file not found: {config_path}")

        with open(config_file, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        return ConfigManager._parse_config(data, config_file.parent)

    @staticmethod
    def _parse_config(data: Dict[str, Any], config_dir: Path) -> OrchestratorConfig:
        """Parse configuration dictionary into OrchestratorConfig."""
        # Parse project config
        project_data = data.get("project", {})
        project = ProjectConfig(
            name=project_data.get("name", "Untitled Project"),
            root=ConfigManager._resolve_path(project_data.get("root", "./workspace"), config_dir),
            description=project_data.get("description", ""),
        )

        # Parse modules
        modules = {}
        for module_name, module_data in data.get("modules", {}).items():
            modules[module_name] = ModuleConfig(
                name=module_name,
                description=module_data.get("description", ""),
                directory=module_data.get("directory", ""),
                files=module_data.get("files", []),
                dependencies=module_data.get("dependencies", []),
            )

        # Parse agents
        agents = []
        for agent_data in data.get("agents", []):
            # Expand environment variables
            environment = {}
            for key, value in agent_data.get("environment", {}).items():
                if isinstance(value, str) and value.startswith("${") and value.endswith("}"):
                    env_var = value[2:-1]
                    environment[key] = os.environ.get(env_var, "")
                else:
                    environment[key] = value

            agents.append(
                AgentConfig(
                    agent_id=agent_data["agent_id"],
                    type=agent_data["type"],
                    executable=agent_data.get("executable", agent_data["type"]),
                    assigned_modules=agent_data.get("assigned_modules", []),
                    working_directory=str(Path(project.root).resolve()),
                    environment=environment,
                    config=agent_data.get("config", {}),
                )
            )

        # Parse monitoring config
        monitoring_data = data.get("monitoring", {})
        monitoring = MonitoringConfig(
            interval_seconds=monitoring_data.get("interval_seconds", 900),
            git_tracking=monitoring_data.get("git_tracking", True),
            file_watching=monitoring_data.get("file_watching", True),
            progress_reports=monitoring_data.get("progress_reports", True),
        )

        # Parse coordination config
        coordination_data = data.get("coordination", {})
        coordination = CoordinationConfig(
            file_locking=coordination_data.get("file_locking", True),
            lock_timeout_seconds=coordination_data.get("lock_timeout_seconds", 600),
            conflict_detection=coordination_data.get("conflict_detection", True),
            auto_merge=coordination_data.get("auto_merge", False),
        )

        # Parse workflow config
        workflow_data = data.get("workflow", {})
        workflow = WorkflowConfig(
            max_concurrent_agents=workflow_data.get("max_concurrent_agents", 3),
            task_timeout_seconds=workflow_data.get("task_timeout_seconds", 3600),
            retry_failed_tasks=workflow_data.get("retry_failed_tasks", True),
            max_retries=workflow_data.get("max_retries", 3),
        )

        config = OrchestratorConfig(
            project=project,
            modules=modules,
            agents=agents,
            monitoring=monitoring,
            coordination=coordination,
            workflow=workflow,
        )

        # Validate configuration
        ConfigManager._validate_config(config)

        return config

    @staticmethod
    def _resolve_path(path: str, base_dir: Path) -> str:
        """Resolve a path relative to the configuration file directory."""
        path_obj = Path(path)
        if not path_obj.is_absolute():
            path_obj = (base_dir / path_obj).resolve()
        return str(path_obj)

    @staticmethod
    def _validate_config(config: OrchestratorConfig) -> None:
        """
        Validate configuration.

        Raises:
            ValueError: If configuration is invalid
        """
        # Validate project root exists or can be created
        project_root = Path(config.project.root)
        if not project_root.exists():
            raise ValueError(f"Project root does not exist: {config.project.root}")

        # Validate at least one agent
        if not config.agents:
            raise ValueError("At least one agent must be configured")

        # Validate agent types
        valid_types = {"claude", "aider", "codex"}
        for agent in config.agents:
            if agent.type not in valid_types:
                raise ValueError(
                    f"Invalid agent type '{agent.type}' for agent '{agent.agent_id}'. "
                    f"Must be one of: {valid_types}"
                )

        # Validate agent IDs are unique
        agent_ids = [agent.agent_id for agent in config.agents]
        if len(agent_ids) != len(set(agent_ids)):
            raise ValueError("Agent IDs must be unique")

        # Validate assigned modules exist
        for agent in config.agents:
            for module_name in agent.assigned_modules:
                if module_name not in config.modules:
                    raise ValueError(
                        f"Agent '{agent.agent_id}' assigned to undefined module '{module_name}'"
                    )

        # Validate module dependencies
        for module_name, module in config.modules.items():
            for dep in module.dependencies:
                if dep not in config.modules:
                    raise ValueError(f"Module '{module_name}' depends on undefined module '{dep}'")

        # Check for circular dependencies
        ConfigManager._check_circular_dependencies(config.modules)

    @staticmethod
    def _check_circular_dependencies(modules: Dict[str, ModuleConfig]) -> None:
        """
        Check for circular dependencies in modules.

        Raises:
            ValueError: If circular dependencies are detected
        """

        def has_cycle(node: str, visited: set, rec_stack: set) -> bool:
            visited.add(node)
            rec_stack.add(node)

            module = modules.get(node)
            if module:
                for dep in module.dependencies:
                    if dep not in visited:
                        if has_cycle(dep, visited, rec_stack):
                            return True
                    elif dep in rec_stack:
                        return True

            rec_stack.remove(node)
            return False

        visited = set()
        rec_stack = set()

        for module_name in modules:
            if module_name not in visited:
                if has_cycle(module_name, visited, rec_stack):
                    raise ValueError(f"Circular dependency detected involving module '{module_name}'")

    @staticmethod
    def save_to_file(config: OrchestratorConfig, config_path: str) -> None:
        """
        Save configuration to a YAML file.

        Args:
            config: Configuration to save
            config_path: Path where to save the configuration
        """
        # Convert config to dictionary
        data = {
            "project": {
                "name": config.project.name,
                "root": config.project.root,
                "description": config.project.description,
            },
            "modules": {
                name: {
                    "description": module.description,
                    "directory": module.directory,
                    "files": module.files,
                    "dependencies": module.dependencies,
                }
                for name, module in config.modules.items()
            },
            "agents": [
                {
                    "agent_id": agent.agent_id,
                    "type": agent.type,
                    "executable": agent.executable,
                    "assigned_modules": agent.assigned_modules,
                    "environment": agent.environment,
                    "config": agent.config,
                }
                for agent in config.agents
            ],
            "monitoring": {
                "interval_seconds": config.monitoring.interval_seconds,
                "git_tracking": config.monitoring.git_tracking,
                "file_watching": config.monitoring.file_watching,
                "progress_reports": config.monitoring.progress_reports,
            },
            "coordination": {
                "file_locking": config.coordination.file_locking,
                "lock_timeout_seconds": config.coordination.lock_timeout_seconds,
                "conflict_detection": config.coordination.conflict_detection,
                "auto_merge": config.coordination.auto_merge,
            },
            "workflow": {
                "max_concurrent_agents": config.workflow.max_concurrent_agents,
                "task_timeout_seconds": config.workflow.task_timeout_seconds,
                "retry_failed_tasks": config.workflow.retry_failed_tasks,
                "max_retries": config.workflow.max_retries,
            },
        }

        config_file = Path(config_path)
        config_file.parent.mkdir(parents=True, exist_ok=True)

        with open(config_file, "w", encoding="utf-8") as f:
            yaml.dump(data, f, default_flow_style=False, sort_keys=False, indent=2)
