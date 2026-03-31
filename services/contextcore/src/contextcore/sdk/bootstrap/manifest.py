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


def _sign_prompt_integrity(
    manifest_dict: dict[str, Any],
    project_id: str,
) -> None:
    """Sign resolved prompts and compute content-addressable versions.

    Must run AFTER ``_resolve_prompt_refs`` (prompts must be resolved to text).
    Modifies manifest_dict nodes in-place, injecting ``prompt_signature`` and
    ``prompt_version`` so they flow through Pydantic validation → ArtifactGenerator
    → Router bundle.

    Uses ``CU_PROJECT_SECRET`` from env. If absent, signing is skipped silently
    (open-source projects without security may not have a secret).
    """
    from contextcore.config import get_core_config

    project_secret = get_core_config().security.project_secret
    if not project_secret:
        logger.debug("CU_PROJECT_SECRET not set — skipping prompt signing")
        return

    router = manifest_dict.get("router", {})
    graph = router.get("graph", {})
    config = graph.get("config", {})
    nodes = graph.get("nodes", [])

    if not nodes:
        return

    from contextcore.sdk.prompt_integrity import compute_prompt_version, sign_prompt
    from contextcore.signing import HmacBackend

    backend = HmacBackend(project_id, project_secret)
    signed_count = 0

    # Pre-compute hashes and signatures directly into the node object
    for node in nodes:
        node_name = node.get("name")
        if not node_name:
            continue

        # Single prompts
        prompt_key = f"{node_name}_prompt"
        if prompt_key in config and isinstance(config[prompt_key], str):
            prompt_val = config[prompt_key]
            node["prompt_version"] = compute_prompt_version(prompt_val)
            node["prompt_signature"] = sign_prompt(prompt_val, backend)
            signed_count += 1

        # Variants map
        sub_prompts_key = f"{node_name}_sub_prompts"
        if sub_prompts_key in config and isinstance(config[sub_prompts_key], dict):
            node["prompt_variants_versions"] = {}
            for sub_key, sub_text in config[sub_prompts_key].items():
                if isinstance(sub_text, str):
                    node["prompt_variants_versions"][sub_key] = compute_prompt_version(sub_text)
                    signed_count += 1

    if signed_count:
        logger.info("Signed %d prompt(s) for project '%s'", signed_count, project_id)
