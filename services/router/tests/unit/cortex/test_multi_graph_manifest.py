"""Typed multi-graph manifest contracts at schema and public RPC seams."""

from __future__ import annotations

import pytest
from contextunity.core.types import JsonDict
from pydantic import ValidationError

from contextunity.router.modules.models.pricing import get_default_model
from contextunity.router.service.payloads import GraphEntry, RegisterManifestPayload

_PROJECT_ID = "multi-graph-manifest-project"
_TENANT_ID = "multi-graph-manifest-tenant"


@pytest.mark.parametrize(
    "entry",
    [
        pytest.param({}, id="missing-source"),
        pytest.param(
            {"template": "yaml:retrieval_augmented", "builtin": "dispatcher"},
            id="ambiguous-source",
        ),
    ],
)
@pytest.mark.ordinary
def test_graph_entry_requires_exactly_one_source(entry: JsonDict) -> None:
    """A graph entry rejects both absent and ambiguous source declarations."""
    with pytest.raises(ValidationError, match="exactly one source"):
        GraphEntry.model_validate(entry)


@pytest.mark.ordinary
def test_manifest_payload_round_trips_typed_multi_graph_structure() -> None:
    """A bundle preserves each declared typed graph and its template configuration."""
    matcher = GraphEntry.model_validate(
        {
            "template": "yaml:retrieval_augmented",
            "config": {"matcher": {"model": get_default_model()}},
        }
    )
    gardener = GraphEntry.model_validate(
        {
            "template": "yaml:gardener",
            "config": {"gardener": {"model": get_default_model()}},
        }
    )
    payload = RegisterManifestPayload.model_validate(
        {
            "bundle": {
                "project_id": _PROJECT_ID,
                "allowed_tenants": [_TENANT_ID],
                "default_graph": "matcher",
                "graph": {
                    "matcher": matcher.model_dump(exclude_none=True),
                    "gardener": gardener.model_dump(exclude_none=True),
                },
            }
        }
    )

    assert payload.model_dump(exclude_none=True) == {
        "bundle": {
            "project_id": _PROJECT_ID,
            "allowed_tenants": [_TENANT_ID],
            "default_graph": "matcher",
            "graph": {
                "matcher": matcher.model_dump(exclude_none=True),
                "gardener": gardener.model_dump(exclude_none=True),
            },
        }
    }


@pytest.mark.ordinary
def test_graph_entry_rejects_extra_fields() -> None:
    """Graph entry validation rejects unknown fields."""
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        GraphEntry.model_validate({"template": "yaml:gardener", "unknown_field": "x"})
