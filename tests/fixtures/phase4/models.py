"""Closed, contract-neutral types for the Phase 4 fixture corpus."""

from __future__ import annotations

import uuid
from typing import Annotated, Generic, Literal, Self, TypeAlias, TypeVar

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

SCHEMA = "contextunity.phase4.scenarios/v1"
MANIFEST_SCHEMA = "contextunity.phase4.fixture-manifest/v1"
SEED = 44

Direction = Literal[
    "brain_read_pressure",
    "conversation_synthesis",
    "dag_coordination",
    "execution_identity",
    "fault_recovery",
    "fault_spool",
    "memory_source_reference",
    "model_invocation",
    "terminal_outcome",
    "tool_effect",
    "udb_exposure",
]
Variant = Literal[
    "cancel",
    "conflict",
    "dependency_failure",
    "duplicate",
    "failure",
    "gate_off",
    "success",
    "tenant_security",
]
TenantId = Literal["acme_backend", "commerce-pim", "contextmed", "_doc", "_test", "_system"]

DIRECTIONS: tuple[Direction, ...] = (
    "brain_read_pressure",
    "conversation_synthesis",
    "dag_coordination",
    "execution_identity",
    "fault_recovery",
    "fault_spool",
    "memory_source_reference",
    "model_invocation",
    "terminal_outcome",
    "tool_effect",
    "udb_exposure",
)
VARIANTS: tuple[Variant, ...] = (
    "cancel",
    "conflict",
    "dependency_failure",
    "duplicate",
    "failure",
    "gate_off",
    "success",
    "tenant_security",
)

UuidText = Annotated[
    str,
    Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"),
]
Sha256Ref = Annotated[str, Field(pattern=r"^sha256:[0-9a-f]{64}$")]
SafeToken = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:/-]+$")]
PositiveAttempt = Annotated[int, Field(ge=1, le=2)]


