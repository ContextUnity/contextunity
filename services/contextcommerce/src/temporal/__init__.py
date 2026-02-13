"""Temporal workflows and activities for ContextCommerce.

Provides async sync between Commerce and Brain via Temporal.
All long-running and async operations are delegated to Temporal workers.
"""

from .activities.brain_sync import (
    fetch_dealer_product,
    fetch_product,
    generate_embedding,
    upsert_to_brain,
)
from .workflows.brain_sync import (
    SyncDealerProductToBrainWorkflow,
    SyncProductToBrainWorkflow,
)

__all__ = [
    # Workflows
    "SyncProductToBrainWorkflow",
    "SyncDealerProductToBrainWorkflow",
    # Activities
    "fetch_product",
    "fetch_dealer_product",
    "generate_embedding",
    "upsert_to_brain",
]
