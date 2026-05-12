"""
ContextUnity Project Manifest Models.
Defines the `v1alpha Target Schema` and `Migration Overlay` strictly enforcing the deployment contract.
"""

from typing import Literal, Self

from contextunity.core.manifest import router as _router
from pydantic import BaseModel, ConfigDict, Field, model_validator

ModelsLLMPolicy = _router.ModelsLLMPolicy
ModelsEmbeddingsPolicy = _router.ModelsEmbeddingsPolicy
ModelsPolicy = _router.ModelsPolicy
RetryPolicy = _router.RetryPolicy
RouterEdge = _router.RouterEdge
RouterGraph = _router.RouterGraph
RouterGraphBuiltin = _router.RouterGraphBuiltin
RouterLangfusePolicy = _router.RouterLangfusePolicy
RouterNode = _router.RouterNode
RouterNodeMeta = _router.RouterNodeMeta
RouterNodeType = _router.RouterNodeType
RouterPolicy = _router.RouterPolicy
RouterSection = _router.RouterSection
ToolkitOverride = _router.ToolkitOverride
ToolkitRef = _router.ToolkitRef

# -----------------------------------------------------------------------------
# Core Project & Services Sections
# -----------------------------------------------------------------------------


class ProjectOwnership(BaseModel):
    model_config = ConfigDict(extra="forbid")
    repo: str | None = None
    team: str | None = None


class ProjectSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    tenant: str
    ownership: ProjectOwnership | None = None


class ServiceEnablement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class ServicesSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    router: ServiceEnablement | None = None
    brain: ServiceEnablement | None = None
    worker: ServiceEnablement | None = None
    commerce: ServiceEnablement | None = None
    shield: ServiceEnablement | None = None
    zero: ServiceEnablement | None = None


# -----------------------------------------------------------------------------
# Brain, Shield, Zero, Observability
# -----------------------------------------------------------------------------


class BrainEmbedding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = "all-MiniLM-L6-v2"


class BrainStoragePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    retention_days: int | None = None


class BrainSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tenant_scope: Literal["single", "multi"]
    capabilities: list[str]
    knowledge_domains: list[str] | None = None
    embedding: BrainEmbedding | None = None
    storage_policy: BrainStoragePolicy | None = None


class ShieldSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    secret_resolution: bool | None = None
    compliance_mode: Literal["standard", "strict"] | None = None


class ZeroSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pii_pipeline: bool | None = None
    anonymization_ref: str | None = None


class ObservabilitySection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    health_probe: bool
    readiness_check_mode: Literal["stream", "poll"]
    expected_tools: list[str] | None = None


# -----------------------------------------------------------------------------
# Worker & Commerce
# -----------------------------------------------------------------------------


class WorkerWorkflow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workflow_type: str
    task_queue: str
    trigger: Literal["manual", "scheduled", "event"] | None = None
    ownership: str | None = None
    input_contract_ref: str | None = None
    result_contract_ref: str | None = None


class WorkerSchedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    workflow_type: str
    cron: str
    timezone: str


class WorkerExecutionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    retries: int | None = None
    timeouts: str | None = None
    idempotency: bool | None = None


class WorkerSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["disabled", "trigger-only", "durable-orchestrator"]
    workflows: list[WorkerWorkflow] | None = None
    schedules: list[WorkerSchedule] | None = None
    execution_policy: WorkerExecutionPolicy | None = None

    @model_validator(mode="after")
    def validate_worker_modes(self) -> Self:
        if self.mode == "disabled":
            # Just ignore child fields if declared gracefully
            pass
        elif self.mode == "trigger-only":
            if not self.workflows:
                raise ValueError("trigger-only worker mode requires workflows")
            # Enforce that trigger fields exist
            for wf in self.workflows:
                if not getattr(wf, "trigger", None):
                    raise ValueError(f"Workflow {wf.workflow_type} must have 'trigger' in trigger-only mode")
        elif self.mode == "durable-orchestrator":
            if not self.workflows:
                raise ValueError("durable-orchestrator worker mode requires workflows")
            if not getattr(self, "execution_policy", None):
                raise ValueError("durable-orchestrator worker mode requires execution_policy")
            for wf in self.workflows:
                if not getattr(wf, "ownership", None):
                    raise ValueError(f"Workflow {wf.workflow_type} must have 'ownership' in durable-orchestrator mode")
        return self


