"""Retired dispatcher trace writer topology node."""

from __future__ import annotations

from langchain_core.runnables import RunnableConfig

from contextunity.router.cortex.types import GraphState, StateUpdate


async def reflect_dispatcher(state: GraphState, config: RunnableConfig) -> StateUpdate:
    """Retain topology compatibility without performing terminal persistence.

    Secured execution finalization owns the single terminal Brain write after
    the complete graph run, including dispatcher flows.
    """
    _ = state, config
    return {}


__all__ = ["reflect_dispatcher"]
