"""Registered project and execution metadata contracts."""

from typing import TypeAlias, TypeGuard

from contextunity.core.types import JsonDict, is_json_dict, is_object_dict, is_object_list
from typing_extensions import TypedDict

from ..compiler.types import CompilerNodeSpec

# -- Registered project configuration (L4 runtime store) -----------------------


class RegisteredToolEntry(TypedDict, total=False):
    """Inline tool registration entry persisted in ``RegisteredProjectConfig.tools``."""

    name: str
    type: str
    description: str
    config: JsonDict


RegisteredGraphMap = dict[str, JsonDict]
"""Serialized graph entries keyed by manifest graph id (values are L2 GraphEntry dicts)."""


class RegisteredProjectConfig(TypedDict, total=False):
    """Runtime projection stored in ``_project_configs[project_id]`` after RegisterManifest.

    This is **not** compile-time :class:`~contextunity.router.cortex.compiler.types.ProjectManifest`.
    Registration copies policy/observability/tools/services/graph from
    :class:`~contextunity.core.manifest.models.RouterRegistrationBundle` and denormalizes
    ``nodes[]`` from all graph entries — read via :func:`~contextunity.router.cortex.config_resolution.get_node_config` (no re-coerce).

    Graph-level goal/persona/model live under ``graph[graph_key]["config"]``, not at the top level.
    """

    policy: JsonDict
    conductor: JsonDict
    observability: JsonDict
    services: JsonDict
    tools: list[RegisteredToolEntry]
    standalone_tools: JsonDict
    graph: RegisteredGraphMap
    nodes: list[CompilerNodeSpec]
    project_id: str
    allowed_tenants: list[str]
    registration_hash: str


# Backward-compatible alias — prefer RegisteredProjectConfig in new code.
TenantProjectConfig = RegisteredProjectConfig


def is_registered_project_config(value: object) -> TypeGuard[RegisteredProjectConfig]:
    """Narrow runtime L4 config blobs to ``RegisteredProjectConfig``."""
    if not is_object_dict(value):
        return False
    graph_raw = value.get("graph")
    if not is_object_dict(graph_raw):
        return False
    policy_raw = value.get("policy")
    if policy_raw is not None and not is_json_dict(policy_raw):
        return False
    observability_raw = value.get("observability")
    if observability_raw is not None and not is_json_dict(observability_raw):
        return False
    services_raw = value.get("services")
    if services_raw is not None and not is_json_dict(services_raw):
        return False
    registration_hash_raw = value.get("registration_hash")
    if registration_hash_raw is not None and not isinstance(registration_hash_raw, str):
        return False
    tools_raw = value.get("tools")
    if tools_raw is not None:
        if not is_object_list(tools_raw):
            return False
        for item in tools_raw:
            if not is_object_dict(item):
                return False
    nodes_raw = value.get("nodes")
    if nodes_raw is not None:
        if not is_object_list(nodes_raw):
            return False
        for item in nodes_raw:
            if not is_object_dict(item):
                return False
    return True


class RuntimeEvidenceTraceSummary(TypedDict):
    """Bounded raw-content-free terminal evidence projected into Trace metadata."""

    run_id: str
    trace_id: str
    registration_hash: str | None
    terminal_status: str
    terminal_reason: str
    node_attempts: int
    failed_node_attempts: int
    model_attempts: int
    failed_model_attempts: int
    tool_attempts: int
    failed_tool_attempts: int
    graph_cycles: int
    input_tokens: int
    output_tokens: int
    cost_micros: int
    progress_hashes: list[str]
    stagnation_hashes: list[str]
    contribution_refs: list[str]
    invalid_contribution_refs: list[str]
    fault_refs: list[str]
    effect_receipt_refs: list[str]


class ExecutionMetadata(TypedDict, total=False):
    """Metadata passed from client request for execution and observability."""

    agent_id: str
    graph_name: str
    model_key: str
    system_prompt: str
    tenant_id: str
    user_id: str
    session_id: str
    platform: str
    project_id: str
    registration_hash: str
    run_id: str
    trace_id: str
    oss_direct_exporter: JsonDict
    terminal_status: str
    terminal_reason: str
    runtime_evidence: RuntimeEvidenceTraceSummary
    project_config: RegisteredProjectConfig
    _inner_provenance: list[str | tuple[str, ...]]
    graph_error: str
    allowed_tools: list[str]
    denied_tools: list[str]


JsonMetadata: TypeAlias = JsonDict
"""JSON metadata maps for Brain SDK filters and upsert schemas.

Semantic alias of :data:`~contextunity.core.types.JsonDict` — not a separate
runtime type. Prefer :class:`ExecutionMetadata` for request-scoped execution
fields.
"""
