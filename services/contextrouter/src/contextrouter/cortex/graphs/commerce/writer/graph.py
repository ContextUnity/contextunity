"""
Commerce product writer subgraph.
"""

from __future__ import annotations

import logging

from langgraph.graph import END, START, StateGraph

from .nodes import make_generate_descriptions
from .state import WriterState

logger = logging.getLogger(__name__)


def build_writer_graph():
    """Create Writer subgraph for product descriptions.

    Flow:
        generate → END
    """
    graph = StateGraph(WriterState)

    node_gen = make_generate_descriptions()
    graph.add_node("generate", node_gen)

    graph.add_edge(START, "generate")
    graph.add_edge("generate", END)

    return graph.compile()
