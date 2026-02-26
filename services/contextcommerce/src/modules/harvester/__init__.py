"""
Harvester Module - Vendor Data Import.

Temporal workflow for importing vendor data:
1. Fetch from external source (HTTP, FTP, email)
2. Transform using supplier-specific logic
3. Save to Brain via gRPC
"""

from .activities import (
    fetch_vendor_data,
    save_to_catalog,
    transform_raw_data,
)
from .workflow import HarvestWorkflow

TASK_QUEUE = "harvest-tasks"


def register(registry) -> None:
    """Register harvester module with worker registry."""
    registry.register(
        name="harvester",
        queue=TASK_QUEUE,
        workflows=[HarvestWorkflow],
        activities=[fetch_vendor_data, transform_raw_data, save_to_catalog],
    )


__all__ = [
    "HarvestWorkflow",
    "fetch_vendor_data",
    "transform_raw_data",
    "save_to_catalog",
    "register",
    "TASK_QUEUE",
]
