"""
Sync Workflow - Channel synchronization orchestration.
"""

from __future__ import annotations

from datetime import timedelta

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from .activities import sync_to_channel


DEFAULT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=5),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=10),
    maximum_attempts=3,
)


@workflow.defn
class SyncWorkflow:
    """Workflow for syncing products to external channels.

    Steps:
    1. Get products ready for sync
    2. Push to channel (Horoshop, Prom, etc.)
    3. Update sync status

    Triggers: Cron schedule or on enrichment complete
    """

    @workflow.run
    async def run(
        self,
        channel: str,
        tenant_id: str,
        sync_type: str = "full",
    ) -> dict:
        """Execute the sync workflow.
        
        Args:
            channel: Target channel (horoshop, prom, rozetka)
            tenant_id: Tenant identifier
            sync_type: "full" or "incremental"
        """
        result = await workflow.execute_activity(
            sync_to_channel,
            args=[channel, tenant_id, sync_type],
            start_to_close_timeout=timedelta(minutes=30),
            retry_policy=DEFAULT_RETRY,
        )

        return result
