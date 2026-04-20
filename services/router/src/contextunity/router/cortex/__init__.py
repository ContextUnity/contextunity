"""RAG cortex - LangGraph agent implementation.

This package provides the LangGraph-based RAG agent for knowledge-driven question answering.

Usage:
    from contextunity.router.cortex import compile_graph
    from contextunity.router.modules.observability import get_langfuse_callbacks

    # Compile and invoke with tracing
    graph = compile_graph()
    callbacks = get_langfuse_callbacks(session_id="my_session", user_id="user123")
    result = graph.invoke(input_state, config={"callbacks": callbacks})
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from contextunity.router.cortex.builder import build_graph, compile_graph, reset_graph
    from contextunity.router.cortex.core_state import (
        AgentState,
        InputState,
        OutputState,
        get_last_user_query,
    )
    from contextunity.router.cortex.dispatcher import invoke_dispatcher, stream_dispatcher
    from contextunity.router.cortex.services import get_graph_service
    from contextunity.router.modules.retrieval.rag.models import Citation, RetrievedDoc

__all__ = [
    "AgentState",
    "InputState",
    "OutputState",
    "get_last_user_query",
    "Citation",
    "RetrievedDoc",
    "get_graph_service",
    "build_graph",
    "compile_graph",
    "reset_graph",
    # Dispatcher runner
    "invoke_dispatcher",
    "stream_dispatcher",
]


_EXPORTS: dict[str, str] = {
    # State
    "AgentState": "contextunity.router.cortex.core_state.AgentState",
    "InputState": "contextunity.router.cortex.core_state.InputState",
    "OutputState": "contextunity.router.cortex.core_state.OutputState",
    "get_last_user_query": "contextunity.router.cortex.core_state.get_last_user_query",
    # Models
    "Citation": "contextunity.router.modules.retrieval.rag.models.Citation",
    "RetrievedDoc": "contextunity.router.modules.retrieval.rag.models.RetrievedDoc",
    # Services
    "get_graph_service": "contextunity.router.cortex.services.get_graph_service",
    # Graph
    "build_graph": "contextunity.router.cortex.builder.build_graph",
    "compile_graph": "contextunity.router.cortex.builder.compile_graph",
    "reset_graph": "contextunity.router.cortex.builder.reset_graph",
    # Dispatcher runner
    "invoke_dispatcher": "contextunity.router.cortex.dispatcher.invoke_dispatcher",
    "stream_dispatcher": "contextunity.router.cortex.dispatcher.stream_dispatcher",
}


def __getattr__(name: str) -> Any:
    """Lazy re-exports to avoid import-time side effects and circular imports."""
    if name not in _EXPORTS:
        raise AttributeError(name)
    path = _EXPORTS[name]
    mod_name, attr = path.rsplit(".", 1)
    mod = importlib.import_module(mod_name)
    return getattr(mod, attr)
