"""
Matcher Workflow - Orchestrating DuckDB and RLM Deep Matching.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict

from temporalio import workflow
from temporalio.common import RetryPolicy

with workflow.unsafe.imports_passed_through():
    from .activities import (
        execute_duckdb_match,
        execute_heuristic_match,
        execute_router_rlm_match,
        export_catalogs,
        save_exact_matches,
    )


DEFAULT_RETRY = RetryPolicy(
    initial_interval=timedelta(seconds=2),
    backoff_coefficient=2.0,
    maximum_interval=timedelta(minutes=2),
    maximum_attempts=3,
)


@workflow.defn
class ProductMatchingWorkflow:
    """Hybrid Data Engineering + AI matching workflow.

    Steps:
    1. Export catalogs as Parquet (Worker -> Database)
    2. DuckDB Exact/Fuzzy Match (Worker -> Brain)
    3. Save Exact Matches (Worker -> Database)
    4. RLM Deep Match for leftovers (Worker -> Router)
    """

    @workflow.run
    async def run(
        self,
        tenant_id: str,
        custom_prompt: str = "",
        dealer_code: str = "",
        target_brand: str = "",
    ) -> Dict[str, Any]:
        """Execute the product matcher workflow."""
        workflow.logger.info(f"Starting ProductMatchingWorkflow for tenant: {tenant_id}")

        # 0. Fast Python memory matching of exact/fuzzy factors
        heuristic_results = await workflow.execute_activity(
            execute_heuristic_match,
            args=[tenant_id, dealer_code, target_brand],
            start_to_close_timeout=timedelta(minutes=10),
            retry_policy=DEFAULT_RETRY,
        )
        workflow.logger.info(
            f"Heuristic Match Phase complete: {heuristic_results.get('matched', 0)} matched out of {heuristic_results.get('total', 0)}."
        )

        # 1. Export Parquet Data Sink to S3
        catalogs = await workflow.execute_activity(
            export_catalogs,
            args=[tenant_id, dealer_code, target_brand],
            start_to_close_timeout=timedelta(minutes=5),
            retry_policy=DEFAULT_RETRY,
        )

        unmatched_url = catalogs.get("unmatched_url")
        canonical_url = catalogs.get("canonical_url")
        leftovers_put_url = catalogs.get("leftovers_put_url")
        leftovers_get_url = catalogs.get("leftovers_get_url")

        # Kept strictly for cleanup by the Worker after Router finishes
        s3_key_leftovers = catalogs.get("s3_key_leftovers")
        bucket_name = catalogs.get("bucket_name")

        if catalogs.get("unmatched_count", 0) == 0:
            workflow.logger.info("No unmatched products to process.")
            return {"status": "success", "message": "No unmatched products."}

        # 2. DuckDB Memory Joins via ContextBrain (Zero-Config HTTPS)
        duckdb_results = await workflow.execute_activity(
            execute_duckdb_match,
            args=[tenant_id, unmatched_url, canonical_url, leftovers_put_url],
            start_to_close_timeout=timedelta(minutes=5),
            retry_policy=DEFAULT_RETRY,
        )

        exact_matches = duckdb_results.get("duckdb_matches", [])
        duckdb_leftovers_count = duckdb_results.get("duckdb_leftovers_count", 0)

        # 3. Synchronize Exact Matches instantly back to Commerce
        if exact_matches:
            await workflow.execute_activity(
                save_exact_matches,
                args=[tenant_id, exact_matches],
                start_to_close_timeout=timedelta(minutes=2),
                retry_policy=DEFAULT_RETRY,
            )

        workflow.logger.info(f"DuckDB Phase complete: {len(exact_matches)} Exact, {duckdb_leftovers_count} Leftovers.")

        # 4. Route leftovers to Language Models (RLM Deep Match) via S3 Presigned GET
        rlm_results = {}
        if duckdb_leftovers_count > 0 and leftovers_get_url:
            rlm_results = await workflow.execute_activity(
                execute_router_rlm_match,
                args=[tenant_id, leftovers_get_url, s3_key_leftovers, bucket_name, custom_prompt],
                start_to_close_timeout=timedelta(minutes=60),  # Heavy RLM Execution
                retry_policy=DEFAULT_RETRY,
            )

        return {
            "status": "success",
            "duckdb_exact": len(exact_matches),
            "rlm_dispatched": duckdb_leftovers_count,
            "rlm_results": rlm_results,
        }
