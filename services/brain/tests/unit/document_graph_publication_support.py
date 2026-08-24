"""Private document-graph publication authority tests."""

from __future__ import annotations

from hashlib import sha256
from typing import Literal
from uuid import uuid4

from contextunity.brain.graph_enrichment import (
    ImmutableSourceRevisionSnapshot,
    SnapshotMember,
)


def _snapshot(
    *, visibility: Literal["user", "tenant"], owner: str | None
) -> ImmutableSourceRevisionSnapshot:
    content = "locked source"
    return ImmutableSourceRevisionSnapshot(
        tenant_id="tenant-a",
        source_id=uuid4(),
        source_revision_id=uuid4(),
        source_owner_user_id=owner,
        source_visibility=visibility,
        scope_path="documents.private",
        manifest_digest="sha256:" + "0" * 64,
        members=(
            SnapshotMember(
                ordinal=0,
                record_key="document:1",
                content=content,
                content_hash=sha256(content.encode()).hexdigest(),
                manifest_cell_id=uuid4(),
                scope_path="documents.private",
                source_visibility=visibility,
            ),
        ),
    )


class _NoWriteStorage:
    def __init__(self) -> None:
        self.calls = 0

    async def publish_fenced_in_transaction(self, **_kwargs: object) -> None:
        self.calls += 1


class _RecordingStorage(_NoWriteStorage):
    def __init__(self) -> None:
        super().__init__()
        self.kwargs: dict[str, object] | None = None

    async def publish_fenced_in_transaction(self, **kwargs: object) -> None:
        self.calls += 1
        self.kwargs = kwargs
