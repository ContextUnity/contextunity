"""Main configuration class that combines all config modules."""

from typing import ClassVar

from contextunity.core import get_contextunit_logger
from contextunity.core.config import ServiceConfig, SharedSecurityConfig, set_env_default
from pydantic import ConfigDict, Field, model_validator

from .models import (
    ConductorSettings,
    LLMConfig,
    MemoryConfig,
    ModelsConfig,
    PrivacyConfig,
    RouterSection,
)
from .providers import (
    AnthropicConfig,
    GoogleCSEConfig,
    GroqConfig,
    HuggingFaceHubConfig,
    InceptionConfig,
    LangfuseConfig,
    LocalOpenAIConfig,
    OpenAIConfig,
    OpenRouterConfig,
    PerplexityConfig,
    PluginsConfig,
    PostgresConfig,
    RunPodConfig,
    SerperConfig,
    VertexConfig,
)
from .security import SecurityConfig


class RouterConfig(ServiceConfig):
    """Main configuration class for contextunity.router."""

    model_config: ClassVar[ConfigDict] = ConfigDict(use_enum_values=True, extra="forbid")

    # Server settings
    port: int = 50050
    debug: bool = False
    debug_graph_messages: bool = False
    debug_tools_messages: bool = False

    # Sub-configurations
    models: ModelsConfig = Field(default_factory=ModelsConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    router: RouterSection = Field(default_factory=RouterSection)
    privacy: PrivacyConfig = Field(default_factory=PrivacyConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    conductor: ConductorSettings = Field(default_factory=ConductorSettings)

    plugins: PluginsConfig = Field(default_factory=PluginsConfig)
    security: SharedSecurityConfig = Field(default_factory=SecurityConfig)

    # Provider configurations
    vertex: VertexConfig = Field(default_factory=VertexConfig)
    postgres: PostgresConfig = Field(default_factory=PostgresConfig)
    openai: OpenAIConfig = Field(default_factory=OpenAIConfig)
    anthropic: AnthropicConfig = Field(default_factory=AnthropicConfig)
    openrouter: OpenRouterConfig = Field(default_factory=OpenRouterConfig)
    groq: GroqConfig = Field(default_factory=GroqConfig)
    inception: InceptionConfig = Field(default_factory=InceptionConfig)
    runpod: RunPodConfig = Field(default_factory=RunPodConfig)
    hf_hub: HuggingFaceHubConfig = Field(default_factory=HuggingFaceHubConfig)
    local: LocalOpenAIConfig = Field(default_factory=LocalOpenAIConfig)
    google_cse: GoogleCSEConfig = Field(default_factory=GoogleCSEConfig)
    langfuse: LangfuseConfig = Field(default_factory=LangfuseConfig)

    perplexity: PerplexityConfig = Field(default_factory=PerplexityConfig)
    serper: SerperConfig = Field(default_factory=SerperConfig)

    @model_validator(mode="after")
    def validate_auto_extract_coordination(self) -> "RouterConfig":
        """Require shared coordination for auto-extract outside local mode."""
        if (
            self.memory.auto_extract.enabled
            and not self.local_mode
            and (not self.redis.enabled or not self.redis.url)
        ):
            raise ValueError("memory.auto_extract requires Redis outside explicit local_mode")
        return self


# ---- Runtime endpoint resolution ----


def _resolve_service_endpoints(config: RouterConfig) -> RouterConfig:
    """Return a config copy with runtime service endpoints resolved.

    Uses SharedConfig.*_url fields as configured_host source.
    Resolved endpoints are written back to the same *_url fields.
    """
    from contextunity.core.discovery import resolve_service_endpoint

    logger = get_contextunit_logger(__name__)

    brain_endpoint = resolve_service_endpoint(
        "brain", configured_host=config.brain_url, default_host="localhost:50051"
    )
    worker_endpoint = resolve_service_endpoint(
        "worker", configured_host=config.worker_url, default_host="localhost:50052"
    )
    shield_endpoint = resolve_service_endpoint(
        "shield", configured_host=config.shield_url, default_host="localhost:50054"
    )

    data = config.model_dump()

    data["brain_url"] = brain_endpoint
    data["worker_url"] = worker_endpoint
    data["shield_url"] = shield_endpoint

    logger.info(
        "Service endpoints resolved: brain=%s, worker=%s, shield=%s",
        brain_endpoint or "(none)",
        worker_endpoint or "(none)",
        shield_endpoint or "(disabled)",
    )
    return RouterConfig.model_validate(data)


# ---- Global config management ----


def _ensure_conductor_catalog_at_load(config: RouterConfig) -> None:
    """Fail closed at startup when cost-aware selection lacks a valid catalog.

    Raises:
        ModelCatalogError: platform ``ROUTER_CATALOG_ERROR`` (config precondition).
    """
    from contextunity.router.conductor.runtime import ensure_conductor_catalog_ready

    conductor = config.conductor
    if not conductor.cost_aware_enabled and not config.memory.auto_extract.enabled:
        return
    # Propagate ModelCatalogError unchanged (ContextUnityError / ROUTER_CATALOG_ERROR).
    ensure_conductor_catalog_ready(
        cost_aware_enabled=True,
        models_catalog_path=conductor.models_catalog_path,
    )


def load_config(config_path: str | None = None) -> RouterConfig:
    """Load router config through the unified config loader."""
    from contextunity.core.config import load_service_config

    # Force Vertex AI mode for langchain-google-genai / google-genai SDK.
    set_env_default("GOOGLE_GENAI_USE_VERTEXAI", "true")

    env_mappings = {
        # Debug flags
        "DEBUG_GRAPH_MESSAGES": "debug_graph_messages",
        "DEBUG_TOOLS_MESSAGES": "debug_tools_messages",
        "CU_ROUTER_DEBUG": "debug",
        "CU_ROUTER_PII_ENCRYPTION_TTL_SEC": "privacy.pii_encryption_ttl_seconds",
        "CU_ROUTER_ALLOW_PLAINTEXT_PII": "privacy.allow_plaintext_pii",
        "CU_ROUTER_MEMORY_SYNAPSE_LOOKUP_ENABLED": "memory.synapse_lookup.enabled",
        "CU_ROUTER_MEMORY_SYNAPSE_POST_NODE_RECORDING_ENABLED": (
            "memory.synapse_post_node_recording_enabled"
        ),
        "CU_ROUTER_DLQ0_PATH": "memory.dlq0_path",
        "CU_ROUTER_MEMORY_AUTO_EXTRACT_ENABLED": "memory.auto_extract.enabled",
        "CU_ROUTER_MEMORY_AUTO_EXTRACT_GRAPH_COMPLETION_ENABLED": (
            "memory.auto_extract.graph_completion.enabled"
        ),
        "CU_ROUTER_MEMORY_AUTO_EXTRACT_GRAPH_COMPLETION_HASH_DEDUP": (
            "memory.auto_extract.graph_completion.hash_dedup"
        ),
        "CU_ROUTER_MEMORY_AUTO_EXTRACT_USER_MESSAGE_ENABLED": (
            "memory.auto_extract.user_message.enabled"
        ),
        "CU_ROUTER_MEMORY_AUTO_EXTRACT_USER_MESSAGE_COOLDOWN_SECONDS": (
            "memory.auto_extract.user_message.cooldown_seconds"
        ),
        "CU_ROUTER_MEMORY_AUTO_EXTRACT_MIN_MESSAGES": "memory.auto_extract.min_messages",
        "CU_ROUTER_MEMORY_AUTO_EXTRACT_MAX_FACTS": "memory.auto_extract.max_facts_per_extraction",
        "CU_ROUTER_MEMORY_AUTO_EXTRACT_MAX_COST_USD": "memory.auto_extract.max_cost_usd",
        "CU_ROUTER_MEMORY_AUTO_EXTRACT_CONFIDENCE_THRESHOLD": (
            "memory.auto_extract.confidence_threshold"
        ),
        "CU_ROUTER_MEMORY_AUTO_EXTRACT_MODEL": "memory.auto_extract.extraction_model",
        "CU_ROUTER_MEMORY_AUTO_EXTRACT_COORDINATION_LEASE_SECONDS": (
            "memory.auto_extract.coordination_lease_seconds"
        ),
        # Conductor / CheapestViable (Phase 3 M05) — catalog path is L0 conductor only
        "CU_ROUTER_CONDUCTOR_COST_AWARE_ENABLED": "conductor.cost_aware_enabled",
        "CU_ROUTER_CONDUCTOR_MODELS_CATALOG_PATH": "conductor.models_catalog_path",
        "CU_ROUTER_CONDUCTOR_QUALITY_THRESHOLD": "conductor.quality_threshold",
        "CU_ROUTER_CONDUCTOR_MAX_COST_USD": "conductor.max_cost_usd",
        "CU_ROUTER_CONDUCTOR_DEFAULT_SAFE_MODEL": "conductor.default_safe_model",
        # Model configuration
        "CU_ROUTER_DEFAULT_LLM": "models.default_llm",
        "CU_ROUTER_ALLOW_GLOBAL_FALLBACK": "models.allow_global_fallback",
        # Vertex configuration
        "VERTEX_PROJECT_ID": "vertex.project_id",
        "VERTEX_LOCATION": "vertex.location",
        "VERTEX_DISCOVERY_ENGINE_LOCATION": "vertex.discovery_engine_location",
        "VERTEX_DATA_STORE_LOCATION": "vertex.data_store_location",
        "VERTEX_CREDENTIALS_PATH": "vertex.credentials_path",
        # Brain configuration
        "CU_BRAIN_INDEX_TOOLS": "router.brain_index_tools",
        # Router server
        "ROUTER_INSTANCE_NAME": "router.instance_name",
        "GCS_DEFAULT_BUCKET": "router.gcs_default_bucket",
        # Providers
        "OPENAI_API_KEY": "openai.api_key",
        "OPENAI_ORGANIZATION": "openai.organization",
        "OPENAI_REASONING_EFFORT": "openai.reasoning_effort",
        "ANTHROPIC_API_KEY": "anthropic.api_key",
        "PERPLEXITY_API_KEY": "perplexity.api_key",
        "SERPER_API_KEY": "serper.api_key",
        "OPENROUTER_API_KEY": "openrouter.api_key",
        "OPENROUTER_BASE_URL": "openrouter.base_url",
        "GROQ_API_KEY": "groq.api_key",
        "GROQ_BASE_URL": "groq.base_url",
        "RUNPOD_API_KEY": "runpod.api_key",
        "RUNPOD_BASE_URL": "runpod.base_url",
        "HF_TOKEN": "hf_hub.api_key",
        "HF_BASE_URL": "hf_hub.base_url",
        "INCEPTION_API_KEY": "inception.api_key",
        "INCEPTION_BASE_URL": "inception.base_url",
        "INCEPTION_REASONING_EFFORT": "inception.reasoning_effort",
        "LOCAL_OLLAMA_BASE_URL": "local.ollama_base_url",
        "LOCAL_VLLM_BASE_URL": "local.vllm_base_url",
        "GOOGLE_CSE_ENABLED": "google_cse.enabled",
        "GOOGLE_CSE_API_KEY": "google_cse.api_key",
        "GOOGLE_CSE_CX": "google_cse.search_engine_id",
        # Langfuse
        "LANGFUSE_SECRET_KEY": "langfuse.secret_key",
        "LANGFUSE_PUBLIC_KEY": "langfuse.public_key",
        "LANGFUSE_HOST": "langfuse.host",
        "LANGFUSE_PROJECT_ID": "langfuse.project_id",
        "LANGFUSE_ENVIRONMENT": "langfuse.environment",
        "LANGFUSE_SERVICE_NAME": "langfuse.service_name",
    }

    config = load_service_config(
        RouterConfig,
        "router",
        env_mappings=env_mappings,
        config_path=config_path,
    )
    resolved = _resolve_service_endpoints(config)
    _ensure_conductor_catalog_at_load(resolved)
    return resolved


from contextunity.core.config import ServiceConfigRegistry  # noqa: E402

_registry = ServiceConfigRegistry(load_config)

get_core_config = _registry.get


def _reset_config_derived_runtime() -> None:
    from contextunity.router.cortex.memory.auto_extract_coordination import (
        reset_auto_extract_coordinator,
    )

    reset_auto_extract_coordinator()


def set_core_config(config: RouterConfig) -> None:
    """Install a config and invalidate config-derived runtime resources."""
    _registry.set(config)
    _reset_config_derived_runtime()


def reset_core_config() -> None:
    """Clear cached config and config-derived runtime resources."""
    _registry.reset()
    _reset_config_derived_runtime()
