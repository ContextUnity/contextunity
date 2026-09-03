"""SQLite execution-trace artifact persistence composition."""

from __future__ import annotations

from ._trace_artifact_hot import TraceArtifactHotMixin
from ._trace_artifact_offload import TraceArtifactOffloadMixin
from ._trace_artifact_purge import TraceArtifactPurgeMixin


class TraceArtifactsMixin(
    TraceArtifactHotMixin,
    TraceArtifactOffloadMixin,
    TraceArtifactPurgeMixin,
):
    """Tenant/project/user-scoped artifact CAS with no content deduplication."""


__all__ = ["TraceArtifactsMixin"]
