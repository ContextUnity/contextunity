"""PostgreSQL source-lifecycle composition surface."""

from __future__ import annotations

from abc import ABC

from .source_lifecycle_common import SourceLifecycleCommonMixin
from .source_lifecycle_currentness import SourceLifecycleCurrentnessMixin
from .source_lifecycle_delete import SourceLifecycleDeleteMixin
from .source_lifecycle_ingest import SourceLifecycleIngestMixin
from .source_lifecycle_purge import SourceLifecyclePurgeMixin
from .source_lifecycle_snapshot import (
    SourceLifecycleSnapshotMixin,
    insert_derived_document_graph_cells_in_transaction,
)


class SourceLifecycleMixin(
    SourceLifecycleCommonMixin,
    SourceLifecycleIngestMixin,
    SourceLifecycleSnapshotMixin,
    SourceLifecycleDeleteMixin,
    SourceLifecyclePurgeMixin,
    SourceLifecycleCurrentnessMixin,
    ABC,
):
    """PostgreSQL implementation of source revision lifecycle persistence."""


__all__ = ["SourceLifecycleMixin", "insert_derived_document_graph_cells_in_transaction"]
