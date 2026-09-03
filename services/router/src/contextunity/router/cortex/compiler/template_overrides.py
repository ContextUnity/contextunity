"""Validated template override ingress and merge behavior."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Literal, TypeAlias, TypedDict, TypeGuard

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import is_json_dict

from contextunity.router.cortex.compiler.node_config import NodeConfig, merge_node_config_dicts

if TYPE_CHECKING:
    from contextunity.router.cortex.compiler.template_loader import TemplateDefinition

TemplateNodeOverrideInput: TypeAlias = Mapping[str, object]
TemplateBuildOverrideInputs: TypeAlias = Mapping[str, TemplateNodeOverrideInput]


class TemplateNodeOverride(TypedDict, total=False):
    """Validated per-node override consumed by the template merge."""

    model: str
    prompt_ref: str
    tool_binding: str
    pii_masking: bool
    response_format: Literal["text", "json"]
    type: Literal["llm", "embeddings", "agent", "tool"]
    config: Mapping[str, object]


TemplateBuildOverrides: TypeAlias = Mapping[str, TemplateNodeOverride]

_OVERRIDE_KEYS = frozenset(
    {"model", "prompt_ref", "tool_binding", "pii_masking", "response_format", "type", "config"}
)
_SAFE_OVERRIDE_KEYS = frozenset(
    {"model", "prompt_ref", "tool_binding", "pii_masking", "response_format", "config"}
)


def _is_response_format(value: str) -> TypeGuard[Literal["text", "json"]]:
    """Return whether a string is a supported template response format."""
    return value == "text" or value == "json"


def _is_template_node_type(value: str) -> TypeGuard[Literal["llm", "embeddings", "agent", "tool"]]:
    """Return whether a string is a supported template node type."""
    return value == "llm" or value == "embeddings" or value == "agent" or value == "tool"


def normalize_template_node_override(value: TemplateNodeOverrideInput) -> TemplateNodeOverride:
    """Validate untrusted override values and return the normalized compiler shape."""
    normalized: TemplateNodeOverride = {}
    for key, item in value.items():
        if key not in _OVERRIDE_KEYS:
            raise ConfigurationError(message=f"Template override contains unsafe key: {key}")
        if key == "pii_masking":
            if not isinstance(item, bool):
                raise ConfigurationError(
                    message="Template override 'pii_masking' must be a boolean"
                )
            normalized["pii_masking"] = item
        elif key == "config":
            if not is_json_dict(item):
                raise ConfigurationError(
                    message="Template override 'config' must be a JSON mapping"
                )
            normalized["config"] = item
        elif key == "response_format":
            if not isinstance(item, str) or not _is_response_format(item):
                raise ConfigurationError(
                    message="Template override 'response_format' must be 'text' or 'json'"
                )
            normalized["response_format"] = item
        elif key == "type":
            if not isinstance(item, str) or not _is_template_node_type(item):
                raise ConfigurationError(
                    message="Template override 'type' must be 'llm', 'embeddings', 'agent', or 'tool'"
                )
            normalized["type"] = item
        else:
            if not isinstance(item, str):
                raise ConfigurationError(message=f"Template override '{key}' must be a string")
            if key == "model":
                normalized["model"] = item
            elif key == "prompt_ref":
                normalized["prompt_ref"] = item
            elif key == "tool_binding":
                normalized["tool_binding"] = item
    return normalized


def is_template_node_override(value: object) -> TypeGuard[TemplateNodeOverride]:
    """Narrow a JSON override blob to the normalized compiler contract."""
    if not is_json_dict(value) or not value:
        return False
    try:
        _ = normalize_template_node_override(value)
    except ConfigurationError:
        return False
    return True


def merge_template_overrides(
    template: TemplateDefinition, overrides: TemplateBuildOverrideInputs
) -> TemplateDefinition:
    """Apply fail-closed validated node overrides to a template."""
    from contextunity.router.cortex.compiler.template_loader import TemplateDefinition, TemplateNode

    if not overrides:
        return template
    node_names = {node.name for node in template.nodes}
    unknown = set(overrides) - node_names
    if unknown:
        raise ConfigurationError(
            message=f"Override references non-existent nodes: {sorted(unknown)}"
        )
    merged_nodes: list[TemplateNode] = []
    for node in template.nodes:
        raw = overrides.get(node.name)
        if raw is None:
            merged_nodes.append(node)
            continue
        unsafe = set(raw) - _SAFE_OVERRIDE_KEYS - {"type"}
        if unsafe:
            raise ConfigurationError(
                message=f"Override for node '{node.name}' contains unsafe keys: {sorted(unsafe)}"
            )
        override = normalize_template_node_override(raw)
        if "type" in override and override["type"] != node.type:
            raise ConfigurationError(message=f"Cannot change node type via override: '{node.name}'")
        config = node.config
        if (raw_config := override.get("config")) is not None:
            config = NodeConfig.model_validate(
                merge_node_config_dicts(node.config.as_manifest_dict(), raw_config)
            )
        response_format = node.response_format
        if (requested_format := override.get("response_format")) in ("text", "json"):
            response_format = requested_format
        merged_nodes.append(
            TemplateNode(
                name=node.name,
                type=node.type,
                model=override.get("model", node.model),
                prompt_ref=override.get("prompt_ref", node.prompt_ref),
                tool_binding=override.get("tool_binding", node.tool_binding),
                pii_masking=override.get("pii_masking", node.pii_masking),
                response_format=response_format,
                config=config,
            )
        )
    return TemplateDefinition(
        name=template.name,
        version=template.version,
        description=template.description,
        nodes=merged_nodes,
        edges=list(template.edges),
        defaults=template.defaults,
        config=template.config,
    )
