"""Closed private failure vocabulary for document graph enrichment."""

from __future__ import annotations

from typing import Literal

from contextunity.core.exceptions import register_error

from contextunity.brain.core.exceptions import ContextbrainError


class GraphEnrichmentError(ContextbrainError):
    """Base class for the closed Brain-private graph failure vocabulary."""


@register_error("BRAIN_GRAPH_ENRICHMENT_OPERATION_CONFLICT")
class GraphEnrichmentOperationConflict(GraphEnrichmentError):
    code = "BRAIN_GRAPH_ENRICHMENT_OPERATION_CONFLICT"


@register_error("BRAIN_GRAPH_ENRICHMENT_SEMANTIC_CONFLICT")
class GraphEnrichmentSemanticConflict(GraphEnrichmentError):
    code = "BRAIN_GRAPH_ENRICHMENT_SEMANTIC_CONFLICT"


@register_error("BRAIN_GRAPH_ENRICHMENT_DISABLED")
class GraphEnrichmentDisabled(GraphEnrichmentError):
    code = "BRAIN_GRAPH_ENRICHMENT_DISABLED"


@register_error("BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED")
class GraphEnrichmentSnapshotRejected(GraphEnrichmentError):
    code = "BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED"


@register_error("BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED")
class GraphEnrichmentExtractorRejected(GraphEnrichmentError):
    code = "BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED"


@register_error("BRAIN_GRAPH_ENRICHMENT_LEASE_LOST")
class GraphEnrichmentLeaseLost(GraphEnrichmentError):
    code = "BRAIN_GRAPH_ENRICHMENT_LEASE_LOST"


@register_error("BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT")
class GraphEnrichmentSourceNotCurrent(GraphEnrichmentError):
    code = "BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT"


@register_error("BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED")
class GraphEnrichmentBatchRejected(GraphEnrichmentError):
    code = "BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED"


@register_error("BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED")
class DocumentGraphAuthorityRejected(GraphEnrichmentError):
    code = "BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED"


@register_error("BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED")
class GraphEnrichmentPublicationFailed(GraphEnrichmentError):
    code = "BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED"


@register_error("BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED")
class GraphEnrichmentRetryExhausted(GraphEnrichmentError):
    code = "BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED"


@register_error("BRAIN_GRAPH_UNAVAILABLE")
class GraphUnavailable(GraphEnrichmentError):
    """Non-oracular private graph read or disabled-publication result."""

    code = "BRAIN_GRAPH_UNAVAILABLE"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, GraphUnavailable)


type GraphEnrichmentErrorCode = Literal[
    "BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED",
    "BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED",
    "BRAIN_GRAPH_ENRICHMENT_LEASE_LOST",
    "BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT",
    "BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED",
    "BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED",
    "BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED",
    "BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED",
]


def durable_graph_enrichment_error_code(
    error: GraphEnrichmentError,
) -> GraphEnrichmentErrorCode:
    """Derive a persisted failure code only from a closed typed error."""
    if isinstance(error, GraphEnrichmentSnapshotRejected):
        return "BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED"
    if isinstance(error, GraphEnrichmentExtractorRejected):
        return "BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED"
    if isinstance(error, GraphEnrichmentLeaseLost):
        return "BRAIN_GRAPH_ENRICHMENT_LEASE_LOST"
    if isinstance(error, GraphEnrichmentSourceNotCurrent):
        return "BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT"
    if isinstance(error, GraphEnrichmentBatchRejected):
        return "BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED"
    if isinstance(error, DocumentGraphAuthorityRejected):
        return "BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED"
    if isinstance(error, GraphEnrichmentPublicationFailed):
        return "BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED"
    if isinstance(error, GraphEnrichmentRetryExhausted):
        return "BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED"
    raise ValueError("non-durable graph enrichment error")


__all__ = [
    "DocumentGraphAuthorityRejected",
    "GraphEnrichmentBatchRejected",
    "GraphEnrichmentDisabled",
    "GraphEnrichmentErrorCode",
    "GraphEnrichmentError",
    "GraphEnrichmentExtractorRejected",
    "GraphEnrichmentLeaseLost",
    "GraphEnrichmentOperationConflict",
    "GraphEnrichmentPublicationFailed",
    "GraphEnrichmentRetryExhausted",
    "GraphEnrichmentSemanticConflict",
    "GraphEnrichmentSnapshotRejected",
    "GraphEnrichmentSourceNotCurrent",
    "GraphUnavailable",
    "durable_graph_enrichment_error_code",
]
