"""Domain contracts and stable hashes for conversation auto-extraction."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Literal, NotRequired, Protocol, TypedDict
from uuid import UUID

from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    canonical_braincell_content_hash,
)
from contextunity.core.sdk.conversation import ConversationRecordRef
from contextunity.core.search_cells import CellKind

AutoExtractTrigger = Literal["graph_completion", "user_message"]


class AutoExtractResult(TypedDict):
    """Closed result shape consumed by the background scheduler."""

    accepted: int
    model_id: NotRequired[str]
    skipped: NotRequired[bool]
    failed: NotRequired[bool]
    reason: NotRequired[str]


EXTRACT_PROMPT = """Analyze this conversation between an AI assistant and a user.
Extract only NEW, durable facts or preferences about the USER or the user's environment
that will remain useful in future conversations.

Never extract:
- greetings, acknowledgements, or trivial chit-chat;
- questions, instructions, or one-time requests as facts;
- assistant claims that the user did not independently state;
- content the user says not to remember, store, retain, or use later.

When nothing qualifies, return an empty facts list. Do not describe excluded content.

Conversation:
{conversation}

Return JSON only:
{{"facts": [{{"cell_kind": "fact", "content": "...", "confidence": 0.0-1.0}}]}}"""


@dataclass(frozen=True)
class ConversationMessage:
    """One normalized conversation message."""

    role: str
    content: str


@dataclass(frozen=True)
class ExtractedCellCandidate:
    """Candidate cell before policy filtering and persistence."""

    cell_kind: CellKind
    content: str
    confidence: float
    content_hash: str
    source_conversation_record_refs: list[ConversationRecordRef] = field(default_factory=list)
    source_synapse_ids: list[str] = field(default_factory=list)
    source_tenant_id: str | None = None


@dataclass(frozen=True)
class AutoExtractJob:
    """Reference-scoped work item for one extraction run."""

    tenant_id: str
    user_id: str
    session_id: str
    graph_run_id: UUID | None
    conversation_record_ref: ConversationRecordRef
    messages: list[ConversationMessage]
    conversation_hash: str
    source_synapse_ids: list[str] = field(default_factory=list)

    @property
    def conversation_record_id(self) -> str:
        """Return the durable owner identity for wire/storage seams."""
        return str(self.conversation_record_ref.record_id)

    @property
    def graph_run_id_wire(self) -> str | None:
        """Return JSON/gRPC-safe graph correlation."""
        return str(self.graph_run_id) if self.graph_run_id else None


class CandidateExtractor(Protocol):
    """Injectable candidate extractor used by focused tests."""

    async def __call__(
        self, messages: list[ConversationMessage], *, model_id: str
    ) -> list[ExtractedCellCandidate]: ...


def compute_conversation_hash(messages: list[ConversationMessage]) -> str:
    """Build the stable conversation hash used for deduplication."""
    body = json.dumps(
        [{"role": message.role, "content": message.content} for message in messages[-20:]],
        sort_keys=True,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(body).hexdigest()


def compute_content_hash(*, tenant_id: str, user_id: str, cell_kind: str, content: str) -> str:
    """Build the auto-extract-owned idempotency hash for one candidate."""
    return canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(source_type="auto_extract"),
        tenant_id=tenant_id,
        user_id=user_id,
        cell_kind=cell_kind,
        content=content,
    )


__all__ = [
    "AutoExtractJob",
    "AutoExtractResult",
    "AutoExtractTrigger",
    "CandidateExtractor",
    "ConversationMessage",
    "EXTRACT_PROMPT",
    "ExtractedCellCandidate",
    "compute_content_hash",
    "compute_conversation_hash",
]
