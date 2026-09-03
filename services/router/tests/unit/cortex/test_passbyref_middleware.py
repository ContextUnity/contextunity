"""Unit tests for the feature-flagged PassByRef Router middleware.

Covers the no-op paths directly (flag off, non-dict result, no token/tenant)
without needing live Brain — those never call ``get_brain_client`` at all.
The actual conversion path (flag on, real write) is proven end-to-end
against a real in-process Brain in ``tests/integration_inproc/
test_passbyref_platform_tool_inproc.py``.

``enable_passbyref`` lives on the cached ``SharedConfig`` singleton
(``get_core_config()``), not a raw env var read — ``monkeypatch.setenv()``
after the singleton is already constructed has no effect, so every test here
patches the live config object's attribute directly, matching the pattern
used throughout ``tests/integration_inproc/``.
"""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.config import get_core_config

from contextunity.router.cortex.compiler.node_executors.passbyref_middleware import (
    maybe_convert_result_to_ref,
    passbyref_enabled,
)
from contextunity.router.cortex.types import GraphState, is_graph_state


def _state(**overrides: object) -> GraphState:
    base: dict[str, object] = {
        "messages": [],
        "metadata": {},
        "tenant_id": "contextmed",
        "session_id": "s1",
        "platform": "test",
        "iteration": 0,
        "max_iterations": 10,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "final_output": {},
    }
    base.update(overrides)
    if not is_graph_state(base):
        raise AssertionError("invalid test graph state")
    return base


def test_flag_off_by_default(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_core_config(), "enable_passbyref", False)
    assert passbyref_enabled() is False


def test_flag_reads_config_when_true(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_core_config(), "enable_passbyref", True)
    assert passbyref_enabled() is True


@pytest.mark.asyncio
async def test_noop_when_flag_off(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_core_config(), "enable_passbyref", False)
    result = {"data": "x" * 5000}

    output = await maybe_convert_result_to_ref(result, state=_state(), node_name="n1")

    assert output is result


@pytest.mark.asyncio
async def test_noop_when_result_is_not_a_dict(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_core_config(), "enable_passbyref", True)

    output = await maybe_convert_result_to_ref("not a dict", state=_state(), node_name="n1")

    assert output == "not a dict"


@pytest.mark.asyncio
async def test_noop_when_no_token_in_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_core_config(), "enable_passbyref", True)
    result = {"data": "x" * 5000}

    output = await maybe_convert_result_to_ref(result, state=_state(), node_name="n1")

    assert output is result


@pytest.mark.asyncio
async def test_noop_when_token_tenant_is_ambiguous(monkeypatch: pytest.MonkeyPatch):
    config = get_core_config()
    monkeypatch.setattr(config, "enable_passbyref", True)
    monkeypatch.setattr(config, "passbyref_threshold_bytes", 1)
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=("memory:write",),
        allowed_tenants=("contextmed", "other"),
        ttl_s=3600.0,
    )
    result = {"data": "x" * 5000}

    def _fail_get_brain_client(tenant_id: str, token: ContextToken) -> object:
        raise AssertionError("ambiguous tenant must not write a PassByRef record")

    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.node_executors.passbyref_middleware.get_brain_client",
        _fail_get_brain_client,
    )

    output = await maybe_convert_result_to_ref(
        result, state=_state(__token__=token, tenant_id="contextmed"), node_name="n1"
    )

    assert output is result


@pytest.mark.asyncio
async def test_noop_when_small_result_even_with_token(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(get_core_config(), "enable_passbyref", True)
    token = TokenBuilder().mint_root(
        user_ctx={}, permissions=("memory:write",), allowed_tenants=("contextmed",), ttl_s=3600.0
    )
    result = {"data": "small"}

    output = await maybe_convert_result_to_ref(
        result, state=_state(__token__=token), node_name="n1"
    )

    assert output is result


@pytest.mark.asyncio
async def test_conversion_uses_configured_passbyref_ttl(monkeypatch: pytest.MonkeyPatch):
    config = get_core_config()
    monkeypatch.setattr(config, "enable_passbyref", True)
    monkeypatch.setattr(config, "passbyref_ttl_seconds", 60)
    token = TokenBuilder().mint_root(
        user_ctx={}, permissions=("memory:write",), allowed_tenants=("contextmed",), ttl_s=3600.0
    )
    seen: dict[str, object] = {}

    class FakeBrainClient:
        async def write_blackboard(self, **kwargs: object) -> dict[str, object]:
            seen.update(kwargs)
            return {
                "id": "ref-1",
                "scope_path": kwargs["scope_path"],
                "created_at": "2026-07-04T00:00:00+00:00",
            }

    def _brain_client(tenant_id: str, token: ContextToken) -> FakeBrainClient:
        _ = tenant_id, token
        return FakeBrainClient()

    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.node_executors.passbyref_middleware.get_brain_client",
        _brain_client,
    )
    result = {"data": "x" * 5000}

    output = await maybe_convert_result_to_ref(
        result,
        state=_state(__token__=token),
        node_name="tool-node",
    )

    assert seen["ttl_seconds"] == 60
    assert isinstance(output, dict)
    assert output["memory_ref"] == "ref-1"
    assert output["expires_at"] == "2026-07-04T00:01:00+00:00"
    # Preserve provenance: graph state holds plain dicts, so the
    # router:auto_passbyref tag rides inside the envelope, and the
    # Blackboard record itself is attributed to the converting node.
    assert output["provenance"] == ["router:auto_passbyref"]
    assert seen["created_by"] == "router:auto_passbyref:tool-node"


@pytest.mark.asyncio
async def test_conversion_threshold_is_configurable(monkeypatch: pytest.MonkeyPatch):
    """Threshold defaults to 1024 but must be configurable
    (CU_PASSBYREF_THRESHOLD_BYTES -> SharedConfig.passbyref_threshold_bytes)."""
    config = get_core_config()
    monkeypatch.setattr(config, "enable_passbyref", True)
    monkeypatch.setattr(config, "passbyref_threshold_bytes", 10_000)
    token = TokenBuilder().mint_root(
        user_ctx={}, permissions=("memory:write",), allowed_tenants=("contextmed",), ttl_s=3600.0
    )

    def _fail_get_brain_client(tenant_id: str, token: ContextToken) -> object:
        raise AssertionError("below-threshold result must not touch Brain at all")

    monkeypatch.setattr(
        "contextunity.router.cortex.compiler.node_executors.passbyref_middleware.get_brain_client",
        _fail_get_brain_client,
    )
    # 5000 bytes: above the 1024 default, below the configured 10000 — must
    # stay inline, proving the configured value (not the constant) is used.
    result = {"data": "x" * 5000}

    output = await maybe_convert_result_to_ref(
        result, state=_state(__token__=token), node_name="n1"
    )

    assert output is result


pytestmark = pytest.mark.ordinary
