"""Public SQLite source-lifecycle facade."""

from ._source_lifecycle_delete import SourceLifecycleDeleteMixin
from ._source_lifecycle_graph_cells import (
    SourceLifecycleGraphCellsMixin,
    insert_derived_document_graph_cells_in_transaction,
)
from ._source_lifecycle_ingest import SourceLifecycleIngestMixin
from ._source_lifecycle_purge import SourceLifecyclePurgeMixin
from ._source_lifecycle_read import SourceLifecycleReadMixin


class SourceLifecycleMixin(
    SourceLifecycleIngestMixin,
    SourceLifecycleReadMixin,
    SourceLifecycleGraphCellsMixin,
    SourceLifecycleDeleteMixin,
    SourceLifecyclePurgeMixin,
):
    """SQLite implementation of source revision CAS, replay, and currentness."""


__all__ = ["SourceLifecycleMixin", "insert_derived_document_graph_cells_in_transaction"]
