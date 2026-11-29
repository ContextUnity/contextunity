"""Compiler-specific types and schemas.

Defines the structural contracts for the graph compilation pipeline:
- ``NodeConfig`` (Pydantic, see ``node_config.py``) / ``PlatformToolConfig`` — per-node configuration hierarchy
- ``CompilerNodeSpec`` / ``CompilerEdgeSpec`` — graph topology specs
- ``CompilerManifestConfig`` — graph-level manifest settings
- Telemetry event schemas (LLM, Tool, Node)
"""

from __future__ import annotations

from typing import Literal, NamedTuple, TypedDict

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import JsonDict, is_json_dict, is_object_dict, is_object_list

from contextunity.router.cortex.compiler.template_overrides import (
    TemplateBuildOverrideInputs,
    TemplateBuildOverrides,
    TemplateNodeOverride,
    TemplateNodeOverrideInput,
    is_template_node_override,
    normalize_template_node_override,
)
from contextunity.router.cortex.compiler.tool_binding_types import ToolBindingConfig

_OVERRIDE_IMPORTS = (
    TemplateBuildOverrideInputs,
    TemplateBuildOverrides,
    TemplateNodeOverride,
    TemplateNodeOverrideInput,
    is_template_node_override,
    normalize_template_node_override,
    ToolBindingConfig,
)

# ── Node Configuration ───────────────────────────────────────────


class NodeMeta(TypedDict, total=False):
    """Node observability metadata passed through to executors."""

    tool_kind: str
    source: str
    toolkit: str


