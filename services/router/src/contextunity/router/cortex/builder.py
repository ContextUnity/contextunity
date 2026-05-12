"""
Graph Dispatcher - Central graph selection and registry.

This module dispatches to the correct graph based on configuration.
Graphs can be:
1. Registered via @register_graph decorator
2. Overridden via router.override_path config
3. Built-in templates/graphs (rag_retrieval, rlm_bulk_matcher, dispatcher)

Usage:
    # Get compiled graph based on config
    graph = compile_graph()
    result = await graph.ainvoke({...})

    # Or build a specific built-in graph directly
    graph = compile_graph("rlm_bulk_matcher")

Configuration:
    # In config or environment
    router.graph = "rlm_bulk_matcher" # Use built-in matcher template
    router.graph = "rag_retrieval" # Use RAG graph (default)
    router.override_path = "myapp.graphs:project_builder"  # Project-specific graph
"""

from __future__ import annotations

import importlib
from typing import Any, Callable

from contextunity.core import GraphBuilderError
from langgraph.graph import StateGraph
from langgraph.graph.state import CompiledStateGraph

from contextunity.router.core import get_core_config
from contextunity.router.core.registry import graph_registry

_compiled_graph: CompiledStateGraph | None = None


def build_graph(graph_name: str | None = None) -> StateGraph:
    """Build graph by name or from config.

    Priority:
    1. Explicit graph_name argument
    2. router.override_path config (custom Python path)
    3. router.graph config (registered or built-in name)
    4. Default: rag_retrieval

    Args:
        graph_name: Optional explicit graph name to build

    Returns:
        Uncompiled StateGraph
    """
    from .compiler.builder import build_from_template

    cfg = get_core_config()

    # Explicit override path still wins (power-user wiring)
    if not graph_name and cfg.router.override_path:
        raw = (cfg.router.override_path or "").strip()
        if not raw:
            raise GraphBuilderError("Empty router.override_path")
        if ":" in raw:
            mod_name, attr = raw.split(":", 1)
        else:
            mod_name, attr = raw.rsplit(".", 1)
        mod = importlib.import_module(mod_name)
        obj: Any = getattr(mod, attr)
        if hasattr(obj, "build_graph"):
            graph = obj.build_graph()
            if isinstance(graph, StateGraph):
                return graph
            raise GraphBuilderError(f"build_graph returned invalid type: {type(graph)}")

        if callable(obj):
            graph = obj()
            if isinstance(graph, StateGraph):
                return graph
            raise GraphBuilderError(f"Callable returned invalid type: {type(graph)}")

        raise GraphBuilderError(f"router.override_path object is not callable: {raw}")

    # Determine graph key
    key = graph_name or (cfg.router.graph or "rag_retrieval").strip() or "rag_retrieval"

    # Check registry first (user-registered graphs)
    if graph_registry.has(key):
        graph = graph_registry.get(key)()
        if isinstance(graph, StateGraph):
            return graph
        raise GraphBuilderError(f"Registered graph '{key}' returned invalid type: {type(graph)}")

    # Built-in graphs
    from .dispatcher_agent import build_dispatcher_graph

    builtin_graphs: dict[str, Callable[[], StateGraph]] = {
        "rag_retrieval": lambda: build_from_template("retrieval_augmented"),
        "sql_analytics": lambda: build_from_template("retrieval_augmented"),
        # Domain templates (compose universal router_* platform tools)
        "gardener": lambda: build_from_template("gardener"),
        "enricher": lambda: build_from_template("enricher"),
        "news_pipeline": lambda: build_from_template("news_pipeline"),
        "rlm_bulk_matcher": lambda: build_from_template("rlm_bulk_matcher"),
        "dispatcher": build_dispatcher_graph,
    }

    # Optional: contextunity.zero privacy proxy graph
    try:
        from contextunity.zero.graph import build_zero_graph

        builtin_graphs["privacy_proxy"] = build_zero_graph
    except ImportError:
        pass

    if key not in builtin_graphs:
        known = sorted(set(graph_registry.list_keys()) | set(builtin_graphs.keys()))
        raise GraphBuilderError(f"Unknown graph='{key}'. Known: {known}")

    return builtin_graphs[key]()


def compile_graph(graph_name: str | None = None) -> CompiledStateGraph:
    """Compile and return graph (cached).

    Args:
        graph_name: Optional explicit graph name. If None, uses config.

    Returns:
        Compiled LangGraph ready for invoke/ainvoke.
    """
    global _compiled_graph

    # If specific name requested, don't use cache
    if graph_name:
        workflow = build_graph(graph_name)
        return workflow.compile()

    # Default: use cached graph from config
    if _compiled_graph is None:
        workflow = build_graph()
        _compiled_graph = workflow.compile()

    if _compiled_graph is None:
        raise GraphBuilderError("Failed to compile graph")

    return _compiled_graph


def reset_graph() -> None:
    """Reset cached graph (for testing or config reload)."""
    global _compiled_graph
    _compiled_graph = None


__all__ = ["build_graph", "compile_graph", "reset_graph"]
