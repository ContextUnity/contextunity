from __future__ import annotations

from typing import Any

import yaml

from contextcore.logging import get_context_unit_logger

logger = get_context_unit_logger(__name__)


def _load_manifest(manifest_path: str) -> dict[str, Any] | None:
    """Load and return manifest dict from YAML file."""
    try:
        with open(manifest_path, encoding="utf-8") as f:
            return yaml.safe_load(f)
    except FileNotFoundError:
        logger.error("Manifest not found: %s", manifest_path)
        return None
    except Exception as e:
        logger.error("Failed to read manifest %s: %s", manifest_path, e)
        return None


def _resolve_prompt_refs(
    manifest_dict: dict[str, Any],
    prompt_map: dict[str, Any],
    project_id: str,
) -> None:
    """Resolve prompt_ref and config refs in-place inside the manifest dict."""
    router = manifest_dict.get("router", {})
    graph = router.get("graph", {})

    if "config" not in graph or not graph["config"]:
        graph["config"] = {}

    for node in graph.get("nodes", []):
        node_name = node.get("name")
        if not node_name:
            continue

        prompt_ref = node.get("prompt_ref")
        if prompt_ref and prompt_ref in prompt_map:
            graph["config"][f"{node_name}_prompt"] = prompt_map[prompt_ref]

        variants_ref = node.get("prompt_variants_ref")
        if variants_ref and variants_ref in prompt_map:
            graph["config"][f"{node_name}_sub_prompts"] = prompt_map[variants_ref]

    for tool in router.get("tools", []):
        tool_config = tool.get("config", {})
        ref_keys = [k for k in tool_config if k.endswith("_ref")]
        for ref_key in ref_keys:
            ref_value = tool_config.pop(ref_key)
            if ref_value in prompt_map:
                target_key = ref_key[:-4]
                tool_config[target_key] = prompt_map[ref_value]
        tool_config["project_id"] = project_id
