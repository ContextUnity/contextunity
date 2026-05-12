"""Tests for contextunity.core.security module."""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

os.environ["CU_PROJECT_SECRET"] = "test_secret"
from contextunity.core.permissions import Permissions
from contextunity.core.security import (
    ServicePermissionInterceptor,
    check_permission,
)
from contextunity.core.token_utils import (
    build_verifier_backend_from_token_string,
    extract_and_verify_token_from_http_request,
    serialize_token,
    verify_token_string,
)
from contextunity.core.tokens import ContextToken

# ── check_permission ────────────────────────────────────────────


class TestCheckPermission:
    """Tests for check_permission helper."""

    def test_direct_permission_allowed(self):
        token = ContextToken(
            token_id="t1",
            permissions=(Permissions.BRAIN_READ,),
        )
        assert check_permission(token, Permissions.BRAIN_READ) is None

    def test_missing_permission_denied(self):
        token = ContextToken(
            token_id="t2",
            permissions=(Permissions.BRAIN_READ,),
        )
        result = check_permission(token, Permissions.BRAIN_WRITE)
        assert result is not None
        assert "missing permission" in result

    def test_inheritance_expansion_allowed(self):
        """zero:anonymize should imply zero:deanonymize via inheritance."""
        token = ContextToken(
            token_id="t3",
            permissions=(Permissions.ZERO_ANONYMIZE,),
        )
        assert check_permission(token, Permissions.ZERO_ANONYMIZE) is None
        assert check_permission(token, Permissions.ZERO_DEANONYMIZE) is None

    def test_tenant_allowed(self):
        token = ContextToken(
            token_id="t4",
            permissions=(Permissions.BRAIN_READ,),
            allowed_tenants=("tenant-a",),
        )
        assert check_permission(token, Permissions.BRAIN_READ, tenant_id="tenant-a") is None

    def test_tenant_denied(self):
        token = ContextToken(
            token_id="t5",
            permissions=(Permissions.BRAIN_READ,),
            allowed_tenants=("tenant-a",),
        )
        result = check_permission(token, Permissions.BRAIN_READ, tenant_id="tenant-b")
        assert result is not None
        assert "tenant access denied" in result


class TestHttpTokenVerification:
    """Tests for verified HTTP token extraction helpers."""

    def test_build_verifier_backend_from_token_string_uses_project_secret(self, monkeypatch):
        from contextunity.core.signing import HmacBackend

        backend = HmacBackend("test_proj", "test_secret")
        token = ContextToken(
            token_id="http-token",
            permissions=(Permissions.BRAIN_READ,),
            allowed_tenants=("tenant-a",),
        )
        token_str = serialize_token(token, backend=backend)

        monkeypatch.setattr(
            "contextunity.core.discovery.get_project_key",
            lambda project_id, **kwargs: {"project_secret": "test_secret"},
        )

        verifier = build_verifier_backend_from_token_string(token_str)
        assert verifier is not None
        verified = verify_token_string(token_str, verifier)
        assert verified is not None
        assert verified.token_id == token.token_id

    def test_extract_and_verify_token_from_http_request(self, monkeypatch):
        from contextunity.core.signing import HmacBackend

        backend = HmacBackend("test_proj", "test_secret")
        token = ContextToken(
            token_id="http-token",
            permissions=(Permissions.BRAIN_READ,),
            allowed_tenants=("tenant-a",),
        )
        token_str = serialize_token(token, backend=backend)
        request = SimpleNamespace(
            META={"HTTP_AUTHORIZATION": f"Bearer {token_str}"},
            headers={},
        )

        monkeypatch.setattr(
            "contextunity.core.token_utils.http.build_verifier_backend_from_token_string",
            lambda *args, **kwargs: backend,
        )

        verified = extract_and_verify_token_from_http_request(request)
        assert verified is not None
        assert verified.token_id == token.token_id


# ── ServicePermissionInterceptor ────────────────────────────────

# Test RPC map
_TEST_RPC_MAP = {
    "Search": Permissions.BRAIN_READ,
    "IngestDocument": Permissions.BRAIN_WRITE,
}


def _make_handler_call_details(method: str, metadata: list | None = None):
    """Create a mock HandlerCallDetails."""
    mock = MagicMock()
    mock.method = method
    mock.invocation_metadata = metadata or []
    return mock


