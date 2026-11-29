"""
contextunity.worker - Temporal Worker Infrastructure for ContextUnity.

Provides utilities for running Temporal workers:
- WorkerRegistry: Module registration and discovery
- create_worker, run_workers: Temporal worker factory

Usage:
    from contextunity.worker import get_registry, run_workers

    registry = get_registry()
    registry.register(
        name="sync",
        queue="tenant-a-tasks",
        workflows=[SyncWorkflow],
        activities=[sync_records],
    )

    await run_workers()
"""

import importlib.metadata

try:
    __version__ = importlib.metadata.version("contextunity-worker")
except importlib.metadata.PackageNotFoundError:
    __version__ = "0.6.0"

from .config import WorkerConfig, get_config
from .core import (
    WorkerRegistry,
    create_worker,
    get_registry,
    run_workers,
)
from .core.worker import get_temporal_client
from .schedules import create_schedule, delete_schedule, list_schedules

__all__ = [
    "__version__",
    # Core
    "WorkerRegistry",
    "get_registry",
    "create_worker",
    "run_workers",
    "get_temporal_client",
    # Config
    "WorkerConfig",
    "get_config",
    # Schedules
    "create_schedule",
    "list_schedules",
    "delete_schedule",
]
