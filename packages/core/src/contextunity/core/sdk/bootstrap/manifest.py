"""Manifest loading, prompt resolution, and integrity signing.
Responsible for:
- Loading ``contextunity.project.yaml`` from disk
- Resolving ``prompt_ref`` values (Python module refs and YAML files)
- Computing HMAC signatures over resolved prompts for tamper detection
"""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from typing import TypeGuard

import yaml
from contextunity.core.logging import get_contextunit_logger

from ..types import JsonDict, JsonValue

logger = get_contextunit_logger(__name__)


def _load_manifest(manifest_path: str) -> JsonDict | None:
    """Load and return manifest dict from YAML file.

    Args:
        manifest_path: The filesystem path to the manifest file.

    Returns:
        JsonDict | None: The loaded manifest dictionary, or None if loading fails.
    """
    try:
        with open(manifest_path, encoding="utf-8") as f:
            loaded = yaml.safe_load(f)
            if isinstance(loaded, dict):
                return loaded
            return None
    except FileNotFoundError:
        logger.error("Manifest not found: %s", manifest_path)
        return None
    except Exception as e:
        logger.error("Failed to read manifest %s: %s", manifest_path, e)
        return None


def _is_json_value(val: object) -> TypeGuard[JsonValue]:
    """Type guard to check if a value is a valid JsonValue."""
    return isinstance(val, (str, int, float, bool, dict, list)) or val is None


def _resolve_prompt_refs(
    manifest_dict: JsonDict,
    prompt_map: dict[str, object],
) -> None:
    """Resolve prompt_ref and config refs in-place inside the manifest dict.

    Args:
        manifest_dict: The manifest dictionary to update in-place.
        prompt_map: Mapping of resolved prompt references to their text values.
    """
    router = manifest_dict.get("router", {})
    if not isinstance(router, dict):
        return
    graph = router.get("graph", {})
    if not isinstance(graph, dict):
        return

    # Collect all (graph_entry, nodes) pairs — handles both structures
    graph_entries: list[JsonDict] = []
    if "nodes" in graph:
        # Single-graph: router.graph.nodes
        graph_entries.append(graph)
    else:
        # Multi-graph: router.graph.{key}.nodes
        for entry in graph.values():
            if isinstance(entry, dict) and "nodes" in entry:
                graph_entries.append(entry)

    for entry in graph_entries:
        config_raw = entry.get("config")
        config: JsonDict
        if isinstance(config_raw, dict):
            config = dict(config_raw)
        else:
            config = {}
        entry["config"] = config

        nodes = entry.get("nodes", [])
        if not isinstance(nodes, list):
            continue

        for node_obj in nodes:
            if not isinstance(node_obj, dict):
                continue
            node: JsonDict = dict(node_obj)
            node_name = node.get("name")
            if not isinstance(node_name, str) or not node_name:
                continue

            prompt_ref = node.get("prompt_ref")
            if isinstance(prompt_ref, str) and prompt_ref in prompt_map:
                val = prompt_map[prompt_ref]
                if _is_json_value(val):
                    config[f"{node_name}_prompt"] = val

            variants_ref = node.get("prompt_variants_ref")
            if isinstance(variants_ref, str) and variants_ref in prompt_map:
                val = prompt_map[variants_ref]
                if _is_json_value(val):
                    config[f"{node_name}_sub_prompts"] = val


