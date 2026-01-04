"""Command-line interface for AgentMux."""

import asyncio
import sys
from pathlib import Path

import click

from ..core.config import ConfigManager
from ..core.orchestrator import Orchestrator
from ..monitoring.reporter import ProgressReporter


@click.group()
@click.version_option(version="0.1.0")
def cli():
    """
    AgentMux - AI Coding Agent Orchestration System

    Coordinate multiple coding agents to collaborate on projects.
    """
    pass


@cli.command()
@click.option(
    "--config",
    "-c",
    type=click.Path(exists=True),
    required=True,
    help="Path to configuration file",
)
@click.option(
    "--check-interval",
    "-i",
    type=int,
    default=None,
    help="Progress check interval in seconds (overrides config)",
)
def start(config, check_interval):
    """Start AgentMux orchestration."""
    try:
        click.echo(f"Starting AgentMux with config: {config}")

        # Load configuration
        config_obj = ConfigManager.load_from_file(config)

        # Override check interval if specified
        if check_interval:
            config_obj.monitoring.interval_seconds = check_interval

        # Run orchestrator
        asyncio.run(run_orchestrator(config_obj))

    except KeyboardInterrupt:
        click.echo("\nShutdown requested by user")
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)


async def run_orchestrator(config):
    """
    Run the orchestrator.

    Args:
        config: Orchestrator configuration
    """
    orchestrator = Orchestrator(config)

    try:
        # Initialize
        click.echo("Initializing orchestrator...")
        await orchestrator.initialize()

        # Start
        click.echo(f"Starting {len(config.agents)} agents...")
        await orchestrator.start()

        click.echo("AgentMux is running. Press Ctrl+C to stop.")
        click.echo(
            f"Progress reports every {config.monitoring.interval_seconds // 60} minutes."
        )

        # Keep running until interrupted
        while orchestrator.state.value == "running":
            await asyncio.sleep(1)

    except KeyboardInterrupt:
        click.echo("\nStopping agents...")
    finally:
        # Cleanup
        await orchestrator.stop()
        click.echo("Stopped.")


@cli.command()
@click.option(
    "--config",
    "-c",
    type=click.Path(exists=True),
    required=True,
    help="Path to configuration file",
)
@click.option("--format", "-f", type=click.Choice(["text", "json", "markdown"]), default="text")
@click.option("--follow", is_flag=True, help="Continuously watch for updates")
def status(config, format, follow):
    """Show current orchestration status and progress."""
    try:
        asyncio.run(show_status(config, format, follow))
    except KeyboardInterrupt:
        click.echo("\nStopped watching.")
    except Exception as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)


async def show_status(config_path, output_format, follow):
    """
    Show status.

    Args:
        config_path: Path to config file
        output_format: Output format (text, json, markdown)
        follow: Whether to continuously update
    """
    # This is a simplified version - ideally would connect to running orchestrator
    config = ConfigManager.load_from_file(config_path)

    orchestrator = Orchestrator(config)
    await orchestrator.initialize()
    await orchestrator.start()

    try:
        while True:
            # Get progress report
            if orchestrator.progress_tracker:
                report = await orchestrator.progress_tracker.collect_progress()

                # Format output
                if output_format == "text":
                    output = ProgressReporter.format_text(report)
                elif output_format == "json":
                    import json

                    output = json.dumps(ProgressReporter.format_json(report), indent=2)
                elif output_format == "markdown":
                    output = ProgressReporter.format_markdown(report)

                # Clear screen for continuous mode
                if follow:
                    click.clear()

                click.echo(output)

            if not follow:
                break

            await asyncio.sleep(5)  # Update every 5 seconds in follow mode

    finally:
        await orchestrator.stop()


@cli.command()
@click.option(
    "--config",
    "-c",
    type=click.Path(exists=True),
    required=True,
    help="Path to configuration file",
)
def stop(config):
    """Stop a running orchestration."""
    # Future: connect to running orchestrator via IPC/socket and send stop signal
    click.echo("Stopping orchestrator...")
    click.echo("Note: Currently you need to Ctrl+C the running process.")


@cli.command()
@click.argument("project_name")
@click.argument("workspace_dir", type=click.Path())
@click.option("--output", "-o", type=click.Path(), help="Output config file path")
def init(project_name, workspace_dir, output):
    """Initialize a new AgentMux project configuration."""
    if not output:
        output = f"{project_name.lower().replace(' ', '_')}_config.yaml"

    # Create basic configuration
    from ..core.config import (
        AgentConfig,
        CoordinationConfig,
        ModuleConfig,
        MonitoringConfig,
        OrchestratorConfig,
        ProjectConfig,
        WorkflowConfig,
    )

    config = OrchestratorConfig(
        project=ProjectConfig(
            name=project_name, root=workspace_dir, description="Generated by AgentMux"
        ),
        modules={
            "main": ModuleConfig(
                name="main",
                description="Main module",
                directory="src",
                files=["src/**/*"],
            )
        },
        agents=[
            AgentConfig(
                agent_id="agent_1",
                type="claude",
                executable="claude",
                assigned_modules=["main"],
                working_directory=workspace_dir,
                environment={"ANTHROPIC_API_KEY": "${ANTHROPIC_API_KEY}"},
            )
        ],
    )

    # Save configuration
    ConfigManager.save_to_file(config, output)

    click.echo(f"Created configuration file: {output}")
    click.echo(f"Project: {project_name}")
    click.echo(f"Workspace: {workspace_dir}")
    click.echo("\nEdit the configuration file to customize your setup.")


@cli.command()
@click.option(
    "--config",
    "-c",
    type=click.Path(exists=True),
    required=True,
    help="Path to configuration file",
)
def validate(config):
    """Validate a configuration file."""
    try:
        config_obj = ConfigManager.load_from_file(config)
        click.echo(f"Configuration is valid!")
        click.echo(f"Project: {config_obj.project.name}")
        click.echo(f"Agents: {len(config_obj.agents)}")
        click.echo(f"Modules: {len(config_obj.modules)}")

    except Exception as e:
        click.echo(f"Configuration validation failed: {e}", err=True)
        sys.exit(1)


if __name__ == "__main__":
    cli()
