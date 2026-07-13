"""Contracts for the Phase 3 Memory Synthesis workflow."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal, Protocol

from contextunity.core.sdk.responses import EpisodeRecord
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.worker.schemas import EpisodeDict
from pydantic import BaseModel, ConfigDict, Field

SynthesisStatus = Literal["skipped", "completed", "partial_failure", "failed", "rejected"]
TriggerMode = Literal["scheduled", "threshold", "admin"]
SynthesisEpisode = EpisodeDict | EpisodeRecord


class BrainSynthesisClient(Protocol):
    """Brain SDK methods used by the synthesis activity."""

    async def get_old_episodes(
        self, *, tenant_id: str, older_than_days: int = 30, limit: int = 100
    ) -> Sequence[SynthesisEpisode]: ...

    async def get_episode_stats(self, *, tenant_id: str = "default") -> ContextUnitPayload: ...

    async def get_embedding_capability(self, *, tenant_id: str) -> ContextUnitPayload: ...

    async def upsert_cell(
        self,
        *,
        cell_kind: str,
        content: str,
        tenant_id: str | None = None,
        cell_id: str | None = None,
        user_id: str | None = None,
        metadata: JsonDict | None = None,
        scope_path: str | None = None,
        content_hash: str | None = None,
        source_type: str = "manual",
        source_ref: str | None = None,
        confidence: float = 0.5,
        visibility: str = "tenant",
    ) -> ContextUnitPayload: ...

    async def enqueue_cell_embedding(
        self, *, tenant_id: str, cell_id: str, content_hash: str
    ) -> ContextUnitPayload: ...

    async def update_synapse_q(
        self,
        *,
        synapse_id: str,
        q_action: float | None = None,
        q_hypothesis: float | None = None,
        q_relevance: float | None = None,
        fault_class: str | None = None,
        status: str | None = None,
        metadata: JsonDict | None = None,
        review_id: str | None = None,
        event_id: str | None = None,
    ) -> ContextUnitPayload: ...

    async def retention_cleanup(
        self, *, tenant_id: str = "default", older_than_days: int = 30, episode_ids: list[str] | None = None
    ) -> int: ...

    async def prune_expired_blackboard(self, *, tenant_id: str) -> int: ...


class MemorySynthesisRequest(BaseModel):
    """Runtime request for one bounded Memory Synthesis batch."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: str = Field(min_length=1)
    trigger_mode: TriggerMode = "admin"
    older_than_days: int = Field(default=30, ge=1, le=3650)
    batch_size: int = Field(default=100, ge=1, le=1000)
    dry_run: bool = False
    prune_blackboard: bool = True


class MemorySynthesisCandidate(BaseModel):
    """Candidate BrainCell produced from old episodes before policy filtering."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    tenant_id: str
    user_id: str
    fact_key: str
    content: str
    confidence: float = Field(default=0.55, ge=0.0, le=1.0)
    source_episode_ids: list[str] = Field(default_factory=list)
    source_hashes: list[str] = Field(default_factory=list)
    source_synapse_ids: list[str] = Field(default_factory=list)
    graph_run_ids: list[str] = Field(default_factory=list)
    content_hash: str


class MemorySynthesisResult(BaseModel):
    """Result summary for one Memory Synthesis run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: SynthesisStatus
    tenant_id: str
    run_id: str
    reason: str | None = None
    episodes: int = 0
    candidates: int = 0
    accepted_cells: int = 0
    rejected_candidates: int = 0
    duplicate_candidates: int = 0
    embedding_enqueued: int = 0
    embedding_existing: int = 0
    embedding_failed: int = 0
    q_updates: int = 0
    deleted_episodes: int = 0
    pruned_blackboard: int = 0
    dlq_events: int = 0
    dry_run: bool = False


__all__ = [
    "BrainSynthesisClient",
    "MemorySynthesisCandidate",
    "MemorySynthesisRequest",
    "MemorySynthesisResult",
    "SynthesisEpisode",
    "SynthesisStatus",
    "TriggerMode",
]
