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
    │   ├── node_executors/   # llm.py, federated.py, platform.py
    │   └── platform_tools/   # Self-contained tool files (logic + config)
    │       ├── __init__.py       # Declarative registration table
    │       ├── _base.py          # Generic executor factory (ONE error-handling path)
    │       ├── extract.py        # router_extract_query
    │       ├── intent.py         # router_detect_intent
    │       ├── retrieve.py       # router_retrieve
    │       ├── ground.py         # router_ground (native grounding)
    │       ├── generate.py       # router_generate
    │       ├── reflect.py        # router_reflect
    │       ├── suggest.py        # router_suggest
    │       ├── no_results.py     # router_no_results
    │       ├── visualize.py      # router_sql_visualize (generic data→components)
    │       ├── memory.py         # Brain memory helpers
    │       ├── content.py        # Universal content tools (7 router_* tools)
    │       ├── rlm.py            # RLM platform tool (router_rlm_process)
    │       ├── sql/              # SQL-specific (planner, verifier, helpers, executor)
    │       ├── brain.py          # Brain service tools
    │       ├── shield.py         # Shield service tools
    │       ├── worker.py         # Worker service tools
    │       ├── zero.py           # Zero service tools
    │       └── language.py       # Language tools
    │
    ├── states/               # Graph state definitions (per-domain)
    │   ├── sql_state.py      # SqlAnalyticsState
    │   └── sql_schemas.py    # SQL state update schemas
    │
    └── dispatcher_agent/     # Meta-routing agent (selects sub-graphs by intent)

    cortex/utils/
    └── pii.py                # PiiSession — LLM call middleware (Zero anonymization)

All domain graphs (commerce, news, etc.) are now compiled via YAML templates
or custom manifests registered through the multi-graph manifest protocol.

Usage:
    from contextunity.router.cortex.graphs import compile_graph
    graph = compile_graph()  # Uses router.graph config
"""

from __future__ import annotations

import importlib
from typing import Any


def __getattr__(name: str) -> Any:
    """Lazy-load graph submodules on first access."""
    _dispatcher_exports = {"build_graph", "compile_graph", "reset_graph"}
    if name in _dispatcher_exports:
        mod = importlib.import_module(".dispatcher", __name__)
        return getattr(mod, name)

    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "build_graph",
    "compile_graph",
    "reset_graph",
]
