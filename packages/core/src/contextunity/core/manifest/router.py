"""Router section models for ContextUnity project manifests."""

from __future__ import annotations

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _validate_provider_qualified(value: str) -> str:
    """Ensure AI model names are provider-qualified."""
    if "/" not in value:
        raise ValueError(f"AI model '{value}' must be provider-qualified (e.g. provider/model).")
    return value


class ToolkitOverride(BaseModel):
    """Per-tool config override within a toolkit reference."""

    model_config = ConfigDict(extra="forbid")
    timeout: int | None = Field(None, ge=1, le=300, description="Tool timeout in seconds")
    retries: int | None = Field(None, ge=0, le=10, description="Max retry attempts")
    retry_policy: Literal["exponential", "linear", "none"] | None = None


class ToolkitRef(BaseModel):
    """Reference to a FederatedToolkit class with optional overrides."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(..., min_length=1, max_length=128)
    exclude: list[str] | None = None
    overrides: dict[str, ToolkitOverride] | None = None


class RouterNodeMeta(BaseModel):
    """Optional resolver metadata for tool-bound nodes."""

    model_config = ConfigDict(extra="forbid", strict=True)
    handler: str | None = Field(
        default=None,
        min_length=1,
        max_length=512,
        description="Resolved handler identifier/path used for tool dispatch.",
    )
    source: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description="Resolver source identifier (e.g. toolkit, registry).",
    )
    toolkit: str | None = Field(
        default=None,
        min_length=1,
        max_length=256,
        description="Toolkit class or logical toolkit identifier for federated tools.",
    )


RouterNodeType = Literal["llm", "agent", "tool"]
RouterGraphBuiltin = Literal["dispatcher"]


class RouterNode(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    name: str
    type: RouterNodeType | None = None
    model: str | None = None
    model_secret_ref: str | None = None
    prompt_ref: str | None = None
    prompt_variants_ref: str | None = None
    prompt_signature: str | None = None
    prompt_version: str | None = None
    prompt_variants_versions: dict[str, str] | None = None
    pii_masking: bool | None = None
    tool_binding: str | list[str] | None = None
    tools: list[str] | None = Field(
        None,
        description=(
            "Tool references available to this node. Explicit namespaces are required: "
            "'platform:my_tool' (platform tool), "
            "'federated:my_tool' (project-registered tool, resolved via manifest mapping)."
        ),
    )
    toolkits: list[str | ToolkitRef] | None = None
    meta: RouterNodeMeta | None = None
    config: dict | None = None
    description: str | None = None

    @field_validator("tool_binding", mode="before")
    @classmethod
    def validate_tool_binding(cls, v: str | list[str] | None) -> str | list[str] | None:
        """Validate tool_binding format.

        Bare values are platform shorthand. Federated tools must be explicit:
        ``federated:<name>``.
        """
        if v is None:
            return v
        from contextunity.core.manifest.helpers import TOOL_BINDING_RE

        values = v if isinstance(v, list) else [v]
        for ref in values:
            if not isinstance(ref, str) or not TOOL_BINDING_RE.match(ref.strip()):
                raise ValueError(
                    f"Invalid tool_binding '{ref}'. Expected '<platform_tool>', "
                    f"'platform:<tool_name>', or 'federated:<tool_name>'."
                )
        return v

    @field_validator("tools", mode="before")
    @classmethod
    def validate_tool_refs(cls, v: list[str] | None) -> list[str] | None:
        """Validate tool ref format: required namespace prefix + identifier."""
        if v is None:
            return v
        from contextunity.core.manifest.helpers import TOOL_REF_RE

        for ref in v:
            if not isinstance(ref, str) or not TOOL_REF_RE.match(ref):
                raise ValueError(f"Invalid tool ref '{ref}'. Expected format: [platform:|federated:]<snake_case_name>")
        return v

    @model_validator(mode="after")
    def infer_node_type(self) -> Self:
        """Infer node type when omitted in manifest for better DX."""
        if self.type is not None:
            return self
        if self.tool_binding:
            self.type = "tool"
            return self
        self.type = "llm"
        return self


class RouterEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source: str = Field(alias="from")
    target: str | None = Field(default=None, alias="to")
    condition_key: str | None = None
    condition_map: dict[str, str] | None = None

    @model_validator(mode="after")
    def validate_edge(self) -> Self:
        if not self.target and not self.condition_key:
            raise ValueError("Edge must have either 'to' or 'condition_key'")
        if self.condition_key and not self.condition_map:
            raise ValueError("Edge with 'condition_key' must provide 'condition_map'")
        return self


class RouterGraph(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str | None = None
    template: str | None = Field(
        None,
        min_length=1,
        max_length=128,
        description="YAML template source, e.g. yaml:retrieval_augmented.",
    )
    builtin: RouterGraphBuiltin | None = Field(
        None,
        description="Platform-owned graph source, e.g. dispatcher.",
    )
    overrides: dict[str, dict] | None = Field(
        None,
        description="Per-node override map for yaml templates. Keys must reference template nodes.",
    )
    nodes: list[RouterNode] | None = None
    edges: list[RouterEdge] | None = None
    config_ref: str | None = None
    config: dict | None = None
    toolkits: list[str | ToolkitRef] | None = Field(
        None, description="List of Toolkit class names attached to this graph"
    )
    router_callbacks: list[str] | None = Field(
        None, description="List of nodes allowed to be executed externally via ExecuteNode RPC"
    )

    @model_validator(mode="after")
    def validate_graph(self) -> Self:
        from contextunity.core.manifest.helpers import validate_graph_source_shape

        validate_graph_source_shape(
            has_inline=self.nodes is not None or self.edges is not None,
            has_template=self.template is not None,
            has_builtin=self.builtin is not None,
            template=self.template,
            overrides=self.overrides,
            nodes=self.nodes,
            edges=self.edges,
            label="router.graph",
        )
        return self


class AiModelPolicy(BaseModel):
    """AI model selection policy."""

    model_config = ConfigDict(extra="forbid")
    default_ai_model: str
    default_model_secret_ref: str | None = None
    fallback_ai_models: list[str] | None = None
    fallback_model_secret_refs: list[str] | None = None

    @field_validator("default_ai_model", mode="after")
    @classmethod
    def val_default_ai_model(cls, value: str) -> str:
        return _validate_provider_qualified(value)

    @field_validator("fallback_ai_models", mode="after")
    @classmethod
    def val_fallback_ai_models(cls, value: list[str] | None) -> list[str] | None:
        if value:
            for item in value:
                _validate_provider_qualified(item)
        return value

    @model_validator(mode="after")
    def validate_fallback_refs_length(self) -> Self:
        if self.fallback_ai_models and self.fallback_model_secret_refs:
            if len(self.fallback_ai_models) != len(self.fallback_model_secret_refs):
                raise ValueError(
                    f"fallback_ai_models ({len(self.fallback_ai_models)}) and "
                    f"fallback_model_secret_refs ({len(self.fallback_model_secret_refs)}) "
                    f"must have equal length"
                )
        return self


class RouterLangfusePolicy(BaseModel):
    """Langfuse observability toggle and secret refs."""

    model_config = ConfigDict(extra="forbid")
    tracing_enabled: bool | None = None
    public_key_ref: str | None = None
    secret_key_ref: str | None = None
    host_ref: str | None = None


class RouterAuthzPolicy(BaseModel):
    """Project-level authorization defaults for the Router."""

    model_config = ConfigDict(extra="forbid")
    default_scope: str | None = None
    tenant_binding: Literal["explicit", "inferred", "none"] = "inferred"
    default_risk: Literal["low", "standard", "high"] = "standard"
    role_bindings: dict[str, list[str]] | None = None
    admin_permissions: list[str] | None = None


class RouterPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allowed_tools: list[str] | None = None
    ai_model_policy_ref: str | None = None
    ai_model_policy: AiModelPolicy | None = None
    prompts_ref: str | None = None
    langfuse: RouterLangfusePolicy | None = None
    authz: RouterAuthzPolicy | None = None

    @model_validator(mode="after")
    def check_ai_policy_mutually_exclusive(self) -> Self:
        if self.ai_model_policy_ref and self.ai_model_policy:
            raise ValueError("ai_model_policy_ref and ai_model_policy are mutually exclusive")
        if not self.ai_model_policy_ref and not self.ai_model_policy:
            raise ValueError("One of ai_model_policy_ref or ai_model_policy is required")
        return self


class RouterSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_graph: str | None = None
    toolkits: list[str | ToolkitRef] | None = Field(
        None, description="Global Toolkit class names attached to all graphs"
    )
    graph: dict[str, RouterGraph]
    policy: RouterPolicy

    @model_validator(mode="after")
    def auto_populate_graph_ids(self) -> Self:
        """Auto-set RouterGraph.id from its map key if omitted."""
        for key, graph in self.graph.items():
            if graph.id is None:
                self.graph[key] = graph.model_copy(update={"id": key})
        return self
