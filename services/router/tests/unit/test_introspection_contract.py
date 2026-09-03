"""Tests for IntrospectRegistrations wire sanitizers (server-side)."""

from __future__ import annotations

import pytest

from contextunity.router.service.introspection_contract import (
    sanitize_introspection_policy,
)


def test_sanitize_policy_uses_router_wire_keys() -> None:
    raw: dict[str, object] = {
        "models": {
            "llm": {"default": "gpt-test", "fallback": ["gpt-backup"]},
            "embeddings": {"default": "embed-model"},
        },
    }
    policy = sanitize_introspection_policy(raw)
    assert policy.get("default_llm") == "gpt-test"
    assert policy.get("fallback_llms") == ["gpt-backup"]
    assert policy.get("default_embeddings") == "embed-model"
    assert set(policy) == {"default_llm", "fallback_llms", "default_embeddings"}


pytestmark = pytest.mark.contract
