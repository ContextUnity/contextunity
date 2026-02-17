"""SQL analytics graph — full pipeline for data analysis.

    planner → execute_sql → anonymize_results → verifier
    → visualizer → deanonymize_results → reflect → END

Usage:
    from contextrouter.cortex.graphs.sql_analytics import build_sql_analytics_graph

    graph = build_sql_analytics_graph(config)
    result = await graph.ainvoke(initial_state)
"""

from contextrouter.cortex.graphs.sql_analytics.builder import build_sql_analytics_graph
from contextrouter.cortex.graphs.sql_analytics.state import SqlAnalyticsState

__all__ = ["SqlAnalyticsState", "build_sql_analytics_graph"]
