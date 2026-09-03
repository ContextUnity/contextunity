"""Tenant and permission contracts through public Brain admin tools."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass, field

import pytest
from contextunity.core import sdk as core_sdk
from contextunity.core.exceptions import SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import ContextUnitPayload, JsonDict

from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.modules.tools.brain_admin_tools import (
    get_analytics_summary,
    list_platform_tenants,
    query_traces,
)


def _mint(permissions: list[str], tenants: list[str]) -> ContextToken:
    return TokenBuilder().mint_root(
        user_ctx={}, permissions=permissions, ttl_s=3600, allowed_tenants=tenants
    )


@dataclass
class BrainAdminBoundary:
    """Typed fake at the public Brain SDK constructor boundary."""

    tenants: list[JsonDict] = field(default_factory=lambda: [{"id": "tenant_a", "trace_count": 1}])
    trace_requests: list[tuple[str | None, str | None, int | None, int, int]] = field(
        default_factory=list
    )
    summary_requests: list[tuple[str | None, int | None]] = field(default_factory=list)
    client_tokens: list[ContextToken] = field(default_factory=list)

    def connect(self, *, host: str, token: ContextToken) -> BrainAdminClient:
        assert host
        self.client_tokens.append(token)
        return BrainAdminClient(self)


@dataclass
class BrainAdminClient:
    boundary: BrainAdminBoundary

    async def admin_search_traces(
        self,
        *,
        tenant_id: str | None,
        agent_id: str | None,
        hours: int | None,
        limit: int,
        offset: int,
    ) -> ContextUnitPayload:
        self.boundary.trace_requests.append((tenant_id, agent_id, hours, limit, offset))
        return {"traces": []}

    async def get_analytics_summary(self, *, tenant_id: str | None, hours: int | None) -> JsonDict:
        self.boundary.summary_requests.append((tenant_id, hours))
        return {"total_traces": 3}

    async def list_tenants(self) -> list[JsonDict]:
        return self.boundary.tenants


@contextmanager
def _caller(token: ContextToken) -> Generator[None, None, None]:
    token_ref = set_current_access_token(token)
    try:
        yield
    finally:
        reset_current_access_token(token_ref)


@pytest.fixture
def brain_admin(monkeypatch: pytest.MonkeyPatch) -> BrainAdminBoundary:
    boundary = BrainAdminBoundary()
    monkeypatch.setattr(core_sdk, "BrainClient", boundary.connect)
    return boundary


@pytest.mark.asyncio
async def test_public_query_traces_fails_closed_without_token(
    brain_admin: BrainAdminBoundary,
) -> None:
    _ = brain_admin
    with pytest.raises(SecurityError):
        await query_traces.ainvoke({"tenant_id": "tenant_a"})


@pytest.mark.asyncio
async def test_public_query_traces_rejects_empty_tenant_scope(
    brain_admin: BrainAdminBoundary,
) -> None:
    _ = brain_admin
    with _caller(_mint([Permissions.ADMIN_READ], [])):
        with pytest.raises(SecurityError, match="outside token scope"):
            await query_traces.ainvoke({"tenant_id": "tenant_a"})


@pytest.mark.asyncio
async def test_public_query_traces_rejects_cross_tenant_scope(
    brain_admin: BrainAdminBoundary,
) -> None:
    _ = brain_admin
    with _caller(_mint([Permissions.ADMIN_READ], ["tenant_a"])):
        with pytest.raises(SecurityError, match="outside token scope"):
            await query_traces.ainvoke({"tenant_id": "tenant_b"})


@pytest.mark.asyncio
async def test_public_query_traces_keeps_admin_all_unscoped(
    brain_admin: BrainAdminBoundary,
) -> None:
    with _caller(_mint([Permissions.ADMIN_ALL], [])):
        assert await query_traces.ainvoke({}) == {"traces": []}

    assert brain_admin.trace_requests == [(None, None, 24, 50, 0)]


@pytest.mark.asyncio
async def test_public_query_traces_allows_admin_all_named_tenant(
    brain_admin: BrainAdminBoundary,
) -> None:
    with _caller(_mint([Permissions.ADMIN_ALL], [])):
        assert await query_traces.ainvoke({"tenant_id": "any_tenant"}) == {"traces": []}

    assert brain_admin.trace_requests == [("any_tenant", None, 24, 50, 0)]


@pytest.mark.asyncio
async def test_public_query_traces_requires_admin_read(brain_admin: BrainAdminBoundary) -> None:
    _ = brain_admin
    with _caller(_mint([Permissions.BRAIN_READ], ["tenant_a"])):
        with pytest.raises(SecurityError, match="admin:read"):
            await query_traces.ainvoke({"tenant_id": "tenant_a"})


@pytest.mark.asyncio
async def test_public_list_platform_tenants_returns_sdk_result(
    brain_admin: BrainAdminBoundary,
) -> None:
    with _caller(_mint([Permissions.ADMIN_READ], ["tenant_a"])):
        result = await list_platform_tenants.ainvoke({})

    assert result == [{"id": "tenant_a", "trace_count": 1}]
    assert [token.allowed_tenants for token in brain_admin.client_tokens] == [("tenant_a",)]


@pytest.mark.asyncio
async def test_public_analytics_summary_resolves_token_tenant(
    brain_admin: BrainAdminBoundary,
) -> None:
    with _caller(_mint([Permissions.ADMIN_READ], ["tenant_a"])):
        result = await get_analytics_summary.ainvoke({"tenant_id": None, "hours": 24})

    assert result == {"total_traces": 3}
    assert brain_admin.summary_requests == [("tenant_a", 24)]


pytestmark = pytest.mark.ordinary
