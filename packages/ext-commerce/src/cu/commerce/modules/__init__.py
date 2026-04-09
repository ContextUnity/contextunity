"""
Commerce Modules — business logic pipelines.

Each module provides async orchestration functions:
- harvester: Vendor data import (Fetch → Transform → Save to Catalog)
- matcher: Product matching (DuckDB fast match → RLM deep match)
- sync: Channel synchronization (Horoshop, Prom, Rozetka)

All modules use gRPC (RouterClient/BrainClient) for external communication.
Executed as Huey background tasks or management commands.
"""

from .harvester import run_harvest
from .matcher import run_product_matching
from .sync import run_sync

__all__ = [
    "run_harvest",
    "run_product_matching",
    "run_sync",
]
