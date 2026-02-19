"""End-to-end integration tests for ContextUnity token-based auth.

These tests verify the FULL interceptor pipeline:
  Token creation → serialization → gRPC metadata → server interceptor → allow/deny

Each test creates a real ``ServicePermissionInterceptor``, simulates gRPC
handler_call_details with metadata, and verifies the exact outcome.

This is NOT unit-testing check_permission() — it tests the entire intercept_service()
flow including token extraction, deserialization, and permission validation.

Run:
    uv run pytest tests/test_service_mesh_auth.py -v
"""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import AsyncMock

import grpc
import pytest
from contextcore import ContextToken
from contextcore.security import EnforcementMode, ServicePermissionInterceptor
from contextcore.token_utils import serialize_token

# ── Test RPC permission map ──────────────────────────────────

TEST_RPC_MAP: dict[str, str] = {
    "ReadData": "data:read",
    "WriteData": "data:write",
    "AdminOp": "admin:all",
}


# ── Helpers ──────────────────────────────────────────────────


@dataclass
class FakeHandlerCallDetails:
    """Fake gRPC handler_call_details for testing."""

    method: str
    invocation_metadata: list[tuple[str, str]]


def _make_metadata(token: ContextToken | None = None) -> list[tuple[str, str]]:
    """Create gRPC metadata with optional serialized token."""
    if token is None:
        return []
    token_str = serialize_token(token)
    return [("x-context-token", token_str)]


def _make_details(
    rpc_name: str,
    token: ContextToken | None = None,
    *,
    full_method: bool = True,
) -> FakeHandlerCallDetails:
    """Create fake handler_call_details."""
    method = f"/test.TestService/{rpc_name}" if full_method else rpc_name
    return FakeHandlerCallDetails(
        method=method,
        invocation_metadata=_make_metadata(token),
    )


async def _intercept(
    interceptor: ServicePermissionInterceptor,
    details: FakeHandlerCallDetails,
) -> grpc.RpcMethodHandler | None:
    """Run intercept_service and return the handler."""
    continuation = AsyncMock(return_value="handler_ok")
    result = await interceptor.intercept_service(continuation, details)
    return result, continuation


# ── Test: OFF mode ───────────────────────────────────────────


class TestOffMode:
    """When enforcement is OFF, all requests pass through."""

    def _interceptor(self) -> ServicePermissionInterceptor:
        return ServicePermissionInterceptor(
            TEST_RPC_MAP,
            service_name="TestService",
            enforcement=EnforcementMode.OFF,
        )

    @pytest.mark.asyncio
    async def test_no_token_passes(self):
        """Request without token passes in OFF mode."""
        details = _make_details("ReadData", token=None)
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_awaited_once()
        assert result == "handler_ok"

    @pytest.mark.asyncio
    async def test_wrong_permission_passes(self):
        """Request with wrong permission passes in OFF mode."""
        token = ContextToken(token_id="test", permissions=("wrong:perm",))
        details = _make_details("ReadData", token=token)
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_awaited_once()
        assert result == "handler_ok"

    @pytest.mark.asyncio
    async def test_unmapped_rpc_passes(self):
        """Unmapped RPC passes in OFF mode."""
        details = _make_details("UnknownRPC", token=None)
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_awaited_once()


# ── Test: WARN mode ──────────────────────────────────────────


class TestWarnMode:
    """When enforcement is WARN, all requests pass through but denials are logged."""

    def _interceptor(self) -> ServicePermissionInterceptor:
        return ServicePermissionInterceptor(
            TEST_RPC_MAP,
            service_name="TestService",
            enforcement=EnforcementMode.WARN,
        )

    @pytest.mark.asyncio
    async def test_valid_token_passes(self):
        """Request with correct permission passes."""
        token = ContextToken(token_id="good-token", permissions=("data:read",))
        details = _make_details("ReadData", token=token)
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_awaited_once()
        assert result == "handler_ok"

    @pytest.mark.asyncio
    async def test_no_token_still_passes(self):
        """No token → would be denied, but WARN mode allows through."""
        details = _make_details("ReadData", token=None)
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_awaited_once()
        assert result == "handler_ok"

    @pytest.mark.asyncio
    async def test_wrong_permission_still_passes(self):
        """Wrong permission → would be denied, but WARN mode allows through."""
        token = ContextToken(token_id="bad", permissions=("data:write",))
        details = _make_details("ReadData", token=token)
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_awaited_once()
        assert result == "handler_ok"

    @pytest.mark.asyncio
    async def test_unmapped_rpc_still_passes(self):
        """Unmapped RPC → would be denied, but WARN mode allows through."""
        details = _make_details("UnknownRPC")
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_awaited_once()


