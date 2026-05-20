"""Core abstract interfaces — ContextUnit transformer pipeline.

Provides :class:`BaseTransformer` and :class:`Transformer` ABCs for
building composable, pure-ish transformation stages over ContextUnit
payloads.  Used by extension modules for custom data processing pipelines.
"""

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

from .sdk import ContextUnit


class BaseTransformer(ABC):
    """Abstract base for ContextUnit transformers -- composable pipeline stages."""

    def __init__(self):
        """Initialize the transformer pipeline stage."""
        self._params: Dict[str, Any] = {}

    def configure(self, params: Optional[Dict[str, Any]] = None) -> None:
        """Configure the transformer stage with parameter dictionary.

        Args:
            params: Optional dictionary of key-value pairs used to configure
                the transformer stage.
        """
        self._params = dict(params or {})

    @property
    def params(self) -> Dict[str, Any]:
        """Get the current transformer configuration dictionary.

        Returns:
            Dict[str, Any]: A dictionary containing the active configuration parameters.
        """
        return self._params

    @abstractmethod
    async def transform(self, unit: ContextUnit) -> ContextUnit:
        """Apply transformation to the given ContextUnit and return the modified unit.

        Args:
            unit: The ContextUnit payload to transform.

        Returns:
            ContextUnit: The resulting transformed ContextUnit.
        """
        raise NotImplementedError


class Transformer(BaseTransformer, ABC):
    """Convenience base -- auto-appends ``name`` to provenance before delegating to ``_transform``."""

    name: str = "transformer"

    async def transform(self, unit: ContextUnit) -> ContextUnit:
        """Apply transformation, automatically appending the transformer name to the unit's provenance.

        Args:
            unit: The ContextUnit payload to transform.

        Returns:
            ContextUnit: The resulting transformed ContextUnit returned by the internal transformation.
        """
        unit.provenance.append(self.name)
        return await self._transform(unit)

    @abstractmethod
    async def _transform(self, unit: ContextUnit) -> ContextUnit:
        """Internal transformation logic to be implemented by subclass.

        Args:
            unit: The ContextUnit payload to transform.

        Returns:
            ContextUnit: The transformed ContextUnit.
        """
        pass


__all__ = ["BaseTransformer", "Transformer"]
