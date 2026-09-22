"""Brain-side app port for Worker-owned encrypted artifact cold offload."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactArchiveReceipt,
    ProtectedExecutionTraceArtifactEnvelope,
)


@runtime_checkable
class TraceArtifactArchive(Protocol):
    """Cold-offload operations that never expose object locations to Brain callers."""

    async def archive(
        self,
        envelope: ProtectedExecutionTraceArtifactEnvelope,
        *,
        offload_profile_id: str,
        source_revision: int,
    ) -> ExecutionTraceArtifactArchiveReceipt: ...

    async def restore(
        self,
        receipt: ExecutionTraceArtifactArchiveReceipt,
    ) -> ProtectedExecutionTraceArtifactEnvelope: ...

    async def purge(self, receipt: ExecutionTraceArtifactArchiveReceipt) -> None: ...


__all__ = ["TraceArtifactArchive"]
