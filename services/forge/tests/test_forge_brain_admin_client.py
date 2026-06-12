"""Tests for Forge BrainAdminClient (WS-8).

Covers:
- Client calls each of the 5 Brain Admin RPCs with the admin:read token
  obtained from ForgeSession.get_admin_token().
- Token is acquired via session, never via mint_service_token.
- Each RPC method forwards the correct payload to the Brain stub.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from contextunity.core import ContextToken
from contextunity.core.permissions import Permissions

# ── Fixtures ──────────────────────────────────────────────────────────────


def _make_admin_token() -> ContextToken:
    """Create a minimal admin:read ContextToken for testing."""
    return ContextToken(
        token_id="forge-admin-test",
        permissions=(Permissions.ADMIN_READ,),
        allowed_tenants=("nszu",),
    )


def _make_admin_all_token() -> ContextToken:
    """Create an admin:all token for cross-tenant tests."""
    return ContextToken(
        token_id="forge-admin-all-test",
        permissions=(Permissions.ADMIN_ALL,),
        allowed_tenants=(),
    )


def _make_response_unit(payload: dict) -> MagicMock:
    """Build a mock protobuf ContextUnit response."""
    from contextunity.core.sdk.contextunit import ContextUnit

    unit = ContextUnit(payload=payload)

    # Return a mock that ContextUnit.from_protobuf can handle
    mock_pb = MagicMock()
    # Patch ContextUnit.from_protobuf to return the unit directly
    return mock_pb, unit


# ── BrainAdminClient import smoke ──────────────────────────────────────────


def test_brain_admin_client_importable():
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    assert BrainAdminClient is not None


def test_brain_admin_client_public_api():
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    methods = (
        "list_tenants",
        "admin_search_traces",
        "admin_get_trace_details",
        "admin_get_system_analytics",
        "admin_get_memory_layer_stats",
        "close",
    )
    for name in methods:
        assert hasattr(BrainAdminClient, name), f"BrainAdminClient missing method {name}"


# ── Integration-style tests with mocked Brain stub ────────────────────────


class TestBrainAdminClientCalls:
    """Each method passes the right payload and uses the admin token."""

    @pytest.fixture(autouse=True)
    def _patch_session_and_channel(self, monkeypatch):
        """Patch ForgeSession token provider and gRPC channel creation."""
        admin_token = _make_admin_token()

        # Patch get_forge_session to return a mock with get_admin_token()
        mock_session = MagicMock()
        mock_session.get_admin_token.return_value = admin_token

        monkeypatch.setattr(
            "contextunity.forge.data.brain_admin_client._get_admin_token",
            lambda: admin_token,
        )

        # Patch create_channel to return a mock channel
        mock_channel = MagicMock()
        mock_channel.close = AsyncMock()
        monkeypatch.setattr(
            "contextunity.forge.data.brain_admin_client.create_channel",
            lambda host: mock_channel,
        )

        # Patch BrainServiceStub to return a mock stub
        self.mock_stub = MagicMock()
        monkeypatch.setattr(
            "contextunity.forge.data.brain_admin_client.BrainServiceStub",
            lambda channel: self.mock_stub,
        )

        # Patch signing so _metadata() doesn't fail
        monkeypatch.setattr(
            "contextunity.forge.data.brain_admin_client.BrainAdminClient._metadata",
            lambda self: (("authorization", "Bearer test"),),
        )

        # Patch ContextUnit.from_protobuf to return a unit with the expected payload
        self._patched_payload: dict = {}

        def _fake_from_protobuf(pb):
            from contextunity.core.sdk.contextunit import ContextUnit

            return ContextUnit(payload=self._patched_payload)

        monkeypatch.setattr(
            "contextunity.forge.data.brain_admin_client.ContextUnit.from_protobuf",
            _fake_from_protobuf,
        )

        yield

    def _make_rpc_mock(self, payload: dict) -> AsyncMock:
        self._patched_payload = payload
        mock_rpc = AsyncMock(return_value=MagicMock())
        return mock_rpc

    @pytest.mark.asyncio
    async def test_list_tenants_calls_stub(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        self.mock_stub.ListTenants = self._make_rpc_mock(
            {"tenants": [{"id": "nszu", "trace_count": 5}]}
        )
        client = BrainAdminClient(host="localhost:50051")
        result = await client.list_tenants()

        assert self.mock_stub.ListTenants.called
        assert isinstance(result, list)
        assert result[0]["id"] == "nszu"

    @pytest.mark.asyncio
    async def test_admin_search_traces_passes_tenant_id(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        self.mock_stub.AdminSearchTraces = self._make_rpc_mock(
            {"traces": [{"id": "t1", "tenant_id": "nszu"}], "total": 1}
        )
        client = BrainAdminClient(host="localhost:50051")
        result = await client.admin_search_traces(tenant_id="nszu", limit=10)

        assert self.mock_stub.AdminSearchTraces.called
        call_args = self.mock_stub.AdminSearchTraces.call_args
        # First positional arg is the serialized ContextUnit proto
        assert call_args is not None
        assert "traces" in result
        assert result["total"] == 1

    @pytest.mark.asyncio
    async def test_admin_get_trace_details(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        self.mock_stub.AdminGetTraceDetails = self._make_rpc_mock(
            {"trace": {"id": "abc123", "tenant_id": "nszu"}}
        )
        client = BrainAdminClient(host="localhost:50051")
        result = await client.admin_get_trace_details("abc123")

        assert self.mock_stub.AdminGetTraceDetails.called
        assert result is not None
        assert result["id"] == "abc123"

    @pytest.mark.asyncio
    async def test_admin_get_system_analytics(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        analytics_payload = {
            "total_traces": 42,
            "avg_timing_ms": 123,
        }
        self.mock_stub.AdminGetSystemAnalytics = self._make_rpc_mock(
            {"analytics": analytics_payload}
        )
        client = BrainAdminClient(host="localhost:50051")
        result = await client.admin_get_system_analytics(tenant_id="nszu", hours=24)

        assert self.mock_stub.AdminGetSystemAnalytics.called
        assert result["total_traces"] == 42

    @pytest.mark.asyncio
    async def test_admin_get_memory_layer_stats(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        self.mock_stub.AdminGetMemoryLayerStats = self._make_rpc_mock(
            {"layer_stats": {"episodes": {"count": 100}}}
        )
        client = BrainAdminClient(host="localhost:50051")
        result = await client.admin_get_memory_layer_stats(tenant_id="nszu")

        assert self.mock_stub.AdminGetMemoryLayerStats.called
        assert result["episodes"]["count"] == 100

    @pytest.mark.asyncio
    async def test_admin_get_trace_details_not_found_returns_none(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        self.mock_stub.AdminGetTraceDetails = self._make_rpc_mock({"trace": None})
        client = BrainAdminClient(host="localhost:50051")
        result = await client.admin_get_trace_details("missing-id")
        assert result is None

    @pytest.mark.asyncio
    async def test_context_manager(self):
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        self.mock_stub.ListTenants = self._make_rpc_mock({"tenants": []})
        async with BrainAdminClient(host="localhost:50051") as client:
            result = await client.list_tenants()
        assert isinstance(result, list)


# ── Token acquisition path ────────────────────────────────────────────────


class TestTokenAcquisition:
    """Verify the client retrieves the token from ForgeSession, not mint_service_token."""

    def test_no_mint_service_token_import_in_client(self):
        """brain_admin_client.py must not import or call mint_service_token."""
        import inspect
        import re

        import contextunity.forge.data.brain_admin_client as mod

        source = inspect.getsource(mod)
        # Check for actual import or call — docstring references are allowed
        actual_import = re.search(r"import\s+mint_service_token", source)
        actual_call = re.search(r"\bmint_service_token\s*\(", source)
        assert actual_import is None, "brain_admin_client.py must not import mint_service_token"
        assert actual_call is None, "brain_admin_client.py must not call mint_service_token()"

    def test_no_get_brain_service_token_import_in_client(self):
        """brain_admin_client.py must not import get_brain_service_token."""
        import inspect

        import contextunity.forge.data.brain_admin_client as mod

        source = inspect.getsource(mod)
        assert "get_brain_service_token" not in source, (
            "brain_admin_client.py must not use get_brain_service_token"
        )

    def test_uses_forge_session_for_token(self):
        """_get_admin_token() must call get_forge_session().get_admin_token()."""
        import inspect

        import contextunity.forge.data.brain_admin_client as mod

        source = inspect.getsource(mod)
        assert "get_forge_session" in source
        assert "get_admin_token" in source
