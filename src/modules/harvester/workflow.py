"""
Harvest Workflow - Vendor data import orchestration.
"""

from __future__ import annotations

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from .activities import fetch_vendor_data, transform_raw_data, save_to_brain


DEFAULT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=5),
    maximum_attempts=3,
)


@workflow.defn
class HarvestWorkflow:
    """Workflow for importing vendor data.

    Steps:
    1. Fetch raw data from vendor URL/file
    2. Transform using supplier-specific transformer
    3. Save to Brain via gRPC

    Triggers: Cron schedule or manual CLI
    """

    @workflow.run
    async def run(self, supplier_code: str, tenant_id: str) -> dict:
        """Execute the harvest workflow.
        
        Args:
            supplier_code: Supplier identifier
            tenant_id: Tenant for multi-tenancy
        """
        # 1. Fetch raw data
        fetch_result = await workflow.execute_activity(
            fetch_vendor_data,
            args=[supplier_code, tenant_id],
            start_to_close_timeout=timedelta(minutes=10),
            retry_policy=DEFAULT_RETRY,
        )

        if fetch_result.get("error"):
            return {"status": "error", "error": fetch_result["error"]}

        # 2. Transform
        transform_result = await workflow.execute_activity(
            transform_raw_data,
            args=[supplier_code, fetch_result["raw_items"]],
            start_to_close_timeout=timedelta(minutes=15),
            retry_policy=DEFAULT_RETRY,
        )

        # 3. Save to Brain
        save_result = await workflow.execute_activity(
            save_to_brain,
            args=[transform_result["items"], supplier_code, tenant_id],
            start_to_close_timeout=timedelta(minutes=10),
            retry_policy=DEFAULT_RETRY,
        )

        return {
            "status": "success",
            "supplier": supplier_code,
            "fetched": fetch_result.get("count", 0),
            "transformed": transform_result.get("count", 0),
            "saved": save_result.get("count", 0),
        }