def _auto_resolve_prompt_refs(
    manifest_dict: JsonDict,
    manifest_path: str,
) -> dict[str, object]:
    """Auto-resolve prompt_ref values from Python modules or YAML files.

    Args:
        manifest_dict: The manifest dictionary.
        manifest_path: The path to the manifest file (used to resolve project root).

    Returns:
        dict[str, object]: A dictionary mapping prompt refs to their resolved content.
    """
    router = manifest_dict.get("router", {})
    if not isinstance(router, dict):
        return {}
    graph = router.get("graph", {})
    if not isinstance(graph, dict):
        return {}

    # Collect nodes from both single-graph and multi-graph structures
    nodes: list[JsonDict] = []
    if "nodes" in graph:
        raw_nodes = graph.get("nodes", [])
        if isinstance(raw_nodes, list):
            nodes = [node for node in raw_nodes if isinstance(node, dict)]
    else:
        for entry in graph.values():
            if isinstance(entry, dict):
                raw_nodes = entry.get("nodes", [])
                if isinstance(raw_nodes, list):
                    nodes.extend(node for node in raw_nodes if isinstance(node, dict))
    if not nodes:
        return {}

    # Collect all refs that need resolving
    refs: list[str] = []
    for node in nodes:
        pr = node.get("prompt_ref")
        if isinstance(pr, str) and pr:
            refs.append(pr)
        vr = node.get("prompt_variants_ref")
        if isinstance(vr, str) and vr:
            refs.append(vr)
    if not refs:
        return {}

    project_root = Path(manifest_path).resolve().parent
    prompt_map: dict[str, object] = {}

    for ref in refs:
        if ref in prompt_map:
            continue

        if "::" in ref:
            # Python module ref: "src/chat/prompts.py::VARIABLE_NAME"
            resolved = _resolve_python_ref(ref, project_root)
            if resolved is not None:
                prompt_map[ref] = resolved
        else:
            # Short key: "tech_reporter" → prompts YAML file
            resolved = _resolve_yaml_prompt(ref, project_root)
            if resolved is not None:
                prompt_map[ref] = resolved

    if prompt_map:
        logger.info("Auto-resolved %d prompt ref(s) from project code", len(prompt_map))

    return prompt_map


def _resolve_python_ref(ref: str, project_root: Path) -> object | None:
    """Resolve ``"path/to/module.py::VARIABLE"`` by importing the module.

    Args:
        ref: The Python module/variable reference string.
        project_root: The root path of the project.

    Returns:
        object | None: The value of the referenced variable, or None if resolution fails.
    """
    try:
        file_part, var_name = ref.split("::", 1)
    except ValueError:
        logger.warning("Invalid Python prompt_ref format: %s (expected 'path::VAR')", ref)
        return None

    # Convert file path to module path: "src/chat/prompts.py" → "chat.prompts"
    # or "src/chat/prompts.py" if under src/
    file_path = project_root / file_part
    if not file_path.exists():
        logger.debug("Prompt ref file not found: %s", file_path)
        return None

    # Find the Python root (first parent that's in sys.path or has __init__.py chain)
    module_path = _file_to_module_path(file_path, project_root)
    if not module_path:
        logger.warning("Cannot determine module path for: %s", file_path)
        return None

    # Ensure project root or src/ is on sys.path
    src_dir = project_root / "src"
    search_root = str(src_dir) if src_dir.is_dir() else str(project_root)
    if search_root not in sys.path:
        sys.path.insert(0, search_root)

    try:
        module = importlib.import_module(module_path)
        value = getattr(module, var_name, None)
        if value is None:
            logger.warning("Variable '%s' not found in module '%s'", var_name, module_path)
            return None
        return value
    except Exception as e:
        logger.warning("Failed to import prompt ref %s: %s", ref, e)
        return None


def _file_to_module_path(file_path: Path, project_root: Path) -> str | None:
    """Convert a .py file path to a dotted module path.

    Args:
        file_path: The file path to the module.
        project_root: The root path of the project.

    Returns:
        str | None: The dotted module path, or None if it cannot be determined.
    """
    # Try relative to src/ first, then project root
    src_dir = project_root / "src"
    for base in [src_dir, project_root]:
        if not base.is_dir():
            continue
        try:
            rel = file_path.relative_to(base)
            parts = list(rel.parts)
            # Remove .py extension from last part
            if parts[-1].endswith(".py"):
                parts[-1] = parts[-1][:-3]
            return ".".join(parts)
        except ValueError:
            continue
    return None


