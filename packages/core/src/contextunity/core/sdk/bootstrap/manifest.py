"""Manifest loading, prompt resolution, and integrity signing.
Responsible for:
- Loading ``contextunity.project.yaml`` from disk
- Resolving ``prompt_ref`` values (Python module refs and YAML files)
- Computing HMAC signatures over resolved prompts for tamper detection
"""

from __future__ import annotations

import importlib
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from contextunity.core.logging import get_contextunit_logger
from contextunity.core.manifest.models import RouterRegistrationBundle, ServiceEnablement
from contextunity.core.parsing import yaml_load
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list, get_str
from contextunity.core.types import JsonDict, is_json_dict, is_json_value, is_object_dict, is_object_list
from pydantic import ValidationError

from ..types import PromptMap

if TYPE_CHECKING:
    from contextunity.core.signing import HmacBackend

logger = get_contextunit_logger(__name__)


@dataclass(frozen=True)
class NodePrompts:
    """Prompt content of one graph node, carried outside the strict manifest dict."""

    graph_key: str | None
    node_name: str
    prompt: str = ""
    variants: tuple[tuple[str, str], ...] = ()


ResolvedPrompts = tuple[NodePrompts, ...]


def _as_json_dict(value: object) -> JsonDict | None:
    """Return ``value`` when it is a recursive JSON object mapping."""
    return value if is_json_dict(value) else None


def _router_graph(manifest_dict: JsonDict) -> JsonDict | None:
    router = _as_json_dict(manifest_dict.get("router", {}))
    if router is None:
        return None
    graph = _as_json_dict(router.get("graph", {}))
    if graph is None:
        return None
    return graph


def _manifest_shield_enabled(manifest_dict: JsonDict) -> bool:
    """Return the Shield flag as manifest validation reads it; invalid or absent is false."""
    services = _as_json_dict(manifest_dict.get("services", {}))
    if services is None:
        return False
    try:
        return ServiceEnablement.model_validate(services.get("shield")).enabled
    except ValidationError:
        return False


def _keyed_graphs(graph: JsonDict) -> list[tuple[str | None, JsonDict]]:
    """Return ``(graph_key, entry)`` pairs; the legacy flat graph has no key."""
    if is_object_list(graph.get("nodes")):
        return [(None, graph)]
    entries: list[tuple[str | None, JsonDict]] = []
    for graph_key in sorted(graph):
        entry = _as_json_dict(graph[graph_key])
        if entry is not None and "nodes" in entry:
            entries.append((graph_key, entry))
    return entries


def _manifest_nodes(manifest_dict: JsonDict) -> list[tuple[str | None, JsonDict, str, JsonDict]]:
    """Return ``(graph_key, graph_config, node_name, node)`` for every named node."""
    graph = _router_graph(manifest_dict)
    if graph is None:
        return []
    return [
        (graph_key, get_json_dict(entry, "config"), node_name, node)
        for graph_key, entry in _keyed_graphs(graph)
        for node in get_json_dict_list(entry, "nodes")
        if (node_name := get_str(node, "name"))
    ]


def _variant_items(value: object) -> tuple[tuple[str, str], ...]:
    """Return the non-empty string variants of ``value``, sorted by variant name."""
    if not is_json_dict(value):
        return ()
    return tuple(sorted((key, text) for key, text in value.items() if isinstance(text, str) and text))


def _node_prompts(manifest_dict: JsonDict, resolved_prompts: ResolvedPrompts) -> list[tuple[JsonDict, NodePrompts]]:
    """Pair each node with its prompts; resolved refs take precedence over graph config."""
    resolved = {(item.graph_key, item.node_name): item for item in resolved_prompts}
    pairs: list[tuple[JsonDict, NodePrompts]] = []
    for graph_key, config, node_name, node in _manifest_nodes(manifest_dict):
        ref = resolved.get((graph_key, node_name), NodePrompts(graph_key, node_name))
        prompt = ref.prompt or get_str(config, f"{node_name}_prompt")
        variants = ref.variants or _variant_items(config.get(f"{node_name}_sub_prompts"))
        pairs.append((node, NodePrompts(graph_key, node_name, prompt, variants)))
    return pairs


def load_manifest(manifest_path: str) -> JsonDict | None:
    """Load and return manifest dict from YAML file.

    Args:
        manifest_path: The filesystem path to the manifest file.

    Returns:
        JsonDict | None: The loaded manifest dictionary, or None if loading fails.
    """
    try:
        with open(manifest_path, encoding="utf-8") as f:
            loaded: object = yaml_load(f)
            if is_json_dict(loaded):
                return loaded
            return None
    except FileNotFoundError:
        logger.error("Manifest not found: %s", manifest_path)
        return None
    except Exception as e:
        logger.error("Failed to read manifest %s: %s", manifest_path, e)
        return None


_load_manifest = load_manifest


