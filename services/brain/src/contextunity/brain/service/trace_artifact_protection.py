"""Brain-side application port for Shield-owned Trace artifact protection."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from contextunity.core.sdk.execution_trace_artifacts import (
    ProtectedExecutionTraceArtifactEnvelope,
    ProtectExecutionTraceArtifactRequest,
    UnprotectedExecutionTraceArtifact,
    UnprotectExecutionTraceArtifactRequest,
)


@runtime_checkable
class SensitivePayloadProtector(Protocol):
    """Protect/unprotect without exposing long-lived key material to Brain."""

    async def protect(
        self,
        request: ProtectExecutionTraceArtifactRequest,
    ) -> ProtectedExecutionTraceArtifactEnvelope: ...

    async def unprotect(
        self,
        request: UnprotectExecutionTraceArtifactRequest,
    ) -> UnprotectedExecutionTraceArtifact: ...


__all__ = ["SensitivePayloadProtector"]
