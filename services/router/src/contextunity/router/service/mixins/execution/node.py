"""ExecuteNode mixin -- handles single-node execution RPCs for graph debugging and testing."""

from __future__ import annotations

import asyncio
import inspect
import time
from contextlib import nullcontext
from typing import TYPE_CHECKING, TypeGuard

from contextunity.core import contextunit_pb2, get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.types import is_json_dict
from grpc.aio import ServicerContext

from contextunity.router.core.context import (
    get_accumulated_provenance,
    init_provenance_accumulator,
    reset_current_access_token,
    reset_provenance_accumulator,
    set_current_access_token,
)
from contextunity.router.cortex.types import GraphNodeExecutor
from contextunity.router.service.decorators import grpc_error_handler
from contextunity.router.service.helpers import make_response, parse_unit
from contextunity.router.service.payloads import ExecuteAgentPayload, ExecuteNodePayload
from contextunity.router.service.security import sanitize_for_struct

from .helpers import (
    _resolve_tenant_id,
    build_execution_token,
    build_run_config,
    extract_last_user_msg,
    get_registered_project_config,
    prepare_execution,
    project_id_from_agent_id,
    resolve_execution_project_id,
    resolve_graph,
    resolve_recursion_limit,
    serialize_messages,
)
from .runtime_evidence_finalizer import finalize_runtime_evidence
from .runtime_evidence_setup import setup_runtime_evidence
from .runtime_scope import reset_execution_scope, setup_execution_scope
from .types import (
    ExecutionMetadata,
    GraphResult,
    ProjectConfigMap,
    ProjectGraphMap,
    ResolvedGraph,
    RouterCallbackMap,
)

if TYPE_CHECKING:
    from contextunity.router.service.execution_ports import DispatcherExecutionPorts

logger = get_contextunit_logger(__name__)

ContextUnit = contextunit_pb2.ContextUnit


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


def _is_graph_node_executor(value: object) -> TypeGuard[GraphNodeExecutor]:
    """Return True when *value* exposes LangGraph node ``ainvoke``."""
    return callable(getattr(value, "ainvoke", None))


def _graph_node_executor(
    graph_nodes: dict[str, GraphNodeExecutor],
    node_name: str,
    *,
    graph_name: str,
) -> GraphNodeExecutor:
    """Resolve a compiled node executor from a LangGraph node map."""
    if node_name not in graph_nodes:
        raise ConfigurationError(
            message=f"Node '{node_name}' does not exist in graph '{graph_name}'",
        )
    executor_obj = graph_nodes[node_name]
    if not _is_graph_node_executor(executor_obj):
        raise ConfigurationError(
            message=f"Node '{node_name}' is not invokable in graph '{graph_name}'",
        )
    return executor_obj


def _node_has_pii_masking(metadata: ExecutionMetadata, node_name: str) -> bool:
    """Return True when the requested node enables PII masking."""
    project_cfg = metadata.get("project_config")
    if not is_json_dict(project_cfg):
        return False
    nodes_raw = project_cfg.get("nodes")
    if not isinstance(nodes_raw, list):
        return False
    for node_cfg in nodes_raw:
        if not is_json_dict(node_cfg):
            continue
        if node_cfg.get("name") == node_name and node_cfg.get("pii_masking") is True:
            return True
    return False


def _coerce_graph_result(value: object) -> GraphResult:
    """Normalize single-node invoke output to ``GraphResult``."""
    if is_json_dict(value):
        return dict(value)
    return {}


def resolve_graph_for_dispatcher(
    graph_name: str,
    tenant_id: str,
    project_graphs: ProjectGraphMap,
) -> ResolvedGraph:
    """Resolve the default service graph through the historical Router seam."""
    return resolve_graph(graph_name, tenant_id, project_graphs)


