"""Main configuration class that combines all config modules."""

from typing import ClassVar

from contextunity.core import get_contextunit_logger
from contextunity.core.config import (
    ServiceConfig,
    ServiceConfigRegistry,
    SharedSecurityConfig,
    set_env_default,
)
from contextunity.core.manifest.models import RouterControlAction
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import (
    ConductorSettings,
    LLMConfig,
    MemoryConfig,
    ModelsConfig,
    PrivacyConfig,
    RouterSection,
)
from .observability import ObservabilityExportSettings
from .providers import (
    AnthropicConfig,
    GoogleCSEConfig,
    GroqConfig,
    HuggingFaceHubConfig,
    InceptionConfig,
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


class FederatedDeliverySettings(BaseModel):
    """C0 hard bounds for the mandatory federated delivery protocol."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    max_pending_per_project: int = Field(default=128, ge=1, le=4096)
    max_message_bytes: int = Field(default=256 * 1024, ge=1024, le=4 * 1024 * 1024)
    ack_timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    resume_window_seconds: int = Field(default=300, ge=1, le=86_400)
    max_resume_attempts: int = Field(default=1, ge=0, le=3)


class TaskDagChronosSettings(BaseModel):
    """C0 bounds resolved once by the secured Task-DAG runtime."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    max_wall_time_seconds: float = Field(default=60.0, gt=0, le=3600)
    max_node_attempts: int = Field(default=64, ge=1, le=4096)
    max_graph_cycles: int = Field(default=64, ge=1, le=64)


class VerdictSettings(BaseModel):
    """Operator-owned ceilings for the default-off RouterCensor runtime."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    mid_exec_enabled: bool = False
    final_enabled: bool = False
    max_provider_attempts: int = Field(default=8, ge=1, le=4_096)
    max_node_attempts: int = Field(default=64, ge=1, le=4_096)
    max_graph_cycles: int = Field(default=64, ge=1, le=4_096)
    max_side_effect_attempts: int = Field(default=16, ge=1, le=4_096)
    max_input_tokens: int = Field(default=1_000_000, ge=1, le=1_000_000_000)
    max_output_tokens: int = Field(default=1_000_000, ge=1, le=1_000_000_000)
    max_cost_micros: int = Field(default=100_000_000, ge=1, le=1_000_000_000_000)
    max_wall_time_seconds: float = Field(default=60.0, gt=0, le=3_600)
    stagnation_window: int = Field(default=3, ge=1, le=64)
    low_q_threshold: float = Field(default=0.4, ge=0.0, le=1.0)
    allowed_actions: frozenset[RouterControlAction] = frozenset(
        {
            "continue",
            "degrade",
            "retry",
            "request_replan",
            "abort_soft",
            "abort_hard",
            "request_human_review",
        }
    )

    @model_validator(mode="after")
    def validate_fail_closed_actions(self) -> "VerdictSettings":
        if not self.allowed_actions or "abort_hard" not in self.allowed_actions:
            raise ValueError("verdict allowed_actions must retain abort_hard")
        if self.final_enabled and not self.mid_exec_enabled:
            raise ValueError("final verdict requires mid-exec RouterCensor")
        return self


class AgenticGuidanceSettings(BaseModel):
    """Select the trusted guidance bundle Router must verify before serving model calls.

    Only operator-owned process configuration may choose a packaged release.
    Unknown, unsigned, or tampered releases fail configuration loading; projects
    and invocation payloads cannot override this selection.
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    release_id: str = Field(default="2026.07.1", min_length=1, max_length=128)

    @model_validator(mode="after")
    def validate_trusted_release(self) -> "AgenticGuidanceSettings":
        from contextunity.router.modules.models.agentic_guidance import (
            resolve_agentic_guidance_release,
        )

        resolve_agentic_guidance_release(self.release_id)
        return self


class RouterConfig(ServiceConfig):
    """Main configuration class for contextunity.router."""

    model_config: ClassVar[ConfigDict] = ConfigDict(use_enum_values=True, extra="forbid")

    # Server settings
    port: int = 50050
    debug: bool = False
    debug_graph_messages: bool = False
    debug_tools_messages: bool = False
    runtime_evidence_v1: bool = True
    task_dag_lifecycle_v1: bool = False
    task_dag_chronos: TaskDagChronosSettings = Field(default_factory=TaskDagChronosSettings)
    verdict: VerdictSettings = Field(default_factory=VerdictSettings)
    federated_delivery: FederatedDeliverySettings = Field(default_factory=FederatedDeliverySettings)
    agentic_guidance: AgenticGuidanceSettings = Field(default_factory=AgenticGuidanceSettings)
    observability_export: ObservabilityExportSettings = Field(
        default_factory=ObservabilityExportSettings
    )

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


def resolve_runtime_endpoints(config: RouterConfig) -> RouterConfig:
    """Resolve mesh endpoints via Redis discovery (service process only).

    Config load/parse must stay pure (no Redis I/O) so unit tests and
    ``get_core_config()`` never pay discovery latency or pick up Compose
    bridge endpoints registered by a live stack.

    Call this once at process start (``serve()``), then install the result
    with ``set_core_config``.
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
        "CU_ROUTER_TASK_DAG_LIFECYCLE_V1": "task_dag_lifecycle_v1",
        "CU_ROUTER_TASK_DAG_CHRONOS_MAX_WALL_TIME_SECONDS": (
            "task_dag_chronos.max_wall_time_seconds"
        ),
        "CU_ROUTER_TASK_DAG_CHRONOS_MAX_NODE_ATTEMPTS": "task_dag_chronos.max_node_attempts",
        "CU_ROUTER_TASK_DAG_CHRONOS_MAX_GRAPH_CYCLES": "task_dag_chronos.max_graph_cycles",
        "CU_ROUTER_VERDICT_MID_EXEC_ENABLED": "verdict.mid_exec_enabled",
        "CU_ROUTER_VERDICT_FINAL_ENABLED": "verdict.final_enabled",
        "CU_ROUTER_VERDICT_MAX_PROVIDER_ATTEMPTS": "verdict.max_provider_attempts",
        "CU_ROUTER_VERDICT_MAX_NODE_ATTEMPTS": "verdict.max_node_attempts",
        "CU_ROUTER_VERDICT_MAX_GRAPH_CYCLES": "verdict.max_graph_cycles",
        "CU_ROUTER_VERDICT_MAX_SIDE_EFFECT_ATTEMPTS": "verdict.max_side_effect_attempts",
        "CU_ROUTER_VERDICT_MAX_INPUT_TOKENS": "verdict.max_input_tokens",
        "CU_ROUTER_VERDICT_MAX_OUTPUT_TOKENS": "verdict.max_output_tokens",
        "CU_ROUTER_VERDICT_MAX_COST_MICROS": "verdict.max_cost_micros",
        "CU_ROUTER_VERDICT_MAX_WALL_TIME_SECONDS": "verdict.max_wall_time_seconds",
        "CU_ROUTER_VERDICT_STAGNATION_WINDOW": "verdict.stagnation_window",
        "CU_ROUTER_VERDICT_LOW_Q_THRESHOLD": "verdict.low_q_threshold",
        "CU_ROUTER_FEDERATED_DELIVERY_MAX_PENDING": "federated_delivery.max_pending_per_project",
        "CU_ROUTER_FEDERATED_DELIVERY_MAX_MESSAGE_BYTES": "federated_delivery.max_message_bytes",
        "CU_ROUTER_FEDERATED_DELIVERY_ACK_TIMEOUT_SECONDS": "federated_delivery.ack_timeout_seconds",
        "CU_ROUTER_FEDERATED_DELIVERY_RESUME_WINDOW_SECONDS": "federated_delivery.resume_window_seconds",
        "CU_ROUTER_FEDERATED_DELIVERY_MAX_RESUME_ATTEMPTS": "federated_delivery.max_resume_attempts",
        "CU_ROUTER_AGENTIC_GUIDANCE_RELEASE_ID": "agentic_guidance.release_id",
        "CU_ROUTER_PII_ENCRYPTION_TTL_SEC": "privacy.pii_encryption_ttl_seconds",
        "CU_ROUTER_ALLOW_PLAINTEXT_PII": "privacy.allow_plaintext_pii",
        "CU_ROUTER_MEMORY_SYNAPSE_LOOKUP_ENABLED": "memory.synapse_lookup.enabled",
        "CU_ROUTER_MEMORY_SYNAPSE_POST_NODE_RECORDING_ENABLED": (
            "memory.synapse_post_node_recording_enabled"
        ),
        "CU_ROUTER_BRAIN_READS_BULKHEAD_ENABLED": "memory.brain_reads.bulkhead.enabled",
        "CU_ROUTER_BRAIN_READS_GLOBAL_LIMIT": "memory.brain_reads.bulkhead.global_limit",
        "CU_ROUTER_BRAIN_READS_PER_TENANT_LIMIT": "memory.brain_reads.bulkhead.per_tenant_limit",
        "CU_ROUTER_BRAIN_READS_DEADLINE_MS": "memory.brain_reads.bulkhead.deadline_ms",
        "CU_ROUTER_BRAIN_READS_MAX_QUEUE": "memory.brain_reads.bulkhead.max_queue",
        "CU_ROUTER_BRAIN_READS_PER_TENANT_QUEUE_LIMIT": (
            "memory.brain_reads.bulkhead.per_tenant_queue_limit"
        ),
        "CU_ROUTER_BRAIN_READS_COALESCING_ENABLED": "memory.brain_reads.coalescing.enabled",
        "CU_ROUTER_BRAIN_READS_MAX_INFLIGHT": "memory.brain_reads.coalescing.max_inflight",
        "CU_ROUTER_BRAIN_READS_PER_TENANT_MAX_INFLIGHT": (
            "memory.brain_reads.coalescing.per_tenant_max_inflight"
        ),
        "CU_ROUTER_BRAIN_READS_DEGRADATION_ENABLED": "memory.brain_reads.degradation.enabled",
        "CU_ROUTER_BRAIN_READS_PRESSURE_THRESHOLD": (
            "memory.brain_reads.degradation.pressure_threshold"
        ),
        "CU_ROUTER_BRAIN_READS_HIGH_PRESSURE_THRESHOLD": (
            "memory.brain_reads.degradation.high_pressure_threshold"
        ),
        "CU_ROUTER_BRAIN_READS_MAX_DEGRADE_STEPS": "memory.brain_reads.degradation.max_steps",
        "CU_ROUTER_DLQ0_PATH": "memory.dlq0_path",
        "CU_ROUTER_UDB_ENABLED": "memory.udb.enabled",
        "CU_ROUTER_UDB_COMPARABLE_RETRY_ENABLED": "memory.udb.comparable_retry_enabled",
        "CU_ROUTER_UDB_FAULT_SPOOL_ENABLED": "memory.udb.fault_spool_enabled",
        "CU_ROUTER_UDB_FAULT_SPOOL_ROOT": "memory.udb.fault_spool.root",
        "CU_ROUTER_UDB_FAULT_SPOOL_LEGACY_IMPORT_PATH": (
            "memory.udb.fault_spool_legacy_import_path"
        ),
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
        # Conductor / CheapestViable (Phase 3 M05) — catalog path is C0 conductor only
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
    }

    config = load_service_config(
        RouterConfig,
        "router",
        env_mappings=env_mappings,
        config_path=config_path,
    )
    # Pure parse only — no Redis/mesh I/O here. Process entrypoints that need
    # discovery call ``resolve_runtime_endpoints`` once (see router serve()).
    _ensure_conductor_catalog_at_load(config)
    return config


_registry = ServiceConfigRegistry(load_config)

get_core_config = _registry.get


def _reset_config_derived_runtime() -> None:
    from contextunity.router.cortex.brain_reads import reset_brain_read_control_plane
    from contextunity.router.cortex.fault_spool import reset_router_fault_spool
    from contextunity.router.cortex.memory.auto_extract_coordination import (
        reset_auto_extract_coordinator,
    )

    reset_auto_extract_coordinator()
    reset_brain_read_control_plane()
    reset_router_fault_spool()


def set_core_config(config: RouterConfig) -> None:
    """Install a config and invalidate config-derived runtime resources."""
    _registry.set(config)
    _reset_config_derived_runtime()


def reset_core_config() -> None:
    """Clear cached config and config-derived runtime resources."""
    _registry.reset()
    _reset_config_derived_runtime()
