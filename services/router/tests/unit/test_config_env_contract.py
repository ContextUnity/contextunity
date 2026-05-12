"""Router config environment contract regressions."""

from __future__ import annotations

from contextunity.router.core.config import get_core_config, reset_core_config


def test_router_nested_env_overrides_do_not_wipe_siblings(monkeypatch):
    """List-style computed env overrides must preserve sibling model keys."""
    reset_core_config()
    monkeypatch.setenv("CU_ROUTER_DEFAULT_LLM", "my-model")
    monkeypatch.setenv("CU_ROUTER_FALLBACK_LLMS", "a,b")

    cfg = get_core_config()

    assert cfg.models.default_llm == "my-model"
    assert cfg.models.fallback_llms == ["a", "b"]
    reset_core_config()


def test_router_brain_grpc_url_is_canonical(monkeypatch):
    """CU_BRAIN_GRPC_URL sets brain_url in SharedConfig (core factory)."""
    from contextunity.core.config import get_core_config as get_shared_config
    from contextunity.core.config import reset_core_config as reset_shared_config

    reset_core_config()
    reset_shared_config()
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "cu-url")

    shared = get_shared_config()
    assert shared.brain_url == "cu-url"

    reset_core_config()
    reset_shared_config()
