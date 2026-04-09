"""RAG cortex - LangGraph agent implementation.

This package provides the LangGraph-based RAG agent for knowledge-driven question answering.

Usage:
    from cu.router.cortex import compile_graph, invoke_agent, stream_agent
    from cu.router.modules.observability import get_langfuse_callbacks

    # Compile and invoke with tracing
    graph = compile_graph()
    callbacks = get_langfuse_callbacks(session_id="my_session", user_id="user123")
    result = graph.invoke(input_state, config={"callbacks": callbacks})

    # Or use the runner helpers (tracing included automatically)
    result = await invoke_agent(messages, session_id, platform)
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from cu.router.cortex.graphs.brain import build_graph, compile_graph, reset_graph
    from cu.router.cortex.runners.ingestion import invoke_ingestion, stream_ingestion

    from cu.router.cortex.models import Citation, RetrievedDoc
    from cu.router.cortex.runners.chat import (
        create_input_from_query,
        invoke_agent,
        invoke_agent_sync,
        stream_agent,
    )
    from cu.router.cortex.services import get_graph_service
    from cu.router.cortex.state import (
        AgentState,
        InputState,
        OutputState,
        get_last_user_query,
    )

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
    "create_input_from_query",
    "invoke_agent",
    "invoke_agent_sync",
    "reset_graph",
    "stream_agent",
    # Ingestion runner
    "invoke_ingestion",
    "stream_ingestion",
    # Dispatcher runner
    "invoke_dispatcher",
    "stream_dispatcher",
]


_EXPORTS: dict[str, str] = {
    # State
    "AgentState": "cu.router.cortex.state.AgentState",
    "InputState": "cu.router.cortex.state.InputState",
    "OutputState": "cu.router.cortex.state.OutputState",
    "get_last_user_query": "cu.router.cortex.state.get_last_user_query",
    # Models
    "Citation": "cu.router.cortex.models.Citation",
    "RetrievedDoc": "cu.router.cortex.models.RetrievedDoc",
    # Services
    "get_graph_service": "cu.router.cortex.services.get_graph_service",
    # Graph
    "build_graph": "cu.router.cortex.graphs.brain.build_graph",
    "compile_graph": "cu.router.cortex.graphs.brain.compile_graph",
    "compile_graph_from_recipe": "cu.router.cortex.graphs.rag_ingestion.compile_graph_from_recipe",
    "reset_graph": "cu.router.cortex.graphs.brain.reset_graph",
    # Runner
    "create_input_from_query": "cu.router.cortex.runners.chat.create_input_from_query",
    "invoke_agent": "cu.router.cortex.runners.chat.invoke_agent",
    "invoke_agent_sync": "cu.router.cortex.runners.chat.invoke_agent_sync",
    "stream_agent": "cu.router.cortex.runners.chat.stream_agent",
    # Ingestion runner
    "invoke_ingestion": "cu.router.cortex.runners.ingestion.invoke_ingestion",
    "stream_ingestion": "cu.router.cortex.runners.ingestion.stream_ingestion",
    # Dispatcher runner
    "invoke_dispatcher": "cu.router.cortex.runners.dispatcher.invoke_dispatcher",
    "stream_dispatcher": "cu.router.cortex.runners.dispatcher.stream_dispatcher",
}


def __getattr__(name: str) -> Any:
    """Lazy re-exports to avoid import-time side effects and circular imports."""
    if name not in _EXPORTS:
        raise AttributeError(name)
    path = _EXPORTS[name]
    mod_name, attr = path.rsplit(".", 1)
    mod = importlib.import_module(mod_name)
    return getattr(mod, attr)
