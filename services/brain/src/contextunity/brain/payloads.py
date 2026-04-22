"""Pydantic payload models for Brain gRPC operations.

These models provide server-side validation for ContextUnit payloads.
Each RPC method extracts and validates its payload using these models.

Example usage in service:
    from .payloads import SearchPayload

    async def Search(self, request, context):
        unit = ContextUnit.from_protobuf(request)
        params = SearchPayload(**unit.payload)
        # params.tenant_id, params.query_text, etc.
"""

from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class StrictPayloadModel(BaseModel):
    """Base model for Brain payload contracts."""

    model_config = ConfigDict(extra="forbid")


# =====================================================
# Core Knowledge Operations
# =====================================================


class SearchPayload(StrictPayloadModel):
    """Payload for Search RPC."""

    tenant_id: str
    user_id: Optional[str] = None
    query_text: str
    limit: int = 10
    min_score: float = 0.0
    source_types: list[str] = Field(default_factory=list)


class GraphSearchPayload(StrictPayloadModel):
    """Payload for GraphSearch RPC.

    Structural graph traversal starting from known entity IDs,
    walking edges up to max_hops.
    """

    tenant_id: str
    user_id: Optional[str] = None
    entrypoint_ids: list[str]
    max_hops: int = Field(default=2, ge=1, le=10)
    allowed_relations: list[str] = Field(default_factory=list)
    max_results: int = Field(default=200, ge=1, le=1000)


class CreateKGRelationPayload(StrictPayloadModel):
    """Payload for CreateKGRelation RPC."""

    tenant_id: str
    user_id: Optional[str] = None
    source_type: str
    source_id: str
    relation: str
    target_type: str
    target_id: str


class UpsertPayload(StrictPayloadModel):
    """Payload for Upsert RPC."""

    tenant_id: str
    user_id: Optional[str] = None
    content: str
    source_type: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class QueryMemoryPayload(StrictPayloadModel):
    """Payload for QueryMemory RPC."""

    tenant_id: str
    user_id: Optional[str] = None
    content: str
    filters: dict[str, Any] = Field(default_factory=dict)


# Episodic & Entity Memory
# =====================================================


class AddEpisodePayload(StrictPayloadModel):
    """Payload for AddEpisode RPC."""

    tenant_id: str
    user_id: Optional[str] = None
    session_id: Optional[str] = None
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class UpsertFactPayload(StrictPayloadModel):
    """Payload for UpsertFact RPC."""

    user_id: str
    tenant_id: str
    key: str
    value: Any
    confidence: float = 1.0
    source_id: Optional[str] = None


class GetRecentEpisodesPayload(StrictPayloadModel):
    """Payload for GetRecentEpisodes RPC."""

    tenant_id: str
    user_id: str
    limit: int = 5


class GetUserFactsPayload(StrictPayloadModel):
    """Payload for GetUserFacts RPC."""

    tenant_id: str
    user_id: str


class RetentionCleanupPayload(StrictPayloadModel):
    """Payload for RetentionCleanup RPC."""

    tenant_id: str
    older_than_days: int = 30
    episode_ids: list[str] | None = None


class GetEpisodeStatsPayload(StrictPayloadModel):
    """Payload for GetEpisodeStats RPC."""

    tenant_id: str


# =====================================================
# Agent Traces
# =====================================================


class LogTracePayload(StrictPayloadModel):
    """Payload for LogTrace RPC."""

    tenant_id: str
    agent_id: str
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    graph_name: Optional[str] = None
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    token_usage: dict[str, Any] = Field(default_factory=dict)
    timing_ms: Optional[int] = None
    security_flags: dict[str, Any] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    provenance: list[str] = Field(default_factory=list)


class GetTracesPayload(StrictPayloadModel):
    """Payload for GetTraces RPC."""

    tenant_id: str
    agent_id: Optional[str] = None
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    limit: int = 20
    since: Optional[str] = None  # ISO datetime


