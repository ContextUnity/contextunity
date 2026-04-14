"""
contextunity.router graphs package.

Structure:
    graphs/
    ├── dispatcher.py         # Central graph selection (by config/registry)
    ├── secure_node.py        # Security wrapper (make_secure_node)
    ├── config_resolution.py  # Node config helper (manifest → config lookup)
    │
    ├── compiler/             # Graph Compiler — builds graphs from YAML manifests
    │   ├── builder.py        # build_custom_graph() — main entry point
    │   └── node_executors/   # llm.py, federated.py, platform.py
    │
    ├── dispatcher_agent/     # Meta-routing agent (selects sub-graphs by intent)
    │
    ├── rag_retrieval/        # RAG pipeline (retrieve → generate)
    │   ├── graph.py, extract.py, intent.py, retrieve.py, generate.py, suggest.py
    │
    ├── commerce/             # Commerce domain (subgraph architecture)
    │   ├── gardener/, matcher/, lexicon/, enricher/, writer/, chat/, queue/
    │
    ├── sql_analytics/        # SQL Analytics graph (NSZU, analytics)
    │
    └── news_engine/          # News Engine (PinkPony harvester + showrunner)

Usage:
    # Via dispatcher (config-based)
    from contextunity.router.cortex.graphs import compile_graph
    graph = compile_graph()  # Uses router.graph config

    # Direct access (no heavy imports)
    from contextunity.router.cortex.graphs.commerce import build_commerce_graph
"""

from __future__ import annotations

import importlib
from typing import Any

# ── Lazy imports to avoid pulling in heavy dependencies (joblib, etc.)
# when only a lightweight subgraph is needed. ──


def __getattr__(name: str) -> Any:
    """Lazy-load graph submodules on first access."""
    # Commerce graph exports
    _commerce_exports = {
        "ChatState",
        "CommerceState",
        "GardenerState",
        "MatcherState",
        "build_commerce_graph",
        "create_chat_subgraph",
        "build_gardener_graph",
        "create_lexicon_subgraph",
        "create_matcher_subgraph",
        "create_rlm_bulk_matcher_subgraph",
        "invoke_chat",
    }
    if name in _commerce_exports:
        mod = importlib.import_module(".commerce", __name__)
        return getattr(mod, name)

    # RAG graph
    if name == "rag_retrieval":
        return importlib.import_module(".rag_retrieval.graph", __name__)

    # Dispatcher
    _dispatcher_exports = {"build_graph", "compile_graph", "reset_graph"}
    if name in _dispatcher_exports:
        mod = importlib.import_module(".dispatcher", __name__)
        return getattr(mod, name)

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    # Dispatcher
    "build_graph",
    "compile_graph",
    "reset_graph",
    # Commerce
    "build_commerce_graph",
    "CommerceState",
    # Chat
    "create_chat_subgraph",
    "invoke_chat",
    "ChatState",
    # Gardener
    "build_gardener_graph",
    "GardenerState",
    # Lexicon
    "create_lexicon_subgraph",
    # Matcher
    "create_matcher_subgraph",
    "create_rlm_bulk_matcher_subgraph",
    "MatcherState",
    # RAG
    "rag_retrieval",
]
