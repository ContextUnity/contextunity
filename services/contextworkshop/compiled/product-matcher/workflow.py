from datetime import timedelta
from typing import Any, Dict

from temporalio import workflow

with workflow.unsafe.imports_passed_through():

    from .activities import fetch_unmatched_activity, rlm_matcher_activity, save_matches_activity


@workflow.defn
class ProductmatcherWorkflow:
    """Generated pipeline"""

    @workflow.run
    async def run(self, tenant_id: str, **kwargs) -> Dict[str, Any]:
        results = {}

        # Stage: fetch_unmatched
        fetch_unmatched_result = await workflow.execute_activity(
            fetch_unmatched_activity,
            args=[tenant_id, kwargs],
            start_to_close_timeout=timedelta(minutes=5),
        )
        results["fetch_unmatched"] = fetch_unmatched_result

        # Stage: rlm_matcher
        rlm_matcher_result = await workflow.execute_activity(
            rlm_matcher_activity,
            args=[tenant_id, kwargs],
            start_to_close_timeout=timedelta(minutes=5),
        )
        results["rlm_matcher"] = rlm_matcher_result

        # Stage: save_matches
        save_matches_result = await workflow.execute_activity(
            save_matches_activity,
            args=[tenant_id, kwargs],
            start_to_close_timeout=timedelta(minutes=5),
        )
        results["save_matches"] = save_matches_result

        return results