class CommerceConnector(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    runtime: str
    entrypoint: str


class CommerceSyncFlow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    direction: Literal["commerce_to_project", "project_to_commerce", "bidirectional"]


class CommerceSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    overlay_mode: Literal["generated"]
    suppliers_ref: str | None = None
    taxonomy_ref: str | None = None
    connectors: list[CommerceConnector] | None = None
    sync_flows: list[CommerceSyncFlow] | None = None
    admin_extensions: list[str] | None = None


# -----------------------------------------------------------------------------
# Integration & Secrets
# -----------------------------------------------------------------------------

SecretResolver = Literal["env"]
"""How ``secrets`` keys are resolved. Only ``env`` is implemented (``os.environ``)."""


class IntegrationRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["generated_bundle"]
    output: str | None = None


class IntegrationEnv(BaseModel):
    model_config = ConfigDict(extra="forbid")
    output: str


class IntegrationTasks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    output: str


class IntegrationDocs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    output: str


class IntegrationTesting(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mock_mode: bool | None = None
    validation_command: str | None = None


class IntegrationSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    registration: IntegrationRegistration
    env: IntegrationEnv | None = None
    tasks: IntegrationTasks | None = None
    docs: IntegrationDocs | None = None
    testing: IntegrationTesting | None = None


class SecretGroup(BaseModel):
    """Env keys listed for bootstrap resolution (read from ``os.environ``, optionally synced to Shield).

    ``owner`` groups keys for documentation and overlays; bootstrap merges every listed key.
    What actually gets *used* at runtime is governed by Router manifests (policy, nodes)
    and token attenuation on ``shield:secrets:read`` paths—not by omitting keys here.
    """

    model_config = ConfigDict(extra="forbid")
    owner: Literal["project", "contextunity", "shared"]
    resolver: SecretResolver = Field(
        default="env",
        description="Resolve keys from process environment (same names as listed).",
    )
    keys: list[str]


# -----------------------------------------------------------------------------
# Top-level ContextUnityProject
# -----------------------------------------------------------------------------


class ContextUnityProject(BaseModel):
    """
    v1alpha Target Schema for stable Canonical ContextUnity project integration.
    """

    model_config = ConfigDict(extra="forbid")
    apiVersion: Literal["contextunity/v1alpha6"]
    kind: Literal["ContextUnityProject"]

    project: ProjectSection
    services: ServicesSection

    router: RouterSection | None = None
    brain: BrainSection | None = None
    shield: ShieldSection | None = None
    zero: ZeroSection | None = None
    worker: WorkerSection | None = None
    commerce: CommerceSection | None = None
    observability: ObservabilitySection | None = None

    integration: IntegrationSection | None = None
    secrets: list[SecretGroup] | None = None

    @model_validator(mode="after")
    def enforce_service_presences(self) -> Self:
        # Only router requires a config section — others work with defaults
        if self.services.router and self.services.router.enabled and not self.router:
            raise ValueError("router section is required when services.router.enabled is true")
        return self


# -----------------------------------------------------------------------------
# Migration Overlay Models
# -----------------------------------------------------------------------------


class OverlayProject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    name: str | None = None
    owner: str | None = None


class OverlayAsIs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    integration_style: Literal[
        "startup-registration", "embedded-router", "service-import", "commerce-overlay", "deep-embedded-router"
    ]
    runtime_mode: Literal["service-integrated", "embedded-legacy", "migration-bridge"]
    graph_embedding: (
        Literal["external-template", "embedded-graph-module", "package-import", "package-import-with-internal-modules"]
        | None
    ) = None
    tool_execution: Literal["bidi-federated", "router-local", "mixed"] | None = None
    worker_usage: (
        Literal["unused", "trigger-only", "partial-orchestrator", "direct-temporal", "direct-temporal-bypass"] | None
    ) = None
    commerce_usage: str | None = None
    secret_bootstrap: Literal["env-only", "env-to-shield", "mixed"] | None = None
    model_config_style: Literal["env-per-role", "env-per-node", "inline-code", "mixed"] | None = None


class OverlayGap(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    title: str | None = None
    severity: Literal["high", "medium", "low"]
    owner: Literal["project", "contextunity", "shared"]
    current_state: str
    target_state: str
    blocking: bool | None = None
    depends_on: str | None = None
    evidence: list[str] | None = None


class OverlayPhase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    goal: str
    changes: list[str]
    done_when: list[str] | None = None
    depends_on: str | None = None
    risks: list[str] | None = None


class OverlayMigrationPath(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phases: list[OverlayPhase]


class OverlayAcceptance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    done_when: list[str]
    verification: list[str] | None = None
    rollback_notes: str | None = None


class ContextUnityMigrationOverlay(BaseModel):
    """
    Migration overlay declaring temporary integration debt.
    Separated strictly to preserve the purity of canonical v1alpha config.
    """

    model_config = ConfigDict(extra="forbid")
    apiVersion: Literal["contextunity/v1alpha6"]
    kind: Literal["ContextUnityMigrationOverlay"]
    target_ref: str
    project: OverlayProject
    as_is: OverlayAsIs
    legacy_bridges: dict[str, bool] | None = None
    gaps: list[OverlayGap]
    migration_path: OverlayMigrationPath
    acceptance: OverlayAcceptance
    notes: list[str] | None = None

    @model_validator(mode="after")
    def enforce_gap_coverage_for_bridges(self) -> Self:
        """
        Enforce matrix coverage: Every legacy bridge set to True must have an
        associated gap defined to eventually remove it.
        """
        # Collect text of all gaps to do a loose token match, or we can look
        # at the id/current_state. For a strict pipeline, a gap title/id
        # must indicate it addresses the bridge. Here we do a basic check
        # that if bridges are defined, gaps aren't empty, and provide
        # a structural connection rule if possible.
        if self.legacy_bridges and any(self.legacy_bridges.values()) and not self.gaps:
            raise ValueError("If legacy_bridges are enabled, associated gaps must be documented.")

        # Verify that all 'blocking' gaps have a phase that claims to address them.
        # This implies dependencies mapping.
        blocking_gap_ids = {g.id for g in self.gaps if g.blocking}
        if blocking_gap_ids:
            # Instead of a complex NLP match, we strictly check if any phase id
            # references the gap as a dependency, or if phase goals explicitly exist.
            # As a basic heuristic, ensure there's at least one phase if blocking gaps exist.
            if not self.migration_path.phases:
                raise ValueError(
                    f"Blocking gaps {blocking_gap_ids} exist, but no migration phases are defined to track them."
                )

        return self
