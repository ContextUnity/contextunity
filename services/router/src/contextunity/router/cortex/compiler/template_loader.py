"""Template Loader for the Graph Compiler (Phase 4).

Loads pre-built graph definitions from YAML template files,
validates schema via Pydantic strict models, and supports
consumer overrides via deep-merge.

Template discovery: ``importlib.resources`` from ``cortex/graphs/compiler/templates/{name}.yaml``.

Security by Construction:
- All models frozen=True, extra='forbid' — no mutation, no injection.
- Literal types on node type, response_format — no arbitrary strings.
- Bounded numerics on timeout, max_retries — no resource exhaustion.
- Override merge blocks node type changes — no privilege escalation.
- Override merge rejects unknown node names — no phantom injection.
"""

from __future__ import annotations

import logging
import re
from io import StringIO
from typing import ClassVar, Literal

from contextunity.core.exceptions import ConfigurationError
from contextunity.core.parsing import yaml_load
from contextunity.core.types import JsonDict, is_json_dict, is_object_dict, is_object_list
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from contextunity.router.cortex.compiler.node_config import NodeConfig
from contextunity.router.cortex.compiler.template_overrides import merge_template_overrides
from contextunity.router.cortex.compiler.types import (
    CompilerEdgeSpec,
    CompilerNodeSpec,
    TemplateBuildOverrideInputs,
)

logger = logging.getLogger(__name__)

# ── Node type enum (typed, not arbitrary string) ──────────────────

NodeType = Literal["llm", "embeddings", "agent", "tool"]
ResponseFormat = Literal["text", "json"]

# Node name: same regex as validation.py — lowercase, alphanumeric, underscores.
_NODE_NAME_RE = re.compile(r"^[_a-z][a-z0-9_]{0,63}$")

# ── Pydantic Models (Strict Hardening) ────────────────────────────


