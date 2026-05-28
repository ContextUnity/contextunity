"""Named type aliases for execution mixins.

Centralizes domain types used across execution helpers, agent/dispatcher/node
mixins to avoid anonymous ``dict[str, ...]`` proliferation.
"""

from __future__ import annotations

from typing import Any, NamedTuple

from langchain_core.callbacks.base import BaseCallbackHandler

from contextunity.router.cortex.types import TenantProjectConfig
from contextunity.router.modules.observability import LangfuseRequestCtx
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.service.shield_check import ShieldCheckResult

# ---------------------------------------------------------------------------
# Semantic aliases — give domain meaning to generic structures
# ---------------------------------------------------------------------------

#: Per-tenant registration config built during RegisterProject / PersistState.
#: Keys: policy, tools, services, graph, nodes.
TenantConfig = TenantProjectConfig

#: Map of tenant_id → registration config for all connected projects.
TenantConfigMap = dict[str, TenantConfig]

#: Map of project_id → {graph_key → registry_name}.
#: Tracks which named graphs each project registered.
ProjectGraphMap = dict[str, dict[str, str]]

#: Map of project_id → [tool_name, ...].
#: Tracks which tools each project registered.
ProjectToolMap = dict[str, list[str]]

#: Map of project_id → {graph_key → [callback_name, ...]}.
#: Tracks router_callbacks declared in each graph entry during RegisterManifest.
RouterCallbackMap = dict[str, dict[str, list[str]]]

#: Graph input dict (messages, metadata, user-provided keys).
GraphInput = dict[str, Any]

#: Final graph execution result state (messages, _token_usage, etc.).
GraphResult = dict[str, object]

#: Execution metadata dict (tenant_id, agent_id, platform, project_config, ...).
ExecutionMetadata = dict[str, object]

#: Security context flags for trace persistence.
#: Rendered as badges in contextunity.view dashboard.
#: Keys: shield_enabled, shield_mode, pii_masking_enabled, redis_enabled, redis_tls,
#:        redis_encrypted, error.
SecurityFlags = dict[str, bool | str]


# ---------------------------------------------------------------------------
# Structured return type
# ---------------------------------------------------------------------------


class ExecutionContext(NamedTuple):
    """Prepared execution context returned by :func:`prepare_execution`."""

    execution_input: GraphInput
    metadata: ExecutionMetadata
    effective_user_id: str | None
    callbacks: list[BaseCallbackHandler]
    auto_tracer: BrainAutoTracer
    langfuse_ctx: LangfuseRequestCtx


__all__ = [
    "ExecutionContext",
    "ExecutionMetadata",
    "GraphInput",
    "GraphResult",
    "ProjectGraphMap",
    "ProjectToolMap",
    "RouterCallbackMap",
    "SecurityFlags",
    "ShieldCheckResult",
    "TenantConfig",
    "TenantConfigMap",
]
