"""
Matcher Module - Product Matching Orchestration.

Temporal workflow for Hybrid Matching:
1. Export catalogs as Parquet (Worker -> FS)
2. Execute DuckDB Fast Matching (Worker -> Brain)
3. Link exact matches directly (Worker -> DB)
4. Execute Router RLM for deep semantic matching (Worker -> Router)
"""

from .activities import (
    execute_duckdb_match,
    execute_router_rlm_match,
    export_catalogs,
    save_exact_matches,
)
from .workflow import ProductMatchingWorkflow

TASK_QUEUE = "matcher-tasks"


def register(registry) -> None:
    """Register matcher module with worker registry."""
    registry.register(
        name="matcher",
        queue=TASK_QUEUE,
        workflows=[ProductMatchingWorkflow],
        activities=[
            export_catalogs,
            execute_duckdb_match,
            save_exact_matches,
            execute_router_rlm_match,
        ],
    )


__all__ = [
    "ProductMatchingWorkflow",
    "export_catalogs",
    "execute_duckdb_match",
    "save_exact_matches",
    "execute_router_rlm_match",
    "register",
    "TASK_QUEUE",
]
