"""SyncRouterClient — synchronous gRPC client for contextunity.router.
For Django views and other sync contexts.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from contextunity.core.grpc_client_errors import wrap_client_error

from .base import ContextUnit, build_default_metadata, get_metadata

if TYPE_CHECKING:
    from contextunity.core import ContextToken


class SyncRouterClient:
    """Synchronous client for interacting with contextunity.router (e.g. for Django views)."""

    def __init__(
        self,
        host: str | None = None,
        token: "ContextToken | None" = None,
    ):
        """Initialize the synchronous Router client.

        Args:
            host: Optional gRPC host string (e.g., 'localhost:50051'). If None,
                it resolves via the core configuration.
            token: Optional ContextToken containing tenant identity and scopes.
                Provides strict SPOT (Single Point of Truth) enforcement.
        """
        from contextunity.core.config import get_core_config
        from contextunity.core.discovery import resolve_service_endpoint
        from contextunity.core.grpc_utils import create_channel_sync
        from contextunity.core.sdk.clients._base import _load_protos
        from contextunity.core.sdk.identity import get_tenant_id

        cu_pb2, grpc_stub = _load_protos("router")

        config = get_core_config()
        configured_host = config.router_url or ""
        self.host = host or resolve_service_endpoint(
            "router",
            configured_host=configured_host,
            default_host="localhost:50051",
            tenant_id=get_tenant_id(),
        )
        self.token = token
        self.channel = create_channel_sync(self.host)
        self._stub = grpc_stub.RouterServiceStub(self.channel)
        self._cu_pb2 = cu_pb2

    def __enter__(self):
        """enter  ."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """exit  .

        Args:
            exc_type (Any): The exc type parameter.
            exc_val (Any): The exc val parameter.
            exc_tb (Any): The exc tb parameter.
        """
        self.close()

    def close(self):
        """Close the gRPC channel."""
        if self.channel:
            self.channel.close()

    def _get_metadata(self, custom_metadata: dict[str, Any] | None = None) -> list[tuple[str, str]]:
        """get metadata.

        Args:
            custom_metadata (dict[str, Any] | None): The custom metadata parameter.

        Returns:
            list[tuple[str, str]]: A list of list[tuple[str, str]].
        """
        return get_metadata(self.token, custom_metadata)

    def execute_agent(
        self,
        graph_name: str,
        payload: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], Any]:
        """Execute a LangGraph agent synchronously via the Router.

        Args:
            graph_name: Name of the registered graph (e.g., "rlm_bulk_matcher").
            payload: Graph input state (mapped to the "input" field).
            metadata: Additional key-value metadata to merge into the input.
                Supports per-call overrides like `langfuse_enabled`. Tenant
                identity is implicitly derived from the token.

        Returns:
            A tuple of (result_payload, metrics), where `result_payload` is a dict
            representing the execution result, and `metrics` contains latency
            and token usage data.

        Raises:
            PlatformServiceError: If the remote execution fails.
        """
        import time

        input_payload = dict(payload or {})
        default_meta = build_default_metadata()

        if metadata or default_meta:
            existing_meta = input_payload.get("metadata", {})
            if not isinstance(existing_meta, dict):
                existing_meta = {}
            input_payload["metadata"] = {**default_meta, **existing_meta, **(metadata or {})}

        unit = ContextUnit(
            payload={
                "agent_id": graph_name,
                "input": input_payload,
            },
            provenance=["sdk:sync_router_client:execute_agent"],
        )

        req = unit.to_protobuf(self._cu_pb2)
        grpc_metadata = self._get_metadata(metadata)
        t0 = time.monotonic()
        with wrap_client_error("Router", "ExecuteAgent"):
            response_pb = self._stub.ExecuteAgent(req, metadata=grpc_metadata, timeout=120)

        wall_ms = (time.monotonic() - t0) * 1000

        response = ContextUnit.from_protobuf(response_pb)
        res = dict(response.payload)
        metrics = response.metrics
        if metrics and not metrics.latency_ms:
            metrics.latency_ms = int(wall_ms)

        return res, metrics

    def execute_node(
        self,
        graph_name: str,
        node_name: str,
        state: dict[str, Any],
        metadata: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], Any]:
        """Execute a specific graph node synchronously via the Router.

        Args:
            graph_name: Name of the compiled graph.
            node_name: The specific node to execute. Must be registered
                within `router_callbacks`.
            state: The state dictionary to pass into the node.
            metadata: Additional request metadata.

        Returns:
            A tuple of (updated_state, metrics) after the node execution.

        Raises:
            PlatformServiceError: If the node execution encounters an error.
        """
        import time

        input_payload = {
            "graph_name": graph_name,
            "node_name": node_name,
            "state": state,
        }

        unit = ContextUnit(
            payload=input_payload,
            provenance=["sdk:sync_router_client:execute_node"],
        )
        req = unit.to_protobuf(self._cu_pb2)
        grpc_metadata = self._get_metadata(metadata)
        t0 = time.monotonic()
        with wrap_client_error("Router", "ExecuteNode"):
            response_pb = self._stub.ExecuteNode(req, metadata=grpc_metadata, timeout=120)

        wall_ms = (time.monotonic() - t0) * 1000

        response = ContextUnit.from_protobuf(response_pb)
        res = dict(response.payload)
        metrics = response.metrics
        if metrics and not metrics.latency_ms:
            metrics.latency_ms = int(wall_ms)

        return res, metrics

    def stream_agent(
        self,
        graph_name: str,
        payload: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ):
        """Stream a LangGraph agent execution synchronously via the Router.

        Args:
            graph_name: Name of the registered graph.
            payload: Graph input state.
            metadata: Optional metadata for the execution (e.g., langfuse settings).

        Yields:
            tuple: (event_type: str, event_data: dict, metrics: Any)
                Where `event_type` is 'progress', 'result', 'done', or 'error'.

        Raises:
            PlatformServiceError: If the remote stream setup or execution fails.
        """
        import time

        input_payload = dict(payload or {})
        default_meta = build_default_metadata()

        if metadata or default_meta:
            existing_meta = input_payload.get("metadata", {})
            if not isinstance(existing_meta, dict):
                existing_meta = {}
            input_payload["metadata"] = {**default_meta, **existing_meta, **(metadata or {})}

        unit = ContextUnit(
            payload={
                "agent_id": graph_name,
                "input": input_payload,
            },
            provenance=["sdk:sync_router_client:stream_agent"],
        )

        req = unit.to_protobuf(self._cu_pb2)
        grpc_metadata = self._get_metadata(metadata)
        t0 = time.monotonic()

        with wrap_client_error("Router", "StreamAgent"):
            # wrap_client_error works for generators if the generator is fully consumed
            # inside the block. But stream_agent is a generator itself. The 'yield'
            # will suspend execution, so wrap_client_error remains active.
            for response_pb in self._stub.StreamAgent(req, metadata=grpc_metadata, timeout=120):
                response = ContextUnit.from_protobuf(response_pb)
                res = response.payload
                event_type = res.get("event_type", "unknown")
                metrics = response.metrics

                if event_type == "progress":
                    yield ("progress", res, None)
                elif event_type == "result":
                    wall_ms = (time.monotonic() - t0) * 1000
                    if metrics and not metrics.latency_ms:
                        metrics.latency_ms = int(wall_ms)
                    yield ("result", res, metrics)
                elif event_type in ("done", "error"):
                    yield (event_type, res, metrics)


__all__ = ["SyncRouterClient"]
