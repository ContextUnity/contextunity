"""Bounded GetTraces and protected execution-trace artifact RPC payloads."""

from typing import Literal
from uuid import UUID

from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ModelIOContentPart,
    ModelIOProviderStatus,
)
from contextunity.core.sdk.types import StrictPayloadModel
from pydantic import Field, model_validator

# Align with AdminSearchTracesPayload (ge=1, le=1000).
GET_TRACES_DEFAULT_LIMIT = 20
GET_TRACES_MAX_LIMIT = 1000


class GetTracesPayload(StrictPayloadModel):
    """Payload for GetTraces RPC."""

    tenant_id: str
    agent_id: str | None = None
    session_id: str | None = None
    user_id: str = Field(min_length=1, max_length=256)
    limit: int = Field(
        default=GET_TRACES_DEFAULT_LIMIT,
        ge=1,
        le=GET_TRACES_MAX_LIMIT,
    )
    since: str | None = None  # ISO datetime


class ReserveExecutionTraceArtifactPayload(StrictPayloadModel):
    """Request reservation protected before provider egress."""

    identity: ExecutionTraceArtifactIdentity
    artifact_id: UUID
    lifecycle_profile_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-z][a-z0-9_-]*$",
    )
    capture_policy_version: Literal["contextunity.model-io-capture/v1"]
    request_parts: list[ModelIOContentPart] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def validate_request_order(self) -> "ReserveExecutionTraceArtifactPayload":
        if [part.sequence for part in self.request_parts] != list(range(len(self.request_parts))):
            raise ValueError("model I/O request part order must be contiguous")
        return self


class FinalizeExecutionTraceArtifactPayload(StrictPayloadModel):
    """Terminal visible response used to finalize one reservation by CAS."""

    identity: ExecutionTraceArtifactIdentity
    artifact_id: UUID
    expected_revision: int = Field(ge=1)
    provider_status: ModelIOProviderStatus
    response_parts: list[ModelIOContentPart] = Field(default_factory=list, max_length=64)

    @model_validator(mode="after")
    def validate_response(self) -> "FinalizeExecutionTraceArtifactPayload":
        if [part.sequence for part in self.response_parts] != list(range(len(self.response_parts))):
            raise ValueError("model I/O response part order must be contiguous")
        if self.provider_status == "succeeded" and not self.response_parts:
            raise ValueError("successful model I/O requires a visible response part")
        return self


class GetExecutionTraceArtifactPayload(StrictPayloadModel):
    """Exact tenant/project/user-scoped protected artifact read."""

    tenant_id: str = Field(min_length=1, max_length=128)
    project_id: str = Field(min_length=1, max_length=128)
    user_id: str = Field(min_length=1, max_length=128)
    artifact_id: UUID


class ArchiveExecutionTraceArtifactPayload(GetExecutionTraceArtifactPayload):
    """Move one finalized hot artifact to its C0-selected cold profile by CAS."""

    expected_revision: int = Field(ge=2)
    lifecycle_profile_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-z][a-z0-9_-]*$",
    )


class RestoreExecutionTraceArtifactPayload(GetExecutionTraceArtifactPayload):
    """Restore one archived artifact to hot ciphertext storage by CAS."""

    expected_revision: int = Field(ge=3)
    lifecycle_profile_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-z][a-z0-9_-]*$",
    )


class PurgeExecutionTraceArtifactPayload(GetExecutionTraceArtifactPayload):
    """CAS purge request; lifecycle legal hold remains C0-owned."""

    expected_revision: int = Field(ge=1)
    lifecycle_profile_id: str = Field(
        min_length=1,
        max_length=64,
        pattern=r"^[a-z][a-z0-9_-]*$",
    )


__all__ = [
    "GET_TRACES_DEFAULT_LIMIT",
    "GET_TRACES_MAX_LIMIT",
    "ArchiveExecutionTraceArtifactPayload",
    "FinalizeExecutionTraceArtifactPayload",
    "GetExecutionTraceArtifactPayload",
    "GetTracesPayload",
    "PurgeExecutionTraceArtifactPayload",
    "ReserveExecutionTraceArtifactPayload",
    "RestoreExecutionTraceArtifactPayload",
]
