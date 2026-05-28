"""ExecuteNode mixin -- handles single-node execution RPCs for graph debugging and testing."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.permissions import Permissions

from contextunity.router.core.context import (
    get_accumulated_provenance,
    init_provenance_accumulator,
    reset_current_access_token,
    reset_provenance_accumulator,
    set_current_access_token,
)
from contextunity.router.modules.observability import (
    get_langfuse_trace_id,
    get_langfuse_trace_url,
    trace_context,
)
from contextunity.router.service.decorators import grpc_error_handler
from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.payloads import ExecuteNodePayload
from contextunity.router.service.security import sanitize_for_struct, validate_dispatcher_access

from .helpers import (
    _resolve_tenant_id,
    build_execution_token,
    build_run_config,
    log_execution_trace,
    prepare_execution,
    resolve_graph,
    serialize_messages,
)
from .types import ProjectGraphMap, TenantConfigMap

if TYPE_CHECKING:
    pass

logger = get_contextunit_logger(__name__)


def _extract_graph_key(resolved_name: str) -> str:
    """Extract the manifest graph key from a ``project:<id>:<key>`` name.

    Args:
        resolved_name: Fully qualified registry name.

    Returns:
        The graph key portion, or the original name if not namespaced.
    """
    parts = resolved_name.split(":", 2)
    if len(parts) == 3 and parts[0] == "project":
        return parts[2]
    return resolved_name


class NodeExecutionMixin:
    """Mixin providing the ``ExecuteNode`` gRPC handler for single-node execution."""

    _project_graphs: ProjectGraphMap = {}
    _project_configs: TenantConfigMap = {}

    @grpc_error_handler
    async def ExecuteNode(self, request, context):
        """Execute a single node from a compiled graph (unary RPC).

        Validates access, checks ``router_callbacks`` allowlist,
        invokes the isolated node, and returns the result with trace data.

        Raises:
            ConfigurationError: If the payload or node name is invalid.
            SecurityError: If the token check or callback allowlist fails.
        """
        unit = parse_unit(request)

        try:
            params = ExecuteNodePayload(**unit.payload)
        except Exception as e:  # graceful-degrade: node cleanup must not mask primary error
            raise ConfigurationError(
                message=f"Invalid ExecuteNode payload: {e}",
            ) from e

        token = validate_dispatcher_access(
            unit,
            context,
            permission=Permissions.ROUTER_EXECUTE_NODE,
            rpc_name="ExecuteNode",
        )
        tenant_id = _resolve_tenant_id(token)

        graph_name, graph = resolve_graph(params.graph_name, tenant_id, self._project_graphs)

        # M2.8 Validation: Ensure node is exposed via `router_callbacks`
        graph_key = _extract_graph_key(graph_name)
        callbacks_map = getattr(self, "_project_router_callbacks", {}).get(tenant_id, {})
        allowed_callbacks = callbacks_map.get(graph_key, [])

        if params.node_name not in allowed_callbacks:
            raise SecurityError(
                message=(
                    f"Node '{params.node_name}' is not exposed for direct execution "
                    f"via router_callbacks in graph '{graph_key}'."
                ),
                node_name=params.node_name,
            )

        if not hasattr(graph, "nodes") or params.node_name not in graph.nodes:
            raise ConfigurationError(
                message=f"Node '{params.node_name}' does not exist in graph '{graph_name}'",
            )

        node_executor = graph.nodes[params.node_name]

        # Use execution prep helper, feeding it a fake ExecuteAgentPayload to reuse logic
        from contextunity.router.service.payloads import ExecuteAgentPayload

        dummy_params = ExecuteAgentPayload(
            agent_id=params.graph_name,
            input=params.state,
            config=params.config_overrides,
        )

        execution_input, metadata, effective_user_id, callbacks, auto_tracer, langfuse_ctx = (
            prepare_execution(
                dummy_params,
                tenant_id,
                token,
                self._project_configs,
            )
        )

        langfuse_trace_id = ""
        langfuse_trace_url = ""
        t0 = time.monotonic()
        result = {}
        graph_error = ""

        # Augment token
        execution_token = build_execution_token(
            token,
            agent_id=params.graph_name,
            platform=str(metadata.get("platform", "grpc")),
        )
        token_ref = set_current_access_token(execution_token)
        accum_ref = init_provenance_accumulator()
        final_accum = []
        try:
            with trace_context(
                session_id=str(metadata.get("session_id", "")),
                platform=str(metadata.get("platform", "grpc")),
                name=f"node_execute:{graph_name}:{params.node_name}",
                user_id=effective_user_id,
                trace_id=str(unit.trace_id),
                trace_input=execution_input,
                trace_metadata=metadata,
                tenant_id=tenant_id,
                langfuse_ctx=langfuse_ctx,
            ):
                langfuse_trace_id = get_langfuse_trace_id()
                langfuse_trace_url = get_langfuse_trace_url(langfuse_ctx=langfuse_ctx)

                if langfuse_trace_id:
                    metadata["langfuse_trace_id"] = langfuse_trace_id
                    metadata["langfuse_trace_url"] = langfuse_trace_url

                execution_input["metadata"] = metadata

                run_config = build_run_config(dummy_params.config, callbacks)

                # Execute single node
                result = await node_executor.ainvoke(execution_input, config=run_config)

            result = serialize_messages(result) if isinstance(result, dict) else result
            final_accum = get_accumulated_provenance()
        except Exception as exc:  # graceful-degrade: node cleanup must not mask primary error
            final_accum = get_accumulated_provenance()
            graph_error = str(exc)
            logger.exception("ExecuteNode '%s' failed: %s", params.node_name, graph_error)
            raise
        finally:
            reset_current_access_token(token_ref)
            reset_provenance_accumulator(accum_ref)

            # PII Session cleanup: destroy ephemeral keys if pii_masking was active
            try:
                any_pii = False
                project_cfg = metadata.get("project_config", {})
                if isinstance(project_cfg, dict):
                    nodes = project_cfg.get("nodes", {})
                    if isinstance(nodes, dict):
                        # For single node execution, only care about THIS node
                        node_cfg = nodes.get(params.node_name)
                        if isinstance(node_cfg, dict) and node_cfg.get("pii_masking"):
                            any_pii = True
                if any_pii:
                    from contextunity.router.cortex.utils.pii import PiiSession

                    session_id = str(metadata.get("session_id", "default"))
                    pii_session = PiiSession(session_id)
                    pii_session.destroy()
            except (
                Exception
            ) as cleanup_e:  # graceful-degrade: node cleanup must not mask primary error
                logger.warning("Failed to destroy PII session in cleanup: %s", cleanup_e)

            metadata["_inner_provenance"] = final_accum

            wall_ms = int((time.monotonic() - t0) * 1000)
            await log_execution_trace(
                auto_tracer=auto_tracer,
                result=result if isinstance(result, dict) else {},
                token=execution_token,
                tenant_id=tenant_id,
                params=dummy_params,
                metadata=metadata,
                effective_user_id=effective_user_id,
                graph_name=graph_name,
                wall_ms=wall_ms,
                last_user_msg="",
                guard_result=None,
                execution_input=execution_input,
                error=graph_error,
            )
            from contextunity.router.modules.observability import flush as langfuse_flush

            langfuse_flush(langfuse_ctx)

        wall_ms = int((time.monotonic() - t0) * 1000)

        response_payload = {
            "output": sanitize_for_struct(result) if isinstance(result, dict) else result,
            "node_name": params.node_name,
            "execution_ms": wall_ms,
        }

        if langfuse_trace_id:
            response_payload["langfuse_trace_id"] = langfuse_trace_id
            response_payload["langfuse_trace_url"] = langfuse_trace_url

        return make_response(
            payload=response_payload,
            trace_id=str(unit.trace_id),
            security=unit.security,
        )