def resolve_prompt_refs(
    manifest_dict: JsonDict,
    prompt_map: PromptMap,
) -> ResolvedPrompts:
    """Resolve node ``prompt_ref`` and ``prompt_variants_ref`` values.

    Args:
        manifest_dict: The manifest dictionary; it is read, never modified.
        prompt_map: Mapping of resolved prompt references to their text values.

    Returns:
        ResolvedPrompts: One entry per node with resolved main or variant text.
    """
    resolved: list[NodePrompts] = []
    for graph_key, _, node_name, node in _manifest_nodes(manifest_dict):
        value: object = prompt_map.get(get_str(node, "prompt_ref"))
        prompt = value if isinstance(value, str) else ""
        variants = _variant_items(prompt_map.get(get_str(node, "prompt_variants_ref")))
        if prompt or variants:
            resolved.append(NodePrompts(graph_key, node_name, prompt, variants))
    return tuple(resolved)


def auto_resolve_prompt_refs(
    manifest_dict: JsonDict,
    manifest_path: str,
) -> dict[str, str | JsonDict]:
    """Auto-resolve prompt_ref values from Python modules or YAML files.

    Args:
        manifest_dict: The manifest dictionary.
        manifest_path: The path to the manifest file (used to resolve project root).

    Returns:
        dict[str, str | JsonDict]: Mapping of prompt refs to resolved content.
    """
    refs = [
        ref
        for _, _, _, node in _manifest_nodes(manifest_dict)
        for ref in (get_str(node, "prompt_ref"), get_str(node, "prompt_variants_ref"))
        if ref
    ]
    if not refs:
        return {}

    project_root = Path(manifest_path).resolve().parent
    prompt_map: dict[str, str | JsonDict] = {}

    for ref in refs:
        if ref in prompt_map:
            continue

        if "::" in ref:
            resolved = _resolve_python_ref(ref, project_root)
            if resolved is not None and is_json_value(resolved):
                if isinstance(resolved, str) or is_json_dict(resolved):
                    prompt_map[ref] = resolved
        else:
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

    file_path = project_root / file_part
    if not file_path.exists():
        logger.debug("Prompt ref file not found: %s", file_path)
        return None

    module_path = _file_to_module_path(file_path, project_root)
    if not module_path:
        logger.warning("Cannot determine module path for: %s", file_path)
        return None

    src_dir = project_root / "src"
    search_root = str(src_dir) if src_dir.is_dir() else str(project_root)
    if search_root not in sys.path:
        sys.path.insert(0, search_root)

    try:
        module = importlib.import_module(module_path)
        value: object = getattr(module, var_name, None)
        if value is None:
            logger.warning("Variable '%s' not found in module '%s'", var_name, module_path)
            return None
        if isinstance(value, str):
            return value
        if is_json_dict(value):
            variants: JsonDict = {}
            for key, item in value.items():
                if isinstance(item, str):
                    variants[key] = item
            if variants:
                return variants
        logger.warning("Prompt ref %s resolved to unsupported value in module '%s'", ref, module_path)
        return None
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
    src_dir = project_root / "src"
    for base in [src_dir, project_root]:
        if not base.is_dir():
            continue
        try:
            rel = file_path.relative_to(base)
            parts = list(rel.parts)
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
                    loaded: object = yaml_load(f)
                loaded_dict = _as_json_dict(loaded)
                if loaded_dict is None:
                    continue
                system_prompt = get_str(loaded_dict, "system_prompt")
                if system_prompt:
                    return system_prompt
                base_prompt = get_str(loaded_dict, "base_prompt")
                if base_prompt:
                    return base_prompt
                return ""
            except Exception as e:
                logger.warning("Failed to read prompt YAML %s: %s", candidate, e)
    return None


def _platform_signing_secret() -> str:
    """Return the no-Shield HMAC secret, empty when unset.

    Raises:
        ConfigurationError: If the configured secrets are rejected by the auth posture.
    """
    from contextunity.core.auth_posture import resolve_auth_runtime_posture, resolve_platform_hmac_secret
    from contextunity.core.config import get_core_config

    config = get_core_config()
    posture = resolve_auth_runtime_posture(local_mode=config.local_mode, shield_enabled=False)
    try:
        return resolve_platform_hmac_secret(
            posture,
            platform_secret=config.security.platform_secret,
            project_secret=config.security.project_secret,
        )
    except ValueError as exc:
        from contextunity.core.exceptions import ConfigurationError

        raise ConfigurationError(str(exc)) from exc


def _stamp_node(node: JsonDict, item: NodePrompts, backend: HmacBackend | None) -> int:
    """Write prompt versions onto ``node``, plus a signature when ``backend`` signs.

    Returns:
        int: Number of prompts stamped.
    """
    from contextunity.core.sdk.prompt_integrity import compute_prompt_version, sign_prompt

    if item.prompt:
        node["prompt_version"] = compute_prompt_version(item.prompt)
        if backend is None:
            node.pop("prompt_signature", None)
        else:
            node["prompt_signature"] = sign_prompt(item.prompt, backend)
    if item.variants:
        node["prompt_variants_versions"] = {key: compute_prompt_version(text) for key, text in item.variants}
    return bool(item.prompt) + len(item.variants)


