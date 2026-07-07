"""BrainSynapse recording side effects owned by the secure-node boundary."""

from __future__ import annotations

from contextunity.core import ContextToken, get_contextunit_logger
from contextunity.core.faults import fault_event
from contextunity.core.types import JsonDict

from contextunity.router.cortex.compiler.dlq0 import write_router_dlq_event
from contextunity.router.cortex.compiler.platform_tools.brain.client import get_brain_client
from contextunity.router.cortex.node_observation import NodeExecutionObservation

logger = get_contextunit_logger(__name__)


async def record_node_execution_observation(
    observation: NodeExecutionObservation,
    *,
    access_token: ContextToken,
) -> None:
    """Record post-node evidence, falling back to DLQ-0 when Brain is unavailable."""
    try:
        client = get_brain_client(observation["tenant_id"], access_token)
        await client.record_synapse(
            tenant_id=observation["tenant_id"],
            agent_id=observation["agent_id"],
            action_type=observation["action_type"],
            action_data=observation["action_data"],
            content_hash=observation["content_hash"],
            graph_name=observation["graph_name"],
            graph_run_id=observation["graph_run_id"],
            node_id=observation["node_id"],
            node_name=observation["node_name"],
            node_role=observation["node_role"],
            scope_path=observation["scope_path"],
            context_summary=observation["context_summary"],
            client_id=observation["client_id"],
            fault_class=observation["fault_class"],
            status=observation["status"],
            metadata=observation["metadata"],
        )
    except Exception as exc:
        metadata: JsonDict = {
            "source": "router.secure_node",
            "node_name": observation["node_name"],
            "node_role": observation["node_role"],
            "idempotency_key": str(observation["metadata"].get("idempotency_key", "")),
        }
        event = fault_event(
            exc,
            event_type="router.node.execution_synapse_write_failed",
            error_code="synapse.post_node_record_failed",
            tenant_id=observation["tenant_id"],
            graph_run_id=observation["graph_run_id"],
            node_id=observation["node_id"],
            content_hash=observation["content_hash"],
            retryable=True,
            provenance=["router.secure_node", "brain.record_synapse"],
            service="ContextRouter",
            component="secure_node",
            phase=2,
            metadata=metadata,
        )
        await write_router_dlq_event(event)
        logger.warning(
            "Post-node Synapse write failed: node=%s fault=%s",
            observation["node_name"],
            event["fault_class"],
        )


__all__ = ["record_node_execution_observation"]