class ClosedModel(BaseModel):
    """Strict immutable fixture model with no compatibility extras."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class ExpectedOutcome(ClosedModel):
    disposition: Literal["accepted", "not_started", "rejected", "deduplicated", "degraded"]
    terminal_status: Literal["succeeded", "disabled", "failed", "cancelled", "conflict", "security_rejected"]
    owner_golden_output: None
    privacy_safe: Literal[True]


class CommonInput(ClosedModel):
    correlation_id: UuidText
    execution_id: UuidText
    graph_run_id: UuidText
    operation_id: UuidText
    config_enabled: bool
    dependency_available: bool
    attempt: PositiveAttempt
    attempted_tenant_id: Literal["untrusted-external"] | None = None


class ExecutionIdentityInput(CommonInput):
    project_id: Literal["fixture-project"]
    principal_ref: Sha256Ref
    operation: Literal["graph.execute"]
    trigger: Literal["operator_request"]
    identity_reused_for_run: bool


class ExpectedUsage(ClosedModel):
    input_tokens: Annotated[int, Field(ge=0)]
    output_tokens: Annotated[int, Field(ge=0)]
    cost_microunits: Annotated[int, Field(ge=0)]
    latency_ms: Annotated[int, Field(ge=0)]


class ModelInvocationInput(CommonInput):
    invocation_shape: Literal[
        "base_generate", "base_stream", "tool_bound_ainvoke", "provider_fallback", "background_platform"
    ]
    provider: Literal["fixture-provider"]
    model: Literal["fixture-model-v1"]
    operation: Literal["bounded_classification"]
    trigger: Literal["graph_node"]
    content_ref: Sha256Ref
    expected_usage: ExpectedUsage


class ToolEffectInput(CommonInput):
    tool_id: Literal["fixture.inventory.lookup"]
    effect_state: Literal["not_started", "committed", "unknown"]
    replay_class: Literal["read_only", "replay_safe"]
    idempotency_key: UuidText
    compensation_state: Literal["compensated", "not_requested"]
    commit_state_source: Literal["typed_receipt"]


class DagSlot(ClosedModel):
    slot: Literal["research", "policy", "action"]
    contribution_ref: UuidText
    payload_hash: Sha256Ref
    attempt: PositiveAttempt
    expires_after_ms: Literal[0, 30000]


class DagCoordinationInput(CommonInput):
    fan_out_slots: Annotated[list[DagSlot], Field(min_length=3, max_length=3)]
    reduction_order: Annotated[list[Literal["research", "policy", "action"]], Field(min_length=3, max_length=3)]
    conflicting_slot: Literal["policy"] | None
    expected_mid_verdict: Literal["continue", "hold"]
    expected_final_verdict: Literal["accept", "reject"]


class FaultRecoveryInput(CommonInput):
    fault_kind: Literal[
        "pass_by_ref_expired", "policy_denied", "provider_unavailable", "queue_saturated", "synthesis_degraded"
    ]
    error_code: Annotated[str, Field(pattern=r"^fixture\.[a-z_]+$")]
    evidence_ref: Sha256Ref
    recovery: Literal["retry_same_identity", "bounded_fallback"]
    redaction_policy_version: Literal["fixture-redaction/v1"]


class UdbExposureInput(CommonInput):
    fingerprint_version: Literal["fixture-fingerprint/v1"]
    evidence_policy: Literal["ErrorEvidencePolicy/v1"]
    comparison_keys: Annotated[
        list[Literal["error_code", "operation", "provider_class"]], Field(min_length=3, max_length=3)
    ]
    producer_idempotency_key: UuidText
    case_revision: Literal[1, 2]
    known_F: Annotated[float, Field(ge=0.0, le=1.0)]
    known_S: Annotated[float, Field(ge=0.0, le=1.0)]
    routine_success_excluded: bool
    candidate_relation: Literal["unrelated_success", "stale_cas", "comparable"]


class BrainReadPressureInput(CommonInput):
    authority_key: Literal["tenant-memory-reader/v1"]
    visibility_key: Literal["tenant"]
    query_hash: Sha256Ref
    consistency_version: Literal["fixture-read/v1"]
    duplicate_of: UuidText | None
    near_miss_dimension: Literal["authority"] | None
    bulkhead_pressure: Literal[2, 100]
    deadline_ms: Literal[0, 250]
    cancel_requested: bool


class ConversationSynthesisInput(CommonInput):
    conversation_ref: UuidText
    source_hash: Sha256Ref
    synthesis_idempotency_key: UuidText
    memory_output_ref: Sha256Ref
    history_available: bool
    phase_local_test_evidence: Literal[True]


class OutcomeObservation(ClosedModel):
    source_authority: Literal["fixture-owner/v1"]
    observation_id: UuidText
    delayed: bool


class TerminalOutcomeInput(CommonInput):
    finalization_key: UuidText
    terminal_request_digest: Sha256Ref
    duplicate_digest_matches: bool
    request_replan: bool
    outcome_observation: OutcomeObservation


class FaultSpoolInput(CommonInput):
    spool_case: Literal[
        "valid_replay",
        "writer_disabled",
        "malformed_poison",
        "abandoned_claim",
        "duplicate_replay",
        "writer_conflict",
        "crash_restart_recovery",
        "tenant_hash_mismatch",
    ]
    record_hash: Sha256Ref
    writer_id: UuidText
    storage_mode: Literal["sqlite_wal"]
    legacy_jsonl_import: bool


class MemorySourceReferenceInput(CommonInput):
    source_kind: Literal["brain_synapse", "brain_cell"]
    source_contract_version: Literal["phase3"]
    source_ref: UuidText
    source_hash: Sha256Ref
    expected_verdict: Literal["accept", "reject"]
    known_q_value_milli: Literal[780, 310]
    documentation_authority: bool


DirectionT = TypeVar("DirectionT", bound=Direction)
InputT = TypeVar("InputT", bound=CommonInput)


class ScenarioBase(ClosedModel, Generic[DirectionT, InputT]):
    direction: DirectionT
    expected: ExpectedOutcome
    input: InputT
    key: SafeToken
    scenario_id: UuidText
    tenant_id: TenantId
    variant: Variant
    production_learning_export: Literal[False] | None = None
    internal_platform_test: Literal[True] | None = None

    @model_validator(mode="after")
    def validate_invariants(self) -> Self:
        direction = self.direction
        if self.key != f"{direction}.{self.variant}":
            raise ValueError("scenario key must be derived from direction and variant")
        expected_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"{SCHEMA}:{SEED}:{self.key}"))
        if self.scenario_id != expected_id:
            raise ValueError("scenario_id must be the canonical UUIDv5 identity")
        if self.tenant_id == "_system":
            if self.internal_platform_test is not True or direction != "execution_identity":
                raise ValueError("_system is restricted to execution-identity platform tests")
        elif self.internal_platform_test is not None:
            raise ValueError("internal_platform_test is restricted to _system")
        if (self.tenant_id == "_test") != (self.production_learning_export is False):
            raise ValueError("only _test must explicitly disable production learning/export")

        variant = self.variant
        if self.input.config_enabled != (variant != "gate_off"):
            raise ValueError("config_enabled disagrees with variant")
        if self.input.dependency_available != (variant != "dependency_failure"):
            raise ValueError("dependency_available disagrees with variant")
        if self.input.attempt != (2 if variant in {"duplicate", "conflict"} else 1):
            raise ValueError("attempt disagrees with variant")
        if (self.input.attempted_tenant_id is not None) != (variant == "tenant_security"):
            raise ValueError("attempted_tenant_id disagrees with variant")
        outcomes = {
            "success": ("accepted", "succeeded"),
            "gate_off": ("not_started", "disabled"),
            "failure": ("rejected", "failed"),
            "cancel": ("accepted", "cancelled"),
            "duplicate": ("deduplicated", "succeeded"),
            "conflict": ("rejected", "conflict"),
            "dependency_failure": ("degraded", "failed"),
            "tenant_security": ("rejected", "security_rejected"),
        }
        if (self.expected.disposition, self.expected.terminal_status) != outcomes[variant]:
            raise ValueError("expected outcome disagrees with variant")
        return self


class BrainReadPressureScenario(ScenarioBase[Literal["brain_read_pressure"], BrainReadPressureInput]):
    """Scenario with bounded tenant-memory read pressure."""


class ConversationSynthesisScenario(ScenarioBase[Literal["conversation_synthesis"], ConversationSynthesisInput]):
    """Scenario with typed conversation synthesis input."""


class DagCoordinationScenario(ScenarioBase[Literal["dag_coordination"], DagCoordinationInput]):
    """Scenario with deterministic DAG coordination input."""


class ExecutionIdentityScenario(ScenarioBase[Literal["execution_identity"], ExecutionIdentityInput]):
    """Scenario with execution-identity input."""


class FaultRecoveryScenario(ScenarioBase[Literal["fault_recovery"], FaultRecoveryInput]):
    """Scenario with bounded fault-recovery input."""


class FaultSpoolScenario(ScenarioBase[Literal["fault_spool"], FaultSpoolInput]):
    """Scenario with durable fault-spool input."""


class MemorySourceReferenceScenario(ScenarioBase[Literal["memory_source_reference"], MemorySourceReferenceInput]):
    """Scenario with an attributed memory-source reference."""


class ModelInvocationScenario(ScenarioBase[Literal["model_invocation"], ModelInvocationInput]):
    """Scenario with bounded model-invocation input."""


class TerminalOutcomeScenario(ScenarioBase[Literal["terminal_outcome"], TerminalOutcomeInput]):
    """Scenario with observed terminal-outcome input."""


class ToolEffectScenario(ScenarioBase[Literal["tool_effect"], ToolEffectInput]):
    """Scenario with replay-safe tool-effect input."""


class UdbExposureScenario(ScenarioBase[Literal["udb_exposure"], UdbExposureInput]):
    """Scenario with typed UDB exposure input."""


_Phase4ScenarioUnion: TypeAlias = (
    BrainReadPressureScenario
    | ConversationSynthesisScenario
    | DagCoordinationScenario
    | ExecutionIdentityScenario
    | FaultRecoveryScenario
    | FaultSpoolScenario
    | MemorySourceReferenceScenario
    | ModelInvocationScenario
    | TerminalOutcomeScenario
    | ToolEffectScenario
    | UdbExposureScenario
)
Phase4Scenario: TypeAlias = Annotated[
    _Phase4ScenarioUnion,
    Field(discriminator="direction"),
]
SCENARIO_ADAPTER: TypeAdapter[Phase4Scenario] = TypeAdapter(Phase4Scenario)


class FixtureCorpus(ClosedModel):
    schema_version: Literal["contextunity.phase4.scenarios/v1"] = Field(alias="schema")
    seed: Literal[44]
    scenarios: list[Phase4Scenario]


CORPUS_ADAPTER: TypeAdapter[FixtureCorpus] = TypeAdapter(FixtureCorpus)