def sign_prompt_integrity(
    manifest_dict: JsonDict,
    project_id: str,
    *,
    resolved_prompts: ResolvedPrompts = (),
) -> None:
    """Version node prompts and, without Shield, sign them.

    Args:
        manifest_dict: The manifest dictionary; node entries are updated in-place.
        project_id: The identifier of the project.
        resolved_prompts: Prompt content resolved from node refs.

    Raises:
        ConfigurationError: If Shield is disabled, prompts exist, and no
            signing secret is configured.
    """
    from contextunity.core.signing import HmacBackend

    graph = _router_graph(manifest_dict)
    if graph is None or not _keyed_graphs(graph):
        return

    node_prompts = _node_prompts(manifest_dict, resolved_prompts)
    backend: HmacBackend | None = None
    if not _manifest_shield_enabled(manifest_dict):
        platform_secret = _platform_signing_secret()
        if not platform_secret:
            # Fail closed: a manifest that ships LLM prompts MUST sign them, or the
            # runtime cannot tamper-check them (infra-level prompt injection).
            if any(item.prompt or item.variants for _, item in node_prompts):
                from contextunity.core.exceptions import ConfigurationError

                raise ConfigurationError(
                    f"Project '{project_id}' manifest defines LLM prompt(s) but CU_PLATFORM_SECRET "
                    "is not set. Prompt-integrity signing is mandatory when prompts are present: "
                    "set CU_PLATFORM_SECRET (no-Shield) or enable services.shield.enabled. "
                    "Refusing to register unsigned prompts (fail-closed — WS-9)."
                )
            logger.debug("No CU_PLATFORM_SECRET and no signable prompts — nothing to sign")
            return
        backend = HmacBackend(project_id, platform_secret)

    versioned_count = sum(_stamp_node(node, item, backend) for node, item in node_prompts)

    if versioned_count:
        logger.info(
            "%s %d prompt(s) for project '%s'",
            "Versioned Shield-backed" if backend is None else "Signed",
            versioned_count,
            project_id,
        )


def extract_node_prompts(
    manifest_dict: JsonDict,
    *,
    resolved_prompts: ResolvedPrompts = (),
) -> dict[str, str]:
    """Return prompt texts keyed for Shield publish.

    Keys are the path suffix after ``{project_id}/prompts/``:

    - Multi-graph map: ``{graph_key}/{node_name}``.
    - Legacy top-level ``graph.nodes``: ``{node_name}``.

    Variant prompts append ``/{variant}`` to their node's key.
    Same node name in two graphs is allowed and does not collide.
    """
    prompts: dict[str, str] = {}
    for _, item in _node_prompts(manifest_dict, resolved_prompts):
        key = f"{item.graph_key}/{item.node_name}" if item.graph_key else item.node_name
        if item.prompt:
            prompts[key] = item.prompt
        for variant, text in item.variants:
            prompts[f"{key}/{variant}"] = text
    return prompts


def attach_resolved_prompts_to_bundle(
    bundle: RouterRegistrationBundle,
    resolved_prompts: ResolvedPrompts,
) -> None:
    """Project resolved prompts onto bundle graph config for no-Shield Router reads.

    Sets ``<node>_prompt`` and ``<node>_sub_prompts`` on the owning graph.
    """
    for item in resolved_prompts:
        entry = bundle.graph.get(item.graph_key or "")
        config = entry.get("config") if is_object_dict(entry) else None
        if not is_object_dict(config):
            continue
        if item.prompt:
            config[f"{item.node_name}_prompt"] = item.prompt
        if item.variants:
            config[f"{item.node_name}_sub_prompts"] = dict(item.variants)


def _strip_referenced_prompts(config: dict[str, object], node: dict[str, object]) -> None:
    """Drop the graph config text that ``node`` supplies by reference."""
    node_name = node.get("name")
    if not isinstance(node_name, str):
        return
    for ref_field, suffix in (("prompt_ref", "prompt"), ("prompt_variants_ref", "sub_prompts")):
        ref = node.get(ref_field)
        if isinstance(ref, str) and ref.strip():
            config.pop(f"{node_name}_{suffix}", None)


def sanitize_router_registration_bundle(bundle: RouterRegistrationBundle) -> None:
    """Remove Shield-resolved prompt text before Router registration.

    Main and variant text remain in the bundle when a node has no non-blank
    ``prompt_ref`` or ``prompt_variants_ref`` respectively. Malformed graph
    entries are left untouched.
    """
    graph_raw: object = bundle.graph
    if not is_object_dict(graph_raw):
        return

    for graph_entry in graph_raw.values():
        if not is_object_dict(graph_entry):
            continue
        config = graph_entry.get("config")
        nodes = graph_entry.get("nodes")
        if not is_object_dict(config) or not is_object_list(nodes):
            continue
        for node_raw in nodes:
            if is_object_dict(node_raw):
                _strip_referenced_prompts(config, node_raw)


_resolve_prompt_refs = resolve_prompt_refs
_auto_resolve_prompt_refs = auto_resolve_prompt_refs
_sign_prompt_integrity = sign_prompt_integrity
