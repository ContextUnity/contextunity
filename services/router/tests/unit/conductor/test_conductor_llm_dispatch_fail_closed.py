"""Fail-closed LLM dispatch tests for RouterConductor."""

from __future__ import annotations

from collections.abc import AsyncIterator
from unittest.mock import patch

import pytest
from unit.conductor.conductor_fail_closed_support import (
    CATALOG_PATH,
)
from unit.conductor.conductor_fail_closed_support import (
    _clear as _clear,
)

from contextunity.router.conductor import (
    clear_conductor_runtime_metrics,
    conductor_runtime_metrics,
)
from contextunity.router.conductor.resolve import ResolvedConductorPolicy
from contextunity.router.conductor.types import ModelSelectionResult
from contextunity.router.core.config import RouterConfig, set_core_config


@pytest.mark.asyncio
async def test_llm_dispatch_runtime_error_records_alarm(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """dispatch_custom_event raises → alarm, no crash, static model still used."""
    from contextunity.core.tokens import TokenBuilder

    from contextunity.router.cortex.compiler.node_executors.llm import make_llm_node
    from contextunity.router.modules.models.base import BaseLLM
    from contextunity.router.modules.models.types import (
        FinalTextEvent,
        ModelRequest,
        ModelResponse,
        ModelStreamEvent,
        ProviderInfo,
    )

    clear_conductor_runtime_metrics()
    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    cfg.conductor.models_catalog_path = str(CATALOG_PATH)
    set_core_config(cfg)

    async def _fake_select(
        **kwargs: object,
    ) -> tuple[str, ModelSelectionResult, ResolvedConductorPolicy]:
        from contextunity.router.conductor.resolve import resolve_conductor_policy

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

        class _MockModel(BaseLLM):
            def __init__(self) -> None:
                super().__init__(provider="mock", model_name="balanced")

            async def _generate(self, request: ModelRequest) -> ModelResponse:
                _ = request
                return ModelResponse(
                    text="ok",
                    raw_provider=ProviderInfo(
                        provider="mock", model_name="balanced", model_key="mock/balanced"
                    ),
                )

            async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
                _ = request
                yield FinalTextEvent(text="")

        mock_model = _MockModel()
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

    async def _fake_select(
        **kwargs: object,
    ) -> tuple[None, ModelSelectionResult, ResolvedConductorPolicy]:
        from contextunity.router.conductor.resolve import resolve_conductor_policy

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
