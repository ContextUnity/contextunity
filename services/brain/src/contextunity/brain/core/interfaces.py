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
    from contextunity.core.tokens import ContextToken

    from contextunity.brain.core.state import GraphState

logger = get_contextunit_logger(__name__)


class BaseAgent(ABC):
    """Base class for LangGraph nodes (strict: nodes are classes).

    Implementations must be async and return partial state updates.
    """

    def __init__(self, registry: object | None = None) -> None:
        """Initialize a new instance of BaseAgent.

        Args:
            registry (object | None): The registry parameter.
        """
        # Registry access (agents can discover connectors/transformers/providers/models).
        self.registry = registry

    @abstractmethod
    async def process(self, state: GraphState) -> dict[str, Any]:
        """Process.

        Args:
            state (GraphState): The state parameter.

        Returns:
            dict[str, Any]: A dictionary containing the results.

        Raises:
            NotImplementedError: If a validation error occurs.
        """
        raise NotImplementedError

    async def __call__(self, state: GraphState) -> dict[str, Any]:
        """call  .

        Args:
            state (GraphState): The state parameter.

        Returns:
            dict[str, Any]: A dictionary containing the results.
        """
        return await self.process(state)


@runtime_checkable
class IRead(Protocol):
    """Read interface (optionally secured; enforced when security enabled)."""

    async def read(
        self,
        query: str,
        *,
        limit: int = 5,
        filters: dict[str, Any] | None = None,
        token: ContextToken,
    ) -> list[ContextUnit]:
        """Read.

        Args:
            query (str): The query parameter.

        Returns:
            list[ContextUnit]: A list of list[ContextUnit].
        """


@runtime_checkable
class IWrite(Protocol):
    """Write interface (optionally secured; enforced when security enabled)."""

    async def write(self, data: ContextUnit, *, token: ContextToken) -> None:
        """Write.

        Args:
            data (ContextUnit): The raw data dictionary or object.
        """


class BaseConnector(ABC):
    """Sources: produce raw data wrapped in ContextUnit envelope."""

    @abstractmethod
    async def connect(self) -> AsyncIterator[ContextUnit]:
        """Connect.

        Returns:
            AsyncIterator[ContextUnit]: An instance of AsyncIterator[ContextUnit].

        Raises:
            NotImplementedError: If a validation error occurs.
        """
        raise NotImplementedError


class BaseTransformer(ABC):
    """Logic pipes: pure-ish transformation over ContextUnit envelope."""

    def __init__(self) -> None:
        """Initialize a new instance of BaseTransformer."""
        self._params: dict[str, Any] = {}

    def configure(self, params: dict[str, Any] | None) -> None:
        """Optional configuration hook.

        Args:
            params (dict[str, Any] | None): The params parameter.
        """

        self._params = dict(params or {})

    @property
    def params(self) -> dict[str, Any]:
        """Params.

        Returns:
            dict[str, Any]: A dictionary containing the results.
        """
        return dict(self._params)

    @abstractmethod
    async def transform(self, envelope: ContextUnit) -> ContextUnit:
        """Transform.

        Args:
            envelope (ContextUnit): The envelope parameter.

        Returns:
            ContextUnit: An instance of ContextUnit.

        Raises:
            NotImplementedError: If a validation error occurs.
        """
        raise NotImplementedError


class BaseProvider(ABC):
    """Sinks: accept ContextUnit envelope and persist/return it somewhere."""

    @abstractmethod
    async def sink(self, envelope: ContextUnit, *, token: ContextToken) -> Any:
        """Sink.

        Args:
            envelope (ContextUnit): The envelope parameter.

        Returns:
            Any: The result of the operation.

        Raises:
            NotImplementedError: If a validation error occurs.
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
