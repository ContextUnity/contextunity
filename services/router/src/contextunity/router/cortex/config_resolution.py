"""Node-level config lookup from registered project configs — linear scan by node name."""

from __future__ import annotations

from contextunity.core import get_contextunit_logger
from contextunity.core.types import JsonDict, is_json_dict, is_object_dict, is_object_list
from typing_extensions import TypedDict

from .compiler.types import CompilerNodeSpec, coerce_compiler_node_spec
from .types import GraphState, RegisteredProjectConfig, is_registered_project_config

logger = get_contextunit_logger(__name__)


class GraphRuntimeConfig(TypedDict, total=False):
    """L4 graph runtime bag merged from registered graph ``config`` blocks.

    Known fields are typed. Per-node open-source HMAC prompt texts live under
    ``node_prompts[node_name]`` (never as free-form top-level keys).
    """

    goal: str
    persona: str
    model_key: str
    node_tool_bindings: JsonDict
    node_prompts: dict[str, str]


def metadata_project_config(state: GraphState) -> RegisteredProjectConfig:
    """Return ``state.metadata.project_config`` when execution injected L4 config."""
    metadata_raw = state.get("metadata")
    if not is_object_dict(metadata_raw):
        return {}
    project_config_raw = metadata_raw.get("project_config")
    if is_registered_project_config(project_config_raw):
        return project_config_raw
    return {}


def metadata_project_id(state: GraphState) -> str:
    """Return the trusted project id injected in runtime project config."""
    project_id = metadata_project_config(state).get("project_id")
    return project_id if isinstance(project_id, str) else ""


def metadata_graph_key(state: GraphState) -> str | None:
    """Return the active graph map key from ``metadata.graph_name`` (strip tenant prefix)."""
    metadata_raw = state.get("metadata")
    if not is_object_dict(metadata_raw):
        return None
    graph_name = metadata_raw.get("graph_name")
    if not isinstance(graph_name, str) or not graph_name:
        return None
    return graph_name.rsplit(":", 1)[-1]


def active_graph_entry(state: GraphState) -> JsonDict | None:
    """Return the active registered graph entry for this run (L2 ``JsonDict``).

    Resolution (fail closed on ambiguity):

    1. ``metadata.graph_name`` → ``project_config.graph[key]`` when present.
    2. If *key is set but missing* from the map → ``None`` (never pick another graph).
    3. If *key is absent* and the project has exactly one graph → that sole entry.
    4. Multi-graph without a resolvable key → ``None``.
    """
    project_config = metadata_project_config(state)
    graph_map = project_config.get("graph")
    if not graph_map:
        return None

    graph_key = metadata_graph_key(state)
    if graph_key is not None:
        entry = graph_map.get(graph_key)
        if entry is None:
            return None
        return entry if is_json_dict(entry) else None

    if len(graph_map) != 1:
        return None
    sole = next(iter(graph_map.values()))
    return sole if is_json_dict(sole) else None


def get_node_config(
    project_config: RegisteredProjectConfig,
    node_name: str,
    *,
    graph_key: str | None = None,
) -> CompilerNodeSpec:
    """Return the node spec for *node_name*, preferring the active graph.

    When *graph_key* is set:

    1. Denormalized ``nodes[]`` with matching ``graph_key`` (L4 store).
    2. Else ``graph[graph_key].nodes`` via :func:`coerce_compiler_node_spec`
       (always stamps ``graph_key`` on the result).

    Without *graph_key*: single unique name match only. Multi-graph + ambiguous
    same-named nodes → empty (fail closed — never first-match).
    """
    nodes = project_config.get("nodes", [])
    if graph_key is not None:
        for node in nodes:
            if node.get("name") == node_name and node.get("graph_key") == graph_key:
                return node
        graph_map = project_config.get("graph")
        if graph_map:
            entry = graph_map.get(graph_key)
            if is_json_dict(entry):
                nodes_raw = entry.get("nodes")
                if is_object_list(nodes_raw):
                    for raw_node in nodes_raw:
                        if not is_json_dict(raw_node):
                            continue
                        if raw_node.get("name") != node_name:
                            continue
                        spec = coerce_compiler_node_spec(raw_node)
                        if "graph_key" not in spec:
                            spec["graph_key"] = graph_key
                        return spec
        return {}

    matches = [node for node in nodes if node.get("name") == node_name]
    if len(matches) == 1:
        return matches[0]
    # 0 or many — fail closed on ambiguity (multi-graph same name).
    return {}


def get_node_attr(
    project_config: RegisteredProjectConfig,
    node_name: str,
    attr: str,
    default: object = None,
    *,
    graph_key: str | None = None,
) -> object:
    """Return ``get_node_config(…)[attr]`` with a *default* fallback."""
    return get_node_config(project_config, node_name, graph_key=graph_key).get(attr, default)


def get_node_manifest_config(state: GraphState, node_name: str) -> CompilerNodeSpec:
    """Extract node config from the active graph (fail-closed multi-graph)."""
    result = get_node_config(
        metadata_project_config(state),
        node_name,
        graph_key=metadata_graph_key(state),
    )
    if not result:
        logger.warning("Node '%s' not found in manifest configuration. Using defaults.", node_name)
    return result


def get_graph_runtime_config(
    project_config: RegisteredProjectConfig,
    *,
    graph_key: str | None = None,
) -> GraphRuntimeConfig:
    """Build runtime bag for **one** graph — never cross-merge multi-graph prompts.

    Resolution:

    1. *graph_key* set → that entry only (missing → empty).
    2. *graph_key* absent + exactly one graph → that sole entry.
    3. Multi-graph without key → empty (fail closed; do not pick first prompt).

    ``ArtifactGenerator`` stores goal/persona/model_key/node_tool_bindings under
    ``graph[graph_key]["config"]``. Prompt HMAC texts appear as
    ``{node_name}_prompt`` and are folded into ``node_prompts``. Opaque
    ``graph[graph_key]["runtime"]`` keys (e.g. max_retries) stay out of typed
    config and are not mixed here into ``node_prompts``.
    """
    graph_map = project_config.get("graph")
    if not graph_map:
        return {}

    entry: object | None = None
    if graph_key is not None:
        entry = graph_map.get(graph_key)
    elif len(graph_map) == 1:
        entry = next(iter(graph_map.values()))
    else:
        return {}

    if not is_json_dict(entry):
        return {}

    merged: GraphRuntimeConfig = {}
    node_prompts: dict[str, str] = {}
    cfg = entry.get("config")
    if not is_json_dict(cfg):
        return {}
    for key, value in cfg.items():
        if key == "node_tool_bindings" and is_json_dict(value):
            merged["node_tool_bindings"] = dict(value)
        elif key in ("goal", "persona", "model_key") and isinstance(value, str):
            merged[key] = value
        elif key.endswith("_prompt") and isinstance(value, str):
            node_name = key[: -len("_prompt")]
            if node_name:
                node_prompts[node_name] = value
    if node_prompts:
        merged["node_prompts"] = node_prompts
    return merged


def active_graph_runtime_config(state: GraphState) -> GraphRuntimeConfig:
    """``get_graph_runtime_config`` for the active run's graph key."""
    return get_graph_runtime_config(
        metadata_project_config(state),
        graph_key=metadata_graph_key(state),
    )


def make_shield_path(node_name: str) -> str:
    """Return the Shield secret subpath for a node's LLM API key (e.g. ``"node_name/model_secret_ref"``)."""
    return f"{node_name}/model_secret_ref"
