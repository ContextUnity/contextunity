"""Node-level config lookup from project manifests — linear scan by node name."""

from __future__ import annotations

from collections.abc import Mapping

from contextunity.core import get_contextunit_logger

from .compiler.types import CompilerNodeSpec, ProjectManifest
from .types import GraphState

logger = get_contextunit_logger(__name__)


def get_node_config(project_config: ProjectManifest, node_name: str) -> CompilerNodeSpec:
    """Scan ``project_config["nodes"]`` for a node matching *node_name* and return its config dict."""
    nodes = project_config.get("nodes", [])
    if not isinstance(nodes, list):
        return {}
    for node in nodes:
        if not isinstance(node, Mapping):
            continue
        if node.get("name") == node_name:
            return dict(node)
    return {}


def get_node_attr(
    project_config: ProjectManifest, node_name: str, attr: str, default: object = None
) -> object:
    """Return ``get_node_config(…)[attr]`` with a *default* fallback."""
    return get_node_config(project_config, node_name).get(attr, default)


def get_node_manifest_config(state: GraphState, node_name: str) -> CompilerNodeSpec:
    """Extract node config from ``state["metadata"]["project_config"]`` — convenience wrapper for node executors."""
    metadata_raw = state.get("metadata", {})
    metadata = metadata_raw if isinstance(metadata_raw, Mapping) else {}
    project_config_raw = metadata.get("project_config", {})
    project_config: ProjectManifest = (
        project_config_raw if isinstance(project_config_raw, Mapping) else {}
    )
    result = get_node_config(project_config, node_name)
    if not result:
        logger.warning("Node '%s' not found in manifest configuration. Using defaults.", node_name)
    return result


def make_shield_path(node_name: str) -> str:
    """Return the Shield secret subpath for a node's LLM API key (e.g. ``"node_name/model_secret_ref"``)."""
    return f"{node_name}/model_secret_ref"
