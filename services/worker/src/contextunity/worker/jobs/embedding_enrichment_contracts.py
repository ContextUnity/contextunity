"""Typed Worker contracts for embedding enrichment activities and workflow state."""

from __future__ import annotations

from typing import Literal, Protocol

from contextunity.core.types import ContextUnitPayload
from pydantic import BaseModel, ConfigDict, Field


class EmbeddingEnrichmentRequest(BaseModel):
    """Tenant-scoped request consumed by a Brain-calling activity."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str = Field(min_length=1, max_length=128)


class EmbeddingJobReference(BaseModel):
    """Reference-only lease payload returned by Brain."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(min_length=1, max_length=128)
    cell_id: str = Field(min_length=1, max_length=128)
    content_hash: str = Field(min_length=1, max_length=128)
    profile: str = Field(min_length=1, max_length=128)
    lease_id: str = Field(min_length=1, max_length=128)
    attempt: int = Field(ge=1, le=100)


class EmbeddingAttemptRequest(EmbeddingEnrichmentRequest):
    """One provider attempt for a previously leased job."""

    job_id: str = Field(min_length=1, max_length=128)
    lease_id: str = Field(min_length=1, max_length=128)


class EmbeddingAttemptResult(BaseModel):
    """Redacted result of one Brain-owned provider attempt."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["ready", "skipped", "retryable", "rejected"]
    error_code: str | None = None


class EmbeddingFailureRequest(EmbeddingAttemptRequest):
    """Terminal failure request with a typed, content-free error code."""

    error_code: str = Field(min_length=1, max_length=128)


class EmbeddingFailureResult(BaseModel):
    """Redacted terminal-write result returned to the workflow."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["completed", "failed", "rejected"] = "completed"
    reason: str | None = None
    dlq_written: bool = False


class EmbeddingEnrichmentWorkflowRequest(EmbeddingEnrichmentRequest):
    """Operator-resolved deterministic retry policy for one Temporal run."""

    max_attempts: int = Field(ge=1, le=10)
    initial_backoff_seconds: float = Field(gt=0, le=300)


class EmbeddingEnrichmentResult(BaseModel):
    """Redacted sweep result containing only counts and statuses."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["completed", "skipped", "rejected", "failed"]
    tenant_id: str
    claimed: int = 0
    ready: int = 0
    skipped: int = 0
    failed: int = 0
    dlq_events: int = 0
    reason: str | None = None


class EmbeddingClaimResult(BaseModel):
    """Activity response containing only a sweep summary and job references."""

    model_config = ConfigDict(extra="forbid")

    result: EmbeddingEnrichmentResult
    jobs: list[EmbeddingJobReference]


class EmbeddingBrainClient(Protocol):
    """Minimal Brain SDK seam used by Worker activities."""

    async def claim_cell_embedding_jobs(self, *, tenant_id: str, limit: int) -> list[ContextUnitPayload]: ...

    async def embed_claimed_cell(self, *, tenant_id: str, job_id: str, lease_id: str) -> ContextUnitPayload: ...

    async def fail_cell_embedding_job(
        self, *, tenant_id: str, job_id: str, lease_id: str, error_code: str
    ) -> ContextUnitPayload: ...


__all__ = [
    "EmbeddingAttemptRequest",
    "EmbeddingAttemptResult",
    "EmbeddingBrainClient",
    "EmbeddingClaimResult",
    "EmbeddingEnrichmentRequest",
    "EmbeddingEnrichmentResult",
    "EmbeddingEnrichmentWorkflowRequest",
    "EmbeddingFailureRequest",
    "EmbeddingFailureResult",
    "EmbeddingJobReference",
]
