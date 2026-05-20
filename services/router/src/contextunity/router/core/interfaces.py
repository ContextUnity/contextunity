"""Core interfaces (ABCs + Protocols).
These interfaces are intentionally small and transport-agnostic.
Business logic lives in modules; orchestration lives in brain.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import (
    TYPE_CHECKING,
    Any,
    AsyncIterator,
    Protocol,
    runtime_checkable,
)

from contextunity.core import get_contextunit_logger

if TYPE_CHECKING:
    from contextunity.core import ContextUnit

    from contextunity.router.cortex.types import GraphState, StateUpdate

logger = get_contextunit_logger(__name__)


class BaseAgent(ABC):
    """Base class for LangGraph nodes (strict: nodes are classes).

    Implementations must be async and return partial state updates.
    """

    def __init__(self, registry: object | None = None) -> None:
        """Initialize with optional component registry.

        Args:
            registry: Component registry for discovering connectors,
                transformers, providers, and models at runtime.
        """
        # Registry access (agents can discover connectors/transformers/providers/models).
        self.registry = registry

    @abstractmethod
    async def process(self, state: GraphState) -> StateUpdate:
        """Execute agent logic on the current graph state.

        Subclasses must implement this to perform their domain-specific
        processing and return a partial state update.

        Args:
            state: Current LangGraph execution state.

        Returns:
            Partial state update dict to merge into the graph.
        """
        raise NotImplementedError

    async def __call__(self, state: GraphState) -> StateUpdate:
        """Callable shorthand — delegates to ``process``.

        Args:
            state: Current graph execution state.

        Returns:
            Result of ``self.process(state)``.
        """
        return await self.process(state)


@runtime_checkable
class IRead(Protocol):
    """Read interface for providers.

    Security is enforced at the SecureTool/secure_node boundary.
    """

    async def read(
        self,
        query: str,
        *,
        limit: int = 5,
        filters: dict[str, Any] | None = None,
    ) -> list[ContextUnit]:
        """Retrieve ContextUnits matching a query.

        Args:
            query: Natural-language or structured search expression.
            limit: Maximum results to return.
            filters: Optional provider-specific filter predicates.

        Returns:
            Ordered list of matching ContextUnits.
        """


@runtime_checkable
class IWrite(Protocol):
    """Write interface for providers.

    Security is enforced at the SecureTool/secure_node boundary.
    """

    async def write(self, data: ContextUnit) -> None:
        """Persist a ContextUnit to the underlying store.

        Args:
            data: ContextUnit payload to persist.
        """


class BaseConnector(ABC):
    """Sources: produce raw data wrapped in ContextUnit."""

    @abstractmethod
    async def connect(self) -> AsyncIterator[ContextUnit]:
        """Yield ContextUnits from the external data source.

        Implementations should produce units asynchronously. The caller
        is responsible for error handling and backpressure.

        Yields:
            ContextUnit from the data source.
        """
        raise NotImplementedError
        yield  # type: ignore


class BaseTransformer(ABC):
    """Logic pipes: pure-ish transformation over ContextUnit."""

    def __init__(self) -> None:
        """Initialize with empty configuration dict."""
        self._params: dict[str, object] = {}

    def configure(self, params: dict[str, object] | None) -> None:
        """Apply configuration parameters before transformation.

        Args:
            params: Key-value configuration dict, or ``None`` to reset.
        """

        self._params = dict(params or {})

    @property
    def params(self) -> dict[str, object]:
        """Return a defensive copy of the current configuration.

        Returns:
            Shallow copy of the internal params dict.
        """
        return dict(self._params)

    @abstractmethod
    async def transform(self, unit: ContextUnit) -> ContextUnit:
        """Apply domain-specific transformation to a ContextUnit.

        Args:
            unit: Input ContextUnit to transform.

        Returns:
            Transformed ContextUnit (may be the same instance, mutated).
        """
        raise NotImplementedError


class BaseProvider(ABC):
    """Sinks: accept ContextUnit and persist/return it somewhere.

    Security is enforced at the SecureTool/secure_node boundary.
    """

    @abstractmethod
    async def sink(self, unit: ContextUnit) -> None:
        """Persist a ContextUnit to the target storage.

        Args:
            unit: ContextUnit payload to persist.
        """
        raise NotImplementedError


__all__ = [
    "BaseAgent",
    "BaseConnector",
    "BaseTransformer",
    "BaseProvider",
    "IRead",
    "IWrite",
]
