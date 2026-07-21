"""Shared state preparation and response formatting for execution mixin handlers."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import is_json_dict as is_json_dict
from contextunity.core.types import is_object_list as is_object_list

from contextunity.router.core.registry import graph_registry
from contextunity.router.cortex.types import is_runnable_graph, merge_graph_state_update
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer as BrainAutoTracer
from contextunity.router.service.mixins.execution.graph_runtime import (
    extract_last_user_msg,
    extract_state_update_from_chain_output,
    invoke_graph,
    iter_graph_events,
)
from contextunity.router.service.mixins.execution.identity import (
    _intersect_tenant_with_project,
    _require_project_binding,
    _resolve_tenant_id,
    build_execution_token,
    get_registered_project_config,
)
from contextunity.router.service.mixins.execution.identity import (
    _project_id_from_registry_graph as _project_id_from_registry_graph,
)
from contextunity.router.service.mixins.execution.identity import (
    project_id_from_agent_id as project_id_from_agent_id,
)
from contextunity.router.service.mixins.execution.identity import (
    resolve_dispatcher_tenant_id as resolve_dispatcher_tenant_id,
)
from contextunity.router.service.mixins.execution.identity import (
    resolve_execution_project_id as resolve_execution_project_id,
)
from contextunity.router.service.mixins.execution.metadata_helpers import (
    execution_metadata_from_payload as execution_metadata_from_payload,
)
from contextunity.router.service.mixins.execution.preparation import prepare_execution
from contextunity.router.service.mixins.execution.run_config import (
    MAX_MANIFEST_RECURSION_LIMIT as MAX_MANIFEST_RECURSION_LIMIT,
)
from contextunity.router.service.mixins.execution.run_config import (
    build_run_config,
    resolve_recursion_limit,
)
from contextunity.router.service.mixins.execution.trace_persistence import log_execution_trace
from contextunity.router.service.mixins.execution.trace_projection import (
    _build_security_flags as _build_security_flags,
)
from contextunity.router.service.mixins.execution.trace_projection import (
    _clean_for_trace as _clean_for_trace,
)
from contextunity.router.service.mixins.execution.trace_projection import (
    _redact_project_config as _redact_project_config,
)
from contextunity.router.service.mixins.execution.trace_projection import (
    _redact_sensitive_keys as _redact_sensitive_keys,
)
from contextunity.router.service.mixins.execution.trace_projection import (
    extract_answer,
    merge_token_usage,
    serialize_messages,
)
from contextunity.router.service.mixins.execution.types import (
    ExecutionContext as ExecutionContext,
)
from contextunity.router.service.mixins.execution.types import (
    ExecutionMetadata as ExecutionMetadata,
)
from contextunity.router.service.mixins.execution.types import (
    ProjectGraphMap,
    ResolvedGraph,
    SecurityFlags,
)
from contextunity.router.service.shield_check import ShieldCheckResult

logger = get_contextunit_logger(__name__)


def call_legacy_build_security_flags(
    guard_result: ShieldCheckResult | None,
    provenance: list[str],
    error: str,
) -> SecurityFlags:
    """Call the live legacy security-flags dependency."""
    return _build_security_flags(guard_result, provenance, error)


def call_legacy_clean_for_trace(metadata: ExecutionMetadata) -> ExecutionMetadata:
    """Call the live legacy trace-redaction dependency."""
    return _clean_for_trace(metadata)


def resolve_graph(
    graph_name: str, tenant_id: str, project_graphs: ProjectGraphMap
) -> ResolvedGraph:
    """Resolve graph name and build a compiled graph from the registry."""
    logger.info(
        "resolve_graph: name=%s, tenant=%s, project_graphs keys=%s, registry=%s",
        graph_name,
        tenant_id,
        list(project_graphs.keys()),
        graph_registry.has(graph_name),
    )
    if not graph_registry.has(graph_name):
        # ── Phase 8 Multi-Graph resolution ──
        # If graph_name has logic (e.g. "{project_id}:{graph_name}")
        # We need to map the provided graph_name string to parts.
        parts = graph_name.split(":", 1) if graph_name else [graph_name]
        project_id = parts[0]

        graph_entry = project_graphs.get(project_id)
        if not graph_entry:
            raise ConfigurationError(
                message=f"No graph registered for agent '{graph_name}' (Tenant: {tenant_id})",
            )

        if len(parts) > 1:
            # Explicit sub-graph requested (e.g. "my_project:gardener")
            sub_graph = parts[1]
            resolved = graph_entry.get(sub_graph)
            if not resolved:
                raise ConfigurationError(
                    message=f"Graph '{sub_graph}' not registered in multi-graph map for '{project_id}'",
                )
            graph_name = resolved
        else:
            # Fallback to default
            resolved = graph_entry.get("default")
            if not resolved:
                raise ConfigurationError(
                    message=f"No default graph configured in multi-graph map for '{project_id}'",
                )
            graph_name = resolved

        if not graph_registry.has(graph_name):
            raise ConfigurationError(
                message=f"Graph '{graph_name}' resolved but not found in registry",
            )

    from contextunity.router.core.registry import as_runnable_graph_factory

    factory = as_runnable_graph_factory(graph_registry.get(graph_name))
    compiled = factory.build()
    if not is_runnable_graph(compiled):
        raise ConfigurationError(
            message=f"Graph '{graph_name}' builder returned a non-runnable graph"
        )
    return ResolvedGraph(graph_name, compiled)


__all__ = [
    "_intersect_tenant_with_project",
    "_resolve_tenant_id",
    "_require_project_binding",
    "build_execution_token",
    "build_run_config",
    "extract_answer",
    "extract_last_user_msg",
    "extract_state_update_from_chain_output",
    "get_registered_project_config",
    "invoke_graph",
    "iter_graph_events",
    "log_execution_trace",
    "merge_graph_state_update",
    "merge_token_usage",
    "prepare_execution",
    "resolve_graph",
    "resolve_recursion_limit",
    "serialize_messages",
]
