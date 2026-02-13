"""
Gardener Module - Product Enrichment.

Temporal workflow for enriching products:
1. Poll pending products from DB
2. Call Router's commerce graph for AI classification
3. Update product enrichment field
"""

from .workflow import GardenerWorkflow
from .activities import (
    poll_pending_products,
    call_gardener_graph,
    update_product_enrichment,
)

TASK_QUEUE = "gardener-tasks"


def register(registry) -> None:
    """Register gardener module with worker registry."""
    registry.register(
        name="gardener",
        queue=TASK_QUEUE,
        workflows=[GardenerWorkflow],
        activities=[
            poll_pending_products,
            call_gardener_graph,
            update_product_enrichment,
        ],
    )


__all__ = [
    "GardenerWorkflow",
    "poll_pending_products",
    "call_gardener_graph",
    "update_product_enrichment",
    "register",
    "TASK_QUEUE",
]
