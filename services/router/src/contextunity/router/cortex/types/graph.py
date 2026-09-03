"""Typed LangGraph runtime boundaries."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Hashable, Mapping, Sequence
from typing import Protocol, TypeAlias, TypeGuard, TypeVar, runtime_checkable

from langchain_core.runnables import Runnable, RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import StateGraph

from .state import GraphState, StateUpdate

_StateT = TypeVar("_StateT", bound=GraphState)


class CortexGraph(StateGraph[_StateT]):
    """StateGraph subclass bound to ``GraphState``.

    Inheriting from ``StateGraph[GraphState]`` satisfies ty's
    ``TypedDictLikeV1`` protocol bound structurally, which enables
    clean ``add_node`` calls without any suppression directives.

    Args:
        state_type: The TypedDict schema for this graph.
                    Defaults to ``GraphState``; pass a subclass
                    (e.g. ``DispatcherState``) for domain-specific graphs.
    """

    def __init__(self, state_type: type[_StateT]) -> None:
        """Delegate to ``StateGraph`` using *state_type*."""
        super().__init__(state_type)

    def add_typed_node(self, node: str, action: NodeFunc | Runnable[object, object]) -> None:
        """Add a named node without leaking LangGraph overload details."""
        from .graph_boundary import graph_add_typed_node

        graph_add_typed_node(self, node, action)

    def add_typed_edge(self, start_key: str, end_key: str) -> None:
        """Add a fixed edge between two nodes."""
        _ = super().add_edge(start_key, end_key)

    def add_typed_conditional_edges(
        self,
        source: str,
        path: Callable[[GraphState], Hashable | Sequence[Hashable]],
        path_map: Mapping[str, str],
    ) -> None:
        """Add conditional routing with a simple string path map."""
        from .graph_boundary import graph_add_typed_conditional_edges

        graph_add_typed_conditional_edges(self, source, path, path_map)

    def set_typed_entry_point(self, key: str) -> None:
        """Set the graph entry point using a narrow signature."""
        _ = super().set_entry_point(key)

    def compile_typed(
        self,
        checkpointer: BaseCheckpointSaver[str] | None = None,
    ) -> RunnableGraph:
        """Compile the graph behind a target-local typed wrapper."""
        from .graph_boundary import graph_compile_typed

        return graph_compile_typed(self, checkpointer)


class GraphNodeExecutor(Protocol):
    """Single compiled-graph node runnable (``ExecuteNode`` path)."""

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
    ) -> object:
        """Execute this node only."""
        ...


class RunnableGraph(Protocol):
    """Compiled LangGraph boundary used by execution mixins (``ainvoke`` / ``astream_events``)."""

    @property
    def nodes(self) -> dict[str, GraphNodeExecutor]:
        """Registered node executors keyed by manifest node name."""
        ...

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
        """Run the graph to completion."""
        ...

    def astream_events(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        version: str = "v2",
        **kwargs: object,
    ) -> AsyncIterator[dict[str, object]]:
        """Stream LangGraph v2 events."""
        ...


GraphFactoryProduct: TypeAlias = (
    RunnableGraph | StateGraph[GraphState, None, GraphState, GraphState] | object
)
"""Product of ``RunnableGraphFactory.build()`` — compiled runnable, uncompiled ``StateGraph``, or compiled LangGraph instance (narrow with ``is_runnable_graph`` / ``isinstance(..., StateGraph)``)."""


@runtime_checkable
class RunnableGraphFactory(Protocol):
    """Registry graph factory (distinct from Brain ``GraphBuilder`` / ``RouterGraphBuilderError``).

    Registered via ``graph_registry`` and resolved by ``resolve_graph`` (compiled) or
    ``cortex.builder.build_graph`` (uncompiled ``StateGraph``).
    """

    def build(self) -> GraphFactoryProduct:
        """Build or return a graph topology for registry resolution."""
        ...


def is_runnable_graph(value: object) -> TypeGuard[RunnableGraph]:
    """Runtime guard for registry-built compiled graphs (structural, not LangGraph generics)."""
    return (
        callable(getattr(value, "ainvoke", None))
        and callable(getattr(value, "astream_events", None))
        and hasattr(value, "nodes")
    )


NodeActionResult: TypeAlias = StateUpdate | Awaitable[StateUpdate]
"""Normalized result accepted from a graph node action before secure wrapping."""


class NodeAction(Protocol):
    """Input action accepted by secure graph-node composition.

    A node may return a ``StateUpdate`` immediately or an awaitable resolving
    to one. The secure wrapper normalizes both forms to ``NodeFunc``.
    """

    def __call__(self, state: GraphState, config: RunnableConfig) -> NodeActionResult:
        """Return an immediate or awaitable graph-state update."""
        ...


class NodeFunc(Protocol):
    """Async graph node executor emitted by secure graph-node composition.

    Using a Protocol instead of ``Callable`` avoids positional-only argument
    resolution in Pyright, which perfectly satisfies LangGraph's node bounds.
    """

    async def __call__(self, state: GraphState, config: RunnableConfig) -> StateUpdate:
        """Execute normalized node logic within the LangGraph pipeline.

        Args:
            state: The current full state of the graph.
            config: LangChain runtime configuration containing callbacks, tags, metadata, etc.

        Returns:
            A partial state update dictionary containing fields to merge into the graph state.
        """
        ...
