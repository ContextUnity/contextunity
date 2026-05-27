"""Core pipeline interfaces — shared ABCs for connectors and transformers.

``BaseConnector`` and ``BaseTransformer`` are service-agnostic primitives
used identically by Router and Brain.  They live in core so that both
services import from a single canonical definition.

Service-specific interfaces (``BaseAgent``, ``IRead``, ``IWrite``,
``BaseProvider``) remain in their owning services because their contracts
diverge (e.g. Brain requires ``ContextToken``; Router does not).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, AsyncIterator

if TYPE_CHECKING:
    from contextunity.core import ContextUnit


class BaseConnector(ABC):
    """Sources: produce raw data wrapped in ContextUnit envelope.

    Implementations yield ContextUnits asynchronously.  The caller is
    responsible for error handling and backpressure.
    """

    @abstractmethod
    async def connect(self) -> AsyncIterator[ContextUnit]:
        """Yield ContextUnits from the external data source.

        Yields:
            ContextUnit from the data source.
        """
        raise NotImplementedError
        yield  # pragma: no cover  # noqa: RET503


class BaseTransformer(ABC):
    """Logic pipes: pure-ish transformation over ContextUnit envelope.

    Supports optional configuration via ``configure()`` before transformation.
    """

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


__all__ = [
    "BaseConnector",
    "BaseTransformer",
]
