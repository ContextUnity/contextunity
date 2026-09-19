"""Canonical SearchCells request construction and generated wire shape."""

import pytest
from contextunity.core.sdk.clients.brain.search_cells import encode_search_cells_request
from contextunity.core.search_cells import (
    SearchCellsMetadataFilter,
    SearchCellsRequest,
    SearchScope,
    terminal_project_scope_path,
)
from contextunity.core.types import JsonDict
from pydantic import ValidationError

pytestmark = pytest.mark.unit

_BASE_REQUEST: JsonDict = {
    "tenant_id": "tenant-1",
    "query_text": "bounded query",
    "scope": {"mode": "tenant"},
}
_CANONICAL_REQUEST_KEYS = frozenset(
    {
        "tenant_id",
        "query_text",
        "scope",
        "cell_kinds",
        "source_types",
        "metadata_filter",
        "limit",
        "retrieval_strategy",
    }
)
_PROHIBITED_LEGACY_FIELDS = (
    "capability",
    "cells_only",
    "scope_policy",
    "ranking_mode",
    "unknown",
)


def test_contract_shape_matrix() -> None:
    """SearchScope accepts only the three explicit path/depth shapes."""
    valid: tuple[JsonDict, ...] = (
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

    invalid: tuple[JsonDict, ...] = (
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


def test_terminal_project_scope_is_injective_ltree_safe_and_searchable() -> None:
    """Terminal identity scope remains an exact project root, not a raw identifier."""
    scope = terminal_project_scope_path(tenant_id="tenant-a", project_id="project-a")

    assert scope == terminal_project_scope_path(tenant_id="tenant-a", project_id="project-a")
    assert scope != terminal_project_scope_path(tenant_id="tenant-b", project_id="project-a")
    assert scope != terminal_project_scope_path(tenant_id="tenant-a", project_id="project-b")
    assert SearchScope(mode="exact", path=scope).path == scope
    assert SearchScope(mode="descendants", path=scope, max_depth=1).path == scope


@pytest.mark.parametrize(
    "override",
    (
        {"source_types": ["x" * 129]},
        {"cell_kinds": ["fact", "fact"]},
        {"cell_kinds": ["unknown"]},
        *({field: "legacy"} for field in _PROHIBITED_LEGACY_FIELDS),
    ),
)
def test_request_rejects_invalid_filters(override: JsonDict) -> None:
    payload: JsonDict = {**_BASE_REQUEST, **override}
    with pytest.raises(ValidationError):
        SearchCellsRequest.model_validate(payload)


@pytest.mark.parametrize(
    ("metadata_filter", "expected"),
    (
        (SearchCellsMetadataFilter(), {}),
        (SearchCellsMetadataFilter(service="brain"), {"service": "brain"}),
        (
            SearchCellsMetadataFilter(source_key_prefix="guide/Part_A%20/"),
            {"source_key_prefix": "guide/Part_A%20/"},
        ),
        (
            SearchCellsMetadataFilter(service="brain", source_key_prefix="guide/"),
            {"service": "brain", "source_key_prefix": "guide/"},
        ),
    ),
    ids=("empty", "service-only", "prefix-only", "both"),
)
def test_request_encoder_preserves_exact_metadata_filter(
    metadata_filter: SearchCellsMetadataFilter, expected: JsonDict
) -> None:
    request = SearchCellsRequest(
        tenant_id="tenant-1",
        query_text="bounded query",
        scope=SearchScope(mode="tenant"),
        metadata_filter=metadata_filter,
    )

    wire = encode_search_cells_request(request)

    assert wire["metadata_filter"] == expected


def test_request_encoder_emits_only_the_canonical_wire_shape() -> None:
    """Generated request payload is the closed canonical key set."""
    defaults = SearchCellsRequest.model_validate(_BASE_REQUEST)
    default_wire = encode_search_cells_request(defaults)
    assert defaults.cell_kinds == ()
    assert frozenset(default_wire) == _CANONICAL_REQUEST_KEYS
    assert default_wire == {
        "tenant_id": "tenant-1",
        "query_text": "bounded query",
        "scope": {"mode": "tenant"},
        "cell_kinds": [],
        "source_types": [],
        "metadata_filter": {},
        "limit": 10,
        "retrieval_strategy": "semantic",
    }
    for field in _PROHIBITED_LEGACY_FIELDS:
        assert field not in default_wire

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
            "source_types": ["docs"],
            "metadata_filter": {"service": "brain"},
            "limit": 5,
        }
    )
    wire = encode_search_cells_request(request)
    assert frozenset(wire) == _CANONICAL_REQUEST_KEYS
    assert wire == {
        "tenant_id": "tenant-1",
        "query_text": "bounded query",
        "scope": {
            "mode": "descendants",
            "path": "system.blueprints",
            "max_depth": 3,
        },
        "cell_kinds": ["fact", "summary"],
        "source_types": ["docs"],
        "metadata_filter": {"service": "brain"},
        "limit": 5,
        "retrieval_strategy": "semantic",
    }
    for field in _PROHIBITED_LEGACY_FIELDS:
        assert field not in wire
