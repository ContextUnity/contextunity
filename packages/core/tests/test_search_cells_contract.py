"""Canonical CU-461 SearchCells contract tests."""

import pytest
from pydantic import ValidationError


def test_contract_shape_matrix() -> None:
    """SearchScope accepts only the three explicit path/depth shapes."""
    from contextunity.core.search_cells import SearchScope

    valid = (
        {"mode": "tenant"},
        {"mode": "exact", "path": "system.blueprints"},
        {
            "mode": "descendants",
            "path": "system.blueprints",
            "max_depth": 3,
        },
    )
    for payload in valid:
        assert SearchScope.model_validate(payload).model_dump(exclude_none=True) == payload

    invalid = (
        {"mode": "tenant", "path": "system"},
        {"mode": "tenant", "max_depth": 1},
        {"mode": "exact"},
        {"mode": "exact", "path": "system", "max_depth": 1},
        {"mode": "descendants", "path": "system"},
        {"mode": "descendants", "max_depth": 1},
        {"mode": "descendants", "path": "system", "max_depth": 65},
        {"mode": "descendants", "path": "system..nested", "max_depth": 1},
        {"mode": "all"},
        {"mode": "tenant", "unknown": True},
    )
    for payload in invalid:
        with pytest.raises(ValidationError):
            SearchScope.model_validate(payload)


def test_request_rejects_unbounded_source_types() -> None:
    from contextunity.core.search_cells import SearchCellsRequest

    with pytest.raises(ValidationError):
        SearchCellsRequest.model_validate(
            {
                "tenant_id": "tenant-1",
                "query_text": "bounded query",
                "scope": {"mode": "tenant"},
                "source_types": ["x" * 129],
            }
        )


def test_request_encoder_emits_only_the_canonical_wire_shape() -> None:
    """Legacy capability and primitive scope-policy fields have no encoding path."""
    from contextunity.core.sdk.clients.brain.search_cells import (
        encode_search_cells_request,
    )
    from contextunity.core.search_cells import SearchCellsRequest

    request = SearchCellsRequest.model_validate(
        {
            "tenant_id": "tenant-1",
            "query_text": "bounded query",
            "scope": {
                "mode": "descendants",
                "path": "system.blueprints",
                "max_depth": 3,
            },
            "cell_kinds": ["fact", "summary"],
            # ``docs`` is a bounded-open legacy producer label; the reserved
            # ``_doc`` documentation path canonically uses ``documentation``.
            "source_types": ["docs"],
            "metadata_filter": {"service": "brain", "doc_type": "runbook"},
            "limit": 5,
        }
    )

    assert encode_search_cells_request(request) == {
        "tenant_id": "tenant-1",
        "query_text": "bounded query",
        "scope": {
            "mode": "descendants",
            "path": "system.blueprints",
            "max_depth": 3,
        },
        "cell_kinds": ["fact", "summary"],
        "source_types": ["docs"],
        "metadata_filter": {"service": "brain", "doc_type": "runbook"},
        "limit": 5,
    }