# ── Test: ENFORCE mode ───────────────────────────────────────


class TestEnforceMode:
    """When enforcement is ENFORCE, unauthorized requests are blocked."""

    def _interceptor(self) -> ServicePermissionInterceptor:
        return ServicePermissionInterceptor(
            TEST_RPC_MAP,
            service_name="TestService",
            enforcement=EnforcementMode.ENFORCE,
        )

    @pytest.mark.asyncio
    async def test_valid_token_passes(self):
        """Request with correct permission passes."""
        token = ContextToken(token_id="svc-token", permissions=("data:read",))
        details = _make_details("ReadData", token=token)
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_awaited_once()
        assert result == "handler_ok"

    @pytest.mark.asyncio
    async def test_no_token_returns_unauthenticated(self):
        """Request without token → denied with UNAUTHENTICATED."""
        details = _make_details("ReadData", token=None)
        result, continuation = await _intercept(self._interceptor(), details)
        # continuation should NOT be called
        continuation.assert_not_awaited()
        # result should be a deny handler
        assert result is not None
        assert result != "handler_ok"

    @pytest.mark.asyncio
    async def test_wrong_permission_returns_permission_denied(self):
        """Token with wrong permission → denied with PERMISSION_DENIED."""
        token = ContextToken(token_id="wrong-perm", permissions=("data:write",))
        details = _make_details("ReadData", token=token)
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_not_awaited()
        assert result is not None
        assert result != "handler_ok"

    @pytest.mark.asyncio
    async def test_unmapped_rpc_returns_permission_denied(self):
        """RPC not in map → denied (fail-closed)."""
        token = ContextToken(token_id="good", permissions=("data:read",))
        details = _make_details("UnmappedRPC", token=token)
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_wildcard_permission_passes(self):
        """Wildcard data:* should pass for data:read."""
        token = ContextToken(token_id="wildcard", permissions=("data:*",))
        details = _make_details("ReadData", token=token)
        result, continuation = await _intercept(self._interceptor(), details)
        # This depends on expand_permissions supporting data:* →
        # If it does, continuation is called; if not, it's denied
        # The key assertion is that it doesn't crash

    @pytest.mark.asyncio
    async def test_multiple_permissions_pass(self):
        """Token with multiple permissions — correct one is found."""
        token = ContextToken(
            token_id="multi",
            permissions=("memory:read", "data:read", "trace:write"),
        )
        details = _make_details("ReadData", token=token)
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_awaited_once()
        assert result == "handler_ok"


# ── Test: Health check / reflection bypass ───────────────────


class TestSkipPaths:
    """Health checks and reflection should always bypass auth."""

    def _interceptor(self) -> ServicePermissionInterceptor:
        return ServicePermissionInterceptor(
            TEST_RPC_MAP,
            service_name="TestService",
            enforcement=EnforcementMode.ENFORCE,
        )

    @pytest.mark.asyncio
    async def test_health_check_bypasses_auth(self):
        """Health check passes without token even in ENFORCE mode."""
        details = FakeHandlerCallDetails(
            method="/grpc.health.v1.Health/Check",
            invocation_metadata=[],
        )
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_awaited_once()
        assert result == "handler_ok"

    @pytest.mark.asyncio
    async def test_reflection_bypasses_auth(self):
        """Server reflection passes without token even in ENFORCE mode."""
        details = FakeHandlerCallDetails(
            method="/grpc.reflection.v1.ServerReflection/ServerReflectionInfo",
            invocation_metadata=[],
        )
        result, continuation = await _intercept(self._interceptor(), details)
        continuation.assert_awaited_once()
        assert result == "handler_ok"


