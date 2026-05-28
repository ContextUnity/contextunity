"""Transformer base utilities -- shared helpers and abstract contracts for data transformation steps."""

from __future__ import annotations

from abc import ABC, abstractmethod

from contextunity.core import ContextUnit

from contextunity.router.core.interfaces import BaseTransformer


class Transformer(BaseTransformer, ABC):
    """Convenience base class for transformers."""

    name: str = "transformer"

    def _with_provenance(self, unit: ContextUnit, step: str) -> ContextUnit:
        """Append *step* to *unit.provenance* and return the unit for chaining."""
        if step.strip():
            unit.provenance.append(step.strip())
        return unit

    @abstractmethod
    async def transform(self, unit: ContextUnit) -> ContextUnit:
        """Apply this transformer’s logic to *unit* and return the mutated result."""


__all__ = ["Transformer"]