def coerce_manifest_int(value: object) -> int | None:
    """Coerce wire/gRPC numeric values into manifest integer fields."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


# ── Compiler Specs ───────────────────────────────────────────────


class CompilerNodeSpec(TypedDict, total=False):
    """Mutable node specification dictionary consumed by the compilation pipeline.

    ``config`` is a plain ``dict`` at runtime (YAML/JSON, in-place mutation during
    compile). The canonical validated shape is :class:`~contextunity.router.cortex.compiler.node_config.NodeConfig`;
    use :meth:`NodeConfig.model_validate` at execution boundaries — do not type
    this field as ``NodeConfig`` here or static analysis will assume a model instance.
    """

    name: str
    type: Literal["llm", "embeddings", "agent", "tool"]
    mode: str | None
    model: str
    prompt_ref: str
    prompt_variants_ref: str
    prompt_version: str
    prompt_signature: str
    prompt_variants_versions: dict[str, str]
    description: str
    model_secret_ref: str
    goal: str
    persona: str
    config: dict[str, object]
    meta: NodeMeta
    tools: list[str]
    toolkits: list[str]
    tool_name: str
    tool_kind: str
    tool_binding: str
    pii_masking: bool
    allowed_tenants: list[str]
    graph_key: str


_COMPILER_NODE_TYPES = frozenset({"llm", "embeddings", "agent", "tool"})
_TOOL_HINT_KEYS = frozenset({"tool_binding", "tools", "toolkits"})
_NODE_META_KEYS = ("tool_kind", "source", "toolkit")


def _optional_str(raw: JsonDict, key: str) -> str | None:
    value = raw.get(key)
    return value if isinstance(value, str) else None


def _optional_nonempty_str(raw: JsonDict, key: str) -> str | None:
    value = _optional_str(raw, key)
    return value if value else None


def _strict_str_list(value: object, *, field: str, node: str) -> list[str] | None:
    """Return a pure ``list[str]`` or ``None`` if the field is absent."""
    if value is None:
        return None
    if not is_object_list(value):
        raise ConfigurationError(message=f"Node '{node}' field '{field}' must be a list")
    items: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ConfigurationError(message=f"Node '{node}' has non-string {field} entries")
        items.append(item)
    return items


def _coerce_node_meta(value: object) -> NodeMeta | None:
    if not is_object_dict(value):
        return None
    meta: NodeMeta = {}
    for key in _NODE_META_KEYS:
        item = value.get(key)
        if isinstance(item, str):
            meta[key] = item
    return meta or None


def _coerce_str_map(value: object) -> dict[str, str] | None:
    if not is_json_dict(value):
        return None
    cleaned = {key: item for key, item in value.items() if isinstance(item, str)}
    return cleaned or None


def _coerce_tool_binding(value: object) -> str | None:
    """``RouterNode.tool_binding`` is ``str | list[str]``; compiler stores a single str.

    Multi-binding lists are expanded into graph ``node_tool_bindings`` at generation
    time; the primary (first) binding remains on the node for type=tool validation.
    """
    if isinstance(value, str):
        return value
    if not is_object_list(value):
        return None
    for item in value:
        if isinstance(item, str) and item:
            return item
    return None


def _coerce_toolkits(value: object, *, node: str) -> list[str] | None:
    """Normalize ``list[str | ToolkitRef dump]`` → toolkit name list."""
    if value is None:
        return None
    if not is_object_list(value):
        raise ConfigurationError(message=f"Node '{node}' field 'toolkits' must be a list")
    names: list[str] = []
    for item in value:
        if isinstance(item, str) and item:
            names.append(item)
            continue
        if is_json_dict(item):
            ref_name = item.get("name")
            if isinstance(ref_name, str) and ref_name:
                names.append(ref_name)
                continue
        raise ConfigurationError(
            message=f"Node '{node}' has invalid toolkits entry (want str or {{name: str}})",
        )
    return names


def coerce_compiler_node_spec(raw: JsonDict) -> CompilerNodeSpec:
    """Narrow a graph-entry / wire node dict into ``CompilerNodeSpec`` (JSON → L4).

    Single choke-point for node shape (registration + active-graph lookup).
    """
    name = _optional_nonempty_str(raw, "name")
    if name is None:
        raise ConfigurationError(message=f"Node entry missing non-empty name: {raw!r}")

    node_type = raw.get("type")
    if node_type is not None and node_type not in _COMPILER_NODE_TYPES:
        raise ConfigurationError(message=f"Invalid node type for '{name}': {node_type!r}")
    if node_type is None and _TOOL_HINT_KEYS.intersection(raw):
        raise ConfigurationError(
            message=f"Node '{name}' declares tool bindings without an explicit valid type",
        )

    spec: CompilerNodeSpec = {"name": name}
    if node_type in ("llm", "embeddings", "agent", "tool"):
        spec["type"] = node_type

    # Optional plain-string fields — explicit puts keep TypedDict honest (no cast).
    if (mode := _optional_str(raw, "mode")) is not None:
        spec["mode"] = mode
    if (model := _optional_str(raw, "model")) is not None:
        spec["model"] = model
    if (prompt_ref := _optional_str(raw, "prompt_ref")) is not None:
        spec["prompt_ref"] = prompt_ref
    if (prompt_variants_ref := _optional_str(raw, "prompt_variants_ref")) is not None:
        spec["prompt_variants_ref"] = prompt_variants_ref
    if (prompt_version := _optional_str(raw, "prompt_version")) is not None:
        spec["prompt_version"] = prompt_version
    if (prompt_signature := _optional_str(raw, "prompt_signature")) is not None:
        spec["prompt_signature"] = prompt_signature
    if (description := _optional_str(raw, "description")) is not None:
        spec["description"] = description
    if (model_secret_ref := _optional_str(raw, "model_secret_ref")) is not None:
        spec["model_secret_ref"] = model_secret_ref
    if (goal := _optional_str(raw, "goal")) is not None:
        spec["goal"] = goal
    if (persona := _optional_str(raw, "persona")) is not None:
        spec["persona"] = persona
    if (tool_name := _optional_str(raw, "tool_name")) is not None:
        spec["tool_name"] = tool_name
    if (tool_kind := _optional_str(raw, "tool_kind")) is not None:
        spec["tool_kind"] = tool_kind
    if (tool_binding := _coerce_tool_binding(raw.get("tool_binding"))) is not None:
        spec["tool_binding"] = tool_binding
    if (graph_key := _optional_nonempty_str(raw, "graph_key")) is not None:
        spec["graph_key"] = graph_key

    if (variants := _coerce_str_map(raw.get("prompt_variants_versions"))) is not None:
        spec["prompt_variants_versions"] = variants
    if isinstance(pii_masking := raw.get("pii_masking"), bool):
        spec["pii_masking"] = pii_masking
    if is_json_dict(config := raw.get("config")):
        spec["config"] = dict(config)
    if (meta := _coerce_node_meta(raw.get("meta"))) is not None:
        spec["meta"] = meta
    if (tools := _strict_str_list(raw.get("tools"), field="tools", node=name)) is not None:
        spec["tools"] = tools
    if (toolkits := _coerce_toolkits(raw.get("toolkits"), node=name)) is not None:
        spec["toolkits"] = toolkits
    if (
        tenants_raw := _strict_str_list(
            raw.get("allowed_tenants"), field="allowed_tenants", node=name
        )
    ) is not None:
        tenants = [tenant for tenant in tenants_raw if tenant]
        if tenants:
            spec["allowed_tenants"] = tenants

    return spec


class CompilerManifestConfig(TypedDict, total=False):
    """Graph-level defaults section of the manifest — used by the compiler pipeline.

    This is the ``config`` layer in the 3-level resolution hierarchy:
    node config → graph manifest config → router defaults.

    Attributes:
        model: Default LLM model key for all nodes that don't specify their own.
        model_secret_ref: Default Shield lookup path for the LLM API key.
        config: Free-form graph ``config`` map. May mix graph-only keys
            (``{node}_prompt``, ``visualizer_*``, tool-binding maps, …) with
            node-default knobs. Only fields declared on
            :class:`~contextunity.router.cortex.compiler.node_config.NodeConfig`
            are merged into each node by ``config_resolver``; the rest is consumed
            by executors directly from this manifest.
        federated_tool_map: Maps logical tool names used in ``tool_binding``
            to actual registered tool names. Enables manifest portability.
    """

    model: str
    model_secret_ref: str
    goal: str
    persona: str
    config: dict[str, object]
    federated_tool_map: dict[str, str]
    data_sources: list[CompilerDataSourceSpec]


class ServiceDependencyConfig(TypedDict, total=False):
    """Per-service dependency declaration in the project manifest.

    Each service (brain, shield, worker) requires at minimum
    ``enabled: true`` to activate the corresponding platform tools.
    """

    enabled: bool
    url: str
    timeout: int


class CompilerDataSourceSpec(TypedDict, total=False):
    """Data source routing entry available to retrieval and intent nodes."""

    type: Literal["vector", "sql", "federated", "web"]
    binding: str
    description: str
    provider: str
    max_results: int
    search_kwargs: dict[str, object]
    config: dict[str, object]


class ProjectManifest(CompilerManifestConfig, total=False):
    """Full project manifest as registered via YAML.

    Extends :class:`CompilerManifestConfig` with the graph topology
    (nodes, edges) and execution constraints. Used by ``config_resolution.py``
    for runtime node lookup and by the builder for graph construction.

    Attributes:
        nodes: List of node specifications in the graph.
        edges: List of edge specifications connecting nodes.
        services: Service dependency declarations (brain, shield, worker).
        max_retries: Maximum retries for cyclic graphs.
        timeout: Graph execution timeout in seconds.
        admin_graph: Explicit opt-in required for any agent node in this
            graph to bind admin-scoped tools (``required_permission`` prefixed
            ``admin:``, e.g. Brain admin observability tools). Defaults to
            False — most graphs must never gain cross-tenant admin access
            just because a manifest happens to list an admin tool's name.
    """

    nodes: list[CompilerNodeSpec]
    edges: list[CompilerEdgeSpec]
    services: dict[str, ServiceDependencyConfig]
    max_retries: int
    timeout: int
    admin_graph: bool


def resolve_manifest_max_retries(config: ProjectManifest) -> int | None:
    """Return ``max_retries`` from manifest top level or nested ``config``."""
    top_level = coerce_manifest_int(config.get("max_retries"))
    if top_level is not None:
        return top_level
    nested = config.get("config")
    if is_object_dict(nested):
        return coerce_manifest_int(nested.get("max_retries"))
    return None


class CompilerEdgeSpec(TypedDict, total=False):
    """Edge specification connecting two nodes in a compiled graph.

    YAML manifests use ``from:``/``to:`` — Pydantic normalizes to
    ``from_node``/``to_node`` at the parse boundary (template_loader).
    All internal runtime code uses these Python-safe keys.
    """

    from_node: str
    to_node: str
    condition_key: str
    condition_map: dict[str, str]


# -- Topology analysis result --------------------------------------------------


class TopologyInfo(NamedTuple):
    """Result of graph topology analysis."""

    entry_nodes: set[str]
    """Nodes reachable from __start__."""
    json_required_nodes: set[str]
    """Nodes whose conditional edges require JSON output format."""


# Re-export: single import path ``from ...compiler.types import NodeConfig``.
