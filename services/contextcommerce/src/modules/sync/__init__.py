"""
Sync Module - Channel Synchronization.

Temporal workflow for syncing products to external channels:
- Horoshop (Ukrainian e-commerce platform)
- Prom.ua (future)
- Rozetka (future)
"""

from .workflow import SyncWorkflow
from .activities import sync_to_channel

TASK_QUEUE = "sync-tasks"


def register(registry) -> None:
    """Register sync module with worker registry."""
    registry.register(
        name="sync",
        queue=TASK_QUEUE,
        workflows=[SyncWorkflow],
        activities=[sync_to_channel],
    )


__all__ = [
    "SyncWorkflow",
    "sync_to_channel",
    "register",
    "TASK_QUEUE",
]
