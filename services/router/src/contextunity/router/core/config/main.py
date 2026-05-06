"""Main configuration class that combines all config modules."""

from contextunity.core import get_contextunit_logger
from contextunity.core.config import ServiceConfig
from pydantic import Field

from .base import get_env, set_env_default
from .models import LLMConfig, ModelsConfig, NewsEngineConfig, RouterConfig
from .providers import (
    AnthropicConfig,
    BrainConfig,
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
    RedisConfig,
    RunPodConfig,
    SerperConfig,
    VertexConfig,
)
from .security import SecurityConfig


class Config(ServiceConfig):
    """Main configuration class for contextunity.router."""

    # Core settings
    debug: bool = False
    debug_graph_messages: bool = False
    debug_tools_messages: bool = False

    # Sub-configurations
    models: ModelsConfig = Field(default_factory=ModelsConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    router: RouterConfig = Field(default_factory=RouterConfig)
    news_engine: NewsEngineConfig = Field(default_factory=NewsEngineConfig)
    plugins: PluginsConfig = Field(default_factory=PluginsConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)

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
    redis: RedisConfig = Field(default_factory=RedisConfig)
    brain: BrainConfig = Field(default_factory=BrainConfig)
    perplexity: PerplexityConfig = Field(default_factory=PerplexityConfig)
    serper: SerperConfig = Field(default_factory=SerperConfig)


# ---- Runtime endpoint resolution ----


def _resolve_service_endpoints(config: Config) -> Config:
    """Return a config copy with runtime service endpoints resolved.

    Loading stays pure (file/env -> validated Config). Service discovery is runtime
    state, so we compute it in one place and return a new validated config instead
    of mutating the loaded object in-place.
    """
    from contextunity.core.discovery import resolve_service_endpoint

    logger = get_contextunit_logger(__name__)

    brain_endpoint = resolve_service_endpoint(
        "brain",
        configured_host=config.brain.grpc_endpoint,
        default_host="localhost:50051",
    )
    worker_endpoint = resolve_service_endpoint(
        "worker",
        configured_host=config.router.worker_grpc_endpoint,
        default_host="localhost:50052",
    )
    zero_endpoint = resolve_service_endpoint(
        "zero",
        configured_host=config.router.zero_grpc_host,
    )
    shield_endpoint = resolve_service_endpoint(
        "shield",
        configured_host=config.router.shield_grpc_host,
    )

    data = config.model_dump()
    data["brain"]["grpc_endpoint"] = brain_endpoint
    data["router"]["worker_grpc_endpoint"] = worker_endpoint
    data["router"]["zero_grpc_host"] = zero_endpoint
    data["router"]["shield_grpc_host"] = shield_endpoint

    logger.info(
        "Service endpoints resolved: brain=%s, worker=%s, zero=%s, shield=%s",
        brain_endpoint or "(none)",
        worker_endpoint or "(none)",
        zero_endpoint or "(disabled)",
        shield_endpoint or "(disabled)",
    )
    return Config.model_validate(data)


# ---- Global config management ----


def load_config(config_path: str | None = None) -> Config:
    """Load router config through the unified config loader."""
    from contextunity.core.config import load_service_config

    # Force Vertex AI mode for langchain-google-genai / google-genai SDK.
    set_env_default("GOOGLE_GENAI_USE_VERTEXAI", "true")

    env_mappings = {
        # Debug flags
        "DEBUG_GRAPH_MESSAGES": "debug_graph_messages",
        "DEBUG_TOOLS_MESSAGES": "debug_tools_messages",
        "CU_ROUTER_DEBUG": "debug",
        # Model configuration
        "CU_ROUTER_DEFAULT_LLM": "models.default_llm",
        "CU_ROUTER_ALLOW_GLOBAL_FALLBACK": "models.allow_global_fallback",
        # Vertex configuration
        "VERTEX_PROJECT_ID": "vertex.project_id",
        "VERTEX_LOCATION": "vertex.location",
        "VERTEX_DISCOVERY_ENGINE_LOCATION": "vertex.discovery_engine_location",
        "VERTEX_DATA_STORE_LOCATION": "vertex.data_store_location",
        "VERTEX_CREDENTIALS_PATH": "vertex.credentials_path",
        # Postgres configuration
        "POSTGRES_DSN": "postgres.dsn",
        "POSTGRES_POOL_MIN_SIZE": "postgres.pool_min_size",
        "POSTGRES_POOL_MAX_SIZE": "postgres.pool_max_size",
        "POSTGRES_RLS_ENABLED": "postgres.rls_enabled",
        "PGVECTOR_DIM": "postgres.vector_dim",
        # Brain configuration
        "CU_BRAIN_MODE": "brain.mode",
        "CU_BRAIN_GRPC_URL": "brain.grpc_endpoint",
        "CU_BRAIN_INDEX_TOOLS": "router.brain_index_tools",
        # Router server & external services
        "ROUTER_PORT": "router.port",
        "ROUTER_INSTANCE_NAME": "router.instance_name",
        "CU_WORKER_GRPC_URL": "router.worker_grpc_endpoint",
        "CU_ZERO_GRPC_URL": "router.zero_grpc_host",
        "CU_SHIELD_GRPC_URL": "router.shield_grpc_host",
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
        # News Engine
        "NEWS_ENGINE_LANGUAGE_TOOL_ENABLED": "news_engine.language_tool_enabled",
        "NEWS_ENGINE_LANGUAGE_TOOL_LANG": "news_engine.language_tool_lang",
        "NEWS_ENGINE_LANGUAGE_TOOL_AUTO_CORRECT": "news_engine.language_tool_auto_correct",
        "NEWS_ENGINE_DEDUPE_THRESHOLD": "news_engine.dedupe_similarity_threshold",
    }

    extra_env = {}
    if fallback_val := get_env("CU_ROUTER_FALLBACK_LLMS"):
        extra_env["models.fallback_llms"] = [
            m.strip() for m in fallback_val.split(",") if m.strip()
        ]
    if v := get_env("ROUTER_TENANTS"):
        extra_env["router.tenants"] = [t.strip() for t in v.split(",") if t.strip()]

    config = load_service_config(
        Config,
        "router",
        extra_env=extra_env,
        env_mappings=env_mappings,
        config_path=config_path,
    )
    return _resolve_service_endpoints(config)


from contextunity.core.config import ServiceConfigRegistry  # noqa: E402

_registry = ServiceConfigRegistry(load_config)

get_core_config = _registry.get
set_core_config = _registry.set
reset_core_config = _registry.reset
