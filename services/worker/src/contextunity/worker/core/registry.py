"""
Worker Module Registry.
Handles registration and discovery of worker modules.
Modules are discovered from configured or built-in Python packages.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)


@dataclass
class ModuleConfig:
    """Configuration for a registered worker module."""

    name: str
    queue: str
    workflows: list[type[Any]] = field(default_factory=list)
    activities: list[Callable[..., Any]] = field(default_factory=list)
    enabled: bool = True


class WorkerRegistry:
    """Registry for worker modules.

    Modules register themselves with:
    - name: unique identifier
    - queue: Temporal task queue
    - workflows: list of workflow classes
    - activities: list of activity functions
    """

    def __init__(self):
        """Initialize the worker registry."""
        self._modules: dict[str, ModuleConfig] = {}
        self._discovered: bool = False

    def register(
        self,
        name: str,
        queue: str,
        workflows: list[type[Any]] | None = None,
        activities: list[Callable[..., Any]] | None = None,
    ) -> None:
        """Register a worker module.

        Args:
            name (str): The name of the entity.
            queue (str): The queue parameter.
            workflows (List[Type]): The workflows parameter.
            activities (List[Callable]): The activities parameter.
        """
        if name in self._modules:
            logger.warning(f"Module {name} already registered, skipping")
            return

        self._modules[name] = ModuleConfig(
            name=name,
            queue=queue,
            workflows=workflows or [],
            activities=activities or [],
        )
        logger.info(f"Registered module: {name} (queue={queue})")

    def get_module(self, name: str) -> Optional[ModuleConfig]:
        """Get a registered module by name.

        Args:
            name (str): The name of the entity.

        Returns:
            Optional[ModuleConfig]: An instance of Optional[ModuleConfig].
        """
        return self._modules.get(name)

    def get_all_modules(self) -> list[ModuleConfig]:
        """Get all registered modules.

        Returns:
            List[ModuleConfig]: A list of List[ModuleConfig].
        """
        return list(self._modules.values())

    def get_enabled_modules(self) -> list[ModuleConfig]:
        """Get all enabled modules.

        Returns:
            List[ModuleConfig]: A list of List[ModuleConfig].
        """
        return [m for m in self._modules.values() if m.enabled]

    def get_queues(self) -> dict[str, list[ModuleConfig]]:
        """Get unique queues and their modules.

        Returns:
            Dict[str, List[ModuleConfig]]: A list of Dict[str, List[ModuleConfig]].
        """
        queues: dict[str, list[ModuleConfig]] = {}
        for module in self.get_enabled_modules():
            if module.queue not in queues:
                queues[module.queue] = []
            queues[module.queue].append(module)
        return queues

    def disable_module(self, name: str) -> None:
        """Disable a module.

        Args:
            name (str): The name of the entity.
        """
        if name in self._modules:
            self._modules[name].enabled = False

    def enable_module(self, name: str) -> None:
        """Enable a module.

        Args:
            name (str): The name of the entity.
        """
        if name in self._modules:
            self._modules[name].enabled = True

    def discover_plugins(self) -> None:
        """Discover and register modules from installed packages.

        Discovery sources (in order):
        1. WORKER_MODULES env var — comma-separated Python import paths
        2. contextunity.worker.jobs — built-in platform workflows
        """
        if self._discovered:
            return

        self._discovered = True

        # Base packages — only real importable Python packages
        known_packages = [
            "contextunity.worker.jobs",  # Built-in platform jobs
        ]

        # Prepend dynamic modules from env (highest priority)

        from contextunity.worker.config import get_config

        if env_modules := get_config().worker_modules:
            custom = [m.strip() for m in env_modules.split(",") if m.strip()]
            known_packages = custom + known_packages

        discovered_any = False
        for package in known_packages:
            try:
                import importlib

                mod = importlib.import_module(package)
                if hasattr(mod, "register_all"):
                    mod.register_all(self)
                    logger.info("Discovered modules from: %s", package)
                    discovered_any = True
            except ImportError:
                continue

        if not discovered_any:
            logger.warning("No worker modules discovered. Register built-ins or set WORKER_MODULES.")


# Global registry instance
_registry: Optional[WorkerRegistry] = None


def get_registry() -> WorkerRegistry:
    """Get or create the global worker registry.

    Returns:
        WorkerRegistry: An instance of WorkerRegistry.
    """
    global _registry
    if _registry is None:
        _registry = WorkerRegistry()
    return _registry
