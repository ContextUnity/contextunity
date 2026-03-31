"""Helper for resolving node configuration dynamically from manifest."""

from typing import Any

from contextcore import get_context_unit_logger

logger = get_context_unit_logger(__name__)


def get_node_manifest_config(state: dict, node_name: str) -> dict[str, Any]:
    """Extract manifest configuration for a specific node from execution state.

    Returns a dictionary containing manifest keys like:
        - model
        - model_secret_ref
        - prompt_ref
        - tools
        - pii_masking
    """
    metadata = state.get("metadata", {})
    project_config = metadata.get("project_config", {})
    nodes = project_config.get("nodes", [])

    for node in nodes:
        if node.get("name") == node_name:
            return node

    logger.warning("Node '%s' not found in manifest configuration. Using defaults.", node_name)
    return {}