class _StrictFrozenTemplateModel(BaseModel):
    """Shared strict base model for template schema objects."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)


class TemplateNode(_StrictFrozenTemplateModel):
    """Single node in a graph template.

    Invariants:
    - type is restricted to known executor types via Literal
    - name validated against ^[_a-z][a-z0-9_]{0,63}$
    - response_format restricted to text/json
    - config validated via :class:`NodeConfig` (``extra="forbid"``; provider
      knobs under ``provider_config``)
    - tool_binding required for tool nodes (validated downstream)
    """

    name: str
    type: NodeType = "llm"
    model: str | None = None
    prompt_ref: str | None = None
    tool_binding: str | None = None
    pii_masking: bool = False
    response_format: ResponseFormat | None = None
    config: NodeConfig = Field(default_factory=NodeConfig)

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        if not _NODE_NAME_RE.match(v):
            msg = f"Invalid node name '{v}'. Must match ^[_a-z][a-z0-9_]{{{{0,63}}}}$"
            raise ValueError(msg)
        return v

    def to_spec(self) -> CompilerNodeSpec:
        """Convert to CompilerNodeSpec TypedDict for the compilation pipeline."""
        spec: CompilerNodeSpec = {"name": self.name, "type": self.type}
        if self.model is not None:
            spec["model"] = self.model
        if self.prompt_ref is not None:
            spec["prompt_ref"] = self.prompt_ref
        if self.tool_binding is not None:
            spec["tool_binding"] = self.tool_binding
        cfg = self.config.as_manifest_dict()
        if cfg:
            spec["config"] = cfg
        return spec


class TemplateEdge(_StrictFrozenTemplateModel):
    """Single edge in a graph template.

    Supports both direct edges (from→to) and conditional edges
    (from→condition_key→condition_map).
    """

    from_node: str
    to_node: str | None = None
    condition_key: str | None = None
    condition_map: dict[str, str] | None = None

    def to_spec(self) -> CompilerEdgeSpec:
        """Convert to CompilerEdgeSpec TypedDict for the compilation pipeline."""
        spec: CompilerEdgeSpec = {"from_node": self.from_node}
        if self.to_node is not None:
            spec["to_node"] = self.to_node
        if self.condition_key is not None:
            spec["condition_key"] = self.condition_key
        if self.condition_map is not None:
            spec["condition_map"] = self.condition_map
        return spec


class TemplateDefaults(_StrictFrozenTemplateModel):
    """Default LLM provider settings merged into every node unless overridden."""

    model: str | None = None
    model_secret_ref: str | None = None
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    max_tokens: int = Field(default=4096, ge=1, le=128000)

    @field_validator("model_secret_ref")
    @classmethod
    def _validate_secret_ref(cls, v: str | None) -> str | None:
        if v is not None and not re.match(r"^[a-zA-Z0-9_-]+$", v):
            msg = (
                f"Invalid model_secret_ref '{v}'. "
                "Must be alphanumeric with underscores/hyphens only — "
                "path separators forbidden (traversal prevention)."
            )
            raise ValueError(msg)
        return v


class DataSourceDefinition(_StrictFrozenTemplateModel):
    """Configuration for an integrated data source.

    Each data source maps an intent route to a platform tool binding.
    The intent_analyzer selects sources based on query analysis.
    """

    type: Literal["vector", "sql", "federated", "web"]
    binding: str = Field(..., min_length=1, max_length=128)
    description: str = Field("", max_length=512)
    config: JsonDict = Field(default_factory=dict)


class TemplateMemorySettings(_StrictFrozenTemplateModel):
    """Template-default ``config.memory`` (v1alpha8) emitted by ``build_from_template``."""

    inject: bool = Field(default=False, description="Auto-inject memory_load/memory_save nodes")
    depth: Literal["shallow", "standard", "deep", "research"] = Field(
        default="standard",
        description="Retrieval depth tier when inject is true",
    )


class TemplateStageToggles(_StrictFrozenTemplateModel):
    """Optional non-memory template stages (not yet all compiler-enforced)."""

    reflection: bool = Field(default=True, description="Enable reflect node for response quality")
    verification: bool = Field(default=False, description="Enable SQL verify step")
    visualization: bool = Field(default=False, description="Enable SQL visualize step")
    suggestions: bool = Field(default=True, description="Enable follow-up suggestions")


class TemplateConfig(_StrictFrozenTemplateModel):
    """Bounded execution limits, data sources, and memory defaults for a template."""

    max_retries: int = Field(default=0, ge=0, le=10)
    timeout: int = Field(default=60, ge=1, le=600)
    data_sources: list[DataSourceDefinition] = Field(default_factory=list)
    memory: TemplateMemorySettings = Field(default_factory=TemplateMemorySettings)
    stages: TemplateStageToggles = Field(default_factory=TemplateStageToggles)


class TemplateDefinition(_StrictFrozenTemplateModel):
    """Complete graph template definition.

    Loaded from YAML, immutable after construction.
    Schema enforced at load time — malformed templates rejected.
    """

    name: str
    version: str
    description: str = ""
    nodes: list[TemplateNode]
    edges: list[TemplateEdge]
    defaults: TemplateDefaults = Field(default_factory=TemplateDefaults)
    config: TemplateConfig = Field(default_factory=TemplateConfig)


# ── Template Loading ──────────────────────────────────────────────


def _parse_yaml(raw: str, template_name: str) -> dict[str, object]:
    """Parse YAML string, fail-closed on parse errors."""
    try:
        data = yaml_load(StringIO(raw))
    except Exception as exc:
        raise ConfigurationError(
            message=f"Template '{template_name}' contains invalid YAML",
        ) from exc

    if not is_json_dict(data):
        raise ConfigurationError(
            message=(
                f"Template '{template_name}' must be a JSON-compatible YAML mapping, "
                f"got {type(data).__name__}"
            ),
        )
    return {str(key): value for key, value in data.items()}


def _normalize_edges(raw_edges: list[dict[str, object]]) -> list[dict[str, object]]:
    """Normalize edge format: 'from' → 'from_node', 'to' → 'to_node'."""
    normalized: list[dict[str, object]] = []
    for edge in raw_edges:
        norm = dict(edge)
        if "from" in norm:
            norm["from_node"] = norm.pop("from")
        if "to" in norm:
            norm["to_node"] = norm.pop("to")
        normalized.append(norm)
    return normalized


def load_template(template_name: str) -> TemplateDefinition:
    """Load and validate a graph template by name.

    Discovery via ``importlib.resources`` from the ``cortex/graphs/compiler/templates`` package.

    Args:
        template_name: Template identifier (e.g., 'retrieval_augmented', 'gardener').

    Returns:
        Validated, frozen TemplateDefinition.

    Raises:
        ConfigurationError: Template not found, invalid YAML, or schema violation.
    """
    # Locate template resource
    templates_pkg = "contextunity.router.cortex.compiler.templates"
    filename = f"{template_name}.yaml"

    try:
        from importlib.resources import files

        ref = files(templates_pkg).joinpath(filename)
        raw = ref.read_text(encoding="utf-8")
    except (FileNotFoundError, ModuleNotFoundError, TypeError) as exc:
        raise ConfigurationError(
            message=f"Template '{template_name}' not found in {templates_pkg}",
        ) from exc

    # Parse YAML
    data = _parse_yaml(raw, template_name)

    # Normalize edge keys (from/to → from_node/to_node for Pydantic)
    raw_edges = data.get("edges")
    if raw_edges is not None:
        if not is_object_list(raw_edges):
            raise ConfigurationError(
                message=f"Template '{template_name}' field 'edges' must be a list.",
            )
        normalized_input: list[dict[str, object]] = []
        for edge in raw_edges:
            if not is_object_dict(edge):
                raise ConfigurationError(
                    message=f"Template '{template_name}' contains a non-mapping edge entry.",
                )
            normalized_input.append({str(key): value for key, value in edge.items()})
        data["edges"] = _normalize_edges(normalized_input)

    # Validate via Pydantic (fail-closed)
    try:
        template = TemplateDefinition.model_validate(data)
    except ValidationError as exc:
        raise ConfigurationError(
            message=f"Template '{template_name}' schema validation failed",
        ) from exc

    logger.info(
        "📋 Loaded template '%s' v%s (%d nodes, %d edges)",
        template.name,
        template.version,
        len(template.nodes),
        len(template.edges),
    )
    return template


# ── Override Merge ────────────────────────────────────────────────


def merge_overrides(
    template: TemplateDefinition,
    overrides: TemplateBuildOverrideInputs,
) -> TemplateDefinition:
    """Preserve the public loader import while delegating override ownership."""
    return merge_template_overrides(template, overrides)


__all__ = [
    "TemplateDefinition",
    "TemplateNode",
    "TemplateEdge",
    "TemplateDefaults",
    "TemplateConfig",
    "DataSourceDefinition",
    "TemplateMemorySettings",
    "TemplateStageToggles",
    "NodeType",
    "ResponseFormat",
    "load_template",
    "merge_overrides",
]
