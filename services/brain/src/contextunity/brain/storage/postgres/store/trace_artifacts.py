"""PostgreSQL execution-trace artifact persistence composition."""

from __future__ import annotations

from abc import ABC

from ._trace_artifact_hot import TraceArtifactHotMixin
from ._trace_artifact_offload import TraceArtifactOffloadMixin
from ._trace_artifact_purge import TraceArtifactPurgeMixin


class TraceArtifactsMixin(
    TraceArtifactHotMixin,
    TraceArtifactOffloadMixin,
    TraceArtifactPurgeMixin,
    ABC,
):
    """RLS-protected artifact CAS matching the SQLite contract."""


__all__ = ["TraceArtifactsMixin"]
