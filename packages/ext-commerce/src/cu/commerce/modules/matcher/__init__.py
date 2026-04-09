"""
Matcher Module - Product Matching Orchestration.

Pipeline (all via gRPC):
1. Heuristic matching (fast, in-memory)
2. Export catalogs as Parquet (Commerce → S3)
3. DuckDB exact matching (Brain gRPC)
4. Save exact matches (Commerce BiDi)
5. RLM deep matching for leftovers (Router LangGraph)
"""

from .activities import (
    execute_duckdb_match,
    execute_heuristic_match,
    execute_router_rlm_match,
    export_catalogs,
    save_exact_matches,
)
from .workflow import ProductMatchingWorkflow, run_product_matching

__all__ = [
    "ProductMatchingWorkflow",
    "run_product_matching",
    "export_catalogs",
    "execute_heuristic_match",
    "execute_duckdb_match",
    "save_exact_matches",
    "execute_router_rlm_match",
]