def _make_token_metadata(token: ContextToken) -> list[tuple[str, str]]:
    """Serialize a token and return it as gRPC metadata."""
    from contextunity.core.signing import HmacBackend

    backend = HmacBackend("test_proj", "test_secret")
    token_str = serialize_token(token, backend=backend)
    return [("authorization", f"Bearer {token_str}")]


class TestServicePermissionInterceptor:
    """Tests for the unified ServicePermissionInterceptor."""

    @pytest.fixture(autouse=True)
    def mock_get_project_key(self, monkeypatch):
        def _mock_get_project_key(project_id, **kwargs):
            return {"project_secret": "test_secret"}

        monkeypatch.setattr("contextunity.core.discovery.get_project_key", _mock_get_project_key)

    @pytest.mark.asyncio
    async def test_health_check_skipped(self):
        """Health check RPCs bypass security even when enforced."""
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        async def _continuation(details):
            return "handler"

        details = _make_handler_call_details("/grpc.health.v1.Health/Check")
        result = await interceptor.intercept_service(_continuation, details)
        assert result == "handler"

    @pytest.mark.asyncio
    async def test_reflection_skipped(self):
        """Reflection RPCs bypass security."""
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        async def _continuation(details):
            return "handler"

        details = _make_handler_call_details("/grpc.reflection.v1.ServerReflection/ServerReflectionInfo")
        result = await interceptor.intercept_service(_continuation, details)
        assert result == "handler"

    @pytest.mark.asyncio
    async def test_unmapped_rpc_denied(self):
        """Unknown/unmapped RPC → PERMISSION_DENIED (fail-closed)."""
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        token = ContextToken(token_id="t1", permissions=(Permissions.BRAIN_READ,))
        metadata = _make_token_metadata(token)

        async def _continuation(details):
            return "handler"

        details = _make_handler_call_details("/test.Service/UnknownRPC", metadata)
        result = await interceptor.intercept_service(_continuation, details)
        # Returns a handler that will abort with PERMISSION_DENIED
        assert result is not None
        assert result != "handler"

    @pytest.mark.asyncio
    async def test_no_token_unauthenticated(self):
        """No token in metadata → UNAUTHENTICATED."""
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        async def _continuation(details):
            return "handler"

        details = _make_handler_call_details("/test.Service/Search", [])
        result = await interceptor.intercept_service(_continuation, details)
        # Returns handler that will abort
        assert result is not None
        assert result != "handler"

    @pytest.mark.asyncio
    async def test_valid_token_allowed(self):
        """Valid token with correct permission → passes through."""
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        token = ContextToken(token_id="valid", permissions=(Permissions.BRAIN_READ,))
        metadata = _make_token_metadata(token)

        async def _continuation(details):
            return "handler"

        details = _make_handler_call_details("/test.Service/Search", metadata)
        result = await interceptor.intercept_service(_continuation, details)
        assert result == "handler"

    @pytest.mark.asyncio
    async def test_wrong_permission_denied(self):
        """Token with wrong permission → PERMISSION_DENIED."""
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        # Token has only trace:write, but Search requires brain:read
        token = ContextToken(token_id="wrong", permissions=(Permissions.TRACE_WRITE,))
        metadata = _make_token_metadata(token)

        async def _continuation(details):
            return "handler"

        details = _make_handler_call_details("/test.Service/Search", metadata)
        result = await interceptor.intercept_service(_continuation, details)
        assert result is not None
        assert result != "handler"

    @pytest.mark.asyncio
    async def test_inherited_permission_allowed(self):
        """Token with zero:anonymize → allowed for zero:deanonymize via inheritance."""
        # Use a Zero RPC map for this test
        zero_rpc_map = {"Deanonymize": Permissions.ZERO_DEANONYMIZE}
        interceptor = ServicePermissionInterceptor(
            zero_rpc_map,
            service_name="Test",
        )

        # Token has zero:anonymize which implies zero:deanonymize
        token = ContextToken(token_id="inherited", permissions=(Permissions.ZERO_ANONYMIZE,))
        metadata = _make_token_metadata(token)

        async def _continuation(details):
            return "handler"

        details = _make_handler_call_details("/test.Service/Deanonymize", metadata)
        result = await interceptor.intercept_service(_continuation, details)
        assert result == "handler"

    def test_constructor_defaults(self):
        """Default constructor values."""
        interceptor = ServicePermissionInterceptor({})
        assert interceptor._service_name == "Service"
        assert interceptor._rpc_map == {}

    @pytest.mark.asyncio
    async def test_expired_token_denied(self):
        """Token with exp_unix in the past → UNAUTHENTICATED."""
        import time

        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        # Create a token that expired 10 seconds ago
        token = ContextToken(
            token_id="expired",
            permissions=(Permissions.BRAIN_READ,),
            exp_unix=time.time() - 10,
        )
        metadata = _make_token_metadata(token)

        async def _continuation(details):
            return "handler"

        details = _make_handler_call_details("/test.Service/Search", metadata)
        result = await interceptor.intercept_service(_continuation, details)
        # Should be denied — expired token
        assert result is not None
        assert result != "handler"

    @pytest.mark.asyncio
    async def test_valid_ttl_token_allowed(self):
        """Token with exp_unix in the future → allowed."""
        import time

        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        # Create a token that expires in 1 hour
        token = ContextToken(
            token_id="valid-ttl",
            permissions=(Permissions.BRAIN_READ,),
            exp_unix=time.time() + 3600,
        )
        metadata = _make_token_metadata(token)

        async def _continuation(details):
            return "handler"

        details = _make_handler_call_details("/test.Service/Search", metadata)
        result = await interceptor.intercept_service(_continuation, details)
        assert result == "handler"

    @pytest.mark.asyncio
    async def test_revoked_token_denied(self, monkeypatch):
        """Revoked tokens must be rejected before permission checks."""
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        class _FakeRedis:
            async def exists(self, key: str):
                return 1

            async def aclose(self):
                return None

        monkeypatch.setattr(
            "redis.asyncio.from_url",
            lambda *args, **kwargs: _FakeRedis(),
        )
        from contextunity.core.config import get_core_config

        config = get_core_config()
        monkeypatch.setattr(config.redis, "url", "redis://localhost:6379/0")

        token = ContextToken(
            token_id="revoked",
            permissions=(Permissions.BRAIN_READ,),
            revocation_id="rev-123",
        )
        metadata = _make_token_metadata(token)

        async def _continuation(details):
            return "handler"

        details = _make_handler_call_details("/test.Service/Search", metadata)
        result = await interceptor.intercept_service(_continuation, details)
        assert result is not None
        assert result != "handler"

    @pytest.mark.asyncio
    async def test_revocation_fails_closed_without_redis_url(self, monkeypatch):
        """Tokens with revocation_id must be denied if redis_url is unset.

        Revocation is a security primitive; an unconfigured store is an
        operator error, not a licence to bypass the check.
        """
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        from contextunity.core.config import get_core_config

        config = get_core_config()
        monkeypatch.setattr(config.redis, "url", "")

        token = ContextToken(
            token_id="revocable",
            permissions=(Permissions.BRAIN_READ,),
            revocation_id="rev-missing-redis",
        )
        assert await interceptor._is_token_revoked(token) is True

    @pytest.mark.asyncio
    async def test_revocation_fails_closed_on_redis_error(self, monkeypatch):
        """Redis errors (connection refused, transport) must fail closed."""
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        class _BrokenRedis:
            async def exists(self, key: str):
                raise ConnectionError("redis unreachable")

            async def aclose(self):
                return None

        monkeypatch.setattr(
            "redis.asyncio.from_url",
            lambda *args, **kwargs: _BrokenRedis(),
        )
        from contextunity.core.config import get_core_config

        config = get_core_config()
        monkeypatch.setattr(config.redis, "url", "redis://localhost:6379/0")

        token = ContextToken(
            token_id="revocable",
            permissions=(Permissions.BRAIN_READ,),
            revocation_id="rev-redis-down",
        )
        assert await interceptor._is_token_revoked(token) is True

    @pytest.mark.asyncio
    async def test_revocation_fails_closed_on_timeout(self, monkeypatch):
        """Revocation store timeouts must fail closed (prefer deny over allow)."""
        import asyncio as _asyncio

        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        class _HangingRedis:
            async def exists(self, key: str):
                await _asyncio.sleep(10)
                return 0

            async def aclose(self):
                return None

        monkeypatch.setattr(
            "redis.asyncio.from_url",
            lambda *args, **kwargs: _HangingRedis(),
        )
        from contextunity.core.config import get_core_config

        config = get_core_config()
        monkeypatch.setattr(config.redis, "url", "redis://localhost:6379/0")

        token = ContextToken(
            token_id="revocable",
            permissions=(Permissions.BRAIN_READ,),
            revocation_id="rev-timeout",
        )

        async def _fast_wait_for(coro, timeout):
            if hasattr(coro, "close"):
                coro.close()
            raise _asyncio.TimeoutError()

        monkeypatch.setattr("asyncio.wait_for", _fast_wait_for)

        assert await interceptor._is_token_revoked(token) is True

    @pytest.mark.asyncio
    async def test_revocation_skips_tokens_without_revocation_id(self, monkeypatch):
        """Tokens without revocation_id are non-revocable and must pass."""
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        from contextunity.core.config import get_core_config

        config = get_core_config()
        monkeypatch.setattr(config.redis, "url", "")

        token = ContextToken(
            token_id="non-revocable",
            permissions=(Permissions.BRAIN_READ,),
            revocation_id=None,
        )
        assert await interceptor._is_token_revoked(token) is False


