"""Tenant isolation tests for Redis memory tools.

Pins the contract: the effective tenant comes from the verified caller token,
never from the agent-supplied parameter alone, and resolution fails closed
without a token.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from contextunity.core.narrowing import await_object, object_attr
from contextunity.core.tokens import TokenBuilder
from contextunity.core.types import JsonDict, is_json_dict
from fakeredis import FakeAsyncRedis

from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.modules.providers.redis import RedisProvider
from contextunity.router.modules.tools.redis_memory import (
    retrieve_memory,
    store_memory,
)


def _mint(permissions: list[str], tenants: list[str]):
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=3600,
        allowed_tenants=tenants,
    )


async def _invoke_tool(tool: object, payload: JsonDict) -> JsonDict:
    invoke = object_attr(tool, "ainvoke")
    if not callable(invoke):
        raise TypeError("Redis memory tool has no async invoke boundary")
    result = await await_object(invoke(payload))
    if not is_json_dict(result):
        raise TypeError("Redis memory tool returned a non-object result")
    return result


@pytest.fixture
def redis_memory_boundary(monkeypatch: pytest.MonkeyPatch) -> tuple[FakeAsyncRedis, RedisProvider]:
    """Route the public provider through fakeredis at a Redis-shaped endpoint."""
    backend = FakeAsyncRedis(decode_responses=True)
    provider = RedisProvider(host="127.0.0.1", port=6380, db=8)

    def redis_at(*args: object, **kwargs: object) -> FakeAsyncRedis:
        assert args == ()
        assert kwargs == {
            "host": "127.0.0.1",
            "port": 6380,
            "db": 8,
            "password": None,
            "decode_responses": True,
        }
        return backend

    monkeypatch.setattr("contextunity.router.modules.providers.redis.redis.Redis", redis_at)
    monkeypatch.setattr(
        "contextunity.router.modules.tools.redis_memory.get_redis_provider", lambda: provider
    )
    return backend, provider


class TestTenantResolutionThroughPublicTool:
    @pytest.mark.asyncio
    async def test_fail_closed_without_token(self) -> None:
        with (
            patch("contextunity.core.authz.context.get_auth_context", return_value=None),
            patch("contextunity.router.core.context.get_current_access_token", return_value=None),
        ):
            result = await _invoke_tool(
                store_memory,
                {"key": "k", "value": "v", "session_id": "s1", "tenant_id": "tenant_a"},
            )
        assert result["success"] is False

    @pytest.mark.asyncio
    async def test_requested_tenant_must_be_allowed(self) -> None:
        token_ref = set_current_access_token(_mint(["brain:read"], ["tenant_a"]))
        try:
            with patch("contextunity.core.authz.context.get_auth_context", return_value=None):
                result = await _invoke_tool(
                    store_memory,
                    {"key": "k", "value": "v", "session_id": "s1", "tenant_id": "tenant_b"},
                )
        finally:
            reset_current_access_token(token_ref)
        assert result["success"] is False
        assert "outside token scope" in str(result.get("error", ""))

    @pytest.mark.asyncio
    async def test_empty_tenant_token_grants_nothing(self) -> None:
        token_ref = set_current_access_token(_mint(["brain:read"], []))
        try:
            with patch("contextunity.core.authz.context.get_auth_context", return_value=None):
                result = await _invoke_tool(
                    store_memory,
                    {"key": "k", "value": "v", "session_id": "s1", "tenant_id": "tenant_a"},
                )
        finally:
            reset_current_access_token(token_ref)
        assert result["success"] is False
        assert "outside token scope" in str(result.get("error", ""))

    @pytest.mark.asyncio
    async def test_multi_tenant_token_requires_explicit_tenant(
        self, redis_memory_boundary: tuple[FakeAsyncRedis, RedisProvider]
    ) -> None:
        _backend, _provider = redis_memory_boundary
        token_ref = set_current_access_token(_mint(["brain:read"], ["tenant_a", "tenant_b"]))
        try:
            with patch("contextunity.core.authz.context.get_auth_context", return_value=None):
                implicit = await _invoke_tool(
                    store_memory, {"key": "k", "value": "v", "session_id": "s1"}
                )
                explicit = await _invoke_tool(
                    store_memory,
                    {"key": "k", "value": "v", "session_id": "s1", "tenant_id": "tenant_b"},
                )
        finally:
            reset_current_access_token(token_ref)
        assert implicit["success"] is False
        assert "multiple allowed_tenants" in str(implicit.get("error", ""))
        assert explicit["success"] is True
        assert explicit["memory_key"] == "memory:tenant_b:s1:k"

    @pytest.mark.asyncio
    async def test_admin_all_token_may_name_any_tenant(
        self, redis_memory_boundary: tuple[FakeAsyncRedis, RedisProvider]
    ) -> None:
        _backend, _provider = redis_memory_boundary
        token_ref = set_current_access_token(_mint(["admin:all"], []))
        try:
            with patch("contextunity.core.authz.context.get_auth_context", return_value=None):
                explicit = await _invoke_tool(
                    store_memory,
                    {"key": "k", "value": "v", "session_id": "s1", "tenant_id": "any_tenant"},
                )
                implicit = await _invoke_tool(
                    store_memory, {"key": "k", "value": "v", "session_id": "s1"}
                )
        finally:
            reset_current_access_token(token_ref)
        assert explicit["success"] is True
        assert explicit["memory_key"] == "memory:any_tenant:s1:k"
        assert implicit["success"] is False
        assert "explicit tenant_id" in str(implicit.get("error", ""))


class TestStoreMemoryToolFailClosed:
    @pytest.mark.asyncio
    async def test_store_and_retrieve_round_trip_is_tenant_scoped_at_redis_boundary(
        self, redis_memory_boundary: tuple[FakeAsyncRedis, RedisProvider]
    ) -> None:
        backend, _provider = redis_memory_boundary
        token_ref = set_current_access_token(_mint(["brain:read"], ["tenant_a"]))
        try:
            with patch("contextunity.core.authz.context.get_auth_context", return_value=None):
                stored_a = await _invoke_tool(
                    store_memory,
                    {
                        "key": "profile",
                        "value": "alice",
                        "session_id": "session-42",
                        "ttl_seconds": 45,
                    },
                )
                retrieved_a = await _invoke_tool(
                    retrieve_memory, {"key": "profile", "session_id": "session-42"}
                )
        finally:
            reset_current_access_token(token_ref)

        tenant_a_key = "memory:tenant_a:session-42:profile"
        assert stored_a == {
            "success": True,
            "key": "profile",
            "memory_key": tenant_a_key,
            "ttl_seconds": 45,
        }
        raw_a = await backend.get(tenant_a_key)
        assert raw_a is not None
        assert json.loads(raw_a) == {
            "value": "alice",
            "session_id": "session-42",
            "tenant_id": "tenant_a",
            "timestamp": retrieved_a["timestamp"],
        }
        assert 0 < await backend.ttl(tenant_a_key) <= 45
        assert retrieved_a["success"] is True
        assert retrieved_a["found"] is True
        assert retrieved_a["key"] == "profile"
        assert retrieved_a["value"] == "alice"

        token_ref = set_current_access_token(_mint(["brain:read"], ["tenant_b"]))
        try:
            with patch("contextunity.core.authz.context.get_auth_context", return_value=None):
                stored_b = await _invoke_tool(
                    store_memory,
                    {
                        "key": "profile",
                        "value": "bob",
                        "session_id": "session-42",
                        "ttl_seconds": 45,
                    },
                )
                retrieved_b = await _invoke_tool(
                    retrieve_memory, {"key": "profile", "session_id": "session-42"}
                )
        finally:
            reset_current_access_token(token_ref)

        tenant_b_key = "memory:tenant_b:session-42:profile"
        assert stored_b["memory_key"] == tenant_b_key
        assert json.loads((await backend.get(tenant_b_key)) or "{}")["value"] == "bob"
        assert retrieved_b["value"] == "bob"
        assert retrieved_a["value"] == "alice"

    @pytest.mark.asyncio
    async def test_cross_tenant_store_refused(self):
        token_ref = set_current_access_token(_mint(["brain:read"], ["tenant_a"]))
        try:
            with patch("contextunity.core.authz.context.get_auth_context", return_value=None):
                result = await _invoke_tool(
                    store_memory,
                    {
                        "key": "k",
                        "value": "v",
                        "session_id": "s1",
                        "tenant_id": "tenant_b",
                    },
                )
        finally:
            reset_current_access_token(token_ref)
        assert result["success"] is False
        assert "outside token scope" in str(result.get("error", ""))

    @pytest.mark.asyncio
    async def test_store_without_any_token_refused(self):
        with (
            patch("contextunity.core.authz.context.get_auth_context", return_value=None),
            patch("contextunity.router.core.context.get_current_access_token", return_value=None),
        ):
            result = await _invoke_tool(
                store_memory, {"key": "k", "value": "v", "session_id": "s1"}
            )
        assert result["success"] is False


pytestmark = pytest.mark.ordinary
