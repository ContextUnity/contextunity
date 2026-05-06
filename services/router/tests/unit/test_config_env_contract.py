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
    """CU_BRAIN_GRPC_URL is canonical; BRAIN_GRPC_ENDPOINT must be ignored."""
    reset_core_config()
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "cu-url")
    monkeypatch.setenv("BRAIN_GRPC_ENDPOINT", "legacy-url")

    cfg = get_core_config()

    assert cfg.brain.grpc_endpoint == "cu-url"
    reset_core_config()
