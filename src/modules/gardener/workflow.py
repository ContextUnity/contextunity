"""
Gardener Workflow - Product enrichment orchestration.
"""

from __future__ import annotations

from datetime import timedelta
from typing import List

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from .activities import (
        poll_pending_products,
        call_gardener_graph,
        update_product_enrichment,
    )


DEFAULT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=5),
    maximum_attempts=3,
)


@workflow.defn
class GardenerWorkflow:
    """Workflow for product enrichment (taxonomy, NER, KG).

    Steps:
    1. Poll pending products from DB
    2. Call Router Gardener graph for classification
    3. Update product enrichment field

    Triggers: Cron schedule (every 5 min) or manual
    """

    @workflow.run
    async def run(
        self,
        tenant_id: str,
        batch_size: int = 50,
        max_batches: int = 10,
    ) -> dict:
        """Execute the gardener workflow.
        
        Args:
            tenant_id: Tenant identifier
            batch_size: Products per batch
            max_batches: Maximum batches to process (safety limit)
        """
        total_processed = 0
        total_errors = 0
        batches_processed = 0

        while batches_processed < max_batches:
            # 1. Poll pending products
            pending = await workflow.execute_activity(
                poll_pending_products,
                args=[tenant_id, batch_size],
                start_to_close_timeout=timedelta(minutes=2),
                retry_policy=DEFAULT_RETRY,
            )

            if not pending.get("product_ids"):
                break

            product_ids: List[int] = pending["product_ids"]
            batches_processed += 1

            # 2. Call Gardener graph
            enrichment = await workflow.execute_activity(
                call_gardener_graph,
                args=[product_ids, tenant_id],
                start_to_close_timeout=timedelta(minutes=10),
                retry_policy=DEFAULT_RETRY,
            )

            # 3. Update products
            for product_id in product_ids:
                result = enrichment.get("results", {}).get(str(product_id), {})
                error = enrichment.get("errors", {}).get(str(product_id))

                update_result = await workflow.execute_activity(
                    update_product_enrichment,
                    args=[product_id, tenant_id, result, error],
                    start_to_close_timeout=timedelta(minutes=1),
                    retry_policy=DEFAULT_RETRY,
                )

                if update_result.get("success"):
                    total_processed += 1
                else:
                    total_errors += 1

        return {
            "status": "success",
            "processed": total_processed,
            "errors": total_errors,
            "batches": batches_processed,
        }
