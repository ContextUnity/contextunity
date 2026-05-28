"""RouterClient — async gRPC client for contextunity.router.
Uses ContextUnit protocol for all gRPC communication.
Provides execute_agent()/stream_agent()/execute_node() for calling
Router-managed graphs and callbacks remotely.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Any

from contextunity.core.grpc_client_errors import wrap_client_error
from contextunity.core.sdk.responses import (
    ExecuteAgentResult,
    ExecuteNodeResult,
    StreamEvent,
    is_brain_event,
    is_progress_event,
    is_result_event,
    is_terminal_event,
)

from .._base import BaseServiceClient
from .base import ContextUnit, build_default_metadata

if TYPE_CHECKING:
    from contextunity.core import ContextToken
    from contextunity.core.sdk.models import UnitMetrics


class RouterClient(BaseServiceClient):
    """Async client for interacting with contextunity.router using ContextUnit protocol.

    Example:
        async with RouterClient(token=my_token) as client:
            result = await client.execute_agent(
                "rlm_bulk_matcher",
                {"intent": "match", "unmatched_products": [...]},
            )
    """

    _service_name = "router"
    _default_port = "50051"
    _config_url_attr = "router_url"
    _stub_class_name = "RouterServiceStub"

    def __init__(
        self,
        host: str | None = None,
        token: "ContextToken | None" = None,
    ):
        """Initialize the async RouterClient.

        Args:
            host: Optional explicit gRPC host address.
            token: Authentication token for Router access.
        """
        super().__init__(host=host, token=token)

    async def execute_node(
        self,
        graph_name: str,
        node_name: str,
        state: dict[str, Any],
        metadata: dict[str, Any] | None = None,
    ) -> ExecuteNodeResult:
        """Execute a specific graph node via Router.

        Args:
            graph_name: Name of the compiled graph (e.g., "rlm_bulk_matcher").
            node_name: Node to execute (must be in router_callbacks).
            state: State dictionary to pass to the node.
            metadata: Additional metadata. Tenant identity is derived from
                the ContextToken on the server — never passed in-band.

        Returns:
            Updated state dict after node execution.
        """
        input_payload = {
            "graph_name": graph_name,
            "node_name": node_name,
            "state": state,
        }

        unit = ContextUnit(
            payload=input_payload,
            provenance=["sdk:router_client:execute_node"],
        )
        req = unit.to_protobuf(self._cu_pb2)
        grpc_metadata = self._get_metadata()
        with wrap_client_error("Router", "ExecuteNode"):
            response_pb = await self._stub.ExecuteNode(req, metadata=grpc_metadata)

        response = ContextUnit.from_protobuf(response_pb)
        payload = response.payload
        return ExecuteNodeResult(**payload)

    async def execute_agent(
        self,
        graph_name: str,
        payload: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ExecuteAgentResult:
        """Execute a LangGraph agent via Router.

        Args:
            graph_name: Name of the registered graph (e.g., "rlm_bulk_matcher", "gardener").
            payload: Graph input state (becomes the "input" field).
            metadata: Key-value pairs merged into input.metadata on the Router side.
                      Use this to pass per-call settings such as ``langfuse_enabled``,
                      ``langfuse_project_id``, etc.  The caller is responsible for
                      reading these from its own config layer. Tenant identity is
                      derived from the ContextToken — never passed in-band.

        Returns:
            Graph execution result as a dict.
        """
        input_payload = dict(payload or {})
        default_meta = build_default_metadata()

        if metadata or default_meta:
            existing_meta = input_payload.get("metadata", {})
            if not isinstance(existing_meta, dict):
                existing_meta = {}
            # caller metadata and explicit input override defaults
            input_payload["metadata"] = {**default_meta, **existing_meta, **(metadata or {})}

        unit = ContextUnit(
            payload={
                "agent_id": graph_name,
                "input": input_payload,
            },
            provenance=["sdk:router_client:execute_agent"],
        )

        req = unit.to_protobuf(self._cu_pb2)
        grpc_metadata = self._get_metadata()
        with wrap_client_error("Router", "ExecuteAgent"):
            response_pb = await self._stub.ExecuteAgent(req, metadata=grpc_metadata)

        response = ContextUnit.from_protobuf(response_pb)
        payload = response.payload
        return ExecuteAgentResult(**payload)

    async def stream_agent(
        self,
        graph_name: str,
        payload: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AsyncIterator[tuple[str, StreamEvent, UnitMetrics | None]]:
        """Stream a LangGraph agent via the Router.

        Args:
            graph_name: Name of the registered graph (e.g., "rlm_bulk_matcher").
            payload: Graph input state (mapped to the "input" field).
            metadata: Additional key-value metadata to merge into the input.
                Tenant identity is implicitly derived from the ContextToken.

        Yields:
            tuple: (event_type: str, event_data: dict, metrics: Any)
                Where `event_type` is 'progress', 'result', 'done', or 'error'.

        Raises:
            PlatformServiceError: If the remote stream execution fails.
        """
        import time

        input_payload = dict(payload or {})
        default_meta = build_default_metadata()

        if metadata or default_meta:
            existing_meta = input_payload.get("metadata", {})
            if not isinstance(existing_meta, dict):
                existing_meta = {}
            # caller metadata and explicit input override defaults
            input_payload["metadata"] = {**default_meta, **existing_meta, **(metadata or {})}

        unit = ContextUnit(
            payload={
                "agent_id": graph_name,
                "input": input_payload,
            },
            provenance=["sdk:router_client:stream_agent"],
        )

        req = unit.to_protobuf(self._cu_pb2)
        grpc_metadata = self._get_metadata()
        t0 = time.monotonic()

        with wrap_client_error("Router", "StreamAgent"):
            async for response_pb in self._stub.StreamAgent(req, metadata=grpc_metadata, timeout=120):
                response = ContextUnit.from_protobuf(response_pb)
                res = response.payload
                event_type = res.get("event_type", "unknown")
                metrics = response.metrics

                if is_progress_event(res):
                    yield ("progress", res, None)
                elif is_result_event(res):
                    wall_ms = (time.monotonic() - t0) * 1000
                    if metrics and not metrics.latency_ms:
                        metrics.latency_ms = int(wall_ms)
                    yield ("result", res, metrics)
                elif is_brain_event(res):
                    yield ("brain_event", res, metrics)
                elif is_terminal_event(res):
                    yield (event_type, res, metrics)


__all__ = ["RouterClient"]
