"""Tests for contextunity.core.security — interceptor, permission, and token seams."""

from __future__ import annotations

import asyncio
import logging
import os
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import NamedTuple

import grpc
import pytest
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    get_auth_context,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.config import get_core_config
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.grpc_metadata import invocation_metadata_as_dict
from contextunity.core.permissions import Permissions
from contextunity.core.security import (
    ServicePermissionInterceptor,
    backend_resolver,
    check_permission,
    mask_token_id,
)
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import (
    build_verifier_backend_from_token_string,
    extract_and_verify_token_from_grpc_metadata,
    extract_and_verify_token_from_http_request,
    serialize_token,
    verify_token_string,
)
from contextunity.core.tokens import ContextToken, PlatformBound, ProjectBinding, ProjectBound, TokenKind
from contextunity.core.types import is_object_iterable, is_object_pair
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

os.environ["CU_PLATFORM_SECRET"] = "test_secret"

_TEST_RPC_MAP = {
    "SearchCells": Permissions.BRAIN_READ,
    "IngestDocument": Permissions.BRAIN_WRITE,
}
_METADATA_KINDS = ("list", "tuple", "aio_metadata")


@pytest.fixture(autouse=True)
def _platform_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the cached security config so HMAC sign/verify share one secret."""
    security = get_core_config().security
    monkeypatch.setattr(security, "platform_secret", "test_secret")
    monkeypatch.setattr(security, "project_secret", "")


_PLATFORM_SECRET_FIXTURE = _platform_secret


def _enable_redis_for_revocation(
    monkeypatch: pytest.MonkeyPatch,
    *,
    url: str = "redis://localhost:6379/0",
) -> None:
    redis = get_core_config().redis
    monkeypatch.setattr(redis, "enabled", True)
    monkeypatch.setattr(redis, "url", url)


class _CallDetailsBase(NamedTuple):
    method: str
    invocation_metadata: tuple[tuple[str, str | bytes], ...]


class _CallDetails(_CallDetailsBase, grpc.HandlerCallDetails):
    pass


def _details(method: str, metadata: object | None = None) -> grpc.HandlerCallDetails:
    pairs: list[tuple[str, str | bytes]] = []
    if is_object_iterable(metadata):
        for entry in metadata:
            if not is_object_pair(entry):
                continue
            key, value = entry
            if isinstance(key, str) and isinstance(value, (str, bytes)):
                pairs.append((key, value))
    return _CallDetails(method, tuple(pairs))


class _AbortContext:
    def __init__(self) -> None:
        self.code: object | None = None
        self.details: str | None = None

    def set_trailing_metadata(self, metadata: tuple[tuple[str, str], ...]) -> None:
        del metadata

    async def abort(self, code: object, details: str) -> None:
        self.code = code
        self.details = details

    def set_code(self, code: object) -> None:
        self.code = code

    def set_details(self, details: str) -> None:
        self.details = details

    def invocation_metadata(self) -> list[tuple[str, str | bytes]]:
        return []


async def _ok(_request: object, _context: object) -> bytes:
    return b"ok"


_PASSTHROUGH: grpc.RpcMethodHandler[object, object] = grpc.unary_unary_rpc_method_handler(_ok)


async def _continuation(_details: object) -> grpc.RpcMethodHandler[object, object]:
    return _PASSTHROUGH


def _hmac_backend() -> HmacBackend:
    return HmacBackend("test_proj", "test_secret")


def _token_metadata(token: ContextToken) -> list[tuple[str, str]]:
    return [("authorization", f"Bearer {serialize_token(token, backend=_hmac_backend())}")]


def _as_metadata_container(pairs: list[tuple[str, str]], kind: str) -> object:
    if kind == "list":
        return list(pairs)
    if kind == "tuple":
        return tuple(pairs)
    if kind == "aio_metadata":
        return grpc.aio.Metadata(*pairs)
    raise ValueError(f"unknown metadata kind: {kind}")


def _interceptor(*, shield_url: str | None = None) -> ServicePermissionInterceptor:
    return ServicePermissionInterceptor(_TEST_RPC_MAP, service_name="Test", shield_url=shield_url)


async def _intercept(
    interceptor: ServicePermissionInterceptor,
    method: str,
    metadata: object | None = None,
) -> object:
    handler: object = await interceptor.intercept_service(_continuation, _details(method, metadata))
    return handler


async def _assert_denied(
    handler: object,
    *,
    code: grpc.StatusCode,
    reason: str,
) -> None:
    assert handler is not None
    assert handler is not _PASSTHROUGH
    unary_obj: object = getattr(handler, "unary_unary", None)
    assert callable(unary_obj)
    unary: Callable[..., object] = unary_obj
    ctx = _AbortContext()
    result = unary(None, ctx)
    if isinstance(result, Awaitable):
        await result
    assert ctx.code == code
    assert ctx.details is not None
    assert reason in ctx.details


class _FakeRedis:
    """One Redis stand-in for revocation exists/get/timeout/error paths."""

    def __init__(
        self,
        *,
        revoked: frozenset[str] = frozenset(),
        epochs: dict[str, str] | None = None,
        exists_error: BaseException | None = None,
        hang: asyncio.Event | None = None,
    ) -> None:
        self._revoked = revoked
        self._epochs = epochs or {}
        self._exists_error = exists_error
        self._hang = hang

    async def exists(self, key: str) -> int:
        if self._hang is not None:
            await self._hang.wait()
        if self._exists_error is not None:
            raise self._exists_error
        suffix = key.rsplit(":", 1)[-1]
        return 1 if key in self._revoked or suffix in self._revoked else 0

    async def get(self, key: str) -> str | None:
        if self._hang is not None:
            await self._hang.wait()
        return self._epochs.get(key)

    async def aclose(self) -> None:
        return None


def _patch_redis(monkeypatch: pytest.MonkeyPatch, client: _FakeRedis) -> None:
    def _from_url(*_args: object, **_kwargs: object) -> _FakeRedis:
        return client

    monkeypatch.setattr("redis.asyncio.from_url", _from_url)


def _explode_redis(*_args: object, **_kwargs: object) -> _FakeRedis:
    raise AssertionError("must not connect to redis")


class TestCheckPermission:
    def test_direct_permission_allowed(self) -> None:
        token = ContextToken(token_id="t1", permissions=(Permissions.BRAIN_READ,))
        assert check_permission(token, Permissions.BRAIN_READ) is None

    def test_missing_permission_denied(self) -> None:
        token = ContextToken(token_id="t2", permissions=(Permissions.BRAIN_READ,))
        result = check_permission(token, Permissions.BRAIN_WRITE)
        assert result is not None
        assert "missing permission" in result

    def test_inheritance_expansion_allowed(self) -> None:
        token = ContextToken(token_id="t3", permissions=(Permissions.PRIVACY_ANONYMIZE,))
        assert check_permission(token, Permissions.PRIVACY_ANONYMIZE) is None
        assert check_permission(token, Permissions.PRIVACY_CHECK_PII) is None
        assert check_permission(token, Permissions.PRIVACY_DEANONYMIZE) is not None

    def test_tenant_allowed(self) -> None:
        token = ContextToken(
            token_id="t4",
            permissions=(Permissions.BRAIN_READ,),
            allowed_tenants=("tenant-a",),
        )
        assert check_permission(token, Permissions.BRAIN_READ, tenant_id="tenant-a") is None

    def test_tenant_denied(self) -> None:
        token = ContextToken(
            token_id="t5",
            permissions=(Permissions.BRAIN_READ,),
            allowed_tenants=("tenant-a",),
        )
        result = check_permission(token, Permissions.BRAIN_READ, tenant_id="tenant-b")
        assert result is not None
        assert "tenant access denied" in result


class TestMaskTokenId:
    def test_none_or_empty(self) -> None:
        assert mask_token_id(None) == "<none>"
        assert mask_token_id("") == "<none>"
        assert mask_token_id("   ") == "<none>"

    def test_short_id_returned_as_is(self) -> None:
        assert mask_token_id("expired") == "expired"
        assert mask_token_id("token-1") == "token-1"

    def test_long_id_masked_to_ends(self) -> None:
        tid = "JFXYN_co0T5xPglUl9UmRyGo6Nv8vtixeNGu51MwbWI"
        masked = mask_token_id(tid)
        assert masked.startswith(tid[:4])
        assert masked.endswith(tid[-4:])
        assert "\u2026" in masked
        assert tid[4:-4] not in masked


class TestHttpTokenVerification:
    def test_build_verifier_backend_from_token_string_uses_platform_secret(self) -> None:
        token = ContextToken(
            token_id="http-token",
            permissions=(Permissions.BRAIN_READ,),
            allowed_tenants=("tenant-a",),
        )
        token_str = serialize_token(token, backend=_hmac_backend())
        verifier = build_verifier_backend_from_token_string(token_str)
        assert verifier is not None
        verified = verify_token_string(token_str, verifier)
        assert verified is not None
        assert verified.token_id == token.token_id

    def test_extract_and_verify_token_from_http_request(self) -> None:
        token = ContextToken(
            token_id="http-token",
            permissions=(Permissions.BRAIN_READ,),
            allowed_tenants=("tenant-a",),
        )
        token_str = serialize_token(token, backend=_hmac_backend())

        class _HttpRequest:
            META = {"HTTP_AUTHORIZATION": f"Bearer {token_str}"}
            headers: dict[str, str] = {}

        verified = extract_and_verify_token_from_http_request(_HttpRequest())
        assert verified is not None
        assert verified.token_id == token.token_id

    @pytest.mark.parametrize("entrypoint", ["verify_string", "http_header", "http_context_token", "grpc_metadata"])
    @pytest.mark.parametrize(("exp_offset", "accepted"), [(3600.0, True), (-10.0, False)], ids=["fresh", "expired"])
    def test_verification_helpers_reject_expired_tokens(
        self, entrypoint: str, exp_offset: float, accepted: bool
    ) -> None:
        token = ContextToken(
            token_id="exp-token",
            permissions=(Permissions.BRAIN_READ,),
            allowed_tenants=("tenant-a",),
            exp_unix=time.time() + exp_offset,
        )
        token_str = serialize_token(token, backend=_hmac_backend())

        class _HttpRequest:
            META = {"HTTP_AUTHORIZATION": f"Bearer {token_str}"}
            headers: dict[str, str] = {}

        class _HttpRequestWithAttachedToken:
            META: dict[str, str] = {}
            headers: dict[str, str] = {}
            context_token = token

        class _GrpcContext:
            def invocation_metadata(self) -> list[tuple[str, str]]:
                return [("authorization", f"Bearer {token_str}")]

        if entrypoint == "verify_string":
            verified = verify_token_string(token_str, _hmac_backend())
        elif entrypoint == "http_header":
            verified = extract_and_verify_token_from_http_request(_HttpRequest())
        elif entrypoint == "http_context_token":
            verified = extract_and_verify_token_from_http_request(_HttpRequestWithAttachedToken())
        else:
            verified = extract_and_verify_token_from_grpc_metadata(_GrpcContext(), _hmac_backend())

        assert (verified is not None) is accepted
        if accepted:
            assert verified is not None
            assert verified.token_id == "exp-token"


class TestServicePermissionInterceptor:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("metadata_kind", _METADATA_KINDS)
    async def test_session_key_refresh_failure_does_not_log_untrusted_parts(
        self,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
        metadata_kind: str,
    ) -> None:
        from contextunity.core.security import backend_resolver

        shield_url = "shield:50054"
        token_str = "project-canary:session-key-canary.payload-canary.signature-canary"
        canaries = (
            "project-canary",
            "session-key-canary",
            "payload-canary",
            "signature-canary",
            "retry-exception-canary",
        )
        cached = HmacBackend("project-canary", "test_secret", kid="session-key-canary")

        async def fail_key_refresh(*_args: object, **_kwargs: object) -> tuple[str, str]:
            raise RuntimeError("retry-exception-canary")

        backend_resolver.reset_session_verifier_cache()
        backend_resolver.cache_session_verifier(
            shield_url=shield_url,
            kid="project-canary:session-key-canary",
            backend=cached,
        )
        monkeypatch.setattr(
            "contextunity.core.token_utils.fetch_project_public_key_async",
            fail_key_refresh,
        )
        metadata = _as_metadata_container(
            [("authorization", f"Bearer {token_str}")],
            metadata_kind,
        )
        caplog.set_level(logging.DEBUG)

        try:
            handler = await _intercept(
                _interceptor(shield_url=shield_url),
                "/test.Service/SearchCells",
                metadata,
            )
        finally:
            backend_resolver.reset_session_verifier_cache()

        await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="invalid token")
        assert token_str not in caplog.text
        for canary in canaries:
            assert canary not in caplog.text

    @pytest.mark.asyncio
    @pytest.mark.parametrize("metadata_kind", _METADATA_KINDS)
    @pytest.mark.parametrize(
        ("token_str", "canaries"),
        [
            (
                "legacy-kid-canary.payload-canary",
                ("legacy-kid-canary", "payload-canary"),
            ),
            (
                "project-canary:unsupported-key-canary.payload-canary.signature-canary",
                (
                    "project-canary",
                    "unsupported-key-canary",
                    "payload-canary",
                    "signature-canary",
                ),
            ),
            (
                "project-canary:hmac-001.payload-canary.signature-canary",
                (
                    "project-canary",
                    "payload-canary",
                    "signature-canary",
                ),
            ),
        ],
    )
    async def test_preverification_token_rejection_does_not_log_untrusted_parts(
        self,
        caplog: pytest.LogCaptureFixture,
        metadata_kind: str,
        token_str: str,
        canaries: tuple[str, ...],
    ) -> None:
        metadata = _as_metadata_container(
            [("authorization", f"Bearer {token_str}")],
            metadata_kind,
        )
        caplog.set_level(logging.INFO)

        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", metadata)

        await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="invalid token")
        assert token_str not in caplog.text
        for canary in canaries:
            assert canary not in caplog.text

    @pytest.mark.asyncio
    @pytest.mark.parametrize("metadata_kind", _METADATA_KINDS)
    async def test_parseable_invalid_token_logs_only_unverified_identity(
        self,
        caplog: pytest.LogCaptureFixture,
        metadata_kind: str,
    ) -> None:
        token = ContextToken(
            token_id="untrusted-token-id",
            permissions=(Permissions.BRAIN_READ,),
            allowed_tenants=("untrusted-tenant",),
            agent_id="untrusted-agent",
        )
        serialized = serialize_token(token, backend=_hmac_backend())
        invalid_token = serialized[:-1] + ("A" if serialized[-1] != "A" else "B")
        metadata = _as_metadata_container(
            [("authorization", f"Bearer {invalid_token}")],
            metadata_kind,
        )
        caplog.set_level(logging.INFO)

        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", metadata)

        await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="invalid token")
        assert "caller=unverified" in caplog.text
        assert "untrusted-agent" not in caplog.text
        assert "untrusted-tenant" not in caplog.text
        assert "untrusted-token-id" not in caplog.text

    @pytest.mark.asyncio
    async def test_local_platform_hmac_is_fail_closed_by_default(self) -> None:
        interceptor = _interceptor(shield_url="shield:50054")
        token = ContextToken(token_id="hmac-shield", permissions=(Permissions.BRAIN_READ,))
        handler = await _intercept(interceptor, "/test.Service/SearchCells", _token_metadata(token))
        await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="invalid token")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "method",
        [
            "/grpc.health.v1.Health/Check",
            "/grpc.reflection.v1.ServerReflection/ServerReflectionInfo",
        ],
        ids=["health", "reflection"],
    )
    async def test_health_check_skipped(self, method: str) -> None:
        handler = await _intercept(_interceptor(), method)
        assert handler is _PASSTHROUGH

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("method", "token", "expected_reason", "expected_code"),
        [
            (
                "/test.Service/UnknownRPC",
                ContextToken(token_id="t1", permissions=(Permissions.BRAIN_READ,)),
                "RPC not mapped to permission",
                grpc.StatusCode.PERMISSION_DENIED,
            ),
            (
                "/test.Service/SearchCells",
                None,
                "no token",
                grpc.StatusCode.UNAUTHENTICATED,
            ),
            (
                "/test.Service/SearchCells",
                ContextToken(token_id="wrong", permissions=(Permissions.TRACE_WRITE,)),
                "missing permission: brain:read",
                grpc.StatusCode.PERMISSION_DENIED,
            ),
            (
                "/test.Service/SearchCells",
                ContextToken(
                    token_id="expired",
                    permissions=(Permissions.BRAIN_READ,),
                    exp_unix=time.time() - 10,
                ),
                "token expired",
                grpc.StatusCode.UNAUTHENTICATED,
            ),
        ],
        ids=["unmapped-rpc", "no-token", "wrong-permission", "expired"],
    )
    async def test_denial_returns_grpc_handler(
        self,
        method: str,
        token: ContextToken | None,
        expected_reason: str,
        expected_code: grpc.StatusCode,
    ) -> None:
        metadata = _token_metadata(token) if token is not None else []
        handler = await _intercept(_interceptor(), method, metadata)
        await _assert_denied(handler, code=expected_code, reason=expected_reason)

    @pytest.mark.asyncio
    async def test_denied_request_does_not_retain_ambient_auth_context(self) -> None:
        ambient_token = ContextToken(token_id="ambient", permissions=(Permissions.BRAIN_READ,))
        denied_token = ContextToken(token_id="wrong", permissions=(Permissions.TRACE_WRITE,))
        set_auth_context(VerifiedAuthContext.from_token(ambient_token, "ambient-token"))

        try:
            handler = await _intercept(
                _interceptor(),
                "/test.Service/SearchCells",
                _token_metadata(denied_token),
            )
            await _assert_denied(
                handler,
                code=grpc.StatusCode.PERMISSION_DENIED,
                reason="missing permission: brain:read",
            )
            assert get_auth_context() is None
        finally:
            reset_auth_context()

    @pytest.mark.asyncio
    async def test_valid_token_allowed(self) -> None:
        token = ContextToken(token_id="valid", permissions=(Permissions.BRAIN_READ,))
        handler = await _intercept(
            _interceptor(),
            "/test.Service/SearchCells",
            tuple(_token_metadata(token)),
        )
        assert handler is _PASSTHROUGH

    @pytest.mark.asyncio
    async def test_inherited_permission_allowed(self) -> None:
        interceptor = ServicePermissionInterceptor(
            {"CheckPii": Permissions.PRIVACY_CHECK_PII},
            service_name="Test",
        )
        token = ContextToken(token_id="inherited", permissions=(Permissions.PRIVACY_ANONYMIZE,))
        handler = await _intercept(interceptor, "/test.Service/CheckPii", _token_metadata(token))
        assert handler is _PASSTHROUGH

    @pytest.mark.asyncio
    async def test_valid_ttl_token_allowed(self) -> None:
        token = ContextToken(
            token_id="valid-ttl",
            permissions=(Permissions.BRAIN_READ,),
            exp_unix=time.time() + 3600,
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        assert handler is _PASSTHROUGH

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("revocation_id", "expect_denied"),
        [("rev-123", True), ("rev-456", False)],
        ids=["revoked", "active"],
    )
    async def test_token_revocation_checks(
        self,
        monkeypatch: pytest.MonkeyPatch,
        revocation_id: str,
        expect_denied: bool,
    ) -> None:
        _patch_redis(monkeypatch, _FakeRedis(revoked=frozenset({"rev-123"})))
        _enable_redis_for_revocation(monkeypatch)
        token = ContextToken(
            token_id="revocable",
            permissions=(Permissions.BRAIN_READ,),
            revocation_id=revocation_id,
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        if expect_denied:
            await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="token revoked")
        else:
            assert handler is _PASSTHROUGH

    @pytest.mark.asyncio
    async def test_revocation_fails_closed_without_redis_url(self, monkeypatch: pytest.MonkeyPatch) -> None:
        config = get_core_config()
        monkeypatch.setattr(config.redis, "url", "")
        monkeypatch.setattr(config.redis, "enabled", False)
        monkeypatch.setattr(config, "local_mode", False)
        token = ContextToken(
            token_id="revocable",
            permissions=(Permissions.BRAIN_READ,),
            revocation_id="rev-missing-redis",
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="token revoked")

    @pytest.mark.asyncio
    async def test_revocation_skipped_in_local_mode_without_redis(self, monkeypatch: pytest.MonkeyPatch) -> None:
        config = get_core_config()
        monkeypatch.setattr(config.redis, "url", "")
        monkeypatch.setattr(config.redis, "enabled", False)
        monkeypatch.setattr(config, "local_mode", True)
        token = ContextToken(
            token_id="local-dev",
            permissions=(Permissions.BRAIN_READ,),
            revocation_id="rev-local-skip",
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        assert handler is _PASSTHROUGH

    @pytest.mark.asyncio
    async def test_revocation_fails_closed_on_redis_error(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_redis(monkeypatch, _FakeRedis(exists_error=ConnectionError("redis unreachable")))
        _enable_redis_for_revocation(monkeypatch)
        token = ContextToken(
            token_id="revocable",
            permissions=(Permissions.BRAIN_READ,),
            revocation_id="rev-redis-down",
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="token revoked")

    @pytest.mark.asyncio
    async def test_revocation_fails_closed_on_timeout(self, monkeypatch: pytest.MonkeyPatch) -> None:
        hang = asyncio.Event()
        _patch_redis(monkeypatch, _FakeRedis(hang=hang))
        _enable_redis_for_revocation(monkeypatch)
        token = ContextToken(
            token_id="revocable",
            permissions=(Permissions.BRAIN_READ,),
            revocation_id="rev-timeout",
        )
        try:
            handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
            await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="token revoked")
        finally:
            hang.set()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "token",
        [
            ContextToken(token_id="non-revocable", permissions=(Permissions.BRAIN_READ,), revocation_id=None),
            ContextToken(token_id="not-a-session-token-id", permissions=(Permissions.BRAIN_READ,)),
        ],
        ids=["no-revocation-id", "non-session"],
    )
    async def test_revocation_skips_tokens_without_revocation_id(
        self,
        monkeypatch: pytest.MonkeyPatch,
        token: ContextToken,
    ) -> None:
        monkeypatch.setattr("redis.asyncio.from_url", _explode_redis)
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        assert handler is _PASSTHROUGH

    @pytest.mark.asyncio
    async def test_revocation_epoch_check_blocks_stale_session_token(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_redis(monkeypatch, _FakeRedis(epochs={"contextunity:epoch:test_proj": "2000000000"}))
        _enable_redis_for_revocation(monkeypatch)
        token = ContextToken(
            token_id="session:test_proj:1000000000",
            iat=1000000000.0,
            permissions=(Permissions.BRAIN_READ,),
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="token revoked")

    @pytest.mark.asyncio
    async def test_revocation_epoch_check_allows_token_issued_after_bump(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_redis(monkeypatch, _FakeRedis(epochs={"contextunity:epoch:test_proj": "1000000000"}))
        _enable_redis_for_revocation(monkeypatch)
        token = ContextToken(
            token_id="session:test_proj:2000000000",
            iat=2000000000.0,
            permissions=(Permissions.BRAIN_READ,),
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        assert handler is _PASSTHROUGH

    @pytest.mark.asyncio
    async def test_revocation_epoch_check_uses_precise_iat_not_truncated_token_id(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_redis(monkeypatch, _FakeRedis(epochs={"contextunity:epoch:test_proj": repr(1000.900)}))
        _enable_redis_for_revocation(monkeypatch)
        token = ContextToken(
            token_id="session:test_proj:1000",
            iat=1000.950,
            permissions=(Permissions.BRAIN_READ,),
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        assert handler is _PASSTHROUGH

    @pytest.mark.asyncio
    async def test_revocation_epoch_check_skipped_without_iat(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("redis.asyncio.from_url", _explode_redis)
        token = ContextToken(
            token_id="session:test_proj:1000000000",
            iat=None,
            permissions=(Permissions.BRAIN_READ,),
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        assert handler is _PASSTHROUGH

    @pytest.mark.asyncio
    async def test_revocation_epoch_check_passes_when_no_epoch_ever_set(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _patch_redis(monkeypatch, _FakeRedis())
        _enable_redis_for_revocation(monkeypatch)
        token = ContextToken(
            token_id="session:test_proj:1000000000",
            iat=1000000000.0,
            permissions=(Permissions.BRAIN_READ,),
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        assert handler is _PASSTHROUGH

    @pytest.mark.asyncio
    @pytest.mark.parametrize("epoch", ["malformed", "NaN", "inf", "-inf"])
    async def test_revocation_epoch_check_denies_unknown_epoch_state(
        self, monkeypatch: pytest.MonkeyPatch, epoch: str
    ) -> None:
        _patch_redis(monkeypatch, _FakeRedis(epochs={"contextunity:epoch:test_proj": epoch}))
        _enable_redis_for_revocation(monkeypatch)
        token = ContextToken(
            token_id="session:test_proj:1000000000",
            iat=1000000000.0,
            permissions=(Permissions.BRAIN_READ,),
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="token revoked")

    @pytest.mark.asyncio
    async def test_revocation_denies_when_redis_client_construction_fails(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fail_construction(*_args: object, **_kwargs: object) -> _FakeRedis:
            raise ValueError("invalid redis URL")

        monkeypatch.setattr("redis.asyncio.from_url", fail_construction)
        _enable_redis_for_revocation(monkeypatch)
        token = ContextToken(
            token_id="session:test_proj:1000000000",
            iat=1000000000.0,
            permissions=(Permissions.BRAIN_READ,),
        )
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(token))
        await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="token revoked")


def _session_token(**overrides: object) -> ContextToken:
    claims = ContextToken(
        token_id=str(uuid.uuid4()),
        token_kind=TokenKind.SESSION,
        project_binding=ProjectBound("proj-s"),
        permissions=(Permissions.BRAIN_READ,),
        iat=1000.950,
        revocation_id="session:proj-s:rid",
    )
    return replace(claims, **overrides)


def _shield_signer(tmp_path: Path) -> Ed25519Backend:
    path = tmp_path / "session.key"
    _ = path.write_bytes(
        Ed25519PrivateKey.generate().private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return Ed25519Backend(private_key_path=str(path), kid="proj-s:session-v1")


class TestSignedSessionAuthority:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("overrides", "epoch", "revoked", "denial"),
        [
            ({}, "1000.900", "", None),
            ({"iat": 1000.850}, "1000.900", "", "token revoked"),
            ({}, "1000.900", "rid", "token revoked"),
            ({"iat": None}, "1000.900", "", "invalid token binding"),
            ({"project_binding": None}, "1000.900", "", "invalid token binding"),
            ({"exp_unix": 1.0}, "1000.900", "", "token expired"),
            ({"project_binding": ProjectBound("proj-t")}, "1000.900", "", "invalid token binding"),
            ({"token_kind": TokenKind.ROOT}, "2000", "", "invalid token binding"),
            ({"token_kind": TokenKind.SERVICE}, "2000", "", "invalid token binding"),
            ({"token_kind": None}, "2000", "", "invalid token binding"),
        ],
        ids=["live", "epoch", "per-token", "no-iat", "unbound", "expired", "project", "root", "service", "stripped"],
    )
    async def test_shield_signed_session_claims_govern_admission(
        self,
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        overrides: dict[str, object],
        epoch: str,
        revoked: str,
        denial: str | None,
    ) -> None:
        signer = _shield_signer(tmp_path)
        _patch_redis(
            monkeypatch,
            _FakeRedis(revoked=frozenset({revoked}), epochs={"contextunity:epoch:proj-s": epoch}),
        )
        _enable_redis_for_revocation(monkeypatch)
        backend_resolver.reset_session_verifier_cache()
        backend_resolver.cache_session_verifier(shield_url="shield:50054", kid="proj-s:session-v1", backend=signer)
        raw = serialize_token(_session_token(**overrides), backend=signer)

        try:
            handler = await _intercept(
                _interceptor(shield_url="shield:50054"),
                "/test.Service/SearchCells",
                [("authorization", f"Bearer {raw}")],
            )
        finally:
            backend_resolver.reset_session_verifier_cache()

        if denial is None:
            assert handler is _PASSTHROUGH
        else:
            await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason=denial)

    @pytest.mark.asyncio
    async def test_platform_hmac_cannot_sign_a_session(self) -> None:
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", _token_metadata(_session_token()))
        await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="invalid token binding")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("token_id", "kind", "binding", "iat"),
        [
            (None, TokenKind.SESSION, None, 1000.0),
            (None, TokenKind.SESSION, PlatformBound(), 1000.0),
            (None, TokenKind.SESSION, ProjectBound("proj-s"), float("nan")),
            (None, TokenKind.SESSION, ProjectBound("proj-s"), float("inf")),
            ("session:proj-s:1000", None, ProjectBound("proj-t"), 1000.0),
            ("session:proj-s:1000", None, ProjectBound("proj-t"), None),
        ],
        ids=["unbound", "platform-bound", "nan-iat", "inf-iat", "legacy-conflict", "legacy-conflict-no-iat"],
    )
    async def test_uncheckable_session_claims_are_revoked(
        self,
        monkeypatch: pytest.MonkeyPatch,
        token_id: str | None,
        kind: TokenKind | None,
        binding: ProjectBinding | None,
        iat: float | None,
    ) -> None:
        # A healthy, empty store: only the claim guards can produce a revocation.
        _patch_redis(monkeypatch, _FakeRedis())
        _enable_redis_for_revocation(monkeypatch)
        token = ContextToken(token_id=token_id or str(uuid.uuid4()), token_kind=kind, project_binding=binding, iat=iat)
        assert await backend_resolver.is_token_revoked(token)


class TestMetadataNormalization:
    def test_grpc_container_shapes_preserve_authorization(self) -> None:
        pairs = [("authorization", "Bearer abc"), ("x-tenant", "sample_project")]
        for kind in _METADATA_KINDS:
            container = _as_metadata_container(pairs, kind)
            result = invocation_metadata_as_dict(container)
            assert result.get("authorization") == "Bearer abc", f"lost auth header for kind={kind}"
            assert result.get("x-tenant") == "sample_project", f"lost x-tenant for kind={kind}"

    def test_dict_metadata_supported(self) -> None:
        assert invocation_metadata_as_dict({"authorization": "Bearer abc"}) == {"authorization": "Bearer abc"}

    def test_bytes_values_preserved(self) -> None:
        result = invocation_metadata_as_dict((("bin-header", b"\x00\x01"),))
        assert result.get("bin-header") == b"\x00\x01"

    """
    @pytest.mark.parametrize("bad", [None, "authorization: Bearer x", b"raw", 42])
    """

    @pytest.mark.parametrize("bad", [None, "authorization: Bearer malformed", 42])
    def test_non_pair_iterables_yield_empty(self, bad: object) -> None:
        assert invocation_metadata_as_dict(bad) == {}


class TestHmacFallbackSemantics:
    @pytest.mark.asyncio
    async def test_hmac_without_env_secret_rejects(self, monkeypatch: pytest.MonkeyPatch) -> None:
        token = ContextToken(token_id="hmac-empty", permissions=(Permissions.BRAIN_READ,))
        metadata = _token_metadata(token)
        monkeypatch.setattr(get_core_config().security, "platform_secret", "")
        handler = await _intercept(_interceptor(), "/test.Service/SearchCells", metadata)
        await _assert_denied(handler, code=grpc.StatusCode.UNAUTHENTICATED, reason="invalid token")


@pytest.mark.asyncio
async def test_session_verifier_cache_avoids_repeated_shield_fetch(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.core.security import backend_resolver

    backend_resolver.reset_session_verifier_cache()
    cached = HmacBackend("sample", "secret")
    backend_resolver.cache_session_verifier(
        shield_url="shield:50054",
        kid="sample:session-v1",
        backend=cached,
    )

    async def fail_fetch(*_args: object, **_kwargs: object) -> tuple[str, str]:
        pytest.fail("cached session verifier must not fetch Shield")

    monkeypatch.setattr(
        "contextunity.core.token_utils.fetch_project_public_key_async",
        fail_fetch,
    )
    try:
        resolved = await backend_resolver.build_verifier_backend(
            "sample:session-v1.payload.signature",
            shield_url="shield:50054",
        )
    finally:
        backend_resolver.reset_session_verifier_cache()

    assert resolved is cached


pytestmark = pytest.mark.unit
