"""Brain sync workflows - durable async sync between Commerce and Brain.

These workflows are triggered by Django signals and execute as durable
async operations in Temporal, solving the Django sync/gRPC async mismatch.
"""

from __future__ import annotations

from datetime import timedelta
from typing import TypedDict

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from contextcore import get_context_unit_logger

logger = get_context_unit_logger(__name__)


class SyncProductParams(TypedDict):
    """Parameters for product sync workflow."""

    product_id: int
    action: str  # "created" | "updated" | "deleted"
    tenant_id: str


class SyncDealerProductParams(TypedDict):
    """Parameters for dealer product sync workflow."""

    dealer_product_id: int
    tenant_id: str


@workflow.defn
class SyncProductToBrainWorkflow:
    """Sync Oscar Product to ContextBrain for KG and RAG.

    Workflow steps:
    1. Fetch product from Commerce database
    2. Generate embedding for product content
    3. Upsert to Brain with embedding and metadata
    """

    @workflow.run
    async def run(self, params: SyncProductParams) -> dict:
        """Execute the sync workflow."""
        product_id = params["product_id"]
        action = params["action"]

        # Skip deleted products for now
        if action == "deleted":
            return {"status": "skipped", "reason": "delete not implemented"}

        retry_policy = RetryPolicy(
            initial_interval=timedelta(seconds=1),
            maximum_attempts=3,
            backoff_coefficient=2.0,
        )

        # 1. Fetch product from Commerce
        product = await workflow.execute_activity(
            "fetch_product",
            args=[product_id],
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=retry_policy,
        )

        if not product:
            return {"status": "error", "reason": "product not found"}

        # 2. Generate embedding for product content
        content = product.get("content", "")
        embedding = await workflow.execute_activity(
            "generate_embedding",
            args=[content],
            start_to_close_timeout=timedelta(seconds=60),
            retry_policy=retry_policy,
        )

        # 3. Upsert to Brain
        result = await workflow.execute_activity(
            "upsert_to_brain",
            args=[
                {
                    "tenant_id": params.get("tenant_id", "default"),
                    "content": content,
                    "embedding": embedding,
                    "metadata": product.get("metadata", {}),
                    "source_type": "product",
                }
            ],
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=retry_policy,
        )

        return {"status": "synced", "brain_id": result.get("id", "")}


@workflow.defn
class SyncDealerProductToBrainWorkflow:
    """Sync DealerProduct to ContextBrain.

    Similar to SyncProductToBrainWorkflow but for raw dealer products.
    """

    @workflow.run
    async def run(self, params: SyncDealerProductParams) -> dict:
        """Execute dealer product sync."""
        dealer_product_id = params["dealer_product_id"]

        retry_policy = RetryPolicy(
            initial_interval=timedelta(seconds=1),
            maximum_attempts=3,
            backoff_coefficient=2.0,
        )

        # 1. Fetch dealer product
        product = await workflow.execute_activity(
            "fetch_dealer_product",
            args=[dealer_product_id],
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=retry_policy,
        )

        if not product:
            return {"status": "error", "reason": "dealer product not found"}

        # 2. Generate embedding
        content = product.get("content", "")
        embedding = await workflow.execute_activity(
            "generate_embedding",
            args=[content],
            start_to_close_timeout=timedelta(seconds=60),
            retry_policy=retry_policy,
        )

        # 3. Upsert to Brain with dealer_product source type
        result = await workflow.execute_activity(
            "upsert_to_brain",
            args=[
                {
                    "tenant_id": params.get("tenant_id", "default"),
                    "content": content,
                    "embedding": embedding,
                    "metadata": product.get("metadata", {}),
                    "source_type": "dealer_product",
                }
            ],
            start_to_close_timeout=timedelta(seconds=30),
            retry_policy=retry_policy,
        )

        return {"status": "synced", "brain_id": result.get("id", "")}


__all__ = ["SyncProductToBrainWorkflow", "SyncDealerProductToBrainWorkflow"]
