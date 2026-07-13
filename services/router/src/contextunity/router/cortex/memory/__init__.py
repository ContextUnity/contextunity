"""Router-side memory workflows (Phase 3 auto-extract)."""

from .auto_extract import (
    AutoExtractJob,
    drain_auto_extract_background_tasks,
    maybe_schedule_auto_extract,
    reset_auto_extract_coordinator,
    run_auto_extract,
)

__all__ = [
    "AutoExtractJob",
    "drain_auto_extract_background_tasks",
    "maybe_schedule_auto_extract",
    "reset_auto_extract_coordinator",
    "run_auto_extract",
]