# ── HMAC Fallback Semantics (ProjectStore Unification Phase 6) ──


class TestHmacFallbackSemantics:
    """Verify HMAC secret resolution in _build_verifier_backend.

    After ProjectStore unification, the contract is:
      - No key_data at all → CU_PROJECT_SECRET dev fallback (single env escape hatch)
      - key_data exists with project_secret → use it (ProjectStore is source of truth)
      - key_data exists WITHOUT project_secret → reject (no silent env fallback)
    """

    @pytest.mark.asyncio
    async def test_no_project_record_falls_back_to_env_secret(self, monkeypatch):
        """Unregistered project → CU_PROJECT_SECRET dev fallback still works."""
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        # get_project_key returns None (project not registered)
        monkeypatch.setattr(
            "contextunity.core.discovery.get_project_key",
            lambda project_id, **kwargs: None,
        )

        # CU_PROJECT_SECRET is set
        from contextunity.core.config import get_core_config

        config = get_core_config()
        monkeypatch.setattr(config.security, "project_secret", "dev-secret-123")

        # kid format: project_id:key_version
        token_str = "unregistered-proj:hmac-v1.fakepayload.fakesig"
        backend = await interceptor._build_verifier_backend(token_str)

        assert backend is not None
        from contextunity.core.signing import HmacBackend

        assert isinstance(backend, HmacBackend)

    @pytest.mark.asyncio
    async def test_registered_project_uses_stored_secret(self, monkeypatch):
        """Registered project with project_secret → verifies through ProjectStore."""
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        monkeypatch.setattr(
            "contextunity.core.discovery.get_project_key",
            lambda project_id, **kwargs: {"project_secret": "stored-secret-abc"},
        )

        token_str = "my-project:hmac-v1.fakepayload.fakesig"
        backend = await interceptor._build_verifier_backend(token_str)

        assert backend is not None
        from contextunity.core.signing import HmacBackend

        assert isinstance(backend, HmacBackend)

    @pytest.mark.asyncio
    async def test_registered_project_without_secret_does_not_fallback_to_env(self, monkeypatch):
        """Registered project WITHOUT project_secret → reject, no env fallback.

        This is the key behavioral change from Phase 6: when the ProjectStore
        has the project registered but it has no HMAC secret (e.g. Ed25519-only
        project), the interceptor must NOT silently fall back to CU_PROJECT_SECRET.
        """
        interceptor = ServicePermissionInterceptor(
            _TEST_RPC_MAP,
            service_name="Test",
        )

        # ProjectStore returns key_data but WITHOUT project_secret
        monkeypatch.setattr(
            "contextunity.core.discovery.get_project_key",
            lambda project_id, **kwargs: {"public_key_b64": "some-pub-key"},
        )

        # CU_PROJECT_SECRET IS set — but should NOT be used
        from contextunity.core.config import get_core_config

        config = get_core_config()
        monkeypatch.setattr(config.security, "project_secret", "should-not-be-used")

        # HMAC token for a registered project that has no HMAC secret
        token_str = "registered-proj:hmac-v1.fakepayload.fakesig"
        backend = await interceptor._build_verifier_backend(token_str)

        # Must be None — no silent fallback
        assert backend is None