# =====================================================
# Taxonomy Operations
# =====================================================


class UpsertTaxonomyPayload(StrictPayloadModel):
    """Payload for UpsertTaxonomy RPC."""

    tenant_id: str
    domain: str = "general"
    name: str
    path: Optional[str] = None
    keywords: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class GetTaxonomyPayload(StrictPayloadModel):
    """Payload for GetTaxonomy RPC."""

    tenant_id: str
    domain: Optional[str] = None


# =====================================================
# Blackboard Operations (Flat Memory)
# =====================================================


class WriteBlackboardPayload(StrictPayloadModel):
    """Payload for WriteBlackboard RPC."""

    tenant_id: str
    scope_path: str  # LTREE path: 'tenant.project.session.step'
    content: dict[str, Any]
    metadata: dict[str, Any] = Field(default_factory=dict)
    ttl_seconds: Optional[int] = None
    created_by: Optional[str] = None


class ReadBlackboardPayload(StrictPayloadModel):
    """Payload for ReadBlackboard RPC."""

    ids: list[str]  # UUID strings


# =====================================================
# Commerce/Dealer Operations
# =====================================================


class GetProductsPayload(StrictPayloadModel):
    """Payload for GetProducts RPC."""

    tenant_id: str
    product_ids: list[int]


class UpsertDealerProductPayload(StrictPayloadModel):
    """Payload for UpsertDealerProduct RPC."""

    tenant_id: str
    dealer_code: str
    dealer_name: str
    sku: str
    name: str = ""
    category: str = ""
    brand_name: str = ""
    quantity: int = 0
    price_retail: float = 0.0
    currency: str = "UAH"
    params: dict[str, Any] = Field(default_factory=dict)
    status: str = "raw"  # raw, enriched, pending_human
    trace_id: Optional[str] = None


class UpdateEnrichmentPayload(StrictPayloadModel):
    """Payload for UpdateEnrichment RPC."""

    tenant_id: str
    product_id: int
    enrichment: dict[str, Any]
    trace_id: Optional[str] = None
    status: str = "enriched"


# =====================================================
# Gardener / Human-in-the-Loop
# =====================================================


class GetPendingPayload(StrictPayloadModel):
    """Payload for GetPendingVerifications RPC."""

    tenant_id: str
    limit: int = 50


class SubmitVerificationPayload(StrictPayloadModel):
    """Payload for SubmitVerification RPC."""

    id: str
    enrichment_json: str


# =====================================================
# Experience Memory (Flat Memory Phase B)
# =====================================================


class RecordExperiencePayload(StrictPayloadModel):
    """Payload for RecordExperience RPC."""

    tenant_id: str
    agent_id: str
    action_type: str
    action_data: dict[str, Any]
    graph_name: Optional[str] = None
    graph_run_id: Optional[str] = None
    context_summary: Optional[str] = None
    client_id: Optional[str] = None
    node_role: str = "worker"
    scope_path: Optional[str] = None
    q_action: float = 0.5
    q_hypothesis: float = 0.5
    q_relevance: float = 0.5


class QueryExperiencesPayload(StrictPayloadModel):
    """Payload for QueryExperiences RPC."""

    tenant_id: str
    action_type: Optional[str] = None
    context_embedding: Optional[list[float]] = None
    min_q: float = Field(default=0.6, ge=0.0, le=1.0)
    limit: int = Field(default=5, ge=1, le=50)
    exploration_rate: float = Field(default=0.1, ge=0.0, le=1.0)
    agent_id: Optional[str] = None
    scope_path: Optional[str] = None


class UpdateExperienceQPayload(StrictPayloadModel):
    """Payload for UpdateExperienceQ RPC."""

    experience_id: str
    q_action: Optional[float] = None
    q_hypothesis: Optional[float] = None
    q_relevance: Optional[float] = None
    fault_class: Optional[str] = None
    status: Optional[str] = None
