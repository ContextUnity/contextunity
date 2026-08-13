"""Closed error contract tests for private document graph enrichment."""

from __future__ import annotations

import pytest

from contextunity.brain.core.exceptions import ContextbrainError
from contextunity.brain.graph_enrichment import (
    DocumentGraphAuthorityRejected,
    GraphEnrichmentBatchRejected,
    GraphEnrichmentDisabled,
    GraphEnrichmentError,
    GraphEnrichmentExtractorRejected,
    GraphEnrichmentLeaseLost,
    GraphEnrichmentOperationConflict,
    GraphEnrichmentPublicationFailed,
    GraphEnrichmentRetryExhausted,
    GraphEnrichmentSemanticConflict,
    GraphEnrichmentSnapshotRejected,
    GraphEnrichmentSourceNotCurrent,
    GraphUnavailable,
    durable_graph_enrichment_error_code,
)


@pytest.mark.parametrize(
    "error_type",
    (
        GraphEnrichmentOperationConflict,
        GraphEnrichmentSemanticConflict,
        GraphEnrichmentDisabled,
        GraphEnrichmentSnapshotRejected,
        GraphEnrichmentExtractorRejected,
        GraphEnrichmentLeaseLost,
        GraphEnrichmentSourceNotCurrent,
        GraphEnrichmentBatchRejected,
        DocumentGraphAuthorityRejected,
        GraphEnrichmentPublicationFailed,
        GraphEnrichmentRetryExhausted,
        GraphUnavailable,
    ),
)
def test_closed_graph_error_types_inherit_brain_contextunity_hierarchy(
    error_type: type[GraphEnrichmentError],
) -> None:
    assert issubclass(error_type, ContextbrainError)


@pytest.mark.parametrize(
    "error, expected",
    (
        (GraphEnrichmentSnapshotRejected(), "BRAIN_GRAPH_ENRICHMENT_SNAPSHOT_REJECTED"),
        (GraphEnrichmentExtractorRejected(), "BRAIN_GRAPH_ENRICHMENT_EXTRACTOR_REJECTED"),
        (GraphEnrichmentLeaseLost(), "BRAIN_GRAPH_ENRICHMENT_LEASE_LOST"),
        (GraphEnrichmentSourceNotCurrent(), "BRAIN_GRAPH_ENRICHMENT_SOURCE_NOT_CURRENT"),
        (GraphEnrichmentBatchRejected(), "BRAIN_GRAPH_ENRICHMENT_BATCH_REJECTED"),
        (DocumentGraphAuthorityRejected(), "BRAIN_DOCUMENT_GRAPH_AUTHORITY_REJECTED"),
        (GraphEnrichmentPublicationFailed(), "BRAIN_GRAPH_ENRICHMENT_PUBLICATION_FAILED"),
        (GraphEnrichmentRetryExhausted(), "BRAIN_GRAPH_ENRICHMENT_RETRY_EXHAUSTED"),
    ),
)
def test_durable_codes_are_derived_from_closed_typed_errors(
    error: GraphEnrichmentError,
    expected: str,
) -> None:
    assert durable_graph_enrichment_error_code(error) == expected


def test_graph_unavailable_has_no_distinguishing_value_state() -> None:
    assert GraphUnavailable() == GraphUnavailable()
