"""
Commerce Modules — business logic pipelines.

Each module provides async orchestration functions:
- harvester: Vendor data import (Fetch → Transform → Save to Catalog)
- gardener: Product enrichment (Taxonomy, NER, KG via Router AI)
- matcher: Product matching (DuckDB fast match → RLM deep match)
- sync: Channel synchronization (Horoshop, Prom, Rozetka)

All modules use gRPC (RouterClient/BrainClient) for external communication.
Executed as Huey background tasks or management commands.
"""

from .gardener import run_gardener
from .harvester import run_harvest
from .matcher import run_product_matching
from .sync import run_sync

__all__ = [
    "run_harvest",
    "run_gardener",
    "run_product_matching",
    "run_sync",
]