def _resolve_yaml_prompt(key: str, project_root: Path) -> str | None:
    """Resolve a short key like ``"tech_reporter"`` from YAML prompt files.

    Args:
        key: The prompt key to search for.
        project_root: The root path of the project.

    Returns:
        str | None: The resolved system or base prompt, or None if not found.
    """
    candidates = [
        project_root / "prompts" / "agents" / f"{key}.yaml",
        project_root / "prompts" / f"{key}.yaml",
    ]
    # Also try under src/*/prompts/
    src_dir = project_root / "src"
    if src_dir.is_dir():
        for pkg_dir in src_dir.iterdir():
            if pkg_dir.is_dir():
                candidates.append(pkg_dir / "prompts" / "agents" / f"{key}.yaml")
                candidates.append(pkg_dir / "prompts" / f"{key}.yaml")

    for candidate in candidates:
        if candidate.exists():
            try:
                with open(candidate, encoding="utf-8") as f:
                    data = yaml.safe_load(f)
                if isinstance(data, dict):
                    return data.get("system_prompt") or data.get("base_prompt") or ""
            except Exception as e:
                logger.warning("Failed to read prompt YAML %s: %s", candidate, e)
    return None


def _sign_prompt_integrity(
    manifest_dict: JsonDict,
    project_id: str,
) -> None:
    """Sign resolved prompts and compute content-addressable versions.

    Args:
        manifest_dict: The manifest dictionary to sign in-place.
        project_id: The identifier of the project.
    """
    from contextunity.core.config import get_core_config

    project_secret = get_core_config().security.project_secret
    if not project_secret:
        logger.debug("CU_PROJECT_SECRET not set — skipping prompt signing")
        return

    router = manifest_dict.get("router", {})
    if not isinstance(router, dict):
        return
    graph = router.get("graph", {})
    if not isinstance(graph, dict):
        return

    # Collect (config, nodes) pairs — handles both single and multi-graph
    graph_entries: list[tuple[JsonDict, list[JsonDict]]] = []
    if "nodes" in graph:
        graph_config = graph.get("config", {})
        graph_nodes = graph.get("nodes", [])
        if isinstance(graph_config, dict) and isinstance(graph_nodes, list):
            nodes_list = [n for n in graph_nodes if isinstance(n, dict)]
            graph_entries.append((graph_config, nodes_list))
    else:
        for entry in graph.values():
            if isinstance(entry, dict) and "nodes" in entry:
                entry_config = entry.get("config", {})
                entry_nodes = entry.get("nodes", [])
                if isinstance(entry_config, dict) and isinstance(entry_nodes, list):
                    nodes_list = [n for n in entry_nodes if isinstance(n, dict)]
                    graph_entries.append((entry_config, nodes_list))

    if not graph_entries:
        return

    from contextunity.core.sdk.prompt_integrity import compute_prompt_version, sign_prompt
    from contextunity.core.signing import HmacBackend

    backend = HmacBackend(project_id, project_secret)
    signed_count = 0

    for config, nodes in graph_entries:
        # Pre-compute hashes and signatures directly into the node object
        for node in nodes:
            node_name = node.get("name")
            if not node_name:
                continue

            # Single prompts
            prompt_key = f"{node_name}_prompt"
            prompt_value = config.get(prompt_key)
            if isinstance(prompt_value, str):
                prompt_val = prompt_value
                node["prompt_version"] = compute_prompt_version(prompt_val)
                node["prompt_signature"] = sign_prompt(prompt_val, backend)
                signed_count += 1

            # Variants map
            sub_prompts_key = f"{node_name}_sub_prompts"
            sub_prompts_value = config.get(sub_prompts_key)
            if isinstance(sub_prompts_value, dict):
                node["prompt_variants_versions"] = {}
                for sub_key, sub_text in sub_prompts_value.items():
                    if isinstance(sub_text, str):
                        node["prompt_variants_versions"][sub_key] = compute_prompt_version(sub_text)
                        signed_count += 1

    if signed_count:
        logger.info("Signed %d prompt(s) for project '%s'", signed_count, project_id)
