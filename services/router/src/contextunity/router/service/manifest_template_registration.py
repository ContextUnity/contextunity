"""Manifest ingress adapter for YAML template build requests."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import is_json_dict, is_object_dict

from contextunity.router.cortex.compiler.template_overrides import (
    TemplateNodeOverride,
    normalize_template_node_override,
)
from contextunity.router.cortex.compiler.types import (
    ProjectManifest,
    ServiceDependencyConfig,
    TemplateBuildOverrides,
    coerce_manifest_int,
)
from contextunity.router.service.payloads import GraphEntry


@dataclass(frozen=True)
class ManifestTemplateBuildRequest:
    """Normalized compiler-bound inputs from one manifest template graph."""

    overrides: TemplateBuildOverrides
    config: ProjectManifest | None


def normalize_manifest_template_overrides(
    overrides: Mapping[str, object] | None,
) -> TemplateBuildOverrides:
    """Normalize every manifest override or fail before registry mutation."""
    if not overrides:
        return {}
    normalized: dict[str, TemplateNodeOverride] = {}
    for node_name, raw_override in overrides.items():
        if not is_json_dict(raw_override) or not raw_override:
            raise ConfigurationError(
                message=f"Template override for node '{node_name}' must be a non-empty object"
            )
        normalized[node_name] = normalize_template_node_override(raw_override)
    return normalized


def federated_tool_map(
    config: dict[str, object] | ProjectManifest | None,
) -> dict[str, str] | None:
    """Extract the ``federated_tool_map`` from graph config, if present."""
    if config is None:
        return None
    resolved_raw = config.get("federated_tool_map")
    if not is_object_dict(resolved_raw):
        return None
    tool_map: dict[str, str] = {}
    for raw_key, raw_value in resolved_raw.items():
        if not isinstance(raw_value, str):
            return None
        tool_map[raw_key] = raw_value
    return tool_map


def _service_dependency_map(
    services_raw: object,
) -> dict[str, ServiceDependencyConfig] | None:
    """Coerce manifest ``services`` into typed service dependency entries."""
    if not is_object_dict(services_raw):
        return None

    services: dict[str, ServiceDependencyConfig] = {}
    for raw_key, raw_value in services_raw.items():
        if not is_object_dict(raw_value):
            raise ConfigurationError(message=f"Service dependency '{raw_key}' must be an object")
        entry: ServiceDependencyConfig = {}
        enabled = raw_value.get("enabled")
        if isinstance(enabled, bool):
            entry["enabled"] = enabled
        url = raw_value.get("url")
        if isinstance(url, str):
            entry["url"] = url
        timeout = raw_value.get("timeout")
        if isinstance(timeout, int):
            entry["timeout"] = timeout
        if not entry:
            raise ConfigurationError(
                message=f"Service dependency '{raw_key}' must declare at least one valid field"
            )
        services[raw_key] = entry
    return services or None


def project_manifest_config(config: dict[str, object] | None) -> ProjectManifest | None:
    """Coerce a free-form graph config map into the compiler manifest subset."""
    if not config:
        return None

    graph_config = {
        str(key): value for key, value in config.items() if key not in {"config", "runtime"}
    }
    nested_config = config.get("config")
    if is_json_dict(nested_config):
        graph_config.update(dict(nested_config))
    manifest: ProjectManifest = {"config": graph_config}

    for key in ("model", "model_secret_ref", "goal", "persona"):
        value = config.get(key)
        if isinstance(value, str):
            manifest[key] = value

    for key in ("max_retries", "timeout"):
        coerced = coerce_manifest_int(config.get(key))
        if coerced is not None:
            manifest[key] = coerced

    for source in (nested_config, config.get("runtime")):
        if not is_json_dict(source):
            continue
        for key in ("max_retries", "timeout"):
            if key not in manifest:
                coerced = coerce_manifest_int(source.get(key))
                if coerced is not None:
                    manifest[key] = coerced

    services = _service_dependency_map(config.get("services"))
    if services is not None:
        manifest["services"] = services

    tool_map = federated_tool_map(config)
    if tool_map is not None:
        manifest["federated_tool_map"] = tool_map

    return manifest


def build_manifest_template_request(graph_config: GraphEntry) -> ManifestTemplateBuildRequest:
    """Build normalized compiler inputs from a validated manifest graph entry."""
    overrides = normalize_manifest_template_overrides(graph_config.overrides)
    runtime = graph_config.runtime
    config = project_manifest_config(
        {**dict(graph_config.config), "runtime": runtime} if runtime else dict(graph_config.config)
    )
    return ManifestTemplateBuildRequest(
        overrides=overrides,
        config=config,
    )
