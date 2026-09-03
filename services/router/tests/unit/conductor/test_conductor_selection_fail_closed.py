"""Fail-closed and edge-path tests for RouterConductor (M05).

Selection, resolve, runtime, catalog, and LLM dispatch error paths.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from contextunity.router.conductor import (
    ModelCatalogEntry,
    ModelCatalogError,
    clear_conductor_runtime_metrics,
    clear_model_catalog_cache,
    conductor_runtime_metrics,
    load_model_catalog,
    select_cheapest_viable,
    select_model_runtime,
)
from contextunity.router.conductor.catalog import estimate_cost_usd
from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

from .conductor_fail_closed_support import (
    CATALOG_PATH,
    make_catalog_entry,
    make_q_evidence,
    make_selection_request,
)


@pytest.fixture(autouse=True)
def reset_conductor_state() -> Iterator[None]:
    clear_model_catalog_cache()
    clear_conductor_runtime_metrics()
    reset_core_config()
    yield
    clear_model_catalog_cache()
    clear_conductor_runtime_metrics()
    reset_core_config()


@pytest.fixture
def catalog() -> list[ModelCatalogEntry]:
    return load_model_catalog(CATALOG_PATH)


def test_pinned_model_context_exceeded_rejects(catalog: list[ModelCatalogEntry]) -> None:
    result = select_cheapest_viable(
        make_selection_request(
            pinned_model="mock/premium",
            input_tokens_estimate=200_000,
            output_tokens_estimate=1,
            max_cost_usd=10.0,
        ),
        catalog=catalog,
        synapses=[make_q_evidence("mock/premium", 0.99)],
    )
    assert result.status == "rejected"
    assert result.reason == "pinned_model_context_exceeded"
    assert result.selected_model is None


@pytest.mark.asyncio
async def test_catalog_missing_rejects_fail_closed() -> None:
    """cost_aware on + missing catalog → reject (never soft-select static)."""
    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    cfg.conductor.models_catalog_path = "/nonexistent/missing.yml"
    set_core_config(cfg)
    model, result, _ = await select_model_runtime(
        tenant_id="acme_backend",
        task_type="memory_extract",
        node_role="worker",
        default_safe_model="mock/cheap-fast",
    )
    assert model is None
    assert result is not None
    assert result.status == "rejected"
    assert result.reason == "catalog_missing"
    assert result.to_metadata()["event_type"] == "router.model.rejected"
    assert conductor_runtime_metrics()["catalog_missing"] == 1


@pytest.mark.asyncio
async def test_catalog_missing_without_static_rejects() -> None:
    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    cfg.conductor.models_catalog_path = None
    set_core_config(cfg)
    model, result, _ = await select_model_runtime(
        tenant_id="acme_backend",
        task_type="memory_extract",
        node_role="worker",
        default_safe_model=None,
    )
    assert model is None
    assert result is not None
    assert result.status == "rejected"
    assert result.reason == "catalog_missing"
    assert result.to_metadata()["event_type"] == "router.model.rejected"


@pytest.mark.asyncio
async def test_explicit_policy_model_is_authoritative_at_runtime() -> None:
    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    cfg.conductor.models_catalog_path = str(CATALOG_PATH)
    set_core_config(cfg)

    model, result, _ = await select_model_runtime(
        tenant_id="acme_backend",
        task_type="memory_extract",
        node_role="worker",
        project_config={
            "policy": {"models": {"llm": {"pinned_model": "mock/premium"}}},
        },
        default_safe_model="mock/cheap-fast",
    )

    assert model == "mock/premium"
    assert result is not None
    assert result.reason == "manifest_pinned"


def test_c1_string_bool_ignored_with_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    import contextunity.router.conductor.resolve as resolve_mod

    warnings: list[object] = []

    def warning(*args: object, **kwargs: object) -> None:
        _ = kwargs
        warnings.append(args)

    monkeypatch.setattr(resolve_mod.logger, "warning", warning)
    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = False
    set_core_config(cfg)
    merged = resolve_mod.resolve_conductor_policy(
        project_config={"conductor": {"cost_aware_enabled": "true"}}
    )
    assert merged.cost_aware_enabled is False
    assert any("cost_aware_enabled" in str(w) for w in warnings)


def test_c1_string_numeric_ignored_with_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    import contextunity.router.conductor.resolve as resolve_mod

    warnings: list[object] = []

    def warning(*args: object, **kwargs: object) -> None:
        _ = kwargs
        warnings.append(args)

    monkeypatch.setattr(resolve_mod.logger, "warning", warning)
    cfg = RouterConfig()
    cfg.conductor.quality_threshold = 0.55
    cfg.conductor.max_cost_usd = 0.9
    set_core_config(cfg)
    merged = resolve_mod.resolve_conductor_policy(
        project_config={
            "conductor": {
                "quality_threshold": "0.99",
                "max_cost_usd": "0.01",
            }
        }
    )
    assert merged.quality_threshold == 0.55
    assert merged.max_cost_usd == 0.9
    assert len(warnings) >= 2


def test_c1_unknown_keys_silently_ignored() -> None:
    cfg = RouterConfig()
    cfg.conductor.quality_threshold = 0.6
    set_core_config(cfg)
    from contextunity.router.conductor import resolve_conductor_policy

    merged = resolve_conductor_policy(
        project_config={
            "conductor": {
                "qality_threshold": 0.99,  # typo — must not apply
                "cost_aware_enabled": True,
            }
        }
    )
    assert merged.cost_aware_enabled is True
    assert merged.quality_threshold == 0.6  # C0 unchanged


@pytest.mark.asyncio
async def test_query_synapses_failure_falls_back_without_q() -> None:
    class _Boom:
        async def query_synapses(self, **kwargs: object) -> list[dict[str, object]]:
            raise ConnectionError("brain unavailable")

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    cfg.conductor.models_catalog_path = str(CATALOG_PATH)
    cfg.conductor.quality_threshold = 0.7
    set_core_config(cfg)
    model, result, _ = await select_model_runtime(
        tenant_id="acme_backend",
        task_type="memory_extract",
        node_role="worker",
        brain_client=_Boom(),
        default_safe_model="mock/balanced",
    )
    assert model is not None
    assert result is not None
    # no Q → quality_floor path (not crash)
    assert result.reason in ("quality_floor_fallback", "insufficient_evidence", "cheapest_viable")
    assert conductor_runtime_metrics().get("query_synapses_failed", 0) == 1


def test_empty_tenant_id_rejects_no_candidates(catalog: list[ModelCatalogEntry]) -> None:
    result = select_cheapest_viable(
        make_selection_request(tenant_id=""),
        catalog=catalog,
        synapses=[make_q_evidence("mock/cheap-fast", 0.99)],
    )
    assert result.status == "rejected"
    assert result.reason == "no_candidates"


def test_none_tenant_id_fail_closed_no_typeerror(
    catalog: list[ModelCatalogEntry],
) -> None:
    # Bypass dataclass construction with object.__setattr__ via replace on a valid req
    req = make_selection_request(tenant_id="acme_backend")
    # Simulate bad caller with None (e.g. untyped state)
    object.__setattr__(req, "tenant_id", None)
    result = select_cheapest_viable(
        req, catalog=catalog, synapses=[make_q_evidence("mock/cheap-fast", 0.99)]
    )
    assert result.status == "rejected"
    assert result.reason == "no_candidates"
    assert result.tenant_id == ""  # normalized in reject path


def test_catalog_yaml_syntax_error_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(tmp_path.resolve()))
    path = tmp_path / "models.yml"
    path.write_text("version: 1\nmodels: [\n")
    with pytest.raises(ModelCatalogError, match="YAML invalid"):
        load_model_catalog(path)


def test_insufficient_evidence_or_budget_reason(
    catalog: list[ModelCatalogEntry],
) -> None:
    """Some Q evidence exists but no candidate clears both quality and budget."""
    # Q for cheap is high quality but we force tiny budget; mock/premium Q high but expensive
    result = select_cheapest_viable(
        make_selection_request(
            quality_threshold=0.95,
            max_cost_usd=0.00001,
            default_safe_model="mock/balanced",
        ),
        catalog=catalog,
        synapses=[
            make_q_evidence("mock/cheap-fast", 0.99),
            make_q_evidence("mock/balanced", 0.99),
            make_q_evidence("mock/premium", 0.99),
        ],
    )
    # When Q exists but nothing viable, safe fallback with budget/evidence reason
    assert result.status in ("selected", "rejected")
    if result.status == "selected":
        assert result.reason in (
            "insufficient_evidence_or_budget",
            "budget_exhausted",
        )
    else:
        assert result.reason in ("budget_exhausted", "context_limit_exceeded")


def test_catalog_duplicate_id_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(tmp_path.resolve()))
    path = tmp_path / "models.yml"
    path.write_text(
        "version: 1\n"
        "models:\n"
        "  - id: mock/dup\n"
        "    provider: mock\n"
        "    input_cost_per_1k: 0.001\n"
        "    output_cost_per_1k: 0.001\n"
        "    latency_class: low\n"
        "    context_limit: 1000\n"
        "    quality_floor: 0.5\n"
        "    allowed_tenants: ['*']\n"
        "    allowed_features: ['*']\n"
        "    capabilities: [extract]\n"
        "    policy_class: standard\n"
        "  - id: mock/dup\n"
        "    provider: mock\n"
        "    input_cost_per_1k: 0.002\n"
        "    output_cost_per_1k: 0.002\n"
        "    latency_class: low\n"
        "    context_limit: 1000\n"
        "    quality_floor: 0.5\n"
        "    allowed_tenants: ['*']\n"
        "    allowed_features: ['*']\n"
        "    capabilities: [extract]\n"
        "    policy_class: standard\n"
    )
    with pytest.raises(ModelCatalogError, match="duplicate model id"):
        load_model_catalog(path)


def test_zero_cost_model_selected_as_cheapest() -> None:
    free = make_catalog_entry("free-tier", input_cost=0.0, output_cost=0.0, quality_floor=0.8)
    paid = make_catalog_entry("paid", input_cost=1.0, output_cost=1.0, quality_floor=0.8)
    result = select_cheapest_viable(
        make_selection_request(quality_threshold=0.7, max_cost_usd=None),
        catalog=[paid, free],
        synapses=[make_q_evidence("free-tier", 0.9), make_q_evidence("paid", 0.95)],
    )
    assert result.status == "selected"
    assert result.selected_model == "free-tier"
    assert result.estimated_cost_usd == 0.0
    assert result.reason == "cheapest_viable"
    assert estimate_cost_usd(free, input_tokens=500, output_tokens=200) == 0.0


pytestmark = pytest.mark.ordinary