class NodeExecutionMixin:
    """Mixin providing the ``ExecuteNode`` gRPC handler for single-node execution."""

    _project_graphs: ProjectGraphMap = {}
    _project_configs: ProjectConfigMap = {}
    _project_router_callbacks: RouterCallbackMap = {}
    _execution_ports: DispatcherExecutionPorts

    @grpc_error_handler
    async def ExecuteNode(
        self,
        request: ContextUnit,
        context: ServicerContext[ContextUnit, ContextUnit],
    ) -> ContextUnit:
        """Execute a single node from a compiled graph (unary RPC).

        Validates access, checks ``router_callbacks`` allowlist,
        invokes the isolated node, and returns the result with trace data.

        Raises:
            ConfigurationError: If the payload or node name is invalid.
            SecurityError: If the token check or callback allowlist fails.
        """
        unit = parse_unit(request)

        try:
            params = ExecuteNodePayload.model_validate(unit.payload or {})
        except Exception as e:  # graceful-degrade: node cleanup must not mask primary error
            raise ConfigurationError(
                message=f"Invalid ExecuteNode payload: {e}",
            ) from e

        token = self._execution_ports.access(
            unit,
            context,
            permission=Permissions.ROUTER_EXECUTE_NODE,
            rpc_name="ExecuteNode",
        )
        tenant_id = _resolve_tenant_id(token)

        selector_project_id = project_id_from_agent_id(params.graph_name)
        selector_graph_key = _extract_graph_key(params.graph_name)
        if (
            not selector_project_id
            or not selector_graph_key
            or params.graph_name != f"project:{selector_project_id}:{selector_graph_key}"
        ):
            raise SecurityError("ExecuteNode graph selector must be project-qualified")

        dummy_params = ExecuteAgentPayload(
            agent_id=params.graph_name,
            input=params.state,
            config=params.config_overrides,
        )
        last_user_msg = extract_last_user_msg(params.state)
        execution_input, metadata, effective_user_id, callbacks, auto_tracer = prepare_execution(
            dummy_params,
            tenant_id,
            token,
            self._project_configs,
        )
        project_config = metadata.get("project_config")
        if project_config is None:
            raise SecurityError("Execution requires a trusted registered project config")

        callbacks_map = self._project_router_callbacks.get(selector_project_id, {})
        allowed_callbacks = callbacks_map.get(selector_graph_key, [])
        if params.node_name not in allowed_callbacks:
            raise SecurityError(
                message=(
                    f"Node '{params.node_name}' is not exposed for direct execution "
                    f"via router_callbacks in graph '{selector_graph_key}'."
                ),
                node_name=params.node_name,
            )

        resolved = self._execution_ports.resolve_graph(
            params.graph_name, tenant_id, self._project_graphs
        )
        graph_name, graph = resolved.name, resolved.graph

        resolved_project_id = resolve_execution_project_id(
            graph_selector=params.graph_name,
            resolved_graph_name=graph_name,
        )
        if (
            resolved_project_id != selector_project_id
            or _extract_graph_key(graph_name) != selector_graph_key
        ):
            raise SecurityError(
                "Resolved graph does not match authorized selector",
            )

        node_executor = _graph_node_executor(
            graph.nodes,
            params.node_name,
            graph_name=graph_name,
        )

        t0 = time.monotonic()
        result: GraphResult = {}
        execution_failure: BaseException | None = None

        execution_token = build_execution_token(
            token,
            agent_id=params.graph_name,
            platform=str(metadata.get("platform", "grpc")),
        )
        runtime_evidence = setup_runtime_evidence(
            token=token,
            tenant_id=tenant_id,
            graph_id=graph_name,
            trace_id=unit.trace_id,
            project_config=project_config,
            metadata=metadata,
            callbacks=callbacks,
            baseline_tracer=auto_tracer,
        )
        metadata = runtime_evidence.metadata
        callbacks = runtime_evidence.callbacks
        execution_input["metadata"] = metadata

        token_ref = None
        accum_ref = None
        final_accum: list[str | tuple[str, ...]] = []
        execution_scope = setup_execution_scope()
        try:
            token_ref = set_current_access_token(execution_token)
            accum_ref = init_provenance_accumulator()
            with nullcontext():
                execution_input["metadata"] = metadata

                project_config = get_registered_project_config(
                    self._project_configs,
                    tenant_id,
                    project_id=selector_project_id,
                )
                default_recursion_limit = resolve_recursion_limit(
                    project_config,
                    graph_name,
                    graph,
                )
                run_config = build_run_config(
                    dummy_params.graph_run_config,
                    callbacks,
                    default_recursion_limit=default_recursion_limit,
                )

                invoke_result = node_executor.ainvoke(execution_input, config=run_config)
                result = _coerce_graph_result(
                    await invoke_result if inspect.isawaitable(invoke_result) else invoke_result,
                )

            result = serialize_messages(result)
            final_accum = get_accumulated_provenance()
        except asyncio.CancelledError as exc:
            final_accum = get_accumulated_provenance()
            execution_failure = exc
            raise
        except Exception as exc:  # graceful-degrade: node cleanup must not mask primary error
            final_accum = get_accumulated_provenance()
            execution_failure = exc
            logger.exception("ExecuteNode '%s' failed: %s", params.node_name, exc)
            raise
        finally:
            context_cleanup_error: Exception | None = None
            if token_ref is not None:
                try:
                    reset_current_access_token(token_ref)
                except Exception as cleanup_error:
                    context_cleanup_error = cleanup_error
                    logger.warning("Failed to reset execution token context: %s", cleanup_error)
            if accum_ref is not None:
                try:
                    reset_provenance_accumulator(accum_ref)
                except Exception as cleanup_error:
                    if context_cleanup_error is None:
                        context_cleanup_error = cleanup_error
                    logger.warning("Failed to reset provenance context: %s", cleanup_error)

            try:
                if _node_has_pii_masking(metadata, params.node_name):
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
            terminal_failure = (
                execution_failure if execution_failure is not None else context_cleanup_error
            )
            try:
                await finalize_runtime_evidence(
                    setup=runtime_evidence,
                    failure=terminal_failure,
                    result=result,
                    token=execution_token,
                    tenant_id=tenant_id,
                    params=dummy_params,
                    metadata=metadata,
                    effective_user_id=effective_user_id,
                    graph_name=graph_name,
                    wall_ms=wall_ms,
                    last_user_msg=last_user_msg,
                    guard_result=None,
                    execution_input=execution_input,
                    terminal_writer=self._execution_ports.terminal_writer,
                )
            finally:
                reset_execution_scope(execution_scope)
            if execution_failure is None and context_cleanup_error is not None:
                raise context_cleanup_error

        wall_ms = int((time.monotonic() - t0) * 1000)

        response_payload = {
            "output": sanitize_for_struct(result),
            "node_name": params.node_name,
            "execution_ms": wall_ms,
        }

        return make_response(
            payload=response_payload,
            trace_id=str(unit.trace_id),
            security=unit.security,
        )
