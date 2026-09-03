"""Fail-closed LLM dispatch tests for RouterConductor."""

from __future__ import annotations

import pytest

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.types import require_graph_state

from .conductor_fail_closed_support import install_conductor_dispatch_recorder


@pytest.mark.asyncio
async def test_llm_conductor_catalog_missing_dispatches_rejection_before_failing_closed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public node emits catalog_missing before rejecting its static model."""
    from contextunity.core.tokens import TokenBuilder

    from contextunity.router.core.exceptions import RouterLLMError
    from contextunity.router.cortex.compiler.node_executors.llm import make_llm_node

    cfg = RouterConfig()
    cfg.conductor.cost_aware_enabled = True
    events = install_conductor_dispatch_recorder(monkeypatch)
    set_core_config(cfg)
    try:
        token = TokenBuilder().mint_root(
            user_ctx={},
            user_id="u1",
            permissions=["brain:write"],
            ttl_s=3600,
            allowed_tenants=["acme_backend"],
        )
        state = require_graph_state(
            {
                "__token__": token,
                "messages": [{"role": "user", "content": "hi"}],
                "metadata": {"project_config": {}, "graph_name": "g"},
            }
        )
        executor = make_llm_node(
            {"name": "n1", "type": "llm", "model": "fixture/not-invoked", "config": {}},
            {},
        )
        with pytest.raises(
            RouterLLMError,
            match=r"cost-aware model selection rejected \(catalog_missing\); refusing static fallback",
        ):
            await executor(state, {})
        assert [(event.name, event.payload["reason"]) for event in events.events] == [
            ("router.model.rejected", "catalog_missing")
        ]
        assert events.events[0].payload["selected_model"] is None
    finally:
        reset_core_config()


pytestmark = pytest.mark.ordinary
