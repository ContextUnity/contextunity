"""Federated-binding and taxonomy tests for cost-aware conductor selection."""

from __future__ import annotations

import pytest

from .cost_aware_selection_support import CATALOG_PATH
from .cost_aware_selection_support import (
    reset_catalog_and_config as reset_catalog_and_config,
)


def test_catalog_allows_task_taxonomy() -> None:
    from contextunity.router.conductor import catalog_allows_task, load_model_catalog

    catalog = load_model_catalog(CATALOG_PATH)
    cheap = next(m for m in catalog if m.model_id == "mock/cheap-fast")
    assert catalog_allows_task(cheap, "memory_extract") is True
    assert catalog_allows_task(cheap, "llm_prompt") is True  # extract in llm_prompt set
    premium = next(m for m in catalog if m.model_id == "mock/premium")
    assert catalog_allows_task(premium, "reason") is True


def test_federated_binding_from_state() -> None:
    from contextunity.router.conductor.federated import (
        STATE_FEDERATED_BINDING_KEY,
        federated_binding_from_state,
        federated_binding_state_update,
    )

    patch = federated_binding_state_update(
        binding="federated:search",
        graph_id="g1",
        node_id="n1",
        tool_result={"status": "ok"},
    )
    state = {**patch, "other": 1}
    ctx = federated_binding_from_state(state)
    assert ctx is not None
    assert ctx.binding == "federated:search"
    assert ctx.graph_scoped is True
    assert STATE_FEDERATED_BINDING_KEY in patch


def test_federated_binding_conflict_records_alarm() -> None:
    from contextunity.router.conductor import (
        clear_conductor_runtime_metrics,
        conductor_runtime_metrics,
    )
    from contextunity.router.conductor.federated import (
        STATE_FEDERATED_BINDING_KEY,
        federated_binding_from_state,
    )

    clear_conductor_runtime_metrics()
    ctx = federated_binding_from_state(
        {
            STATE_FEDERATED_BINDING_KEY: {
                "binding": "federated:search",
                "graph_id": "g1",
                "node_id": "n1",
            },
            "dynamic": {
                "federated_binding": {
                    "binding": "federated:sql",
                    "graph_id": "g2",
                    "node_id": "n2",
                }
            },
        }
    )
    assert ctx is not None
    assert ctx.binding == "federated:search"
    assert conductor_runtime_metrics()["federated_binding_conflict"] == 1
    clear_conductor_runtime_metrics()


def test_sanitize_tool_result_strips_content() -> None:
    from contextunity.router.conductor.federated import sanitize_tool_result_for_events

    raw = {
        "status": "ok",
        "duration_ms": 42,
        "error_code": "federated.timeout",
        "retryable": True,
        "body": "user@example.com secret payload",
        "rows": [{"ssn": "123"}],
    }
    clean = sanitize_tool_result_for_events(raw)
    assert clean == {
        "status": "ok",
        "duration_ms": 42,
        "error_code": "federated.timeout",
        "retryable": True,
    }
    assert "body" not in clean
    assert "rows" not in clean


def test_empty_capabilities_deny() -> None:
    """Catalog rows must declare capabilities (no unrestricted legacy allow)."""
    from contextunity.router.conductor.catalog import ModelCatalogEntry
    from contextunity.router.conductor.taxonomy import catalog_allows_task

    entry = ModelCatalogEntry(
        model_id="x",
        provider="mock",
        input_cost_per_1k=0.1,
        output_cost_per_1k=0.1,
        latency_class="low",
        context_limit=1000,
        quality_floor=0.5,
        allowed_tenants=frozenset({"*"}),
        allowed_features=frozenset(),
        capabilities=frozenset(),
        policy_class="standard",
    )
    assert catalog_allows_task(entry, "memory_extract") is False
    assert catalog_allows_task(entry, "unknown_task") is False


def test_unknown_task_type_denied_without_feature_pin() -> None:
    from contextunity.router.conductor.catalog import ModelCatalogEntry
    from contextunity.router.conductor.taxonomy import catalog_allows_task

    entry = ModelCatalogEntry(
        model_id="x",
        provider="mock",
        input_cost_per_1k=0.1,
        output_cost_per_1k=0.1,
        latency_class="low",
        context_limit=1000,
        quality_floor=0.5,
        allowed_tenants=frozenset({"*"}),
        allowed_features=frozenset(),
        capabilities=frozenset({"extract"}),
        policy_class="standard",
    )
    assert catalog_allows_task(entry, "totally_unknown_task") is False
    pinned = ModelCatalogEntry(
        model_id="y",
        provider="mock",
        input_cost_per_1k=0.1,
        output_cost_per_1k=0.1,
        latency_class="low",
        context_limit=1000,
        quality_floor=0.5,
        allowed_tenants=frozenset({"*"}),
        allowed_features=frozenset({"totally_unknown_task"}),
        capabilities=frozenset({"extract"}),
        policy_class="standard",
    )
    assert catalog_allows_task(pinned, "totally_unknown_task") is True


pytestmark = pytest.mark.ordinary
