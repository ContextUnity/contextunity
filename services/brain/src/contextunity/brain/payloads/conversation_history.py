"""Strict Conversation History request payloads owned by Brain."""

import hashlib
from datetime import datetime
from typing import Literal
from uuid import UUID

from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.types import JsonDict
from pydantic import Field, model_validator

_SHA256_PATTERN = r"sha256:[0-9a-f]{64}"


class AppendConversationRecordPayload(StrictPayloadModel):
    """Closed canonical record accepted by ``AppendConversationRecord``."""

    record_id: UUID
    tenant_id: str = Field(min_length=1, max_length=128)
    user_id: str = Field(min_length=1, max_length=256)
    session_id: str | None = Field(default=None, max_length=256)
    role: Literal["user", "assistant", "system", "tool"]
    kind: Literal["message", "turn_summary", "conversation_note"]
    content: str = Field(min_length=1, max_length=65536)
    content_hash: str = Field(pattern=_SHA256_PATTERN)
    source_hash: str = Field(pattern=_SHA256_PATTERN)
    graph_run_id: UUID | None = None
    metadata_version: Literal[1] = 1
    idempotency_key: str = Field(min_length=1, max_length=256)
    metadata: JsonDict = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_content_hash(self) -> "AppendConversationRecordPayload":
        actual = "sha256:" + hashlib.sha256(self.content.encode("utf-8")).hexdigest()
        if self.content_hash != actual:
            raise ValueError("content_hash does not match content")
        return self


class QueryConversationHistoryPayload(StrictPayloadModel):
    """One bounded query contract with a closed projection selector."""

    tenant_id: str = Field(min_length=1, max_length=128)
    projection: Literal["recent", "older_than", "session", "trace_related"]
    user_id: str | None = Field(default=None, max_length=256)
    session_id: str | None = Field(default=None, max_length=256)
    graph_run_id: UUID | None = None
    older_than_days: int | None = Field(default=None, ge=0, le=36500)
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0, le=1_000_000)

    @model_validator(mode="after")
    def _validate_projection_selector(self) -> "QueryConversationHistoryPayload":
        if self.projection == "recent":
            if (
                self.user_id is None
                or self.session_id is not None
                or self.graph_run_id is not None
                or self.older_than_days is not None
            ):
                raise ValueError("conversation query requires exactly one projection selector")
            return self
        if self.user_id is not None and self.projection != "session":
            raise ValueError("conversation query requires exactly one projection selector")
        selectors = {
            "older_than": self.older_than_days,
            "session": self.session_id,
            "trace_related": self.graph_run_id,
        }
        selected = selectors[self.projection]
        supplied = sum(value is not None for value in selectors.values())
        if selected is None or supplied != 1:
            raise ValueError("conversation query requires exactly one projection selector")
        return self


class GetConversationHistoryStatsPayload(StrictPayloadModel):
    """Tenant-scoped bounded Conversation History statistics request."""

    tenant_id: str = Field(min_length=1, max_length=128)


class ApplyConversationRetentionPayload(StrictPayloadModel):
    """Fail-closed owner retention request with explicit policy evidence."""

    tenant_id: str = Field(min_length=1, max_length=128)
    record_ids: list[UUID] = Field(min_length=1, max_length=500)
    cutoff: datetime
    policy_version: Literal["contextunity.conversation-retention/v1"]
    hold_evidence_hash: str = Field(pattern=_SHA256_PATTERN)


__all__ = [
    "AppendConversationRecordPayload",
    "ApplyConversationRetentionPayload",
    "GetConversationHistoryStatsPayload",
    "QueryConversationHistoryPayload",
]
