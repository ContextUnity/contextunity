"""Post-node telemetry, token cleanup, and observation recording."""

from __future__ import annotations

from contextvars import Token
from typing import Protocol

from contextunity.core import ContextToken

from contextunity.router.cortex.compiler.types import CompilerNodeSpec
from contextunity.router.cortex.events import BrainEvent as BrainEventType
from contextunity.router.cortex.node_observation import NodeExecutionObservation
from contextunity.router.cortex.secure_node_facade_dependencies import (
    BrainEvent,
    logger,
    reset_current_access_token,
)
from contextunity.router.cortex.types import GraphState, StateUpdate


class DispatchCustomEvent(Protocol):
    """Dispatch an event to the active router telemetry sink."""

    def __call__(self, event_name: str, event: dict[str, BrainEventType]) -> None: ...


class BuildNodeExecutionObservation(Protocol):
    """Build the durable observation for one completed node."""

    def __call__(
        self,
        *,
        node_name: str,
        node_spec: CompilerNodeSpec,
        state: GraphState,
        token: ContextToken,
        started_at: float,
        result: StateUpdate | None,
        error: BaseException | None,
    ) -> NodeExecutionObservation: ...


class RecordNodeExecutionObservation(Protocol):
    """Persist one completed node observation."""

    async def __call__(
        self,
        observation: NodeExecutionObservation,
        *,
        access_token: ContextToken,
    ) -> None: ...


async def finalize_node_execution(
    token_ref: Token[ContextToken | None],
    *,
    node_name: str,
    node_spec: CompilerNodeSpec,
    effective_state: GraphState,
    recording_token: ContextToken | None,
    started_at: float,
    result: StateUpdate | None,
    error: BaseException | None,
    dispatch_custom_event: DispatchCustomEvent,
    build_node_execution_observation: BuildNodeExecutionObservation,
    record_node_execution_observation: RecordNodeExecutionObservation,
) -> None:
    """Dispatch completion, restore context, and record one node observation."""
    try:
        dispatch_custom_event("brain_event", {"event": BrainEvent(type="node_end", node=node_name)})
    except RuntimeError:
        pass
    reset_current_access_token(token_ref)
    if recording_token is None:
        return

    from contextunity.router.core.config.main import get_core_config

    if not get_core_config().memory.synapse_post_node_recording_enabled:
        return
    try:
        observation = build_node_execution_observation(
            node_name=node_name,
            node_spec=node_spec,
            state=effective_state,
            token=recording_token,
            started_at=started_at,
            result=result,
            error=error,
        )
    except Exception as exc:
        # A failed record already writes DLQ-0 inside the recorder; a failed *build*
        # must leave the same replayable trace with whatever attribution is known.
        from contextunity.core.faults import fault_event

        from contextunity.router.cortex.compiler.dlq0 import write_router_dlq_event

        event = fault_event(
            exc,
            event_type="router.node.observation_build_failed",
            error_code="synapse.observation_build_failed",
            node_id=node_name,
            retryable=False,
            provenance=["router.secure_node"],
            service="ContextRouter",
            component="secure_node",
            phase=2,
            metadata={"source": "router.secure_node", "node_name": node_name},
        )
        await write_router_dlq_event(event)
        logger.warning(
            "Post-node observation build failed without masking node result: node=%s error=%s",
            node_name,
            exc.__class__.__name__,
        )
        return
    try:
        await record_node_execution_observation(observation, access_token=recording_token)
    except Exception as exc:
        # The recorder owns its own DLQ-0 fallback; node output remains authoritative.
        logger.warning(
            "Post-node observation failed without masking node result: node=%s error=%s",
            node_name,
            exc.__class__.__name__,
        )
