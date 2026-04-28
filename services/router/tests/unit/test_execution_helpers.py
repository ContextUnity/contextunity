"""Tests for shared Router execution helpers."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core.tokens import ContextToken

from contextunity.router.service.mixins.execution import helpers as execution_helpers


class _DummyAutoTracer:
    def get_token_usage(self):
        return {}

    def get_nested_steps(self):
        return []

    def get_tool_calls_summary(self):
        return []


@pytest.mark.asyncio
async def test_log_execution_trace_uses_effective_token_user_id(monkeypatch):
    """Brain trace payload user_id must match the forwarded request token user_id."""
    captured: dict = {}

    async def _fake_trace(**kwargs):
        captured.update(kwargs)
        return {"success": True, "trace_id": "tr-1"}

    monkeypatch.setattr(
        "contextunity.router.modules.tools.brain_trace_tools.log_execution_trace.coroutine",
        _fake_trace,
    )

    token = ContextToken(
        token_id="request-token",
        permissions=("trace:write",),
        allowed_tenants=("tenant-a",),
        user_id="dev",
    )

    await execution_helpers.log_execution_trace(
        auto_tracer=_DummyAutoTracer(),
        result={},
        token=token,
        tenant_id="tenant-a",
        params=SimpleNamespace(agent_id="agent-a"),
        metadata={"session_id": "s1", "platform": "grpc"},
        effective_user_id="dev",
        graph_name="main",
        wall_ms=10,
        last_user_msg="hi",
        guard_result=None,
        execution_input={"messages": [{"role": "user", "content": "hi"}]},
    )

    assert captured["user_id"] == "dev"
    assert captured["metadata"]["user_id"] == "dev"


@pytest.mark.asyncio
async def test_log_execution_trace_uses_platform_for_unbound_tokens(monkeypatch):
    """Unbound service tokens keep the explicit platform sandbox identity."""
    captured: dict = {}

    async def _fake_trace(**kwargs):
        captured.update(kwargs)
        return {"success": True, "trace_id": "tr-1"}

    monkeypatch.setattr(
        "contextunity.router.modules.tools.brain_trace_tools.log_execution_trace.coroutine",
        _fake_trace,
    )

    await execution_helpers.log_execution_trace(
        auto_tracer=_DummyAutoTracer(),
        result={},
        token=ContextToken(token_id="service-token", permissions=("trace:write",)),
        tenant_id="tenant-a",
        params=SimpleNamespace(agent_id="agent-a"),
        metadata={"session_id": "s1", "platform": "grpc"},
        effective_user_id=None,
        graph_name="main",
        wall_ms=10,
        last_user_msg="",
        guard_result=None,
        execution_input={},
    )

    assert captured["user_id"] == "platform"
    assert captured["metadata"]["user_id"] == "platform"
