"""
Commerce Worker Modules.

Temporal workflows and activities for Commerce operations.
Requires ContextWorker to be installed.

Modules:
- harvester: Vendor data import (Fetch → Transform → DB)
- gardener: Product enrichment (Taxonomy, NER, KG)
- sync: Channel synchronization (Horoshop, Prom, Rozetka)

Usage:
    # Run via Worker CLI
    python -m contextworker
    
    # Worker discovers modules automatically via import
"""

from .harvester import register as register_harvester
from .gardener import register as register_gardener
from .sync import register as register_sync


def register_all(registry) -> None:
    """Register all Commerce modules with Worker registry.
    
    Called by Worker's plugin discovery.
    """
    register_harvester(registry)
    register_gardener(registry)
    register_sync(registry)


def get_all_modules():
    """Get list of available modules."""
    return ["harvester", "gardener", "sync"]
