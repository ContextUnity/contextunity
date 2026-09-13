"""Frozen public contract for CU-383 graph-first retrieval.

These tests deliberately name only public configuration, SDK, protobuf, and
Core payload surfaces. They are the independent pre-Build oracle; a production
change that makes them pass must still be proven through the in-process reader
seam.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from pydantic import ValidationError

pytestmark = pytest.mark.contract


@pytest.fixture(autouse=True)
def reset_router_config_fixture() -> Iterator[None]:
    """Keep C0 environment parsing isolated between contract scenarios."""
    from contextunity.router.core.config import reset_core_config

    reset_core_config()
    yield
    reset_core_config()


def test_graph_first_c0_defaults_off_and_accepts_only_the_admitted_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """C1: the sole C0 switch starts off and has one environment override.

    Mutation detected: adding an implicit default-on rollout or mapping a
    second graph-first environment variable changes this observable contract.
    """
    from contextunity.router.core.config import get_core_config, reset_core_config
    from contextunity.router.core.config.main import RouterConfig
    from contextunity.router.core.config.models import GraphFirstRetrievalSettings

    defaults = GraphFirstRetrievalSettings()
    assert defaults.enabled is False
    assert defaults.max_cells == 50
    assert defaults.max_engrams == 5
    assert defaults.max_graph_hops == 3
    assert defaults.vector_fallback_limit == 20
    assert defaults.rrf_enabled is False
    assert defaults.rrf_k == 60

    assert get_core_config().memory.graph_first_retrieval == defaults

    reset_core_config()
    monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
    monkeypatch.setenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_MAX_CELLS", "1")
    enabled = get_core_config().memory.graph_first_retrieval
    assert enabled.enabled is True
    # Numeric budget env mappings are intentionally not admitted in Phase 5.
    assert enabled.max_cells == 50

    reset_core_config()
    monkeypatch.delenv("ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED")
    monkeypatch.setenv("CU_ROUTER_MEMORY_GRAPH_FIRST_RETRIEVAL_ENABLED", "true")
    assert get_core_config().memory.graph_first_retrieval.enabled is False

    with pytest.raises(ValidationError):
        _ = RouterConfig.model_validate({"memory": {"graph_first_retrieval": {"unexpected_budget": 1}}})
    with pytest.raises(ValidationError):
        _ = GraphFirstRetrievalSettings(max_cells=0)


def test_batched_evidence_resolver_is_a_closed_public_contextunit_payload_surface() -> None:
    """C4: callers receive one bounded resolver over the universal envelope.

    Mutation detected: a custom protobuf envelope, an open reference union, a
    caller tenant field, unbounded input, or incomplete match metadata breaks
    this contract.
    """
    from contextunity.core import (
        BrainCellResolutionRef,
        BrainClient,
        ResolveEngramsByEvidenceRefsRequest,
        ResolveEngramsByEvidenceRefsResult,
        brain_pb2,
    )

    service = brain_pb2.DESCRIPTOR.services_by_name["BrainService"]
    method = service.methods_by_name["ResolveEngramsByEvidenceRefs"]
    assert method.input_type.name == "ContextUnit"
    assert method.output_type.name == "ContextUnit"
    assert callable(getattr(BrainClient, "resolve_engrams_by_evidence_refs"))

    request_schema = ResolveEngramsByEvidenceRefsRequest.model_json_schema()
    result_schema = ResolveEngramsByEvidenceRefsResult.model_json_schema()
    request_properties = request_schema["properties"]
    assert request_schema["additionalProperties"] is False
    assert {"evidence_refs", "scope", "limit"}.issubset(request_properties)
    assert "tenant_id" not in request_properties
    assert request_properties["limit"]["minimum"] >= 1
    assert "maximum" in request_properties["limit"]

    evidence_refs = request_properties["evidence_refs"]
    assert evidence_refs["minItems"] >= 1
    assert "maxItems" in evidence_refs
    reference_members = {item["$ref"].rsplit("/", maxsplit=1)[-1] for item in evidence_refs["items"]["anyOf"]}
    assert reference_members == {"BrainCellResolutionRef", "CellEdgeRevisionRef"}
    reference_definitions = request_schema["$defs"]
    for member in reference_members:
        member_schema = reference_definitions[member]
        assert member_schema["additionalProperties"] is False
        assert all(
            "maxLength" in field_schema or "format" in field_schema
            for field_schema in member_schema["properties"].values()
        )
    assert BrainCellResolutionRef.model_json_schema()["additionalProperties"] is False

    match_metadata = {"matched_ref", "source_hash", "visibility"}
    result_matches = result_schema["properties"]["matches"]
    assert result_matches["minItems"] == 0
    assert "maxItems" in result_matches
    match_name = result_matches["items"]["$ref"].rsplit("/", maxsplit=1)[-1]
    match_schema = result_schema["$defs"][match_name]
    match_properties = match_schema["properties"]
    assert match_schema["additionalProperties"] is False
    assert match_metadata.issubset(match_properties)
    assert {"engram_id", "active_engram_id"}.intersection(match_properties)
    assert {"lifecycle", "eligibility"}.intersection(match_properties)


def test_search_cells_retrieval_strategy_is_closed_and_defaults_to_semantic() -> None:
    """W1A: canonical SearchCells exposes only explicit keyword or semantic retrieval.

    Mutation detected: omitting the strategy, silently accepting an unknown
    strategy, defaulting to keyword, or adding an unreviewed strategy changes
    the public canonical retrieval contract.
    """
    from contextunity.core import SearchCellsRequest, SearchScope

    default_request = SearchCellsRequest(
        tenant_id="tenant-a",
        query_text="w1a keyword anchor",
        scope=SearchScope(mode="tenant"),
    )
    keyword_request = SearchCellsRequest(
        tenant_id="tenant-a",
        query_text="w1a keyword anchor",
        scope=SearchScope(mode="tenant"),
        retrieval_strategy="keyword",
    )
    schema = SearchCellsRequest.model_json_schema()
    strategy_schema = schema["properties"]["retrieval_strategy"]

    assert default_request.retrieval_strategy == "semantic"
    assert keyword_request.retrieval_strategy == "keyword"
    assert strategy_schema["default"] == "semantic"
    assert strategy_schema["type"] == "string"
    assert set(strategy_schema["enum"]) == {"keyword", "semantic"}
    with pytest.raises(ValidationError):
        _ = SearchCellsRequest.model_validate(
            {
                "tenant_id": "tenant-a",
                "query_text": "w1a keyword anchor",
                "scope": {"mode": "tenant"},
                "retrieval_strategy": "unbounded-vector-mode",
            }
        )
