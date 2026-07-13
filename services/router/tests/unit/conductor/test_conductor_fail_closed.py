"""Fail-closed and edge-path tests for RouterConductor (M05).

Selection, resolve, runtime, catalog, and LLM dispatch error paths.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from contextunity.router.conductor import (
    ModelCatalogEntry,
    ModelCatalogError,
    ModelSelectionRequest,
    clear_conductor_runtime_metrics,
    clear_model_catalog_cache,
    conductor_runtime_metrics,
    load_model_catalog,
    select_cheapest_viable,
    select_model_runtime,
)
from contextunity.router.conductor.catalog import estimate_cost_usd
from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config

_REPO_ROOT = Path(__file__).resolve().parents[5]
FIXTURE_DIR = _REPO_ROOT / "tests" / "fixtures" / "phase3"
CATALOG_PATH = FIXTURE_DIR / "models.yml"


@pytest.fixture(autouse=True)
def _clear() -> None:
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


def _req(
    *,
    tenant_id: str = "acme_backend",
    task_type: str = "memory_extract",
    node_role: str = "worker",
    quality_threshold: float = 0.7,
    max_cost_usd: float | None = 0.01,
    default_safe_model: str | None = "mock/balanced",
    pinned_model: str | None = None,
    input_tokens_estimate: int = 500,
    output_tokens_estimate: int = 200,
) -> ModelSelectionRequest:
    return ModelSelectionRequest(
        tenant_id=tenant_id,
        task_type=task_type,
        node_role=node_role,
        quality_threshold=quality_threshold,
        max_cost_usd=max_cost_usd,
        default_safe_model=default_safe_model,
        pinned_model=pinned_model,
        input_tokens_estimate=input_tokens_estimate,
        output_tokens_estimate=output_tokens_estimate,
    )


def _q(model_id: str, q: float) -> dict[str, object]:
    return {
        "id": f"syn-{model_id}-{q}",
        "q_composite": q,
        "action_data": {"model_id": model_id},
        "metadata": {},
    }


def _entry(
    model_id: str,
    *,
    input_cost: float = 0.001,
    output_cost: float = 0.002,
    context_limit: int = 8000,
    quality_floor: float = 0.75,
    tenants: frozenset[str] = frozenset({"*"}),
) -> ModelCatalogEntry:
    return ModelCatalogEntry(
        model_id=model_id,
        provider="mock",
        input_cost_per_1k=input_cost,
        output_cost_per_1k=output_cost,
        latency_class="low",
        context_limit=context_limit,
        quality_floor=quality_floor,
        allowed_tenants=tenants,
        allowed_features=frozenset({"*"}),
        capabilities=frozenset({"extract"}),
        policy_class="standard",
    )


def test_pinned_model_context_exceeded_rejects(catalog: list[ModelCatalogEntry]) -> None:
    result = select_cheapest_viable(
        _req(
            pinned_model="mock/premium",
            input_tokens_estimate=200_000,
            output_tokens_estimate=1,
            max_cost_usd=10.0,
        ),
        catalog=catalog,
        synapses=[_q("mock/premium", 0.99)],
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


def test_l1_string_bool_ignored_with_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    import contextunity.router.conductor.resolve as resolve_mod

    warnings: list[object] = []
    monkeypatch.setattr(resolve_mod.logger, "warning", lambda *a, **k: warnings.append(a))
    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = False
    set_core_config(cfg)
    merged = resolve_mod.resolve_conductor_policy(
        project_config={"conductor": {"cost_aware_enabled": "true"}}
    )
    assert merged.cost_aware_enabled is False
    assert any("cost_aware_enabled" in str(w) for w in warnings)


def test_l1_string_numeric_ignored_with_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    import contextunity.router.conductor.resolve as resolve_mod

    warnings: list[object] = []
    monkeypatch.setattr(resolve_mod.logger, "warning", lambda *a, **k: warnings.append(a))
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


def test_l1_unknown_keys_silently_ignored() -> None:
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
    assert merged.quality_threshold == 0.6  # L0 unchanged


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
        _req(tenant_id=""),
        catalog=catalog,
        synapses=[_q("mock/cheap-fast", 0.99)],
    )
    assert result.status == "rejected"
    assert result.reason == "no_candidates"


def test_none_tenant_id_fail_closed_no_typeerror(
    catalog: list[ModelCatalogEntry],
) -> None:
    # Bypass dataclass construction with object.__setattr__ via replace on a valid req
    req = _req(tenant_id="acme_backend")
    # Simulate bad caller with None (e.g. untyped state)
    object.__setattr__(req, "tenant_id", None)
    result = select_cheapest_viable(req, catalog=catalog, synapses=[_q("mock/cheap-fast", 0.99)])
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
        _req(
            quality_threshold=0.95,
            max_cost_usd=0.00001,
            default_safe_model="mock/balanced",
        ),
        catalog=catalog,
        synapses=[
            _q("mock/cheap-fast", 0.99),
            _q("mock/balanced", 0.99),
            _q("mock/premium", 0.99),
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
    free = _entry("free-tier", input_cost=0.0, output_cost=0.0, quality_floor=0.8)
    paid = _entry("paid", input_cost=1.0, output_cost=1.0, quality_floor=0.8)
    result = select_cheapest_viable(
        _req(quality_threshold=0.7, max_cost_usd=None),
        catalog=[paid, free],
        synapses=[_q("free-tier", 0.9), _q("paid", 0.95)],
    )
    assert result.status == "selected"
    assert result.selected_model == "free-tier"
    assert result.estimated_cost_usd == 0.0
    assert result.reason == "cheapest_viable"
    assert estimate_cost_usd(free, input_tokens=500, output_tokens=200) == 0.0


@pytest.mark.asyncio
async def test_llm_dispatch_runtime_error_records_alarm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """dispatch_custom_event raises → alarm, no crash, static model still used."""
    from contextunity.core.tokens import TokenBuilder

    from contextunity.router.cortex.compiler.node_executors.llm import make_llm_node
    from contextunity.router.modules.models.types import ModelResponse, ProviderInfo

    clear_conductor_runtime_metrics()
    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    cfg.conductor.models_catalog_path = str(CATALOG_PATH)
    set_core_config(cfg)

    async def _fake_select(**kwargs: object) -> tuple[str, Any, Any]:
        from contextunity.router.conductor.resolve import resolve_conductor_policy
        from contextunity.router.conductor.types import ModelSelectionResult

        res = ModelSelectionResult(
            status="selected",
            selected_model="mock/balanced",
            estimated_cost_usd=0.001,
            reason="cheapest_viable",
            candidates=(),
            q_value_evidence=(),
            fallback_reason=None,
            task_type="llm_prompt",
            tenant_id="acme_backend",
            node_role="worker",
        )
        return "mock/balanced", res, resolve_conductor_policy()

    monkeypatch.setattr(
        "contextunity.router.conductor.runtime.select_model_runtime",
        _fake_select,
    )
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.node_executors.llm.dispatch_custom_event",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no callback manager")),
    )

    with patch(
        "contextunity.router.cortex.compiler.node_executors.llm._get_model_registry"
    ) as mock_reg:
        mock_model = AsyncMock()
        mock_model.generate.return_value = ModelResponse(
            text="ok",
            raw_provider=ProviderInfo(
                provider="mock", model_name="mock/balanced", model_key="mock/balanced"
            ),
        )
        mock_reg.return_value.create_llm.return_value = mock_model

        token = TokenBuilder().mint_root(
            user_ctx={},
            user_id="u1",
            permissions=["brain:write"],
            ttl_s=3600,
            allowed_tenants=["acme_backend"],
        )
        state = {
            "__token__": token,
            "messages": [{"role": "user", "content": "hi"}],
            "metadata": {"project_config": {}, "graph_name": "g"},
        }
        executor = make_llm_node(
            {"name": "n1", "type": "llm", "model": "openai/gpt-4o", "config": {}},
            {},
        )
        result = await executor(state, {})
        assert result is not None
        assert conductor_runtime_metrics().get("model_selection_event_dispatch_failed", 0) >= 1


@pytest.mark.asyncio
async def test_llm_dispatch_fires_on_catalog_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """catalog_missing dispatches event then fail-closes (no static fallback)."""
    from contextunity.core.tokens import TokenBuilder

    from contextunity.router.core.exceptions import RouterLLMError
    from contextunity.router.cortex.compiler.node_executors.llm import make_llm_node

    events: list[tuple[object, object]] = []

    async def _fake_select(**kwargs: object) -> tuple[None, Any, Any]:
        from contextunity.router.conductor.resolve import resolve_conductor_policy
        from contextunity.router.conductor.types import ModelSelectionResult

        res = ModelSelectionResult(
            status="rejected",
            selected_model=None,
            estimated_cost_usd=None,
            reason="catalog_missing",
            candidates=(),
            q_value_evidence=(),
            fallback_reason="catalog_missing",
            task_type="llm_prompt",
            tenant_id="acme_backend",
            node_role="worker",
            event_type="router.model.rejected",
        )
        return None, res, resolve_conductor_policy()

    monkeypatch.setattr(
        "contextunity.router.conductor.runtime.select_model_runtime",
        _fake_select,
    )
    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.node_executors.llm.dispatch_custom_event",
        lambda name, payload, **k: events.append((name, payload)),
    )

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    set_core_config(cfg)

    token = TokenBuilder().mint_root(
        user_ctx={},
        user_id="u1",
        permissions=["brain:write"],
        ttl_s=3600,
        allowed_tenants=["acme_backend"],
    )
    state = {
        "__token__": token,
        "messages": [{"role": "user", "content": "hi"}],
        "metadata": {"project_config": {}, "graph_name": "g"},
    }
    executor = make_llm_node(
        {"name": "n1", "type": "llm", "model": "openai/gpt-4o", "config": {}},
        {},
    )
    with pytest.raises(RouterLLMError, match="cost-aware model selection rejected"):
        await executor(state, {})
    assert events, "dispatch_custom_event must fire for catalog_missing before reject"
    assert any(
        (isinstance(p, dict) and p.get("reason") == "catalog_missing")
        or (isinstance(n, str) and "rejected" in n)
        for n, p in events
    )