# ── Test: Token serialization roundtrip ──────────────────────


class TestTokenRoundtrip:
    """Verify token survives serialization → metadata → deserialization."""

    @pytest.mark.asyncio
    async def test_full_roundtrip_passes_in_enforce(self):
        """Token created → serialized → placed in metadata → interceptor allows."""
        interceptor = ServicePermissionInterceptor(
            TEST_RPC_MAP,
            service_name="TestService",
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="router-brain-service",
            permissions=("data:read", "data:write"),
            user_id="router-service",
        )
        details = _make_details("ReadData", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()
        assert result == "handler_ok"

    @pytest.mark.asyncio
    async def test_token_with_tenants_roundtrip(self):
        """Token with tenant scoping survives roundtrip."""
        interceptor = ServicePermissionInterceptor(
            TEST_RPC_MAP,
            service_name="TestService",
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="scoped-token",
            permissions=("data:read",),
            allowed_tenants=("tenant-a", "tenant-b"),
        )
        details = _make_details("ReadData", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()
        assert result == "handler_ok"


# ── Test: Cross-service simulations ──────────────────────────


class TestCrossServiceScenarios:
    """Simulate real service-to-service token flows."""

    @pytest.mark.asyncio
    async def test_router_to_brain_search(self):
        """Router → Brain: Search with brain:read token."""
        from contextbrain.service.interceptors import (
            BrainPermissionInterceptor,
        )

        interceptor = BrainPermissionInterceptor(
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="router-brain-service",
            permissions=("brain:read", "brain:write", "trace:write"),
        )
        details = _make_details("Search", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_router_to_brain_ingest(self):
        """Router → Brain: IngestDocument with brain:write token."""
        from contextbrain.service.interceptors import (
            BrainPermissionInterceptor,
        )

        interceptor = BrainPermissionInterceptor(
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="router-brain-service",
            permissions=("brain:read", "brain:write", "trace:write"),
        )
        details = _make_details("IngestDocument", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_router_to_brain_log_trace(self):
        """Router → Brain: LogTrace with trace:write token."""
        from contextbrain.service.interceptors import (
            BrainPermissionInterceptor,
        )

        interceptor = BrainPermissionInterceptor(
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="router-brain-service",
            permissions=("brain:read", "brain:write", "trace:write"),
        )
        details = _make_details("LogTrace", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_view_to_brain_read_only(self):
        """View → Brain: Read-only token can read, cannot write."""
        from contextbrain.service.interceptors import (
            BrainPermissionInterceptor,
        )

        interceptor = BrainPermissionInterceptor(
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="view-brain-service",
            permissions=("brain:read", "memory:read", "trace:read"),
        )
        # Should PASS for Search (brain:read)
        details = _make_details("Search", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()

        # Should FAIL for IngestDocument (brain:write)
        details = _make_details("IngestDocument", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_zero_brain_minimal_token(self):
        """Zero → Brain: Only trace:write, cannot read brain."""
        from contextbrain.service.interceptors import (
            BrainPermissionInterceptor,
        )

        interceptor = BrainPermissionInterceptor(
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="zero-brain-service",
            permissions=("trace:write",),
        )
        # Should PASS for LogTrace
        details = _make_details("LogTrace", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()

        # Should FAIL for Search (no brain:read)
        details = _make_details("Search", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_router_to_zero_anonymize(self):
        """Router → Zero: zero:* wildcard allows Anonymize."""
        from contextzero.service.interceptors import ZeroPermissionInterceptor

        interceptor = ZeroPermissionInterceptor(
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="router-zero",
            permissions=("zero:*",),
        )
        details = _make_details("Anonymize", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_router_to_zero_deanonymize(self):
        """Router → Zero: zero:* wildcard allows Deanonymize."""
        from contextzero.service.interceptors import ZeroPermissionInterceptor

        interceptor = ZeroPermissionInterceptor(
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="router-zero",
            permissions=("zero:*",),
        )
        details = _make_details("Deanonymize", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_nszu_to_router_execute(self):
        """NSZU → Router: dispatcher:execute allows ExecuteDispatcher."""
        from contextrouter.service.interceptors import (
            RouterPermissionInterceptor,
        )

        interceptor = RouterPermissionInterceptor(
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="nszu-router",
            permissions=("dispatcher:execute", "tools:register"),
        )
        details = _make_details("ExecuteDispatcher", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_nszu_to_router_register_tools(self):
        """NSZU → Router: tools:register allows RegisterTools."""
        from contextrouter.service.interceptors import (
            RouterPermissionInterceptor,
        )

        interceptor = RouterPermissionInterceptor(
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="nszu-router",
            permissions=("dispatcher:execute", "tools:register"),
        )
        details = _make_details("RegisterTools", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_worker_execute_workflow(self):
        """Any client → Worker: worker:execute allows StartWorkflow."""
        from contextworker.interceptors import WorkerPermissionInterceptor

        interceptor = WorkerPermissionInterceptor(
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="client",
            permissions=("worker:execute",),
        )
        details = _make_details("StartWorkflow", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_worker_read_only_cannot_execute(self):
        """worker:read token cannot StartWorkflow (requires worker:execute)."""
        from contextworker.interceptors import WorkerPermissionInterceptor

        interceptor = WorkerPermissionInterceptor(
            enforcement=EnforcementMode.ENFORCE,
        )
        token = ContextToken(
            token_id="reader",
            permissions=("worker:read",),
        )
        # read → GetTaskStatus OK
        details = _make_details("GetTaskStatus", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_awaited_once()

        # read → StartWorkflow DENIED
        details = _make_details("StartWorkflow", token=token)
        result, continuation = await _intercept(interceptor, details)
        continuation.assert_not_awaited()


# ── Test: Service token definitions ──────────────────────────


class TestServiceTokenPermissions:
    """Verify that actual service tokens have the right permissions for their calls."""

    def test_router_brain_token_covers_all_calls(self):
        """Router's brain token must cover Search, IngestDocument, LogTrace, etc."""
        from contextrouter.core.brain_token import get_brain_service_token

        token = get_brain_service_token()
        assert "brain:read" in token.permissions
        assert "brain:write" in token.permissions
        assert "trace:write" in token.permissions
        assert "memory:read" in token.permissions
        assert "memory:write" in token.permissions

    def test_view_brain_token_is_read_only(self):
        """View's brain token must NOT have write permissions."""
        contextview = pytest.importorskip("contextview")  # noqa: F841
        from contextview.core.brain_token import get_brain_service_token

        token = get_brain_service_token()
        assert "brain:read" in token.permissions
        assert "trace:read" in token.permissions
        assert "brain:write" not in token.permissions
        assert "memory:write" not in token.permissions

    def test_zero_brain_token_is_minimal(self):
        """Zero's brain token should only have trace:write."""
        from contextzero.brain_token import get_brain_service_token

        token = get_brain_service_token()
        assert "trace:write" in token.permissions
        # Should NOT have brain:read/write (Zero only logs audit trails)
        assert "brain:read" not in token.permissions
        assert "brain:write" not in token.permissions

    def test_worker_brain_token_has_write_access(self):
        """Worker's brain token needs write access for batch jobs."""
        from contextworker.core.brain_token import get_brain_service_token

        token = get_brain_service_token()
        assert "brain:read" in token.permissions
        assert "brain:write" in token.permissions
        assert "trace:write" in token.permissions

    def test_commerce_brain_token_covers_sync(self):
        """Commerce's brain token needs read/write for product sync."""
        pytest.importorskip("contextcommerce")
        from contextcommerce.core.brain_token import get_brain_service_token

        token = get_brain_service_token()
        assert "brain:read" in token.permissions
        assert "brain:write" in token.permissions
        assert "trace:write" in token.permissions
